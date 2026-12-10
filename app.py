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
import time
import uuid
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from duitcheck import config, limits
from duitcheck.graph import ask, build_graph
from duitcheck.tools import get_bnm_dataset, get_prices

st.set_page_config(page_title="DuitCheck", page_icon="🇲🇾", layout="wide")

TOPICS = [
    "Compare the annualised return of Kijang Emas gold over its full available history with the latest 12-month fixed deposit rate.",
    "What is the monthly instalment for a RM500,000, 30-year housing loan at today's rates?",
    "What is the latest CPI inflation rate?",
    "How is household debt split between housing, cars and credit cards, according to the latest BNM data?",
    "What is the difference between the OPR and the base rate?",
    "How much does the monthly instalment on a RM500,000, 30-year housing loan increase if the rate rises by 0.25%?",
]

TOPIC_GROUPS = [
    ("Rates", "OPR, base rate, BLR, fixed deposits, savings"),
    ("Loans", "instalments, affordability, what a rate bump costs"),
    ("Gold", "Kijang Emas prices, returns, gold vs fixed deposit"),
    ("Inflation", "CPI headline rate and how it is measured"),
    ("Household debt", "loans by purpose: housing, cars, cards"),
    ("Concepts", "what a term means and how the numbers fit together"),
]


def _env_int(name, default):
    try:
        return int(config.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name, default):
    try:
        return float(config.get(name, default))
    except (TypeError, ValueError):
        return default


# Public-demo guards. 0 disables a cap; the Azure TPM limit is the backstop.
MAX_TURNS = _env_int("DEMO_MAX_TURNS", 10)
MAX_DAILY = _env_int("DEMO_MAX_DAILY", 200)
MAX_CHARS = _env_int("DEMO_MAX_CHARS", 400)
COOLDOWN_S = _env_float("DEMO_COOLDOWN_S", 2)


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
# chart in the chat bubble (presentation only, no graph changes)
# --------------------------------------------------------------------------- #
def _latest_rates(rows):
    latest = {}
    for r in rows:
        if r.get("institution") != "commercial_banks" or not r.get("rate"):
            continue
        if r["rate"] not in latest or r.get("date", "") > latest[r["rate"]].get("date", ""):
            latest[r["rate"]] = r
    return latest


def build_chart(out):
    """Build one small chart from what the graph already returned."""
    comp = out.get("computation") or {}
    kind = comp.get("type")
    try:
        if kind == "loan":
            loan = comp["loan"]
            bump = loan.get("rate_bump_pct", 0.25)
            df = pd.DataFrame({
                "case": [
                    f"Now ({loan['annual_rate_pct']:.2f}%)",
                    f"+{bump}% ({loan['bumped_rate_pct']:.2f}%)",
                ],
                "monthly": [loan["monthly_rm"], loan["bumped_monthly_rm"]],
            })
            fig = px.bar(df, x="case", y="monthly", text="monthly",
                         title="Monthly instalment (RM)")
            fig.update_traces(texttemplate="RM%{text:,.0f}", textposition="outside")
            fig.update_layout(yaxis_title="RM / month", xaxis_title=None, height=300,
                              margin=dict(l=10, r=10, t=40, b=10))
            return fig

        if kind == "gold":
            gold = comp["gold"]
            if comp.get("fd"):
                df = pd.DataFrame({
                    "label": ["Gold (CAGR)", "12-month FD"],
                    "pct": [gold["cagr_pct"], comp["fd"]["value_pct"]],
                })
                fig = px.bar(df, x="label", y="pct", text="pct",
                             title="Annual return (%, per year)")
                fig.update_traces(texttemplate="%{text:.2f}%", textposition="outside")
                fig.update_layout(yaxis_title="% per year", xaxis_title=None, height=300,
                                  margin=dict(l=10, r=10, t=40, b=10))
                return fig
            df = pd.DataFrame({
                "label": [gold["start_date"], gold["end_date"]],
                "RM": [gold["start_value"], gold["end_value"]],
            })
            fig = px.bar(df, x="label", y="RM", text="RM",
                         title=f"Kijang Emas 1 oz, {gold['years']:.1f} years (RM)")
            fig.update_traces(texttemplate="RM%{text:,.0f}", textposition="outside")
            fig.update_layout(yaxis_title="RM per oz", xaxis_title=None, height=300,
                              margin=dict(l=10, r=10, t=40, b=10))
            return fig

        if kind == "composition":
            parts = comp.get("parts") or []
            if not parts:
                return None
            df = pd.DataFrame(parts[:6])
            df["RM bn"] = df["outstanding_rm"] / 1e9
            fig = px.bar(df, x="RM bn", y="purpose", orientation="h", text="RM bn",
                         title=f"Household loans by purpose ({comp.get('date', '')})")
            fig.update_traces(texttemplate="RM%{text:,.0f} bn", textposition="outside")
            fig.update_layout(xaxis_title="RM billion", yaxis_title=None, height=320,
                              margin=dict(l=10, r=10, t=40, b=10))
            return fig

        if kind == "cpi":
            rows = next(
                (r.get("data", {}).get("rows", []) for r in out.get("tool_results", [])
                 if r.get("tool") == "get_prices" and r.get("ok")),
                [],
            )
            df = pd.DataFrame(rows)
            if df.empty or "index" not in df:
                return None
            df["index"] = pd.to_numeric(df["index"], errors="coerce")
            df["date"] = pd.to_datetime(df["date"])
            df = df.dropna(subset=["index"]).sort_values("date")
            df["yoy"] = df["index"].pct_change(12) * 100
            df = df.dropna(subset=["yoy"]).tail(60)
            fig = px.line(df, x="date", y="yoy",
                          title="CPI inflation (% YoY, last 5 years)")
            fig.update_layout(yaxis_title="% YoY", xaxis_title=None, height=300,
                              margin=dict(l=10, r=10, t=40, b=10))
            return fig

        # rate_lookup / everything else: chart the latest retail rates
        rows = next(
            (r.get("data", {}).get("rows", []) for r in out.get("tool_results", [])
             if r.get("tool") == "get_bnm_dataset" and r.get("ok")
             and r.get("data", {}).get("dataset_id") == "interest_rates_monthly"),
            [],
        )
        latest = _latest_rates(rows)
        wanted = ["base_rate", "base_lending_rate", "average_lending_rate",
                  "fixed_deposit_12m", "savings_deposit"]
        picked = [{"rate": k, "value": float(latest[k]["value"])}
                  for k in wanted if k in latest]
        if len(picked) < 2:
            return None
        df = pd.DataFrame(picked)
        fig = px.bar(df, x="rate", y="value", text="value",
                     title="Latest retail rates (%, commercial banks)")
        fig.update_traces(texttemplate="%{text:.2f}%", textposition="outside")
        fig.update_layout(yaxis_title="%", xaxis_title=None, height=300,
                          margin=dict(l=10, r=10, t=40, b=10))
        return fig
    except Exception:  # noqa: BLE001 - a chart must never break the answer
        return None


# --------------------------------------------------------------------------- #
# session
# --------------------------------------------------------------------------- #
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "web-" + uuid.uuid4().hex[:8]
if "history" not in st.session_state:
    st.session_state.history = []
if "last" not in st.session_state:
    st.session_state.last = None
if "turns" not in st.session_state:
    st.session_state.turns = 0
if "last_ask_ts" not in st.session_state:
    st.session_state.last_ask_ts = 0.0


def cap_message():
    """Why the demo is currently blocked, or None if it is open."""
    if MAX_TURNS > 0 and st.session_state.turns >= MAX_TURNS:
        return (
            f"This demo allows {MAX_TURNS} questions per session. "
            "Please try again later."
        )
    if MAX_DAILY > 0 and limits.today_count() >= MAX_DAILY:
        return (
            f"The shared daily limit of {MAX_DAILY} questions is used up. "
            "Please try again tomorrow."
        )
    return None


def run_turn(question):
    """Run one guarded turn. Returns True when the agent actually ran."""
    question = (question or "").strip()
    if not question:
        return False
    if MAX_CHARS > 0 and len(question) > MAX_CHARS:
        st.warning(f"Please keep questions under {MAX_CHARS} characters.")
        return False
    reason = cap_message()
    if reason:
        st.warning(reason)
        return False
    wait = COOLDOWN_S - (time.time() - st.session_state.last_ask_ts)
    if wait > 0:
        st.warning(f"One question every {COOLDOWN_S:g}s - try again in {wait:.0f}s.")
        return False
    allowed, _used = limits.take(limit=MAX_DAILY)
    if not allowed:
        st.warning(cap_message() or "Daily demo limit reached.")
        return False

    st.session_state.turns += 1
    st.session_state.last_ask_ts = time.time()
    st.session_state.history.append({"role": "user", "text": question})
    try:
        out = ask(get_graph(), question, thread_id=st.session_state.thread_id)
    except Exception as e:  # noqa: BLE001 - friendly message, not a traceback
        busy = "429" in str(e) or "rate" in str(e).lower()
        text = (
            "The model is rate-limited right now. Please try again shortly. "
            if busy
            else "The model is unavailable right now. Please try again shortly. "
        )
        st.session_state.history.append({
            "role": "assistant",
            "text": text + f"`{type(e).__name__}`",
            "chart": None,
        })
        return True

    st.session_state.history.append({
        "role": "assistant",
        "text": out["answer"],
        "chart": build_chart(out),
    })
    st.session_state.last = out
    return True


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
    _session_cap = "unlimited" if MAX_TURNS <= 0 else MAX_TURNS
    _daily_cap = "unlimited" if MAX_DAILY <= 0 else MAX_DAILY
    st.caption(
        f"Demo use: {st.session_state.turns}/{_session_cap} this session · "
        f"{limits.today_count()}/{_daily_cap} today"
    )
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

    with st.expander("What can I ask?"):
        st.caption("The agent is strongest on these six areas, all from BNM and data.gov.my.")
        for group, detail in TOPIC_GROUPS:
            st.markdown(f"**{group}** — {detail}")

    blocked = cap_message()
    if blocked:
        st.info(blocked)

    cols = st.columns(2)
    for i, topic in enumerate(TOPICS):
        if cols[i % 2].button(
            topic, key=f"chip{i}", width="stretch", disabled=bool(blocked)
        ):
            st.session_state.pending = topic
            st.rerun()

    if "pending" in st.session_state:
        q = st.session_state.pop("pending")
        with st.spinner("Planning, fetching, computing..."):
            ran = run_turn(q)
        if ran:
            st.rerun()

    for i, msg in enumerate(st.session_state.history):
        if isinstance(msg, tuple):  # older sessions / AppTest replay
            role, text, chart = msg[0], msg[1], None
        else:
            role, text, chart = msg.get("role"), msg.get("text"), msg.get("chart")
        with st.chat_message(role):
            st.markdown(text)
            if chart is not None:
                st.plotly_chart(
                    chart,
                    width="stretch",
                    alt="Chart summarising the main figures in this answer",
                    key=f"chart_{i}",
                )

    question = st.chat_input(
        "Ask about OPR, loans, gold, inflation, household debt...",
        disabled=bool(blocked),
    )
    if question:
        with st.spinner("Planning, fetching, computing..."):
            ran = run_turn(question)
        if ran:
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
