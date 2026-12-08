
from pglast import parse_sql
from pglast.parser import ParseError
from pglast.visitors import Visitor


# PostgreSQL functions that are not permitted
FORBIDDEN_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_stat_file",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_logfile_rotate",
}


DATE_PG_TYPES = {
    "date",
    "timestamp",
    "timestamp without time zone",
    "timestamp with time zone",
    "timestamptz",
}

NUMERIC_CAST_TARGETS = {
    "numeric",
    "decimal",
    "int",
    "int2",
    "int4",
    "int8",
    "integer",
    "bigint",
    "smallint",
    "float4",
    "float8",
    "real",
    "double precision",
}

TEXT_SLICE_FUNCTIONS = {"substr", "substring", "left", "right"}


def _column_ref_name(node) -> tuple[str | None, str | None]:
    """Return (qualifier, column_name) from a ColumnRef AST node."""
    if type(node).__name__ != "ColumnRef" or not getattr(node, "fields", None):
        return None, None
    parts = [getattr(part, "sval", None) for part in node.fields]
    if len(parts) == 1 and parts[0]:
        return None, str(parts[0]).lower()
    if len(parts) >= 2 and parts[-1] and parts[-2]:
        return str(parts[-2]).lower(), str(parts[-1]).lower()
    if len(parts) >= 2 and parts[-2]:
        return str(parts[-2]).lower(), None
    return None, None


class FunctionValidator(Visitor):

    def __init__(self, column_types=None):
        super().__init__()
        self.forbidden_function = None
        self.cte_names: set[str] = set()
        self.referenced_tables: list[tuple[str | None, str]] = []
        self.declared_qualifiers: set[str] = set()
        self.qualified_refs: list[str] = []
        self.missing_from_error: str | None = None
        self.date_usage_error: str | None = None
        self.column_types = {
            str(k).lower(): str(v).lower()
            for k, v in (column_types or {}).items()
        }

    def visit_CommonTableExpr(self, ancestors, node):
        if getattr(node, "ctename", None):
            cte = str(node.ctename).lower()
            self.cte_names.add(cte)
            self.declared_qualifiers.add(cte)

    def visit_RangeVar(self, ancestors, node):
        relname = str(node.relname).lower() if getattr(node, "relname", None) else ""
        schemaname = str(node.schemaname).lower() if getattr(node, "schemaname", None) else None
        alias_node = getattr(node, "alias", None)
        aliasname = str(alias_node.aliasname).lower() if alias_node and getattr(alias_node, "aliasname", None) else None
        if relname:
            self.referenced_tables.append((schemaname, relname))
            self.declared_qualifiers.add(aliasname or relname)

    def visit_RangeSubselect(self, ancestors, node):
        alias_node = getattr(node, "alias", None)
        if alias_node and getattr(alias_node, "aliasname", None):
            self.declared_qualifiers.add(str(alias_node.aliasname).lower())

    def visit_RangeFunction(self, ancestors, node):
        alias_node = getattr(node, "alias", None)
        if alias_node and getattr(alias_node, "aliasname", None):
            self.declared_qualifiers.add(str(alias_node.aliasname).lower())

    def visit_SelectStmt(self, ancestors, node):
        if (
            self.missing_from_error is None
            and getattr(node, "targetList", None)
            and getattr(node, "fromClause", None) is None
            and getattr(node, "larg", None) is None
            and getattr(node, "rarg", None) is None
            and not getattr(node, "valuesLists", None)
        ):
            # Check if any target expression references table columns without a FROM clause
            has_col_ref = {"found": False}

            class _ColFinder(Visitor):
                def visit_ColumnRef(self_inner, inner_ancestors, inner_node):
                    has_col_ref["found"] = True

            finder = _ColFinder()
            for target in node.targetList:
                finder(target)
            if has_col_ref["found"]:
                self.missing_from_error = "SQL references column(s) without a FROM table clause."

    def visit_ColumnRef(self, ancestors, node):
        qual, _ = _column_ref_name(node)
        if qual:
            self.qualified_refs.append(qual)

    def visit_TypeCast(self, ancestors, node):
        if self.date_usage_error is not None or not self.column_types:
            return
        _, col_name = _column_ref_name(getattr(node, "arg", None))
        if col_name and self.column_types.get(col_name) in DATE_PG_TYPES:
            type_node = getattr(node, "typeName", None)
            names = [getattr(n, "sval", "").lower() for n in (getattr(type_node, "names", None) or []) if getattr(n, "sval", None)]
            target_type = names[-1] if names else ""
            if target_type in NUMERIC_CAST_TARGETS:
                self.date_usage_error = (
                    f"Invalid cast of date/timestamp column '{col_name}' to {target_type}. "
                    "Use EXTRACT() or DATE_TRUNC() instead."
                )

    def visit_FuncCall(self, ancestors, node):

        function_name = ".".join(
            part.sval for part in node.funcname
        ).lower()

        # Check the actual function name, including schema-qualified calls
        function_name = function_name.split(".")[-1]

        if function_name in FORBIDDEN_FUNCTIONS:
            self.forbidden_function = function_name
            return

        if (
            self.date_usage_error is None
            and self.column_types
            and function_name in TEXT_SLICE_FUNCTIONS
            and getattr(node, "args", None)
        ):
            _, col_name = _column_ref_name(node.args[0])
            if col_name and self.column_types.get(col_name) in DATE_PG_TYPES:
                self.date_usage_error = (
                    f"Do not call {function_name.upper()}() on native date/timestamp column '{col_name}'. "
                    "Use EXTRACT() or DATE_TRUNC() instead."
                )


def validate_sql(sql, allowed_tables=None, column_types=None):
    """
    Validate SQL syntax, statement type, function safety, table access,
    declared aliases/FROM clauses, and date/timestamp safety rules.
    Only one SELECT statement is allowed.
    """

    if not sql or not sql.strip():
        return False, "SQL query is empty."

    try:
        statements = parse_sql(sql)

    except ParseError as e:
        return False, f"Invalid SQL syntax: {e}"

    except Exception:
        return False, "Unable to parse SQL query."

    if len(statements) == 0:
        return False, "SQL query is empty."

    if len(statements) > 1:
        return False, "Multiple SQL statements are not allowed."

    statement = statements[0].stmt

    if type(statement).__name__ != "SelectStmt":
        return False, "Only SELECT queries are allowed."

    # Inspect SQL AST for forbidden functions, aliases, FROM clauses, date casts, and table references
    validator = FunctionValidator(column_types=column_types)
    validator(statement)

    if validator.forbidden_function:
        return False, (
            f"Use of function '{validator.forbidden_function}' "
            "is not allowed."
        )

    if validator.missing_from_error:
        return False, validator.missing_from_error

    if validator.date_usage_error:
        return False, validator.date_usage_error

    for qual in validator.qualified_refs:
        if qual not in validator.declared_qualifiers:
            return False, (
                f"Undefined table or alias '{qual}'. "
                "Use plain column names or a table alias explicitly declared in FROM."
            )

    normalized_allowed = (
        {str(t).lower() for t in allowed_tables}
        if allowed_tables is not None
        else None
    )

    for schemaname, relname in validator.referenced_tables:
        if schemaname in {"app_auth", "pg_catalog", "information_schema"}:
            return False, f"Access to schema '{schemaname}' is not allowed."
        if schemaname is None and relname in validator.cte_names:
            continue
        if schemaname is not None and schemaname not in {"public", "uploaded"}:
            return False, f"Access to schema '{schemaname}' is not allowed."
        if normalized_allowed is not None and relname not in normalized_allowed:
            return False, f"Access to table '{relname}' is not authorized for this request."

    return True, "SQL is valid."


if __name__ == "__main__":

    test_queries = [
        "SELECT * FROM products",
        "SELECT COUNT(*) FROM customers",
        "SELECT SUM(quantity), AVG(quantity) FROM order_items",
        "SELECT NOW()",
        "SELECT CURRENT_DATE",
        "SELECT pg_sleep(10)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT pg_catalog.pg_ls_dir('/')",
        "DELETE FROM products",
        "SELECT 1; SELECT 2",
    ]

    print("\nSQL VALIDATOR TEST")
    print("=" * 60)

    for query in test_queries:

        valid, message = validate_sql(query)

        print("\nSQL:")
        print(query)

        print("Result:", valid)
        print("Message:", message)
