import re
from collections import Counter
from app.schema_inspector import inspect_database


TABLE_KEYWORDS = {
    "customers": [
        "customer", "customers", "buyer", "buyers", "user", "users"
    ],
    "sellers": [
        "seller", "sellers", "vendor", "vendors", "merchant", "merchants"
    ],
    "categories": [
        "category", "categories", "type", "department"
    ],
    "products": [
        "product", "products", "item", "items", "goods"
    ],
    "discounts": [
        "discount", "discounts", "offer", "offers", "coupon", "coupons"
    ],
    "orders": [
        "order", "orders", "purchase", "purchases", "transaction"
    ],
    "order_items": [
        "order item", "order items", "quantity", "units", "sold", "sales"
    ],
    "payments": [
        "payment", "payments", "paid", "revenue", "amount paid"
    ],
    "shipments": [
        "shipment", "shipments", "shipping", "delivery", "delivered"
    ],
    "returns": [
        "return", "returns", "refund", "refunds", "returned"
    ],
    "reviews": [
        "review", "reviews", "rating", "ratings", "feedback"
    ]
}

GENERIC_QUERY_WORDS = {
    "total", "sum", "average", "avg", "count", "number", "many", "much",
    "most", "least", "highest", "lowest", "top", "bottom", "show", "list",
    "give", "find", "what", "which", "how", "each", "per", "by", "from",
    "the", "and", "or", "for", "with", "in", "on", "of", "all", "are",
    "is", "was", "were", "have", "has", "generated", "placed", "paid",
    "data", "dataset", "table", "file", "csv", "uploaded", "record", "records",
    "monthly", "daily", "weekly", "yearly", "quarterly", "annual",
}


def is_uploaded_table(table_name, schema_info=None):
    return (
        table_name.startswith("uploaded_")
        or (schema_info or {}).get("schema") == "uploaded"
    )


def _strip_upload_prefix(table_name):
    stripped = re.sub(r"^uploaded_u_[0-9a-f]{8}_", "", table_name)
    if stripped != table_name:
        return stripped
    if table_name.startswith("uploaded_"):
        return table_name[len("uploaded_"):]
    return table_name


def _singularize(word):
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("ses") and len(word) > 4:
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _has_word_match(question, term):
    if not term:
        return False
    if re.search(r"\b" + re.escape(term) + r"\b", question):
        return True
    singular = _singularize(term)
    if singular != term and re.search(r"\b" + re.escape(singular) + r"\b", question):
        return True
    if not term.endswith("s"):
        if re.search(r"\b" + re.escape(term + "s") + r"\b", question):
            return True
        if term.endswith("y") and len(term) > 3:
            if re.search(r"\b" + re.escape(term[:-1] + "ies") + r"\b", question):
                return True
    return False


def _uploaded_table_tokens(table_name):
    display_name = _strip_upload_prefix(table_name).lower()
    return [
        w for w in display_name.replace("_", " ").split()
        if len(w) >= 2 and w not in GENERIC_QUERY_WORDS
    ]


def _uploaded_terms(table_name, table_info):
    terms = set()
    for w in _uploaded_table_tokens(table_name):
        terms.add(w)
        terms.add(_singularize(w))
    for col in table_info.get("columns", []):
        col_name = col["name"].lower()
        terms.add(col_name)
        terms.add(_singularize(col_name))
        for part in col_name.replace("_", " ").split():
            if len(part) >= 3 and part not in GENERIC_QUERY_WORDS:
                terms.add(part)
                terms.add(_singularize(part))
    return terms


def _compute_uploaded_token_frequencies(schema):
    table_token_freq = Counter()
    col_token_freq = Counter()

    for table_name, info in schema.items():
        if not is_uploaded_table(table_name, info):
            continue

        seen_t = {_singularize(w) for w in _uploaded_table_tokens(table_name)}
        for w in seen_t:
            table_token_freq[w] += 1

        seen_c = set()
        for col in info.get("columns", []):
            col_name = col["name"].lower()
            seen_c.add(_singularize(col_name))
            for part in col_name.replace("_", " ").split():
                if len(part) >= 3 and part not in GENERIC_QUERY_WORDS:
                    seen_c.add(_singularize(part))
        for w in seen_c:
            col_token_freq[w] += 1

    return table_token_freq, col_token_freq


def _score_uploaded_table(question_lower, table_name, table_info, table_token_freq, col_token_freq):
    display_name = _strip_upload_prefix(table_name).lower()
    readable_table = display_name.replace("_", " ")
    table_words = _uploaded_table_tokens(table_name)

    table_match_score = 0
    column_match_score = 0
    matched_unique_tokens = 0
    matched_col_tokens = set()

    if readable_table and _has_word_match(question_lower, readable_table):
        table_match_score += 8
    elif _has_word_match(question_lower, table_name.lower()):
        table_match_score += 8

    for word in table_words:
        if _has_word_match(question_lower, word):
            freq = table_token_freq.get(_singularize(word), 1)
            if freq == 1:
                table_match_score += 6
                matched_unique_tokens += 1
            else:
                table_match_score += 2

    for column in table_info.get("columns", []):
        column_name = column["name"].lower()
        readable_col = column_name.replace("_", " ")
        col_freq = col_token_freq.get(_singularize(column_name), 1)

        if _has_word_match(question_lower, column_name) or (
            readable_col != column_name and _has_word_match(question_lower, readable_col)
        ):
            column_match_score += 6 if col_freq == 1 else 4
            if col_freq == 1:
                matched_unique_tokens += 1
            matched_col_tokens.add(_singularize(column_name))
        else:
            tokens = [
                t for t in readable_col.split()
                if len(t) >= 3 and t not in GENERIC_QUERY_WORDS
            ]
            for token in tokens:
                stem = _singularize(token)
                if stem in matched_col_tokens:
                    continue
                if _has_word_match(question_lower, token):
                    tok_freq = col_token_freq.get(stem, 1)
                    column_match_score += 4 if tok_freq == 1 else 2
                    if tok_freq == 1:
                        matched_unique_tokens += 1
                    matched_col_tokens.add(stem)
                    break

    total = table_match_score + column_match_score
    if total > 0 and (_has_word_match(question_lower, "uploaded") or _has_word_match(question_lower, "csv")):
        total += 2

    return {
        "total": total,
        "table_match": table_match_score,
        "column_match": column_match_score,
        "unique_matches": matched_unique_tokens,
    }


def _ecommerce_table_name_matched(question, table_name):
    table_words = [
        w for w in table_name.lower().replace("_", " ").split()
        if w not in GENERIC_QUERY_WORDS
    ]
    return any(_has_word_match(question, word) for word in table_words)


def calculate_relevance(question, table_name, schema, _freq_cache=None):

    question_lower = question.lower()
    table_info = schema[table_name]

    if is_uploaded_table(table_name, table_info):
        if _freq_cache is None:
            _freq_cache = _compute_uploaded_token_frequencies(schema)
        table_token_freq, col_token_freq = _freq_cache
        return _score_uploaded_table(
            question_lower,
            table_name,
            table_info,
            table_token_freq,
            col_token_freq,
        )["total"]

    score = 0

    # Existing e-commerce scoring (preserved for public schema)
    table_words = table_name.lower().replace("_", " ").split()

    for word in table_words:
        if word in question_lower:
            score += 3

    # Match keywords
    for keyword in TABLE_KEYWORDS.get(table_name, []):

        if keyword in question_lower:
            score += 2

    # Match column names
    for column in table_info["columns"]:

        column_name = column["name"].lower()
        readable_name = column_name.replace("_", " ")

        if column_name in question_lower:
            score += 1

        if readable_name in question_lower:
            score += 1

    return score


def get_related_tables(table_name, schema):

    """
    Find tables directly connected through
    foreign-key relationships.
    """

    related = set()

    # Tables referenced by this table
    for fk in schema[table_name]["foreign_keys"]:

        related.add(
            fk["references_table"]
        )

    # Tables that reference this table
    for other_table, info in schema.items():

        for fk in info["foreign_keys"]:

            if fk["references_table"] == table_name:

                related.add(other_table)

    return related


def select_tables_with_ambiguity_check(
    question,
    top_k=3,
    dataset=None,
    allowed_uploaded_tables=None,
):
    """
    Dynamically select the most relevant tables for a question across authorized
    `uploaded` tables and `public` schema, or scope explicitly to `dataset` when
    provided ("ecommerce" or a specific uploaded table name).
    """
    schema = inspect_database()

    if allowed_uploaded_tables is not None:
        allowed_set = set(allowed_uploaded_tables)
        schema = {
            name: info
            for name, info in schema.items()
            if (not is_uploaded_table(name, info)) or (name in allowed_set)
        }

    if dataset == "ecommerce":
        schema = {
            name: info for name, info in schema.items()
            if not is_uploaded_table(name, info)
        }
    elif dataset:
        if dataset in schema and is_uploaded_table(dataset, schema[dataset]):
            return {
                "tables": {dataset: schema[dataset]},
                "ambiguous": False,
                "candidate_tables": [],
                "message": None,
            }
        return {
            "tables": {},
            "ambiguous": False,
            "candidate_tables": [],
            "message": f"Dataset '{dataset}' was not found.",
        }

    question_lower = question.lower()
    freq_cache = _compute_uploaded_token_frequencies(schema)

    uploaded_details = []
    ecom_scores = []

    for table_name, table_info in schema.items():
        if is_uploaded_table(table_name, table_info):
            details = _score_uploaded_table(
                question_lower,
                table_name,
                table_info,
                freq_cache[0],
                freq_cache[1],
            )
            if details["total"] > 0:
                uploaded_details.append((table_name, details))
        else:
            score = calculate_relevance(question, table_name, schema, _freq_cache=freq_cache)
            if score > 0:
                ecom_scores.append((table_name, score))

    uploaded_details.sort(key=lambda x: x[1]["total"], reverse=True)
    ecom_scores.sort(key=lambda x: x[1], reverse=True)

    # Check if an e-commerce table was specifically named and is NOT covered
    # by a matching uploaded table.
    selected_group = None
    ambiguous_candidates = []

    if uploaded_details:
        top_uploaded_name, top_uploaded_info = uploaded_details[0]
        top_uploaded_score = top_uploaded_info["total"]

        # Check for ambiguity among uploaded datasets (equal top score,
        # neither matched uniquely by table name).
        tied_uploaded = [
            (name, info) for name, info in uploaded_details
            if info["total"] == top_uploaded_score
        ]
        if len(tied_uploaded) > 1 and all(info["table_match"] == 0 for _, info in tied_uploaded):
            ambiguous_candidates = [name for name, _ in tied_uploaded]
            return {
                "tables": {name: schema[name] for name in ambiguous_candidates},
                "ambiguous": True,
                "candidate_tables": ambiguous_candidates,
                "message": (
                    "Your question matches multiple uploaded datasets "
                    f"({', '.join(ambiguous_candidates)}). "
                    "Please specify which dataset you would like to query."
                ),
            }

        # Check whether an e-commerce-only table (not present in uploaded schemas)
        # is explicitly requested (e.g., "orders", "returns", "shipments").
        all_uploaded_terms = set()
        for t_name, _ in uploaded_details:
            all_uploaded_terms.update(_uploaded_terms(t_name, schema[t_name]))

        top_display = _strip_upload_prefix(top_uploaded_name).lower().replace("_", " ")
        explicit_upload_ref = (
            (top_display and _has_word_match(question_lower, top_display))
            or _has_word_match(question_lower, top_uploaded_name.lower())
            or _has_word_match(question_lower, "uploaded")
            or _has_word_match(question_lower, "csv")
        )

        # Count distinct e-commerce tables matched by their actual table name
        # whose concept is NOT covered by the matching uploaded dataset(s).
        uncovered_ecom_named = any(
            _ecommerce_table_name_matched(question_lower, t)
            and not any(
                _singularize(w) in all_uploaded_terms
                for w in t.lower().replace("_", " ").split()
                if w not in GENERIC_QUERY_WORDS
            )
            for t, _ in ecom_scores
        )

        # If an e-commerce entity (e.g. "orders", "returns", "products") was
        # explicitly named and NO uploaded table covers that entity in its table
        # name or columns (and the user did not explicitly name the uploaded table),
        # preserve the e-commerce tables.
        top_ecom_score = ecom_scores[0][1] if ecom_scores else 0

        if uncovered_ecom_named and not explicit_upload_ref:
            selected_group = ecom_scores
        elif uncovered_ecom_named and top_ecom_score > top_uploaded_score:
            selected_group = ecom_scores
        elif top_uploaded_info["column_match"] > 0 or top_uploaded_info["table_match"] > 0:
            # Uploaded CSV tables have no FKs to each other; keep only the top
            # uploaded winner unless a runner-up matches an additional distinct term
            # or explicitly has a table_match.
            top_terms = _uploaded_terms(top_uploaded_name, schema[top_uploaded_name])
            filtered_uploaded = [(top_uploaded_name, top_uploaded_score)]
            for name, info in uploaded_details[1:]:
                if info["table_match"] > 0 and info["total"] >= top_uploaded_score - 2:
                    filtered_uploaded.append((name, info["total"]))
                elif info["total"] >= top_uploaded_score and not (
                    _uploaded_terms(name, schema[name]) <= top_terms
                ):
                    filtered_uploaded.append((name, info["total"]))
            selected_group = filtered_uploaded
        else:
            selected_group = ecom_scores if top_ecom_score >= top_uploaded_score else [
                (name, info["total"]) for name, info in uploaded_details
            ]
    else:
        selected_group = ecom_scores

    selected_tables = [
        table
        for table, _ in selected_group
    ][:top_k]

    # Add related FK tables only when they also have some relevance
    for table in list(selected_tables):

        related_tables = get_related_tables(
            table,
            schema
        )

        for related in related_tables:

            related_score = calculate_relevance(
                question,
                related,
                schema,
                _freq_cache=freq_cache,
            )

            if related_score > 0:
                selected_tables.append(
                    related
                )

    # Remove duplicates
    selected_tables = list(
        dict.fromkeys(selected_tables)
    )

    return {
        "tables": {
            table: schema[table]
            for table in selected_tables
        },
        "ambiguous": False,
        "candidate_tables": [],
        "message": None,
    }


def retrieve_relevant_tables(question, top_k=3, dataset=None, allowed_uploaded_tables=None):
    return select_tables_with_ambiguity_check(
        question,
        top_k=top_k,
        dataset=dataset,
        allowed_uploaded_tables=allowed_uploaded_tables,
    )["tables"]


def format_schema_for_llm(schema):

    output = []

    for table_name, info in schema.items():

        table_schema = info.get("schema", "public")
        fq_name = f"{table_schema}.{table_name}" if table_schema == "uploaded" else table_name
        output.append(
            f"TABLE: {fq_name}"
        )

        output.append("COLUMNS:")

        for column in info["columns"]:
            col_name = column["name"]
            col_type = column["type"]
            col_type_lower = str(col_type).lower()
            hint = ""
            if col_type_lower in {"date", "timestamp without time zone", "timestamp with time zone", "timestamp"}:
                hint = " [native PostgreSQL date/timestamp: use EXTRACT/DATE_TRUNC directly; never cast to numeric or use SUBSTR]"
            elif table_schema == "uploaded" and col_type_lower in {"text", "character varying"} and "date" in col_name.lower():
                hint = " [stored as TEXT, not native DATE]"

            output.append(
                f"- {col_name} ({col_type}){hint}"
            )

        if info["primary_keys"]:

            output.append(
                "PRIMARY KEY: "
                + ", ".join(info["primary_keys"])
            )

        if info["foreign_keys"]:

            output.append("FOREIGN KEYS:")

            for fk in info["foreign_keys"]:

                output.append(
                    f"- {fk['column']} → "
                    f"{fk['references_table']}."
                    f"{fk['references_column']}"
                )

        output.append("")

    return "\n".join(output)


if __name__ == "__main__":

    question = input(
        "\nEnter your question: "
    )

    retrieved_schema = retrieve_relevant_tables(
        question
    )

    print("\n" + "=" * 70)
    print("RELEVANT TABLES")
    print("=" * 70)

    if not retrieved_schema:

        print("No relevant tables found.")

    else:

        for table in retrieved_schema:

            print(f"\n✓ {table}")

    print("\n" + "=" * 70)
    print("SCHEMA FOR LLM")
    print("=" * 70)

    print(
        format_schema_for_llm(
            retrieved_schema
        )
    )