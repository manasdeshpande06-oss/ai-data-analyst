import plotly.express as px


def generate_chart(analysis):
    """
    Generate a Plotly chart based on result analyzer output.
    """

    if not analysis:
        return None

    chart_type = analysis.get("chart_type")

    if chart_type is None:
        return None

    columns = analysis["columns"]
    rows = analysis["rows"]

    # Convert database rows into dictionaries
    data = []

    for row in rows:
        record = {}

        for index, column in enumerate(columns):
            record[column] = row[index]

        data.append(record)

    if chart_type == "bar":
        fig = px.bar(
            data,
            x=analysis["x_column"],
            y=analysis["y_column"],
            title="Data Analysis"
        )

    elif chart_type == "line":
        fig = px.line(
            data,
            x=analysis["x_column"],
            y=analysis["y_column"],
            title="Data Analysis"
        )

    else:
        return None

    fig.update_layout(
        template="plotly_white",
        xaxis_title=analysis["x_column"],
        yaxis_title=analysis["y_column"],
        hovermode="x unified"
    )

    return fig


if __name__ == "__main__":

    # Sample data for testing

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

    fig.write_html("test_chart.html")

print("Chart generated successfully!")
print("Saved as: test_chart.html")