
import streamlit as st
import requests
import pandas as pd
import plotly.express as px

# ==================================================
# CONFIGURATION
# ==================================================

API_URL = "http://127.0.0.1:8000"
QUERY_URL = f"{API_URL}/query"

st.set_page_config(
    page_title="Analyst | Business Intelligence",
    page_icon="A",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==================================================
# WARM PAPER & FOREST DESIGN SYSTEM
# ==================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
    --paper: #F7F6F3;
    --white: #FFFFFF;
    --border: #E5E3DC;
    --text: #1C1B18;
    --muted: #6E6B64;
    --forest: #166534;
    --forest-light: #EAF2EC;
}

html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
    color: var(--text);
}

.stApp {
    background: var(--paper);
}

[data-testid="stSidebar"] {
    background: var(--paper);
    border-right: 1px solid var(--border);
}

.block-container {
    max-width: 1450px;
    padding: 2.2rem 2.5rem 4rem 2.5rem;
}

h1, h2, h3 {
    font-family: 'Manrope', sans-serif !important;
    color: var(--text) !important;
    letter-spacing: -0.6px;
}

h1 {
    font-size: 2rem !important;
    font-weight: 800 !important;
}

h2 {
    font-size: 1.35rem !important;
    font-weight: 700 !important;
}

h3 {
    font-size: 1rem !important;
    font-weight: 700 !important;
}

p, label {
    color: var(--text);
}

.brand {
    font-family: 'Manrope', sans-serif;
    font-size: 1.55rem;
    font-weight: 800;
    letter-spacing: -1px;
}

.brand span {
    color: var(--forest);
}

.sidebar-caption {
    color: var(--muted);
    font-size: 0.82rem;
    margin-top: -8px;
}

.nav-label {
    color: var(--muted);
    font-size: 0.69rem;
    font-weight: 700;
    letter-spacing: 1.3px;
    margin: 28px 0 8px 0;
}

.page-eyebrow {
    color: var(--muted);
    font-size: 0.70rem;
    font-weight: 700;
    letter-spacing: 1.4px;
    text-transform: uppercase;
}

.page-description {
    color: var(--muted);
    font-size: 0.91rem;
    margin-top: -8px;
}

.kpi-label {
    color: var(--muted);
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}

.kpi-value {
    color: var(--text);
    font-family: 'Manrope', sans-serif;
    font-size: 1.8rem;
    font-weight: 800;
    margin-top: 8px;
    overflow-wrap: anywhere;
}

.kpi-foot {
    color: var(--muted);
    font-size: 0.76rem;
    margin-top: 5px;
}

.panel-title {
    font-family: 'Manrope', sans-serif;
    font-size: 1.05rem;
    font-weight: 700;
    margin-bottom: 3px;
}

.panel-caption {
    color: var(--muted);
    font-size: 0.80rem;
    margin-bottom: 15px;
}

div[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--white);
    border-color: var(--border);
    border-radius: 9px;
}

.stButton > button {
    border: 1px solid var(--border);
    background: var(--white);
    color: var(--text);
    border-radius: 7px;
    font-weight: 600;
    transition: 0.15s ease;
}

.stButton > button:hover {
    border-color: var(--forest);
    color: var(--forest);
    background: var(--forest-light);
}

.stButton > button[kind="primary"] {
    background: var(--forest);
    border-color: var(--forest);
    color: white;
}

.stButton > button[kind="primary"]:hover {
    background: #14532D;
    color: white;
}

[data-testid="stChatInput"] {
    border-color: var(--border);
    background: var(--white);
}

[data-testid="stChatInput"]:focus-within {
    border-color: var(--forest);
}

[data-testid="stDataFrame"] {
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
}

[data-testid="stMetric"] {
    background: var(--white);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 15px;
}

[data-testid="stMetricLabel"] {
    color: var(--muted);
}

[data-testid="stExpander"] {
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--white);
}

hr {
    border-color: var(--border);
}

footer {
    visibility: hidden;
}

#MainMenu {
    visibility: hidden;
}
</style>
""", unsafe_allow_html=True)


# ==================================================
# API FUNCTIONS
# ==================================================

@st.cache_data(ttl=300, show_spinner=False)
def fetch_query(question):
    """Send a natural-language question to the existing API."""
    response = requests.post(
        QUERY_URL,
        json={"question": question},
        timeout=180
    )
    response.raise_for_status()
    return response.json()


def api_is_online():
    try:
        response = requests.get(API_URL, timeout=3)
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False


def get_result(data):
    result = data.get("result", {})
    return result if isinstance(result, dict) else {}


def get_dataframe(result):
    columns = result.get("columns", [])
    rows = result.get("rows", [])

    if columns and rows:
        return pd.DataFrame(rows, columns=columns)

    return None


def get_first_value(data):
    result = get_result(data)
    rows = result.get("rows", [])

    if rows and rows[0]:
        return rows[0][0]

    return None


def format_number(value):
    if value is None:
        return "—"

    try:
        number = float(value)

        if number.is_integer():
            return f"{int(number):,}"

        return f"{number:,.2f}"

    except (ValueError, TypeError):
        return str(value)


def make_chart(data, title, chart_type="line"):
    result = get_result(data)
    dataframe = get_dataframe(result)

    if dataframe is None or len(dataframe.columns) < 2:
        st.info("No chart data was returned for this query.")
        return

    x_column = dataframe.columns[0]
    y_column = dataframe.columns[1]

    dataframe[y_column] = pd.to_numeric(
        dataframe[y_column],
        errors="coerce"
    )

    dataframe = dataframe.dropna(subset=[y_column])

    if dataframe.empty:
        st.info("There is no numeric data available to plot.")
        return

    if chart_type == "bar":
        figure = px.bar(
            dataframe,
            x=x_column,
            y=y_column,
            title=title,
            color_discrete_sequence=["#166534"]
        )
    else:
        figure = px.line(
            dataframe,
            x=x_column,
            y=y_column,
            title=title,
            markers=True,
            color_discrete_sequence=["#166534"]
        )

    figure.update_layout(
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(
            family="DM Sans",
            color="#1C1B18"
        ),
        title_font=dict(
            family="Manrope",
            size=16
        ),
        margin=dict(l=15, r=15, t=55, b=15),
        height=340,
        showlegend=False
    )

    figure.update_xaxes(
        showgrid=False,
        linecolor="#E5E3DC"
    )

    figure.update_yaxes(
        gridcolor="#F0EEE9",
        zeroline=False
    )

    st.plotly_chart(
        figure,
        use_container_width=True
    )


# ==================================================
# SESSION STATE
# ==================================================

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

if "explorer_result" not in st.session_state:
    st.session_state.explorer_result = None

if "explorer_question" not in st.session_state:
    st.session_state.explorer_question = ""


# ==================================================
# SIDEBAR NAVIGATION
# ==================================================

with st.sidebar:

    st.markdown(
        '<div class="brand"><span>◆</span> Analyst</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="sidebar-caption">Business intelligence platform</div>',
        unsafe_allow_html=True
    )

    st.markdown('<div class="nav-label">WORKSPACE</div>',
                unsafe_allow_html=True)

    page = st.radio(
        "Navigation",
        [
            "Overview",
            "AI Analyst",
            "Data Explorer",
            "System Information"
        ],
        label_visibility="collapsed"
    )

    st.markdown('<div class="nav-label">CONNECTION</div>',
                unsafe_allow_html=True)

    online = api_is_online()

    if online:
        st.success("API connected", icon=":material/check_circle:")
    else:
        st.error("API disconnected", icon=":material/error:")

    st.divider()

    st.markdown(
        '<div class="sidebar-caption">PostgreSQL · Llama 3.2 · FAISS</div>',
        unsafe_allow_html=True
    )


# ==================================================
# PAGE 1 — OVERVIEW DASHBOARD
# ==================================================

if page == "Overview":

    st.markdown(
        '<div class="page-eyebrow">BUSINESS INTELLIGENCE / OVERVIEW</div>',
        unsafe_allow_html=True
    )

    st.title("Business overview")

    st.markdown(
        '<div class="page-description">A consolidated view of your business performance and key metrics.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    if not online:
        st.error(
            "The FastAPI backend is not running. Start it before loading dashboard data."
        )
        st.stop()

    # ----------------------------------------------
    # FETCH LIVE KPI DATA
    # ----------------------------------------------

    with st.spinner("Loading business metrics..."):

        try:
            revenue_data = fetch_query("What is the total revenue?")
            orders_data = fetch_query("How many orders are there?")
            customers_data = fetch_query("How many customers are there?")
            refunds_data = fetch_query("How many refunds were issued?")

            revenue_value = get_first_value(revenue_data)
            orders_value = get_first_value(orders_data)
            customers_value = get_first_value(customers_data)
            refunds_value = get_first_value(refunds_data)

            kpi_error = None

        except Exception as error:
            kpi_error = str(error)

    if kpi_error:
        st.error(f"Unable to load dashboard metrics: {kpi_error}")
        st.stop()

    # ----------------------------------------------
    # KPI CARDS
    # ----------------------------------------------

    st.markdown(
        '<div class="page-eyebrow">KEY PERFORMANCE INDICATORS</div>',
        unsafe_allow_html=True
    )

    k1, k2, k3, k4 = st.columns(4)

    kpis = [
        (k1, "TOTAL REVENUE", revenue_value, "From order data"),
        (k2, "TOTAL ORDERS", orders_value, "Recorded orders"),
        (k3, "TOTAL CUSTOMERS", customers_value, "Registered customers"),
        (k4, "TOTAL REFUNDS", refunds_value, "Recorded returns")
    ]

    for column, label, value, footnote in kpis:
        with column:
            with st.container(border=True):
                st.markdown(
                    f'<div class="kpi-label">{label}</div>',
                    unsafe_allow_html=True
                )
                st.markdown(
                    f'<div class="kpi-value">{format_number(value)}</div>',
                    unsafe_allow_html=True
                )
                st.markdown(
                    f'<div class="kpi-foot">{footnote}</div>',
                    unsafe_allow_html=True
                )

    st.write("")

    # ----------------------------------------------
    # CHARTS
    # ----------------------------------------------

    st.markdown(
        '<div class="page-eyebrow">PERFORMANCE ANALYTICS</div>',
        unsafe_allow_html=True
    )

    chart_left, chart_right = st.columns([1.4, 1])

    with chart_left:
        with st.container(border=True):
            st.markdown(
                '<div class="panel-title">Revenue trend</div>',
                unsafe_allow_html=True
            )
            st.markdown(
                '<div class="panel-caption">Revenue grouped by month</div>',
                unsafe_allow_html=True
            )

            try:
                monthly_data = fetch_query(
                    "Show the monthly revenue trend."
                )
                make_chart(
                    monthly_data,
                    "Monthly revenue",
                    "line"
                )
            except Exception as error:
                st.warning(f"Could not load revenue trend: {error}")

    with chart_right:
        with st.container(border=True):
            st.markdown(
                '<div class="panel-title">Top products</div>',
                unsafe_allow_html=True
            )
            st.markdown(
                '<div class="panel-caption">Top 5 products by revenue</div>',
                unsafe_allow_html=True
            )

            try:
                products_data = fetch_query(
                    "What are the top 5 products by revenue?"
                )
                make_chart(
                    products_data,
                    "Top products by revenue",
                    "bar"
                )
            except Exception as error:
                st.warning(f"Could not load product chart: {error}")

    st.write("")

    # ----------------------------------------------
    # BUSINESS INSIGHTS
    # ----------------------------------------------

    with st.container(border=True):

        st.markdown(
            '<div class="panel-title">Business insights</div>',
            unsafe_allow_html=True
        )
        st.markdown(
            '<div class="panel-caption">Highlights from the latest product revenue analysis</div>',
            unsafe_allow_html=True
        )

        try:
            product_result = get_result(products_data)
            insights = product_result.get("insights", [])

            if isinstance(insights, str):
                insights = [insights]

            if insights:
                for insight in insights:
                    st.markdown(f"- {insight}")
            else:
                st.caption("No additional insights were returned.")

        except Exception:
            st.caption("Insights are not currently available.")

    st.caption(
        "Dashboard figures are retrieved from the connected business database. "
        "Results are cached for five minutes."
    )


# ==================================================
# PAGE 2 — AI ANALYST
# ==================================================

elif page == "AI Analyst":

    st.markdown(
        '<div class="page-eyebrow">INTELLIGENCE / AI ANALYST</div>',
        unsafe_allow_html=True
    )

    st.title("AI Analyst")

    st.markdown(
        '<div class="page-description">Ask questions about your business data and company documents.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    for message in st.session_state.chat_history:

        with st.chat_message(message["role"]):

            if message["role"] == "user":
                st.write(message["content"])

            elif "error" in message:
                st.error(message["error"])

            else:
                data = message["data"]
                intent = data.get("intent", "UNKNOWN")

                st.caption(f"REQUEST TYPE / {intent}")

                if intent == "DATA":
                    result = get_result(data)

                    st.markdown("### Analysis")
                    st.write(
                        result.get(
                            "answer",
                            "Query executed successfully."
                        )
                    )

                    dataframe = get_dataframe(result)

                    if dataframe is not None:
                        st.dataframe(
                            dataframe,
                            use_container_width=True,
                            hide_index=True
                        )

                    if result.get("insights"):
                        st.markdown("#### Business insights")
                        insights = result["insights"]

                        if isinstance(insights, str):
                            insights = [insights]

                        for insight in insights:
                            st.write(f"- {insight}")

                    if result.get("sql"):
                        with st.expander("View generated SQL"):
                            st.code(result["sql"], language="sql")

                    make_chart(data, "Query visualization", "bar")

                elif intent == "DOCUMENT":
                    st.markdown("### Policy answer")
                    st.write(data.get("answer", ""))

                elif intent == "HYBRID":
                    result = get_result(data)

                    st.markdown("### Combined analysis")
                    st.write(result.get("final_answer", ""))

                    data_result = result.get("data_result", {})
                    dataframe = get_dataframe(data_result)

                    if dataframe is not None:
                        st.dataframe(
                            dataframe,
                            use_container_width=True,
                            hide_index=True
                        )

                    if data_result.get("sql"):
                        with st.expander("View generated SQL"):
                            st.code(
                                data_result["sql"],
                                language="sql"
                            )

                    if result.get("document_answer"):
                        with st.expander("View document answer"):
                            st.write(result["document_answer"])

                else:
                    st.info(
                        data.get(
                            "message",
                            "Please ask about business data or company policies."
                        )
                    )

    question = st.chat_input(
        "Ask about revenue, orders, products, customers or policies..."
    )

    if question:

        st.session_state.chat_history.append({
            "role": "user",
            "content": question
        })

        try:
            with st.spinner("Analyzing your question..."):
                answer = fetch_query(question)

            st.session_state.chat_history.append({
                "role": "assistant",
                "data": answer
            })

        except Exception as error:
            st.session_state.chat_history.append({
                "role": "assistant",
                "error": str(error)
            })

        st.rerun()

    if st.button("Clear chat"):
        st.session_state.chat_history = []
        st.rerun()


# ==================================================
# PAGE 3 — DATA EXPLORER
# ==================================================

elif page == "Data Explorer":

    st.markdown(
        '<div class="page-eyebrow">DATA / EXPLORER</div>',
        unsafe_allow_html=True
    )

    st.title("Data explorer")

    st.markdown(
        '<div class="page-description">Run a business question and inspect its structured results and generated SQL.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    with st.form("explorer_form"):

        explorer_question = st.text_input(
            "Business question",
            placeholder="Example: What are the top 10 products by revenue?"
        )

        submitted = st.form_submit_button(
            "Run analysis",
            type="primary"
        )

    if submitted and explorer_question.strip():

        try:
            with st.spinner("Executing analysis..."):
                st.session_state.explorer_result = fetch_query(
                    explorer_question.strip()
                )
                st.session_state.explorer_question = explorer_question.strip()

        except Exception as error:
            st.error(f"Query failed: {error}")

    if st.session_state.explorer_result:

        data = st.session_state.explorer_result
        result = get_result(data)

        st.divider()

        st.markdown("#### Query details")
        st.write(st.session_state.explorer_question)
        st.caption(f"Detected intent: {data.get('intent', 'UNKNOWN')}")

        if data.get("intent") == "DATA":

            dataframe = get_dataframe(result)

            if dataframe is not None:
                st.markdown("#### Result table")
                st.dataframe(
                    dataframe,
                    use_container_width=True,
                    hide_index=True
                )

            if result.get("sql"):
                with st.expander("Generated SQL"):
                    st.code(result["sql"], language="sql")

            if result.get("insights"):
                st.markdown("#### Insights")
                insights = result["insights"]

                if isinstance(insights, str):
                    insights = [insights]

                for insight in insights:
                    st.write(f"- {insight}")

        elif data.get("intent") == "DOCUMENT":
            st.write(data.get("answer", ""))

        elif data.get("intent") == "HYBRID":
            st.write(result.get("final_answer", ""))

        else:
            st.info(data.get("message", "Unsupported question."))


# ==================================================
# PAGE 4 — SYSTEM INFORMATION
# ==================================================

elif page == "System Information":

    st.markdown(
        '<div class="page-eyebrow">PLATFORM / SYSTEM</div>',
        unsafe_allow_html=True
    )

    st.title("System information")

    st.markdown(
        '<div class="page-description">Technology stack and application connectivity.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    st.markdown("### Application status")

    status_col1, status_col2 = st.columns(2)

    with status_col1:
        with st.container(border=True):
            st.markdown("**FastAPI backend**")
            if online:
                st.success("Connected")
            else:
                st.error("Disconnected")

    with status_col2:
        with st.container(border=True):
            st.markdown("**API endpoint**")
            st.code(QUERY_URL)

    st.write("")

    st.markdown("### Technology stack")

    technologies = [
        ("Frontend", "Streamlit", "Dashboard and interactive interface"),
        ("Backend", "FastAPI", "API and request handling"),
        ("Database", "PostgreSQL", "Business data storage"),
        ("Language model", "Llama 3.2", "Intent classification and SQL generation"),
        ("Retrieval", "FAISS", "Document similarity search"),
        ("Embeddings", "all-MiniLM-L6-v2", "Text embeddings"),
        ("Visualization", "Plotly", "Interactive charts"),
        ("Data processing", "Python / Pandas", "Result analysis and processing")
    ]

    for category, technology, description in technologies:
        with st.container(border=True):
            col1, col2 = st.columns([1, 2])

            with col1:
                st.markdown(f"**{category}**")
                st.write(technology)

            with col2:
                st.markdown(
                    f'<div class="page-description">{description}</div>',
                    unsafe_allow_html=True
                )

    st.caption("AI Data Analyst · Business Intelligence Platform")
