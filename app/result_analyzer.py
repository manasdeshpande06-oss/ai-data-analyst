
def analyze_result(columns, rows, question=""):

    if not columns or not rows:
        return {
            "result_type": "empty",
            "chart_type": None,
            "message": "No results found."
        }

    column_names = [column.lower() for column in columns]

    number_of_columns = len(columns)

    numeric_columns = []

    for index, column in enumerate(columns):

        values = [
            row[index]
            for row in rows
            if row[index] is not None
        ]

        if values and all(
            isinstance(value, (int, float))
            or hasattr(value, "as_integer_ratio")
            for value in values
        ):
            numeric_columns.append(column)

    if not numeric_columns:
        return {
            "result_type": "table",
            "chart_type": None,
            "columns": columns,
            "rows": rows,
            "message": "Results are best displayed as a table."
        }

    # Understand the user's chart intent
    question_lower = question.lower()

    wants_distribution = any(
        keyword in question_lower
        for keyword in [
            "distribution",
            "proportion",
            "percentage breakdown",
            "share by",
            "composition"
        ]
    )

    wants_trend = any(
        keyword in question_lower
        for keyword in [
            "trend",
            "over time",
            "monthly",
            "weekly",
            "yearly",
            "quarterly"
        ]
    )

    wants_ranking = any(
        keyword in question_lower
        for keyword in [
            "top ",
            "bottom ",
            "highest",
            "lowest",
            "rank",
            "ranking"
        ]
    )

    # Identify categorical columns
    categorical_columns = [
        column for column in columns
        if column not in numeric_columns
    ]

    # Detect time-related columns
    time_keywords = [
        "date",
        "month",
        "year",
        "week",
        "quarter",
        "time"
    ]

    time_columns = [
        column for column in columns
        if any(
            keyword in column.lower()
            for keyword in time_keywords
        )
    ]

    # Time-series chart
    if time_columns and numeric_columns and len(numeric_columns) == 1 and (
    wants_trend or not wants_distribution
    ):
        return {
            "result_type": "time_series",
            "chart_type": "line",
            "columns": columns,
            "rows": rows,
            "x_column": time_columns[0],
            "y_column": numeric_columns[0],
            "message": "A line chart is suitable for showing trends over time."
        }

    # Pie chart for category distribution
    if (
        wants_distribution
        and not wants_ranking
        and number_of_columns == 2
        and len(numeric_columns) == 1
        and categorical_columns
    ):

        category_column = categorical_columns[0]

        category_count = len(set(
            row[columns.index(category_column)]
            for row in rows
        ))

        if 2 <= category_count <= 5:

            return {
                "result_type": "categorical_distribution",
                "chart_type": "pie",
                "columns": columns,
                "rows": rows,
                "names_column": category_column,
                "values_column": numeric_columns[0],
                "message": "A pie chart is suitable for showing category distribution."
            }

    # Multiple numeric columns
    if len(numeric_columns) >= 2:

        return {
            "result_type": "multiple_numeric",
            "chart_type": "grouped_bar",
            "columns": columns,
            "rows": rows,
            "numeric_columns": numeric_columns,
            "x_column": categorical_columns[0] if categorical_columns else columns[0],
            "message": "A grouped bar chart can compare multiple numeric measures."
        }

    # One categorical column and one numeric column
    if number_of_columns == 2 and len(numeric_columns) == 1:

        return {
            "result_type": "categorical_numeric",
            "chart_type": "bar",
            "columns": columns,
            "rows": rows,
            "x_column": categorical_columns[0],
            "y_column": numeric_columns[0],
            "message": "A bar chart is suitable for comparing categories."
        }

    return {
        "result_type": "table",
        "chart_type": None,
        "columns": columns,
        "rows": rows,
        "message": "Results are best displayed as a table."
    }

def calculate_result_facts(columns, rows):
    """
    Calculate verified numerical facts from SQL query results.
    """

    from decimal import Decimal

    if not columns or not rows:
        return {
            "message": "No data available for analysis."
        }

    numeric_columns = {}

    for index, column in enumerate(columns):

        values = [
            row[index]
            for row in rows
            if row[index] is not None
            and isinstance(row[index], (int, float, Decimal))
            and not isinstance(row[index], bool)
        ]

        if values:
            numeric_columns[column] = [
                float(value) for value in values
            ]

    if not numeric_columns:
        return {
            "message": "No numerical data available."
        }

    if len(rows) == 1 and len(numeric_columns) == 1:

        column = list(numeric_columns.keys())[0]
        value = numeric_columns[column][0]

        return {
            "result_type": "single_aggregate",
            "column": column,
            "value": round(value, 2),
            "result_count": 1
        }

    facts = {}

    for column, values in numeric_columns.items():

        facts[column] = {
            "count": len(values),
            "total": round(sum(values), 2),
            "average": round(sum(values) / len(values), 2),
            "minimum": round(min(values), 2),
            "maximum": round(max(values), 2)
        }

    # Identify the first categorical column
    categorical_columns = [
        column for column in columns
        if column not in numeric_columns
    ]

    if categorical_columns and len(numeric_columns) >= 1:

        category_column = categorical_columns[0]
        numeric_column = list(numeric_columns.keys())[0]

        category_index = columns.index(category_column)
        numeric_index = columns.index(numeric_column)

        category_values = [
            (
                row[category_index],
                float(row[numeric_index])
            )
            for row in rows
            if row[numeric_index] is not None
        ]

        sorted_values = sorted(
            category_values,
            key=lambda item: item[1],
            reverse=True
        )

        facts["top_3"] = [
            {
                "category": category,
                "value": round(value, 2)
            }
            for category, value in sorted_values[:3]
        ]

        facts["bottom_3"] = [
            {
                "category": category,
                "value": round(value, 2)
            }
            for category, value in sorted_values[-3:]
        ]

        total = sum(value for _, value in category_values)

        if total > 0:

            facts["top_3_shares"] = [
                {
                    "category": category,
                    "percentage": round(
                        value / total * 100, 2
                    )
                }
                for category, value in sorted_values[:3]
            ]

            facts["top_3_combined_share"] = round(
                sum(value for _, value in sorted_values[:3])
                / total * 100,
                2
            )

            facts["percentage_basis"] = "returned_result_rows"

    return facts