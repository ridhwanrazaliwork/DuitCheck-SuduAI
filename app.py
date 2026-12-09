"""DuitCheck - Streamlit demo UI.

Run:
    streamlit run app.py

Three tabs:
    Chat      ask a research question; shows the plan before the answer
    Dashboard the same public data, charted
    Trace     what the last run actually did (tools, latency, errors, sources)
"""

import json
import sqlite3
import uuid
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from duitcheck import config
from duitcheck.graph import ask, build_graph
from duitcheck.tools import get_bnm_dataset, get_prices

st.set_page_config(page_title="DuitCheck", page_icon="🇲🇾", layout="wide")

TOPICS = [
    "Compare gold returns with a 12-month fixed deposit.",
    "What is the monthly instalment for a RM500,000 house loan over 30 years?",
    "What is the latest CPI inflation rate?",
    "How is household debt split between housing, cars and credit cards?",
]


# --------------------------------------------------------------------------- #
# cached loaders
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_graph():
    return build_graph()


@st.cache_data(ttl=3600, show_spinner=False)
def load_rates():
    r = get_bnm_dataset("interest_rates_monthly")
    df = pd.DataFrame(r["data"]["rows"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"])
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def load_opr():
    r = get_bnm_dataset("opr_decisions")
    df = pd.DataFrame(r["data"]["rows"])
    df["opr"] = pd.to_numeric(df["opr"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"])
    return df.dropna(subset=["opr"]).sort_values("date")


@st.cache_data(ttl=3600, show_spinner=False)
def load_gold():
    r = get_bnm_dataset("kijang_emas_daily")
    df = pd.DataFrame(r["data"]["rows"])
    df = df[df["weight"] == "one_oz"].copy()
    df["selling"] = pd.to_numeric(df["selling"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"])
    return df.dropna(subset=["selling"]).sort_values("date")


@st.cache_data(ttl=3600, show_spinner=False)
def load_loans():
    r = get_bnm_dataset("household_loans_purpose_monthly")
    df = pd.DataFrame(r["data"]["rows"])
    df["outstanding"] = pd.to_numeric(df["outstanding"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"])
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def load_cpi():
    r = get_prices("cpi_headline", division="overall")
    df = pd.DataFrame(r["data"]["rows"])
    df["index"] = pd.to_numeric(df["index"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"])
    return df.dropna(subset=["index"]).sort_values("date")


# --------------------------------------------------------------------------- #
# session
# --------------------------------------------------------------------------- #
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "web-" + uuid.uuid4().hex[:8]
if "history" not in st.session_state:
    st.session_state.history = []
if "last" not in st.session_state:
    st.session_state.last = None


def run_turn(question):
    st.session_state.history.append(("user", question))
    out = ask(get_graph(), question, thread_id=st.session_state.thread_id)
    st.session_state.history.append(("assistant", out["answer"]))
    st.session_state.last = out


# --------------------------------------------------------------------------- #
# sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.title("DuitCheck")
    st.caption("Malaysian personal-finance research, from BNM + data.gov.my.")
    st.write("**Thread**", f"`{st.session_state.thread_id}`")
    if st.button("New conversation", width="stretch"):
        st.session_state.thread_id = "web-" + uuid.uuid4().hex[:8]
        st.session_state.history = []
        st.session_state.last = None
        st.rerun()
    st.divider()
    st.caption(
        "Model: " + config.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "?") +
        " · data is keyless · answers cite the dataset"
    )

chat_tab, dash_tab, trace_tab = st.tabs(
    ["Chat", "Dashboard", "Trace"], on_change="rerun", key="main_tabs"
)


# --------------------------------------------------------------------------- #
# Chat
# --------------------------------------------------------------------------- #
with chat_tab:
    st.subheader("Ask a research question")
    st.caption("Pick a topic or type your own. The agent shows its plan first.")

    cols = st.columns(2)
    for i, topic in enumerate(TOPICS):
        if cols[i % 2].button(topic, key=f"chip{i}", width="stretch"):
            st.session_state.pending = topic
            st.rerun()

    if "pending" in st.session_state:
        q = st.session_state.pop("pending")
        with st.spinner("Planning, fetching, computing..."):
            run_turn(q)
        st.rerun()

    for role, text in st.session_state.history:
        with st.chat_message(role):
            st.markdown(text)

    question = st.chat_input("Ask about OPR, loans, gold, inflation, household debt...")
    if question:
        with st.spinner("Planning, fetching, computing..."):
            run_turn(question)
        st.rerun()

    last = st.session_state.last
    if last:
        with st.expander("How this answer was produced", expanded=False):
            st.write("**Intent**", last.get("intent"))
            st.write("**Turn**", last.get("turn"), "· **retries**", last.get("retry_count"))
            for step in last.get("plan") or []:
                st.markdown(f"- {step}")


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
def render_dashboard():
    st.subheader("The same public data, charted")

    rates = load_rates()
    opr = load_opr()
    gold = load_gold()
    loans = load_loans()
    cpi = load_cpi()

    latest_rate = (
        rates[rates["institution"] == "commercial_banks"]
        .sort_values("date")
        .groupby("rate")
        .tail(1)
        .set_index("rate")["value"]
    )

    def rate_text(name):
        v = latest_rate.get(name)
        return f"{v:.2f}%" if pd.notna(v) else "n/a"

    with st.grid(5, gap="small"):
        st.metric("OPR", f"{opr.iloc[-1]['opr']:.2f}%", border=True, height="stretch")
        st.metric("Base rate", rate_text("base_rate"), border=True, height="stretch")
        st.metric("12-month FD", rate_text("fixed_deposit_12m"), border=True, height="stretch")
        st.metric(
            "Kijang Emas 1 oz",
            f"RM{gold.iloc[-1]['selling']:,.0f}",
            border=True,
            height="stretch",
        )
        cpi_yoy = cpi["index"].pct_change(12).mul(100).dropna()
        st.metric("CPI YoY", f"{cpi_yoy.iloc[-1]:.2f}%", border=True, height="stretch")

    c1, c2 = st.columns(2)

    with c1:
        fig = px.line(opr, x="date", y="opr", title="Overnight Policy Rate (%)")
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(
            fig,
            width="stretch",
            alt="Overnight policy rate over time, around 2.75% at the latest reading",
        )

    with c2:
        cb = rates[rates["institution"] == "commercial_banks"].copy()
        latest = (
            cb.sort_values("date").groupby("rate", as_index=False).tail(1)
        )
        wanted = [
            "base_rate",
            "base_lending_rate",
            "average_lending_rate",
            "fixed_deposit_12m",
            "savings_deposit",
        ]
        latest = latest[latest["rate"].isin(wanted)]
        fig = px.bar(
            latest, x="rate", y="value",
            title="Latest retail rates (%, commercial banks)",
            text="value",
        )
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(
            fig,
            width="stretch",
            alt="Latest retail rates at commercial banks, base lending rate highest",
        )

    c3, c4 = st.columns(2)

    with c3:
        fig = px.line(gold, x="date", y="selling", title="Kijang Emas 1 oz (RM, selling)")
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(
            fig,
            width="stretch",
            alt="Kijang Emas one-ounce selling price, long-term rise to about RM16,700",
        )

    with c4:
        snap = loans[
            (loans["institution"] == "banking_system")
            & (loans["purpose_level"] == "1")
        ].copy()
        latest_date = snap["date"].max()
        snap = snap[snap["date"] == latest_date]
        snap = snap.nlargest(6, "outstanding")
        snap["RM bn"] = snap["outstanding"] / 1e9
        fig = px.bar(
            snap, x="RM bn", y="purpose", orientation="h",
            title=f"Household loans by purpose (RM bn, {latest_date:%b %Y})",
        )
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(
            fig,
            width="stretch",
            alt="Household loans by purpose, residential property by far the largest",
        )

    cpi = cpi.copy()
    cpi["yoy"] = cpi["index"].pct_change(12) * 100
    cpi = cpi.dropna(subset=["yoy"]).tail(60)
    fig = px.line(cpi, x="date", y="yoy", title="CPI inflation, headline (% YoY)")
    fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(
        fig,
        width="stretch",
        alt="Headline CPI inflation year over year, latest near 2%",
    )

    st.caption(
        "Sources: Bank Negara Malaysia Open Data (data.bnm.gov.my) and "
        "data.gov.my. Charts use the same cached CSVs as the agent."
    )


with dash_tab:
    if dash_tab.open:
        render_dashboard()
    else:
        st.caption("Open this tab to load the charts.")


# --------------------------------------------------------------------------- #
# Trace
# --------------------------------------------------------------------------- #
def render_trace():
    st.subheader("What the last run did")
    last = st.session_state.last
    if not last:
        st.info("Ask a question in the Chat tab first.")
    else:
        st.write(
            f"**intent** `{last.get('intent')}` · **turn** {last.get('turn')} · "
            f"**retries** {last.get('retry_count')}"
        )

        rows = []
        for r in last.get("tool_results", []):
            rows.append({
                "tool": r.get("tool"),
                "ok": r.get("ok"),
                "cached": r.get("cached"),
                "latency_ms": r.get("latency_ms"),
                "attempt": r.get("attempt"),
                "error": r.get("error") or "",
            })
        if rows:
            st.dataframe(
                pd.DataFrame(rows),
                width="stretch",
                hide_index=True,
                alt="Last run's tool calls with latency, cache status and errors",
            )

        if last.get("errors"):
            st.warning("Errors (handled):\n\n- " + "\n- ".join(last["errors"]))

        with st.expander("Sources returned to the writer"):
            st.json(last.get("sources") or [])

        with st.expander("Computation"):
            st.json(last.get("computation") or {})

    st.divider()
    st.write("**Checkpoint store**")
    try:
        con = sqlite3.connect(str(config.DB_PATH))
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        stats = {}
        for t in tables:
            stats[t] = con.execute(f"select count(*) from {t}").fetchone()[0]
        st.json(stats)
    except Exception as e:  # noqa: BLE001
        st.caption(f"No checkpoint DB yet: {e}")

    log = Path(config.LOG_DIR) / "errors.jsonl"
    if log.exists():
        st.write("**Recent tool errors** (`data/logs/errors.jsonl`)")
        lines = log.read_text(encoding="utf-8").strip().splitlines()[-8:]
        for line in lines:
            try:
                rec = json.loads(line)
                st.code(f"{rec.get('ts')}  {rec.get('tool')}  {rec.get('error')[:160]}")
            except json.JSONDecodeError:
                st.code(line)


with trace_tab:
    if trace_tab.open:
        render_trace()
    else:
        st.caption("Ask a question, then open this tab to inspect the run.")
