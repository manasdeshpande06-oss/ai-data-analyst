
import plotly.express as px


def generate_chart(analysis):
    """
    Generate a Plotly chart based on result analyzer output.
    """

    if not analysis or analysis.get("chart_type") is None:
        return None

    columns = analysis.get("columns", [])
    rows = analysis.get("rows", [])

    if not columns or not rows:
        return None

    # Convert database rows into dictionaries.
    data = []

    for row in rows:
        if len(row) != len(columns):
            return None

        record = {}

        for index, column in enumerate(columns):
            record[column] = row[index]

        data.append(record)

    chart_type = analysis.get("chart_type")
    x_column = analysis.get("x_column")

    try:

        if chart_type == "bar":

            y_column = analysis.get("y_column")

            if x_column not in columns or y_column not in columns:
                return None

            fig = px.bar(
                data,
                x=x_column,
                y=y_column,
                title=f"{y_column.replace('_', ' ').title()} by {x_column.replace('_', ' ').title()}",
                text_auto=".2s"
            )

        elif chart_type == "line":

            y_column = analysis.get("y_column")

            if x_column not in columns or y_column not in columns:
                return None

            fig = px.line(
                data,
                x=x_column,
                y=y_column,
                title=f"{y_column.replace('_', ' ').title()} Trend",
                markers=True
            )

        elif chart_type == "grouped_bar":

            numeric_columns = analysis.get("numeric_columns", [])

            if not numeric_columns or x_column not in columns:
                return None

            if not all(column in columns for column in numeric_columns):
                return None

            fig = px.bar(
                data,
                x=x_column,
                y=numeric_columns,
                barmode="group",
                title=f"Comparison of Measures by {x_column.replace('_', ' ').title()}"
            )

        elif chart_type == "pie":

            names_column = analysis.get("names_column")
            values_column = analysis.get("values_column")

            if names_column not in columns or values_column not in columns:
                return None

            fig = px.pie(
                data,
                names=names_column,
                values=values_column,
                title=f"{values_column.replace('_', ' ').title()} Distribution",
                hole=0.35
            )

        else:
            return None

        fig.update_layout(
            template="plotly_white",
            hovermode="closest",
            title_x=0.5,
            margin=dict(l=40, r=40, t=80, b=40)
        )

        if chart_type != "pie":
            fig.update_layout(
                xaxis_title=x_column.replace("_", " ").title()
            )

        if chart_type in ["bar", "line"]:
            fig.update_layout(
                yaxis_title=y_column.replace("_", " ").title()
            )

        return fig

    except (ValueError, KeyError, TypeError):
        return None


if __name__ == "__main__":

    analysis = {
        "result_type": "categorical_numeric",
        "chart_type": "bar",
        "columns": ["product_name", "sales"],
        "rows": [
            ("Eco Sequi Ut", 3321608.31),
            ("Classic A Magnam", 2744761.08),
            ("Advanced Expedita Veritatis", 2691336.30),
            ("Eco Et Nisi", 2688956.16),
            ("Ultra Consequatur Quibusdam", 2653397.19)
        ],
        "x_column": "product_name",
        "y_column": "sales"
    }

    fig = generate_chart(analysis)

    if fig is not None:
        fig.write_html("test_chart.html")
        print("Chart generated successfully!")
        print("Saved as: test_chart.html")
    else:
        print("Chart could not be generated.")
