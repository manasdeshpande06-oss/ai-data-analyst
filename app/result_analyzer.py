def analyze_result(columns, rows):

    if not columns or not rows:
        return {
            "result_type": "empty",
            "chart_type": None,
            "message": "No results found."
        }

    column_names = [column.lower() for column in columns]

    number_of_columns = len(columns)
    number_of_rows = len(rows)

    numeric_columns = []

    for index, column in enumerate(columns):

        values = []

        for row in rows:
            value = row[index]

            if value is not None:
                values.append(value)

        if values:

            if all(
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

    # Check for time-series data BEFORE generic categorical charts
    time_keywords = [
        "date",
        "month",
        "year",
        "week",
        "quarter",
        "time"
    ]

    has_time_column = any(
        keyword in column
        for column in column_names
        for keyword in time_keywords
    )

    if has_time_column and numeric_columns:

        return {
            "result_type": "time_series",
            "chart_type": "line",
            "columns": columns,
            "rows": rows,
            "x_column": columns[0],
            "y_column": numeric_columns[0],
            "message": "A line chart is suitable for showing trends over time."
        }

    # One categorical column + one numeric column
    if number_of_columns == 2 and len(numeric_columns) == 1:

        return {
            "result_type": "categorical_numeric",
            "chart_type": "bar",
            "columns": columns,
            "rows": rows,
            "x_column": columns[0],
            "y_column": numeric_columns[0],
            "message": "A bar chart is suitable for comparing categories."
        }

    # Multiple numeric columns
    if len(numeric_columns) >= 2:

        return {
            "result_type": "multiple_numeric",
            "chart_type": "bar",
            "columns": columns,
            "rows": rows,
            "numeric_columns": numeric_columns,
            "x_column": columns[0],
            "message": "A bar chart can compare the numeric measures."
        }

    return {
        "result_type": "table",
        "chart_type": None,
        "columns": columns,
        "rows": rows,
        "message": "Results are best displayed as a table."
    }


if __name__ == "__main__":

    columns = ["product_name", "sales"]

    rows = [
        ("Eco Sequi Ut", 3321608.31),
        ("Classic A Magnam", 2744761.08),
        ("Advanced Expedita Veritatis", 2691336.30),
        ("Eco Et Nisi", 2688956.16),
        ("Ultra Consequatur Quibusdam", 2653397.19)
    ]

    result = analyze_result(columns, rows)

    print("\nRESULT ANALYZER")
    print("=" * 60)

    for key, value in result.items():
        print(f"{key}: {value}")