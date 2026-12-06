
import json
import re
from ollama import chat

def build_safe_fallback(result_facts):
    """
    Generate a factual explanation directly from Python.
    """

    top_products = result_facts.get("top_3", [])

    if not top_products:
        return "Unable to generate a verified business interpretation."

    metric = next(
        (
            key for key, value in result_facts.items()
            if isinstance(value, dict)
            and "total" in value
        ),
        None
    )

    if metric is None:
        return "Unable to generate a verified business interpretation."

    metric_name = metric.replace("_", " ")

    lines = [
        "Key Finding:",
        f"The highest-ranked item is {top_products[0]['category']} "
        f"with {metric_name} of {top_products[0]['value']:,.2f}.",
        "",
        "Important Observations:"
    ]

    for item in top_products:
        lines.append(
            f"- {item['category']}: {item['value']:,.2f}"
        )

    shares = result_facts.get("top_3_shares", [])

    if shares:
        lines.append(
            "The following percentages are calculated "
            "within the returned result rows:"
        )

        for item in shares:
            lines.append(
                f"- {item['category']}: {item['percentage']:.2f}%"
            )

        combined_share = result_facts.get("top_3_combined_share")

        if combined_share is not None:
            lines.append(
                f"The combined share of these three items "
                f"within the returned rows is {combined_share:.2f}%."
            )

    lines.extend([
        "",
        "Business Interpretation:",
        "These results show the revenue ranking within the "
        "returned query results. They do not establish "
        "profitability, customer demand, or business growth."
    ])

    return "\n".join(lines)

def validate_insights(generated_text, result_facts):
    """
    Reject generated insights containing known unsupported claims.
    """

    text = generated_text.lower()
    
    # Reject currency symbols when currency is not specified.
    currency_symbols = ["$", "₹", "€", "£"]

    currency_is_specified = any(
        isinstance(details, dict)
        and details.get("currency") is not None
        for details in result_facts.values()
    )

    if not currency_is_specified:
        if any(symbol in generated_text for symbol in currency_symbols):
            return build_safe_fallback(result_facts)

    unsupported_phrases = [
        "most profitable",
        "more profitable",
        "highly profitable",
        "driving business growth",
        "drive business growth",
        "driving growth",
        "high demand",
        "in high demand",
        "total company revenue",
        "company's total revenue",
        "entire company revenue",
        "overall company revenue",
        "among all products",
        "across all products",
        "highest revenue among all",
        "all products in the business"
    ]


    if any(phrase in text for phrase in unsupported_phrases):
        return build_safe_fallback(result_facts)

    # Reject numerical values not supplied by Python.
    allowed_numbers = set()

    def collect_numbers(value):
        if isinstance(value, bool):
            return

        if isinstance(value, (int, float)):
            allowed_numbers.add(round(float(value), 2))

        elif isinstance(value, dict):
            for nested_value in value.values():
                collect_numbers(nested_value)

        elif isinstance(value, list):
            for item in value:
                collect_numbers(item)

    collect_numbers(result_facts)

    mentioned_numbers = re.findall(
        r"(?<![A-Za-z])\b\d[\d,]*(?:\.\d+)?\b",
        generated_text
    )

    for number in mentioned_numbers:
        try:
            value = round(float(number.replace(",", "")), 2)

            if value not in allowed_numbers:
                return build_safe_fallback(result_facts)

        except ValueError:
            return build_safe_fallback(result_facts)

    # Reject subjective descriptions.
    subjective_terms = [
        "moderate",
        "strong",
        "weak",
        "excellent",
        "poor"
    ]

    if any(term in text for term in subjective_terms):
        return build_safe_fallback(result_facts)

    # Reject percentages that were not calculated by Python.
    supplied_percentages = set()

    for details in result_facts.values():

        if not isinstance(details, dict):
            continue

        for item in details.get("top_3_shares", []):
            supplied_percentages.add(
                round(float(item["percentage"]), 2)
            )

        combined = details.get("top_3_combined_share")

        if combined is not None:
            supplied_percentages.add(round(float(combined), 2))

    mentioned_percentages = re.findall(
        r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*%",
        generated_text
    )

    for percentage in mentioned_percentages:

        try:
            number = float(percentage.replace(",", ""))

            if round(number, 2) not in supplied_percentages:
                return build_safe_fallback(result_facts)

        except ValueError:
            return build_safe_fallback(result_facts)

    # Returned-row percentages must not be described as total revenue.
    for details in result_facts.values():

        if (
            isinstance(details, dict)
            and details.get("percentage_basis") == "returned_result_rows"
        ):
            if "total revenue" in text or "overall revenue" in text:
                return build_safe_fallback(result_facts)

    return generated_text


def generate_insights(question, result_facts):
    """
    Generate business insights using verified Python facts.
    """

    if not result_facts or "message" in result_facts:
        return "Insufficient numerical data to generate business insights."

    # Handle single aggregate results directly using Python.
    for metric, details in result_facts.items():

        if (
            isinstance(details, dict)
            and details.get("result_type") == "single_aggregate"
        ):
            value = details.get("value")

            if not isinstance(value, (int, float)):
                return "Unable to generate insights: invalid aggregate value."

            formatted_value = f"{value:,.2f}"
            metric_name = metric.replace("_", " ")

            return (
                f"Key Finding:\n"
                f"The {metric_name} is {formatted_value}.\n\n"
                f"Important Observations:\n"
                f"A single aggregate value was returned.\n\n"
                f"Business Interpretation:\n"
                f"The SQL query returned {formatted_value} "
                f"for {metric_name}."
            )

    facts_json = json.dumps(result_facts, indent=2)

    prompt = f"""
You are a careful business data analyst.

Explain the SQL results using ONLY the supplied Python-calculated facts.

USER QUESTION:
{question}

VERIFIED FACTS:
{facts_json}

RULES:
1. Never invent names, values, percentages, or rankings.
2. Mention only categories supplied in the facts.
3. Revenue is not profit.
4. Do not claim customer demand or business growth.
5. Percentages based on returned rows must be described
   as percentages of returned rows, not total company revenue.
6. Do not perform additional calculations.
7. Do not make unsupported recommendations.
8. Never assume a currency symbol.
9. Use numerical values exactly as supplied in VERIFIED FACTS.
10. Do not calculate totals, averages, minimums, maximums, or percentages.
11. Do not use subjective terms such as moderate, strong, weak, excellent, or poor.
12. Do not make comparisons unless explicitly supported by the facts.
13. Do not describe a result as representative of the entire business unless the facts establish that.

OUTPUT FORMAT:

Key Finding:
State the strongest supported finding.

Important Observations:
Mention supported numerical facts.

Business Interpretation:
Explain only what the available results establish.

Return only the insights.
"""

    try:
        response = chat(
            model="llama3.2:3b",
            messages=[
                {"role": "user", "content": prompt}
            ],
            options={"temperature": 0}
        )

        generated_text = response.message.content.strip()

        return validate_insights(generated_text, result_facts)

    except Exception as error:
        return f"Unable to generate business insights: {error}"
