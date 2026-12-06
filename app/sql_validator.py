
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


class FunctionValidator(Visitor):

    def __init__(self):
        super().__init__()
        self.forbidden_function = None
        self.cte_names: set[str] = set()
        self.referenced_tables: list[tuple[str | None, str]] = []

    def visit_CommonTableExpr(self, ancestors, node):
        if getattr(node, "ctename", None):
            self.cte_names.add(str(node.ctename).lower())

    def visit_RangeVar(self, ancestors, node):
        relname = str(node.relname).lower() if getattr(node, "relname", None) else ""
        schemaname = str(node.schemaname).lower() if getattr(node, "schemaname", None) else None
        if relname:
            self.referenced_tables.append((schemaname, relname))

    def visit_FuncCall(self, ancestors, node):

        function_name = ".".join(
            part.sval for part in node.funcname
        ).lower()

        # Check the actual function name, including schema-qualified calls
        function_name = function_name.split(".")[-1]

        if function_name in FORBIDDEN_FUNCTIONS:
            self.forbidden_function = function_name


def validate_sql(sql, allowed_tables=None):
    """
    Validate SQL syntax, statement type, function safety, and optional table access.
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

    # Inspect SQL AST for forbidden function calls and table references
    validator = FunctionValidator()
    validator(statement)

    if validator.forbidden_function:
        return False, (
            f"Use of function '{validator.forbidden_function}' "
            "is not allowed."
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
