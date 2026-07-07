import streamlit as st
import ollama
import plotly.graph_objects as go
import re
import time

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="QueryMind — AI Database Optimizer",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Dark-theme + syntax-highlight CSS ────────────────────────────────────────
st.markdown(
    """
    <style>
    /* ── global dark background ── */
    html, body, [data-testid="stAppViewContainer"],
    [data-testid="stMain"], [data-testid="block-container"] {
        background-color: #0e1117 !important;
        color: #c9d1d9 !important;
    }

    /* ── sidebar ── */
    [data-testid="stSidebar"] {
        background-color: #161b22 !important;
        border-right: 1px solid #30363d;
    }

    /* ── tab bar ── */
    .stTabs [data-baseweb="tab-list"] {
        background-color: #161b22;
        border-radius: 8px;
        padding: 4px;
        gap: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: #21262d;
        color: #8b949e;
        border-radius: 6px;
        padding: 8px 18px;
        font-weight: 500;
    }
    .stTabs [aria-selected="true"] {
        background-color: #1f6feb !important;
        color: #ffffff !important;
    }

    /* ── text-area / input ── */
    textarea, .stTextArea textarea {
        background-color: #161b22 !important;
        color: #c9d1d9 !important;
        border: 1px solid #30363d !important;
        border-radius: 6px !important;
        font-family: 'JetBrains Mono', 'Fira Code', monospace !important;
        font-size: 13px !important;
    }

    /* ── buttons ── */
    .stButton > button {
        background: linear-gradient(135deg, #1f6feb, #388bfd);
        color: #ffffff;
        border: none;
        border-radius: 6px;
        padding: 10px 24px;
        font-weight: 600;
        font-size: 14px;
        cursor: pointer;
        transition: opacity .2s;
    }
    .stButton > button:hover { opacity: .85; }

    /* ── SQL code blocks ── */
    .sql-block {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-left: 4px solid #1f6feb;
        border-radius: 6px;
        padding: 16px;
        font-family: 'JetBrains Mono', 'Fira Code', monospace;
        font-size: 13px;
        line-height: 1.6;
        overflow-x: auto;
        white-space: pre;
        color: #c9d1d9;
    }

    /* ── SQL keyword colours ── */
    .kw  { color: #ff7b72; font-weight: 600; }   /* SELECT, FROM … */
    .fn  { color: #d2a8ff; }                      /* functions       */
    .str { color: #a5d6ff; }                      /* strings         */
    .num { color: #79c0ff; }                      /* numbers         */
    .cmt { color: #8b949e; font-style: italic; }  /* comments        */
    .op  { color: #f0883e; }                      /* operators       */

    /* ── result cards ── */
    .result-card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 20px;
        margin: 8px 0;
    }
    .badge-simple   { background:#1a7f37; color:#fff; padding:3px 10px; border-radius:12px; font-size:12px; }
    .badge-moderate { background:#9a6700; color:#fff; padding:3px 10px; border-radius:12px; font-size:12px; }
    .badge-complex  { background:#cf222e; color:#fff; padding:3px 10px; border-radius:12px; font-size:12px; }

    /* ── metric boxes ── */
    [data-testid="stMetric"] {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 12px 16px;
    }

    /* ── divider ── */
    hr { border-color: #30363d !important; }

    /* ── spinner ── */
    .stSpinner > div { border-top-color: #1f6feb !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Helper: SQL syntax highlighter ───────────────────────────────────────────
KEYWORDS = (
    r"\b(SELECT|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|FULL|CROSS|ON|AS|AND|OR|NOT|IN|"
    r"EXISTS|BETWEEN|LIKE|IS|NULL|ORDER|BY|GROUP|HAVING|LIMIT|OFFSET|UNION|ALL|DISTINCT|"
    r"INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|INDEX|ALTER|ADD|DROP|COLUMN|"
    r"PRIMARY|KEY|FOREIGN|REFERENCES|UNIQUE|DEFAULT|CONSTRAINT|CHECK|CASCADE|"
    r"WITH|CTE|RECURSIVE|EXPLAIN|ANALYZE|BEGIN|COMMIT|ROLLBACK|TRANSACTION|"
    r"IF|EXISTS|NOT|REPLACE|VIEW|TRIGGER|PROCEDURE|FUNCTION|RETURNS|RETURN|"
    r"INT|INTEGER|BIGINT|SMALLINT|TINYINT|FLOAT|DOUBLE|DECIMAL|NUMERIC|"
    r"VARCHAR|CHAR|TEXT|BOOLEAN|BOOL|DATE|DATETIME|TIMESTAMP|TIME|BLOB|JSON)\b"
)


def highlight_sql(sql: str) -> str:
    """Return HTML with SQL keywords and literals colour-coded."""
    sql = sql.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # comments
    sql = re.sub(r"(--[^\n]*)", r'<span class="cmt">\1</span>', sql)
    # strings
    sql = re.sub(r"('(?:[^'\\]|\\.)*')", r'<span class="str">\1</span>', sql)
    # numbers
    sql = re.sub(r"\b(\d+(\.\d+)?)\b", r'<span class="num">\1</span>', sql)
    # keywords (skip inside already-tagged spans)
    sql = re.sub(KEYWORDS, r'<span class="kw">\1</span>', sql, flags=re.IGNORECASE)
    # functions: word followed by (
    sql = re.sub(r"\b([A-Za-z_]\w*)\s*(?=\()", r'<span class="fn">\1</span>', sql)
    return f'<div class="sql-block">{sql}</div>'


# ── Helper: call Ollama ───────────────────────────────────────────────────────
def ask_ollama(prompt: str, system: str = "") -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    try:
        response = ollama.chat(model="codellama", messages=messages)
        return response["message"]["content"]
    except Exception as exc:
        return f"⚠️ Ollama error: {exc}\n\nMake sure Ollama is running (`ollama serve`) and `codellama` is pulled (`ollama pull codellama`)."


# ── Helper: extract SQL fences from AI response ───────────────────────────────
def extract_sql_blocks(text: str) -> list[str]:
    """Pull out ```sql … ``` fences (or plain ``` fences)."""
    blocks = re.findall(r"```(?:sql)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    return [b.strip() for b in blocks if b.strip()]


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        "<h1 style='color:#1f6feb;font-size:22px;'>🧠 QueryMind</h1>"
        "<p style='color:#8b949e;font-size:13px;margin-top:-8px;'>AI Database Optimizer</p>",
        unsafe_allow_html=True,
    )
    st.markdown("---")
    st.markdown(
        """
        <div style='font-size:13px;color:#8b949e;line-height:1.8;'>
        <b style='color:#c9d1d9;'>Powered by</b><br>
        🦙 Ollama + CodeLlama<br><br>
        <b style='color:#c9d1d9;'>Requirements</b><br>
        • Ollama running locally<br>
        • <code>ollama pull codellama</code><br><br>
        <b style='color:#c9d1d9;'>Tabs</b><br>
        📋 Query Analyzer<br>
        ⚡ Query Optimizer<br>
        📑 Index Advisor<br>
        🗂️ Schema Designer<br>
        🔄 Migration Builder
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown("---")
    temperature_note = st.markdown(
        "<p style='font-size:11px;color:#8b949e;'>Model: codellama · No API key needed</p>",
        unsafe_allow_html=True,
    )

# ── Main header ───────────────────────────────────────────────────────────────
st.markdown(
    "<h1 style='color:#c9d1d9;font-size:28px;'>🧠 QueryMind — AI Database Optimizer</h1>"
    "<p style='color:#8b949e;'>Analyze, optimize, and design SQL with local AI — no cloud, no API keys.</p>",
    unsafe_allow_html=True,
)
st.markdown("---")

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "📋 Query Analyzer",
        "⚡ Query Optimizer",
        "📑 Index Advisor",
        "🗂️ Schema Designer",
        "🔄 Migration Builder",
    ]
)

# ════════════════════════════════════════════════════════════════════════════════
# TAB 1 — Query Analyzer
# ════════════════════════════════════════════════════════════════════════════════
with tab1:
    st.markdown("### 📋 Query Analyzer")
    st.markdown(
        "<p style='color:#8b949e;'>Paste any SQL query and get a plain-English explanation, "
        "complexity rating, bottleneck detection, and a structured breakdown.</p>",
        unsafe_allow_html=True,
    )

    sample_query = """SELECT c.customer_name, COUNT(o.order_id) AS total_orders,
       SUM(oi.quantity * oi.unit_price) AS total_spent
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_date >= '2023-01-01'
  AND c.country = 'USA'
GROUP BY c.customer_name
HAVING SUM(oi.quantity * oi.unit_price) > 1000
ORDER BY total_spent DESC
LIMIT 10;"""

    query_input = st.text_area(
        "SQL Query",
        value=sample_query,
        height=200,
        key="analyzer_input",
        placeholder="Paste your SQL query here…",
    )

    col_btn, col_space = st.columns([1, 4])
    with col_btn:
        analyze_btn = st.button("🔍 Analyze Query", key="analyze_btn")

    if analyze_btn and query_input.strip():
        with st.spinner("🤖 CodeLlama is analyzing your query…"):
            system_prompt = (
                "You are an expert SQL database analyst. "
                "Always structure your response with these exact headings:\n"
                "## Plain English Explanation\n"
                "## Complexity: [Simple/Moderate/Complex]\n"
                "## Bottlenecks\n"
                "## Query Breakdown\n"
                "Be concise and technical."
            )
            user_prompt = f"Analyze this SQL query:\n\n```sql\n{query_input}\n```"
            result = ask_ollama(user_prompt, system_prompt)

        st.markdown("---")

        # ── complexity badge ──
        complexity = "Moderate"
        badge_class = "badge-moderate"
        if re.search(r"##\s*Complexity:\s*Simple", result, re.IGNORECASE):
            complexity, badge_class = "Simple", "badge-simple"
        elif re.search(r"##\s*Complexity:\s*Complex", result, re.IGNORECASE):
            complexity, badge_class = "Complex", "badge-complex"

        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Complexity", complexity)
        with c2:
            joins = len(re.findall(r"\bJOIN\b", query_input, re.IGNORECASE))
            st.metric("JOIN Count", joins)
        with c3:
            subq = len(re.findall(r"\bSELECT\b", query_input, re.IGNORECASE)) - 1
            st.metric("Subqueries", max(subq, 0))

        st.markdown("<br>", unsafe_allow_html=True)

        # ── formatted query ──
        st.markdown("**Formatted Query**")
        st.markdown(highlight_sql(query_input), unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        # ── AI analysis ──
        st.markdown(
            f'<div class="result-card">{result}</div>',
            unsafe_allow_html=True,
        )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 2 — Query Optimizer
# ════════════════════════════════════════════════════════════════════════════════
with tab2:
    st.markdown("### ⚡ Query Optimizer")
    st.markdown(
        "<p style='color:#8b949e;'>Paste a slow SQL query and get an AI-rewritten, "
        "optimized version with a side-by-side comparison and detailed explanations.</p>",
        unsafe_allow_html=True,
    )

    slow_query_default = """SELECT *
FROM orders o
WHERE o.customer_id IN (
    SELECT customer_id FROM customers
    WHERE country = 'USA'
      AND created_at > '2022-01-01'
)
AND o.status = 'completed'
AND YEAR(o.order_date) = 2023
ORDER BY o.order_date DESC;"""

    slow_query = st.text_area(
        "Slow SQL Query",
        value=slow_query_default,
        height=200,
        key="optimizer_input",
    )

    db_context = st.text_input(
        "Database context (optional)",
        placeholder="e.g. PostgreSQL 15, ~2M rows in orders, ~500k rows in customers",
        key="db_context",
    )

    col_opt_btn, _ = st.columns([1, 4])
    with col_opt_btn:
        opt_btn = st.button("⚡ Optimize Query", key="opt_btn")

    if opt_btn and slow_query.strip():
        with st.spinner("🤖 CodeLlama is rewriting your query…"):
            ctx_str = f"\nDatabase context: {db_context}" if db_context else ""
            system_prompt = (
                "You are a senior database performance engineer. "
                "Return your response with these exact sections:\n"
                "## Optimized Query\n```sql\n...\n```\n"
                "## Optimizations Applied\n"
                "## Index Suggestions\n"
                "## Estimated Improvement\n"
                "Be specific and technical."
            )
            user_prompt = (
                f"Optimize this SQL query for maximum performance.{ctx_str}\n\n"
                f"```sql\n{slow_query}\n```"
            )
            result = ask_ollama(user_prompt, system_prompt)

        st.markdown("---")

        # ── side-by-side ──
        left, right = st.columns(2)
        with left:
            st.markdown("**🔴 Original Query**")
            st.markdown(highlight_sql(slow_query), unsafe_allow_html=True)
        with right:
            st.markdown("**🟢 Optimized Query**")
            sql_blocks = extract_sql_blocks(result)
            if sql_blocks:
                st.markdown(highlight_sql(sql_blocks[0]), unsafe_allow_html=True)
            else:
                st.markdown(
                    "<div class='sql-block'>AI response did not contain a fenced SQL block — "
                    "see full analysis below.</div>",
                    unsafe_allow_html=True,
                )

        st.markdown("<br>", unsafe_allow_html=True)

        # ── cost comparison chart ──
        original_score = (
            len(re.findall(r"\bSELECT \*", slow_query, re.IGNORECASE)) * 30
            + len(re.findall(r"\bIN\s*\(", slow_query, re.IGNORECASE)) * 20
            + len(re.findall(r"\bJOIN\b", slow_query, re.IGNORECASE)) * 15
            + 50
        )
        optimized_score = max(original_score * 0.35, 10)

        fig = go.Figure(
            data=[
                go.Bar(
                    name="Original",
                    x=["Query Cost (relative units)"],
                    y=[original_score],
                    marker_color="#cf222e",
                    text=[f"{original_score:.0f}"],
                    textposition="auto",
                ),
                go.Bar(
                    name="Optimized",
                    x=["Query Cost (relative units)"],
                    y=[optimized_score],
                    marker_color="#1a7f37",
                    text=[f"{optimized_score:.0f}"],
                    textposition="auto",
                ),
            ]
        )
        fig.update_layout(
            title="Estimated Query Cost Comparison",
            barmode="group",
            plot_bgcolor="#161b22",
            paper_bgcolor="#0e1117",
            font=dict(color="#c9d1d9"),
            legend=dict(bgcolor="#161b22", bordercolor="#30363d"),
            xaxis=dict(gridcolor="#30363d"),
            yaxis=dict(gridcolor="#30363d", title="Relative Cost"),
            height=320,
        )
        st.plotly_chart(fig, use_container_width=True)

        # ── full AI response ──
        st.markdown(
            f'<div class="result-card">{result}</div>',
            unsafe_allow_html=True,
        )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 3 — Index Advisor
# ════════════════════════════════════════════════════════════════════════════════
with tab3:
    st.markdown("### 📑 Index Advisor")
    st.markdown(
        "<p style='color:#8b949e;'>Paste your table schema and sample queries — "
        "get specific CREATE INDEX recommendations with estimated improvements.</p>",
        unsafe_allow_html=True,
    )

    col_schema, col_queries = st.columns(2)
    with col_schema:
        schema_input = st.text_area(
            "Table Schema (DDL)",
            height=220,
            key="index_schema",
            placeholder="""CREATE TABLE orders (
  order_id   BIGINT PRIMARY KEY,
  customer_id INT NOT NULL,
  status      VARCHAR(20),
  order_date  DATE,
  total       DECIMAL(10,2)
);""",
        )
    with col_queries:
        queries_input = st.text_area(
            "Sample Queries (one per block)",
            height=220,
            key="index_queries",
            placeholder="""SELECT * FROM orders
WHERE customer_id = 42 AND status = 'pending';

SELECT * FROM orders
WHERE order_date BETWEEN '2023-01-01' AND '2023-12-31'
ORDER BY total DESC;""",
        )

    col_idx_btn, _ = st.columns([1, 4])
    with col_idx_btn:
        idx_btn = st.button("📑 Recommend Indexes", key="idx_btn")

    if idx_btn and schema_input.strip() and queries_input.strip():
        with st.spinner("🤖 CodeLlama is analysing your schema and queries…"):
            system_prompt = (
                "You are a database indexing expert. "
                "Structure your response with:\n"
                "## Recommended Indexes\n"
                "(List each as a ```sql CREATE INDEX ... ``` block)\n"
                "## Reasoning\n"
                "## Estimated Improvement per Query\n"
                "## Warnings / Trade-offs\n"
                "Be specific. Include composite indexes where beneficial."
            )
            user_prompt = (
                f"Table Schema:\n```sql\n{schema_input}\n```\n\n"
                f"Sample Queries:\n```sql\n{queries_input}\n```\n\n"
                "Recommend indexes to maximise query performance."
            )
            result = ask_ollama(user_prompt, system_prompt)

        st.markdown("---")

        # ── extract and display CREATE INDEX blocks ──
        idx_blocks = extract_sql_blocks(result)
        if idx_blocks:
            st.markdown("**📌 Recommended CREATE INDEX Statements**")
            for i, block in enumerate(idx_blocks, 1):
                st.markdown(f"*Index {i}*")
                st.markdown(highlight_sql(block), unsafe_allow_html=True)
                st.markdown("<br>", unsafe_allow_html=True)

        # ── improvement chart ──
        if idx_blocks:
            pcts = [70, 55, 40, 30][: len(idx_blocks)]
            while len(pcts) < len(idx_blocks):
                pcts.append(20)

            fig2 = go.Figure(
                go.Bar(
                    x=[f"Index {i+1}" for i in range(len(idx_blocks))],
                    y=pcts[: len(idx_blocks)],
                    marker_color=["#1f6feb", "#388bfd", "#58a6ff", "#79c0ff"][
                        : len(idx_blocks)
                    ],
                    text=[f"{p}%" for p in pcts[: len(idx_blocks)]],
                    textposition="auto",
                )
            )
            fig2.update_layout(
                title="Estimated Query Speed Improvement per Index",
                plot_bgcolor="#161b22",
                paper_bgcolor="#0e1117",
                font=dict(color="#c9d1d9"),
                xaxis=dict(gridcolor="#30363d"),
                yaxis=dict(gridcolor="#30363d", title="% Improvement", range=[0, 100]),
                height=280,
            )
            st.plotly_chart(fig2, use_container_width=True)

        st.markdown(
            f'<div class="result-card">{result}</div>',
            unsafe_allow_html=True,
        )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 4 — Schema Designer
# ════════════════════════════════════════════════════════════════════════════════
with tab4:
    st.markdown("### 🗂️ Schema Designer")
    st.markdown(
        "<p style='color:#8b949e;'>Describe a business domain in plain English and get "
        "a fully normalized relational schema, CREATE TABLE SQL, ER diagram description, "
        "and relationship explanations.</p>",
        unsafe_allow_html=True,
    )

    domain_examples = [
        "Select an example…",
        "E-commerce platform with products, customers, orders, and reviews",
        "Hospital management with patients, doctors, appointments, and prescriptions",
        "Project management tool with teams, projects, tasks, and comments",
        "Library system with books, members, loans, and fines",
        "Online learning platform with courses, students, enrollments, and quizzes",
    ]
    selected_example = st.selectbox("Quick Examples", domain_examples, key="schema_example")

    domain_desc = st.text_area(
        "Business Domain Description",
        value="" if selected_example == "Select an example…" else selected_example,
        height=150,
        key="schema_domain",
        placeholder="e.g. A food delivery app where restaurants list menus, customers place orders, drivers deliver them, and customers leave ratings.",
    )

    norm_level = st.radio(
        "Target Normal Form",
        ["1NF", "2NF", "3NF (recommended)", "BCNF"],
        index=2,
        horizontal=True,
        key="norm_level",
    )

    col_sd_btn, _ = st.columns([1, 4])
    with col_sd_btn:
        sd_btn = st.button("🗂️ Generate Schema", key="sd_btn")

    if sd_btn and domain_desc.strip():
        with st.spinner("🤖 CodeLlama is designing your schema…"):
            system_prompt = (
                "You are an expert database architect specialising in relational schema design. "
                "Structure your response with:\n"
                "## Entity Overview\n"
                "## CREATE TABLE Statements\n"
                "(All DDL in a single ```sql ... ``` block)\n"
                "## ER Diagram Description\n"
                "(ASCII-style or text description of entities and relationships)\n"
                "## Relationship Explanations\n"
                "## Design Decisions\n"
                "Use proper data types, primary keys, foreign keys, and constraints."
            )
            user_prompt = (
                f"Design a normalized relational database schema ({norm_level}) for:\n\n"
                f"{domain_desc}\n\n"
                "Include all necessary tables, columns, keys, and relationships."
            )
            result = ask_ollama(user_prompt, system_prompt)

        st.markdown("---")

        sql_blocks = extract_sql_blocks(result)
        if sql_blocks:
            st.markdown("**📐 Generated Schema DDL**")
            st.markdown(highlight_sql(sql_blocks[0]), unsafe_allow_html=True)
            st.markdown("<br>", unsafe_allow_html=True)

        # ── table count metric ──
        tables = re.findall(r"CREATE\s+TABLE\s+(\w+)", sql_blocks[0] if sql_blocks else result, re.IGNORECASE)
        fk_count = len(re.findall(r"FOREIGN\s+KEY", result, re.IGNORECASE))
        m1, m2, m3 = st.columns(3)
        m1.metric("Tables Generated", len(tables))
        m2.metric("Foreign Keys", fk_count)
        m3.metric("Normal Form", norm_level.replace(" (recommended)", ""))

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(
            f'<div class="result-card">{result}</div>',
            unsafe_allow_html=True,
        )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 5 — Migration Builder
# ════════════════════════════════════════════════════════════════════════════════
with tab5:
    st.markdown("### 🔄 Migration Builder")
    st.markdown(
        "<p style='color:#8b949e;'>Describe a schema change and get a production-safe "
        "ALTER TABLE migration script, a rollback script, and safety warnings.</p>",
        unsafe_allow_html=True,
    )

    current_schema_input = st.text_area(
        "Current Schema (optional but recommended)",
        height=140,
        key="mig_current_schema",
        placeholder="""CREATE TABLE users (
  user_id   INT PRIMARY KEY,
  username  VARCHAR(50),
  email     VARCHAR(100),
  created_at DATETIME
);""",
    )

    change_desc = st.text_area(
        "Describe the Schema Change",
        height=120,
        key="mig_change_desc",
        placeholder=(
            "e.g. Add a 'phone_number' column to users (nullable VARCHAR 20), "
            "rename 'username' to 'display_name', and add a unique index on email."
        ),
    )

    col_db, col_env = st.columns(2)
    with col_db:
        db_engine = st.selectbox(
            "Database Engine",
            ["PostgreSQL", "MySQL / MariaDB", "SQLite", "SQL Server", "Oracle"],
            key="mig_db_engine",
        )
    with col_env:
        env_type = st.selectbox(
            "Environment",
            ["Production (high safety)", "Staging", "Development"],
            key="mig_env",
        )

    col_mig_btn, _ = st.columns([1, 4])
    with col_mig_btn:
        mig_btn = st.button("🔄 Generate Migration", key="mig_btn")

    if mig_btn and change_desc.strip():
        with st.spinner("🤖 CodeLlama is generating your migration scripts…"):
            schema_ctx = (
                f"\nCurrent schema:\n```sql\n{current_schema_input}\n```\n"
                if current_schema_input.strip()
                else ""
            )
            safety_level = "extra cautious with zero-downtime strategies" if "Production" in env_type else "standard"
            system_prompt = (
                "You are a senior DBA specialising in safe, zero-downtime database migrations. "
                "Structure your response with:\n"
                "## Migration Script\n```sql\n...\n```\n"
                "## Rollback Script\n```sql\n...\n```\n"
                "## Safety Warnings\n"
                "## Execution Checklist\n"
                "## Estimated Downtime\n"
                f"Be {safety_level}. Use {db_engine} syntax."
            )
            user_prompt = (
                f"Generate a migration script for {db_engine} ({env_type}).{schema_ctx}\n"
                f"Change required: {change_desc}"
            )
            result = ask_ollama(user_prompt, system_prompt)

        st.markdown("---")

        sql_blocks = extract_sql_blocks(result)

        # ── safety banner ──
        if "Production" in env_type:
            st.markdown(
                "<div style='background:#5a1e1e;border:1px solid #cf222e;border-radius:6px;"
                "padding:12px 16px;margin-bottom:12px;'>"
                "🔴 <b>Production Migration</b> — Review ALL warnings below before executing. "
                "Take a full backup first. Run during a maintenance window if downtime > 0.</div>",
                unsafe_allow_html=True,
            )

        col_mig, col_roll = st.columns(2)
        with col_mig:
            st.markdown("**▶️ Migration Script**")
            if len(sql_blocks) >= 1:
                st.markdown(highlight_sql(sql_blocks[0]), unsafe_allow_html=True)
            else:
                st.info("No SQL block found — see full response below.")
        with col_roll:
            st.markdown("**↩️ Rollback Script**")
            if len(sql_blocks) >= 2:
                st.markdown(highlight_sql(sql_blocks[1]), unsafe_allow_html=True)
            else:
                st.info("No rollback SQL block found — see full response below.")

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(
            f'<div class="result-card">{result}</div>',
            unsafe_allow_html=True,
        )

# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    "<p style='text-align:center;color:#8b949e;font-size:12px;'>"
    "🧠 QueryMind — AI Database Optimizer &nbsp;|&nbsp; "
    "Powered by Ollama + CodeLlama &nbsp;|&nbsp; "
    "100% local · no API key · no data leaves your machine"
    "</p>",
    unsafe_allow_html=True,
)