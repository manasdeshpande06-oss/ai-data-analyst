
import json
import re
from app.llm_client import LLMError, generate_text
from app.result_analyzer import _is_dimension_numeric_column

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
    if result_facts.get("result_type") == "single_aggregate":
        value = result_facts.get("value")
        metric = result_facts.get("column", "value")

        if not isinstance(value, (int, float)):
            return "Unable to generate insights: invalid aggregate value."

        formatted_value = f"{value:,.2f}"
        metric_name = str(metric).replace("_", " ")

        return (
            f"Key Finding:\n"
            f"The {metric_name} is {formatted_value}.\n\n"
            f"Important Observations:\n"
            f"A single aggregate value was returned.\n\n"
            f"Business Interpretation:\n"
            f"The SQL query returned {formatted_value} "
            f"for {metric_name}."
        )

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

    facts_json = json.dumps(result_facts, indent=2, default=str)

    numeric_summaries = [
        (key, details)
        for key, details in result_facts.items()
        if isinstance(details, dict)
        and {"count", "total", "average", "minimum", "maximum"}.issubset(details.keys())
    ]

    focus_metric = result_facts.get("focus_metric")
    if focus_metric:
        focused = next(((k, d) for k, d in numeric_summaries if k == focus_metric), None)
        if focused is not None:
            numeric_summaries = [focused] + [(k, d) for k, d in numeric_summaries if k != focus_metric]

    top_3 = result_facts.get("top_3")
    bottom_3 = result_facts.get("bottom_3")
    top_3_shares = result_facts.get("top_3_shares")
    top_3_combined_share = result_facts.get("top_3_combined_share")

    if isinstance(top_3, list) and top_3 and numeric_summaries:
        metric_key, summary = numeric_summaries[0]
        metric_label = str(metric_key).replace("_", " ")
        leader = top_3[0]
        leader_val = leader.get("value")
        leader_val_str = f"{leader_val:,.2f}" if isinstance(leader_val, (int, float)) else str(leader_val)
        row_count = int(summary["count"])

        secondary_notes = [
            f"{str(k).replace('_', ' ')}: {d['total']:,.2f}"
            for k, d in numeric_summaries[1:3]
            if isinstance(d.get("total"), (int, float))
            and not _is_dimension_numeric_column(k)
        ]

        if row_count == 1:
            obs_parts = [f"A single matching group ({leader.get('category')}) was returned with {metric_label} of {leader_val_str}."]
            if secondary_notes:
                obs_parts.append(f"Other reported metrics: {', '.join(secondary_notes)}.")
            return (
                f"Key Finding:\n"
                f"{leader.get('category')} ranks first with {metric_label} of {leader_val_str}.\n\n"
                f"Important Observations:\n"
                f"{' '.join(obs_parts)}\n\n"
                f"Business Interpretation:\n"
                f"The query isolated {leader.get('category')} as the top matching entry for {metric_label}."
            )

        leader_share_note = ""
        if isinstance(top_3_shares, list) and top_3_shares:
            pct = top_3_shares[0].get("percentage")
            if isinstance(pct, (int, float)):
                leader_share_note = f" ({pct}% of returned rows)"

        obs_parts = [
            "Top entries: "
            + ", ".join(
                f"{item.get('category')} ({item.get('value'):,.2f})"
                if isinstance(item.get("value"), (int, float))
                else f"{item.get('category')} ({item.get('value')})"
                for item in top_3
            )
            + ".",
            f"Across {row_count} returned rows, {metric_label} totals {summary['total']:,.2f} "
            f"with an average of {summary['average']:,.2f} "
            f"(range {summary['minimum']:,.2f} to {summary['maximum']:,.2f}).",
        ]
        if isinstance(top_3_combined_share, (int, float)):
            obs_parts.append(
                f"The top {len(top_3)} entries account for {top_3_combined_share}% of the returned rows."
            )
        elif isinstance(bottom_3, list) and bottom_3 and len(top_3) > 1:
            lowest = bottom_3[-1]
            if isinstance(lowest.get("value"), (int, float)):
                obs_parts.append(
                    f"Lowest returned entry: {lowest.get('category')} ({lowest.get('value'):,.2f})."
                )
        if secondary_notes:
            obs_parts.append(f"Additional returned totals: {', '.join(secondary_notes)}.")

        return (
            f"Key Finding:\n"
            f"{leader.get('category')} has the highest {metric_label} at {leader_val_str}{leader_share_note}.\n\n"
            f"Important Observations:\n"
            f"{' '.join(obs_parts)}\n\n"
            f"Business Interpretation:\n"
            f"The returned query rows establish the distribution of {metric_label} across {row_count} groups."
        )

    if numeric_summaries:
        metric_key, summary = numeric_summaries[0]
        metric_label = str(metric_key).replace("_", " ")
        row_count = int(summary["count"])
        if row_count == 1:
            metric_pairs = [
                f"{str(k).replace('_', ' ')}: {d['total']:,.2f}"
                for k, d in numeric_summaries
                if isinstance(d.get("total"), (int, float))
            ]
            return (
                f"Key Finding:\n"
                f"The query returned {metric_label} of {summary['total']:,.2f}.\n\n"
                f"Important Observations:\n"
                f"Reported summary values: {', '.join(metric_pairs)}.\n\n"
                f"Business Interpretation:\n"
                f"These figures represent the aggregate result for the requested metric(s)."
            )
        return (
            f"Key Finding:\n"
            f"Across {row_count} returned rows, {metric_label} averages {summary['average']:,.2f} "
            f"(total {summary['total']:,.2f}).\n\n"
            f"Important Observations:\n"
            f"Values range from a minimum of {summary['minimum']:,.2f} to a maximum of {summary['maximum']:,.2f}.\n\n"
            f"Business Interpretation:\n"
            f"These metrics summarize the {row_count} rows returned for this query."
        )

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
        generated_text = generate_text(
            prompt,
            temperature=0.0,
            max_output_tokens=180,
        )

        return validate_insights(generated_text, result_facts)

    except LLMError:
        raise
    except Exception as error:
        return f"Unable to generate business insights: {error}"
