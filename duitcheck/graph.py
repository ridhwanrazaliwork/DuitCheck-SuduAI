"""DuitCheck LangGraph.

    START -> planner -> fetch_data -> calculate -> respond -> END
                 |            |            |
                 +-- conditional edges ---+

Nodes (4)
    planner     LLM turns the question into intent + tool calls + params
    fetch_data  runs the data/retrieval tools (never raises)
    calculate   deterministic maths (loan instalment, CAGR, shares)
    respond     LLM writes a 5-part brief; code appends short forms + sources

Conditional edges (3)
    route_after_planner   fetch_data | calculate | respond
    route_after_fetch     fetch_data (retry on error) | calculate | respond
    route_after_calc      calculate (retry on error) | respond

Persistence
    SqliteSaver keyed by thread_id, so a thread survives a process restart.
"""

import inspect
import json
import re
import sqlite3
from datetime import date

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from . import config
from .llm import get_llm
from .state import DuitState, PlannerOutput
from .tools import cagr, call_tool, loan_calculator

DATA_TOOLS = {"get_bnm_dataset", "get_prices", "explain_concept", "read_source"}
CACHE_TOOLS = {"loan_calculator", "cagr"}
MAX_RETRY = 2

# If a dataset id 404s, retry once with a dataset that contains the same series.
DATASET_FALLBACK = {
    "base_rate": "interest_rates_monthly",
    "base_lending_rate": "interest_rates_monthly",
    "fixed_deposit": "interest_rates_monthly",
    "opr": "opr_decisions",
    "cpi": "cpi_headline",
}

# --------------------------------------------------------------------------- #
# prompts
# --------------------------------------------------------------------------- #
PLANNER_SYSTEM = """You are the planner for DuitCheck, a Malaysian personal-finance research agent.
Turn the user's question into: an intent, the data tools to call, and the numbers to compute.

BNM dataset ids you may fetch:
- opr_decisions                 (date, opr, ceiling, floor)
- interest_rates_monthly        (date, institution, rate, value; rates include base_rate,
                                 base_lending_rate, fixed_deposit_12m, savings_deposit, ...)
- kijang_emas_daily             (date, weight, selling, buying)
- household_loans_purpose_monthly (date, institution, purpose, outstanding)

data.gov.my:
- cpi_headline  (division="overall")
- fuelprice     (series_type="level")

Local notes: explain_concept(query) for OPR, BR/BLR, CPI, FD, DSR, etc.

Rules:
- Only use the dataset ids above. If the user EXPLICITLY names a dataset id, use exactly that id
  (the graph retries with a fallback if it 404s).
- gold vs fixed deposit: call get_bnm_dataset for kijang_emas_daily AND interest_rates_monthly,
  needs_calc=true, params {"asset":"gold","compare_to":"fixed_deposit"}.
  Use the FULL gold history by default. Only set window_years when the user explicitly
  asks about a holding period ("if I held it 2 years", "over the last 5 years").
  A "12-month fixed deposit" is the FD product's tenure, NOT the gold holding window,
  so do not set window_years for it.
- loan affordability / monthly instalment: call get_bnm_dataset for interest_rates_monthly,
  needs_calc=true, params {"principal":..., "years":..., "spread_pct":1.2}.
  Spread is an ASSUMPTION; default 1.2.
- rate question (OPR / base rate / FD rate): call get_bnm_dataset for the rate dataset,
  needs_calc=false.
- inflation / CPI / cost of living: intent="trend", get_prices for cpi_headline, needs_calc=true.
- household debt composition: get_bnm_dataset for household_loans_purpose_monthly,
  needs_calc=true.
- Follow-ups ("what if 2 years", "and for 500k?"): keep the previous intent and params,
  change only the relevant param (window_years for a holding period, years for a loan).
- If the question is not about Malaysian personal finance: intent="unknown", no tools.
- steps: 3-5 short bullets. Describe only what the graph actually does: fetch these
  datasets, then run ONE deterministic calculation (loan / CAGR / CPI YoY / shares)
  on the requested period. Do not promise rolling windows or multiple scenarios.
- "Today", "now" and "latest" mean the newest published row: name that row's date
  and do not imply the data is current to today.

Return JSON matching the schema. Do not write the final answer.
"""

RESPOND_SYSTEM = r"""You are DuitCheck, a Malaysian personal-finance research assistant.
Write a short brief with exactly these five numbered headings, in order:

1. Question
2. What the data says
3. Computation
4. Trade-off / caveat
5. ELI5

Put each heading on its own line, followed by a blank line, then the content.
Do NOT repeat or paraphrase these instructions; the headings above are all the
user sees.

Rules:
- Restate the question in one line under heading 1.
- Use ONLY numbers present in the evidence. Never invent or round a number into a different one.
- Include units with every number: %, pp, RM, or years.
- Bold the headline figures, for example **11.36%** or **RM16,698**.
- Heading 2: facts only, at most 4 bullets, one fact and one citation per
  bullet. Do not repeat the maths here.
- In a comparison, state the gap in percentage points, for example 9.19 pp.
- Heading 3: maths only. If a calculation was run, put the formula in a
  display block on its own paragraph, with a blank line before and after:

  $$
  \begin{aligned}
  CAGR &= \left(\frac{V_{end}}{V_{start}}\right)^{1/n} - 1 \\
       &= 11.36\%
  \end{aligned}
  $$

  Use \frac (never \dfrac), and \mathrm{RM} if a currency label is needed.
  Keep the block to at most two aligned lines: the formula, then the result.
  Do not typeset the full numeric substitution; put those numbers in a short
  plain-text line if needed.
  Put dataset citations on an italic line after the maths, not inside LaTeX.
  If no calculation was run, write "No computation needed."
- Heading 4: at most 2 sentences, then one line starting with
  :orange-badge[ASSUMPTION] if an assumption was made.
- Heading 5: explain the answer to a smart 12-year-old in 2-3 short sentences:
  plain words, no jargon, no new numbers or facts. If the explanation needs
  more than 3 sentences, use 3-4 short bullets instead.
- Do not add a short-forms or sources section; the code appends both.
- If a tool failed, say so plainly and do not pretend the data exists.
- "Today", "now" and "latest" mean the newest row in the evidence: state its
  date and do not imply the data is current to today.
- Keep the whole brief under 240 words.
"""


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _history(state, n=6):
    out = []
    for m in state.get("messages", [])[-n:]:
        role = getattr(m, "type", None) or "user"
        content = getattr(m, "content", None) or str(m)
        out.append(f"{role}: {str(content)[:300]}")
    return "\n".join(out)


def _today_line():
    """Give the model a clock; its training data ends long before today."""
    return f"Today is {date.today().isoformat()}."


DATE_QUESTION = re.compile(
    r"\b(?:what(?:'s| is)?(?: the)? (?:date|day)(?: today)?"
    r"|what day is (?:it|today)"
    r"|today'?s date"
    r"|current date"
    r"|tarikh (?:hari ini|sekarang)|hari ini tarikh)",
    re.IGNORECASE,
)


def _asks_date(question):
    return bool(DATE_QUESTION.search(question or ""))


def _spoken_date():
    d = date.today()
    return f"{d:%A}, {d.day} {d:%B %Y}"


def _rows_from(state, tool_name, dataset_id=None):
    """Return (rows, raw_result) for the latest matching successful tool call."""
    for r in reversed(state.get("tool_results", [])):
        if r.get("tool") != tool_name or not r.get("ok"):
            continue
        data = r.get("data", {})
        if tool_name == "get_bnm_dataset" and dataset_id is not None:
            if data.get("dataset_id") != dataset_id:
                continue
        if tool_name == "get_prices" and dataset_id is not None:
            if data.get("dataset") != dataset_id:
                continue
        return data.get("rows", []), r
    return [], None


def _latest_rate(rows, rate_name, institution="commercial_banks"):
    cands = [
        r
        for r in rows
        if r.get("rate") == rate_name and r.get("institution") == institution and r.get("value")
    ]
    cands.sort(key=lambda r: r.get("date", ""))
    return cands[-1] if cands else None


def _param_years(params):
    """Read a gold holding window. Deliberately ignores `years`, which is a
    loan tenure, so "12-month fixed deposit" cannot shrink the gold history."""
    for key in ("window_years", "holding_period_years"):
        if params.get(key):
            return float(params[key])
    if params.get("holding_period_months"):
        return float(params["holding_period_months"]) / 12
    return None


def _cut_years(points, years):
    """Keep only the last N years of a sorted date/value series."""
    if not years or len(points) < 2:
        return points
    try:
        years = float(years)
    except (TypeError, ValueError):
        return points
    points = sorted(points, key=lambda p: p["date"])
    y, m, d = map(int, points[-1]["date"].split("-"))
    try:
        cutoff = date(y - int(years), m, d)
    except ValueError:  # 29 Feb
        cutoff = date(y - int(years), m, 28)
    return [p for p in points if p["date"] >= cutoff.isoformat()]


def _cpi_yoy(rows):
    by_date = {r["date"]: float(r["index"]) for r in rows if r.get("index")}
    if not by_date:
        return None
    last = max(by_date)
    y, m, _ = last.split("-")
    prev = f"{int(y) - 1}-{m}-01"
    if prev not in by_date:
        return None
    return {
        "date": last,
        "index": by_date[last],
        "prev_date": prev,
        "prev_index": by_date[prev],
        "yoy_pct": round((by_date[last] / by_date[prev] - 1) * 100, 2),
    }


# --------------------------------------------------------------------------- #
# node 1: planner
# --------------------------------------------------------------------------- #
def planner(state):
    llm = get_llm()
    prev = {
        "intent": state.get("intent"),
        "params": state.get("params", {}),
    }
    user = (
        f"Previous turn: {json.dumps(prev, ensure_ascii=False)}\n\n"
        f"Conversation so far:\n{_history(state) or '(none)'}\n\n"
        f"New question: {state['question']}"
    )
    # function_calling (not strict json_schema) because `args` is a free-form dict
    out = llm.with_structured_output(PlannerOutput, method="function_calling").invoke(
        [("system", _today_line() + "\n" + PLANNER_SYSTEM), ("user", user)]
    )
    return {
        "intent": out.intent,
        "understanding": out.understanding,
        "plan": out.steps,
        "tool_calls": [t.model_dump() for t in out.tool_calls],
        "needs_calc": out.needs_calc,
        "params": {**state.get("params", {}), **out.params},
        "tool_results": [],
        "computation": None,
        "errors": [],
        "last_errors": [],
        "retry_count": 0,
        "sources": [],
        "answer": "",
        "turn": state.get("turn", 0) + 1,
    }


# --------------------------------------------------------------------------- #
# node 2: fetch_data
# --------------------------------------------------------------------------- #
def _normalise_args(name, args):
    """Accept the arg aliases an LLM commonly emits."""
    args = dict(args or {})
    if name == "get_bnm_dataset" and "dataset_id" not in args:
        for alias in ("id", "dataset", "dataset_name", "name"):
            if alias in args:
                args["dataset_id"] = args.pop(alias)
                break
    if name == "get_prices" and "dataset" not in args:
        for alias in ("id", "dataset_id", "name"):
            if alias in args:
                args["dataset"] = args.pop(alias)
                break
    # the planner occasionally wraps a single id in a list; unwrap it so
    # dataset lookups and fallbacks stay hashable / string-based
    for key in ("dataset_id", "dataset"):
        if isinstance(args.get(key), (list, tuple)):
            args[key] = args[key][0] if args[key] else None
    # drop anything the tool does not accept (e.g. a planner field leaking in)
    from .tools import TOOL_REGISTRY

    fn = TOOL_REGISTRY.get(name)
    if fn:
        allowed = set(inspect.signature(fn).parameters)
        args = {k: v for k, v in args.items() if k in allowed}
    return args


REQUIRED_DATASETS = {
    "comparison": ["kijang_emas_daily", "interest_rates_monthly"],
    "cost_projection": ["interest_rates_monthly"],
    "affordability": ["interest_rates_monthly"],
    "composition": ["household_loans_purpose_monthly"],
}


def _ensure_datasets(state, results):
    """Guarantee the datasets the calculation needs are present.

    On a follow-up the planner sometimes emits a terse call (no dataset_id).
    Rather than fail, we add whatever the intent requires. This keeps the agent
    working without letting the LLM decide whether data is "already loaded".
    """
    intent = state.get("intent")
    have = {
        r.get("data", {}).get("dataset_id")
        for r in results
        if r.get("tool") == "get_bnm_dataset"
        and r.get("ok")
        and isinstance(r.get("data", {}).get("dataset_id"), str)
    }
    need = list(REQUIRED_DATASETS.get(intent, []))
    if intent == "rate_lookup" and not any(r.get("ok") for r in results):
        need = ["interest_rates_monthly"]

    errors = []
    for ds in need:
        if ds in have:
            continue
        res = call_tool("get_bnm_dataset", dataset_id=ds)
        res["auto"] = True
        results.append(res)
        if res.get("ok"):
            have.add(ds)
        else:
            errors.append(f"auto get_bnm_dataset({ds}): {res.get('error')}")
    return results, errors


def fetch_data(state):
    retry = state.get("retry_count", 0)
    results, last_errors = [], []

    for call in state.get("tool_calls", []):
        name = call.get("name")
        if name not in DATA_TOOLS:
            continue
        args = _normalise_args(name, call.get("args"))

        # a terse follow-up call may have no dataset id; _ensure_datasets fills it
        if name == "get_bnm_dataset" and not args.get("dataset_id"):
            continue
        if name == "get_prices" and not args.get("dataset"):
            args["dataset"] = "cpi_headline"

        # on a retry, swap a 404-prone dataset id for its fallback
        if retry > 0 and name == "get_bnm_dataset":
            ds = args.get("dataset_id")
            if isinstance(ds, str) and ds in DATASET_FALLBACK:
                args["dataset_id"] = DATASET_FALLBACK[ds]

        res = call_tool(name, **args)
        res["attempt"] = retry + 1
        results.append(res)
        if not res.get("ok"):
            last_errors.append(f"{name}({args}): {res.get('error')}")

    results, auto_errors = _ensure_datasets(state, results)
    last_errors += auto_errors

    return {
        "tool_results": results,
        "last_errors": last_errors,
        "errors": list(state.get("errors", [])) + last_errors,
        "retry_count": retry + (1 if last_errors else 0),
    }


# --------------------------------------------------------------------------- #
# node 3: calculate (deterministic)
# --------------------------------------------------------------------------- #
def calculate(state):
    intent = state.get("intent")
    params = state.get("params") or {}
    retry = state.get("retry_count", 0)
    computation = None
    last_errors = []

    try:
        if intent in ("cost_projection", "affordability"):
            rows, _ = _rows_from(state, "get_bnm_dataset", "interest_rates_monthly")
            base = _latest_rate(rows, "base_rate")
            fallback_note = None
            if base is None and retry > 0:
                base = _latest_rate(rows, "base_lending_rate")
                fallback_note = "base_rate unavailable; fell back to base_lending_rate (BLR)"
            if base is None:
                raise ValueError("no base_rate / base_lending_rate row in interest_rates_monthly")

            spread = float(params.get("spread_pct", 1.2))
            rate = float(base["value"]) + spread
            calc = loan_calculator(
                principal=float(params.get("principal", 500000)),
                annual_rate_pct=rate,
                years=float(params.get("years", 30)),
                rate_bump_pct=float(params.get("rate_bump_pct", 0.25)),
                assumptions=[
                    f"{base['rate']} {base['value']}% from BNM interest_rates_monthly ({base['date']})",
                    f"spread +{spread}% is an ASSUMPTION (not published by BNM)",
                    "fixed rate for the full tenure",
                ],
            )
            if not calc.get("ok"):
                raise ValueError(calc.get("error"))
            computation = {
                "type": "loan",
                "base_rate_row": base,
                "spread_pct": spread,
                "loan": calc["data"],
            }
            if fallback_note:
                computation["fallback"] = fallback_note

        elif intent != "composition":
            # CPI -> year-on-year; gold -> CAGR. Works for trend / comparison /
            # rate_lookup alike, so a mislabelled intent still gets real maths.
            cpi_rows, _ = _rows_from(state, "get_prices", "cpi_headline")
            gold_rows, _ = _rows_from(state, "get_bnm_dataset", "kijang_emas_daily")
            if cpi_rows:
                yoy = _cpi_yoy(cpi_rows)
                if not yoy:
                    raise ValueError("not enough CPI history for a year-on-year figure")
                computation = {"type": "cpi", "yoy": yoy}
            elif gold_rows:
                points = [
                    {"date": r["date"], "value": float(r["selling"])}
                    for r in gold_rows
                    if r.get("weight") == "one_oz" and r.get("selling")
                ]
                if not points:
                    raise ValueError("no one_oz Kijang Emas rows")
                points = _cut_years(points, _param_years(params))
                g = cagr(points)
                if not g.get("ok"):
                    raise ValueError(g.get("error"))
                comp = {"type": "gold", "gold": g["data"]}
                if intent == "comparison":
                    rate_rows, _ = _rows_from(state, "get_bnm_dataset", "interest_rates_monthly")
                    fd = _latest_rate(rate_rows, "fixed_deposit_12m")
                    if fd:
                        comp["fd"] = {"value_pct": float(fd["value"]), "date": fd["date"]}
                        comp["diff_pp"] = round(g["data"]["cagr_pct"] - float(fd["value"]), 2)
                computation = comp

        elif intent == "composition":
            rows, _ = _rows_from(state, "get_bnm_dataset", "household_loans_purpose_monthly")
            if not rows:
                raise ValueError("no household_loans rows")
            latest = max(r["date"] for r in rows)
            total_row = next(
                (
                    r
                    for r in rows
                    if r["date"] == latest
                    and r.get("institution") == "banking_system"
                    and r.get("purpose") == "total"
                ),
                None,
            )
            parts = {}
            for r in rows:
                if (
                    r["date"] == latest
                    and r.get("institution") == "banking_system"
                    and r.get("purpose_level") == "1"
                ):
                    parts[r["purpose"]] = float(r["outstanding"])
            total = float(total_row["outstanding"]) if total_row else sum(parts.values())
            ranked = sorted(parts.items(), key=lambda kv: kv[1], reverse=True)
            computation = {
                "type": "composition",
                "date": latest,
                "total_rm": total,
                "parts": [
                    {"purpose": k, "outstanding_rm": v, "share_pct": round(v / total * 100, 1)}
                    for k, v in ranked
                ],
            }

        # rate_lookup / unknown: no computation

    except Exception as e:  # noqa: BLE001 - errors are state, not crashes
        last_errors = [f"calculate: {e}"]

    return {
        "computation": computation,
        "last_errors": last_errors,
        "errors": list(state.get("errors", [])) + last_errors,
        "retry_count": retry + (1 if last_errors else 0),
    }


# --------------------------------------------------------------------------- #
# node 4: respond
# --------------------------------------------------------------------------- #
def _evidence(state):
    lines = []
    for r in state.get("tool_results", []):
        if not r.get("ok"):
            lines.append(f"- TOOL FAILED {r.get('tool')}: {r.get('error')}")
            continue
        data = r.get("data", {})
        tool = r.get("tool")

        if tool == "get_bnm_dataset":
            rows = data.get("rows", [])
            lines.append(
                f"- BNM {data.get('dataset_id')}: {data.get('row_count')} rows, "
                f"{data.get('date_min')}..{data.get('date_max')}"
            )
            if data.get("dataset_id") == "interest_rates_monthly":
                latest = {}
                for row in rows:
                    if row.get("institution") != "commercial_banks":
                        continue
                    k = row.get("rate")
                    if not k:
                        continue
                    if k not in latest or row.get("date", "") > latest[k].get("date", ""):
                        latest[k] = row
                for k, v in list(latest.items()):
                    lines.append(f"    {k} = {v['value']}%  ({v['date']})")
            elif data.get("dataset_id") == "kijang_emas_daily":
                one = [r for r in rows if r.get("weight") == "one_oz"]
                if one:
                    lines.append(
                        f"    one_oz selling: {one[0]['date']} RM{one[0]['selling']} -> "
                        f"{one[-1]['date']} RM{one[-1]['selling']}"
                    )
            elif data.get("dataset_id") == "household_loans_purpose_monthly":
                latest_date = max((r["date"] for r in rows), default=None)
                for row in rows:
                    if (
                        row["date"] == latest_date
                        and row.get("institution") == "banking_system"
                        and row.get("purpose") in
                        ("residential_property", "fixed_assets_vehicles_cars", "personal_uses", "credit_card")
                    ):
                        lines.append(f"    {row['purpose']} = RM{float(row['outstanding']):,.0f}")
            else:
                lines.append(f"    latest: {json.dumps(rows[-2:], ensure_ascii=False)[:500]}")

        elif tool == "get_prices":
            lines.append(
                f"- {data.get('dataset')}: {data.get('row_count_filtered')} rows ({data.get('note')})"
            )
            lines.append(f"    latest: {json.dumps(data.get('rows', [])[-3:], ensure_ascii=False)[:500]}")

        elif tool == "explain_concept":
            for h in data.get("hits", []):
                lines.append(f"- NOTE {h['name']}: {h['excerpt'][:350]}")

        elif tool == "read_source":
            lines.append(f"- PAGE {data.get('url')}: {str(data.get('text'))[:500]}")

    if state.get("computation"):
        lines.append("COMPUTATION: " + json.dumps(state["computation"], ensure_ascii=False)[:2000])
    if state.get("errors"):
        lines.append("ERRORS: " + "; ".join(state["errors"])[:600])
    return "\n".join(lines)


def _collect_sources(state):
    seen, out = set(), []
    for r in state.get("tool_results", []):
        s = r.get("source")
        if not isinstance(s, dict):
            continue
        key = (s.get("kind"), s.get("url") or s.get("id") or s.get("name") or s.get("dir"))
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    if state.get("computation"):
        out.append({"kind": "formula", "name": state["computation"].get("type")})
    return out


BRIEF_HEADINGS = [
    "1. Question",
    "2. What the data says",
    "3. Computation",
    "4. Trade-off / caveat",
    "5. ELI5",
]


MATH_SPAN = re.compile(r"(\$\$.*?\$\$|\$[^$\n]+\$)", re.S)


def _map_outside_math(text, fn):
    """Apply `fn` to plain text only; leave $...$ and $$...$$ untouched."""
    parts = MATH_SPAN.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = fn(parts[i])
    return "".join(parts)


def _tidy_numbers(text):
    """Thousands separators for RM, and at most 2 decimals for percentages."""

    def _tidy(segment):
        segment = re.sub(
            r"RM(\d{4,})(?!\d)(?!,\d{3})",
            lambda m: f"RM{int(m.group(1)):,}",
            segment,
        )
        segment = re.sub(r"RM([\d,]+)\.0+\b", r"RM\1", segment)
        return re.sub(
            r"(\d[\d,]*\.\d{2,})%",
            lambda m: f"{float(m.group(1).replace(',', '')):,.2f}%",
            segment,
        )

    return _map_outside_math(text, _tidy)


def _decorate(text):
    """Colour a pp difference and turn ASSUMPTION: into a badge."""

    def _deco(segment):
        if ":orange-badge[ASSUMPTION]" not in segment:
            segment = re.sub(r"ASSUMPTIONS?:", ":orange-badge[ASSUMPTION]:", segment)
        if ":green[" not in segment and ":red[" not in segment:
            def _paint(v):
                colour = "red" if v.startswith("-") else "green"
                return f":{colour}[**{v}**]"

            # consume an existing **bold** wrapper so we do not nest the markers
            segment = re.sub(
                r"\*\*([+-]?\d[\d,]*\.\d+ pp)\*\*|([+-]?\d[\d,]*\.\d+ pp)(?!\w)",
                lambda m: _paint(m.group(1) or m.group(2)),
                segment,
            )
        return segment

    return _map_outside_math(text, _deco)


def _promote_math(text):
    """Turn a lone long inline formula in section 3 into a display block."""
    head = re.search(r"(?m)^3\. Computation[ \t]*$", text)
    if not head:
        return text
    tail = re.search(r"(?m)^4\. Trade-off / caveat[ \t]*$", text)
    stop = tail.start() if tail else len(text)
    section = text[head.end():stop]

    def _line(line):
        stripped = line.strip()
        if not stripped or "$$" in stripped or stripped.count("$") != 2:
            return line
        m = re.fullmatch(r"[-*]\s*(?:[^$]{0,40}?=\s*)?\$([^$]+)\$(.*)", stripped)
        if not m:
            return line
        inner, rest = m.group(1).strip(), m.group(2).strip()
        if len(inner) < 24 or "=" not in inner:
            return line
        out = f"\n$$\n{inner}\n$$"
        if rest and re.search(r"[A-Za-z]", rest):
            out += f"\n\n_{rest}_"
        return out

    section = "\n".join(_line(line) for line in section.splitlines()) + "\n\n"
    return text[:head.end()] + section + text[stop:]


def _space_display_math(text):
    """Give every $$...$$ block its own paragraph."""
    text = re.sub(
        r"\n*(\$\$.*?\$\$)\n*",
        lambda m: "\n\n" + m.group(1).strip() + "\n\n",
        text,
        flags=re.S,
    )
    return text


def _eli5_style(text):
    """Keep ELI5 as sentences when short; split long ones into bullets."""
    head = re.search(r"(?m)^5\. ELI5[ \t]*$", text)
    if not head:
        return text
    body = text[head.end():].strip()
    if not body or re.match(r"^[-*]\s", body):
        return text
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", body)
        if s.strip()
    ]
    if len(sentences) <= 3:
        return text
    return text[:head.end()] + "\n\n" + "\n".join(f"- {s}" for s in sentences)


def _format_brief(text):
    """Force the heading layout and apply the presentation rules."""
    text = text.strip()
    for heading in BRIEF_HEADINGS:
        h = re.escape(heading)
        text = re.sub(rf"\n*{h}", f"\n\n{heading}", text)      # blank line before
        text = re.sub(rf"{h}[ \t]*\n*", f"{heading}\n\n", text)  # blank line after
    text = text.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
    text = _tidy_numbers(text)
    text = _decorate(text)
    text = _promote_math(text)
    text = _space_display_math(text)
    # keep an italic citation line clear of the next block
    text = re.sub(r"(?m)^(_[^\n]+_)[ \t]*\n(?!\n)", r"\1\n\n", text)
    # give the assumption line its own paragraph
    text = re.sub(r"(?m)(\S)\n(:orange-badge\[ASSUMPTION\])", r"\1\n\n\2", text)
    text = _eli5_style(text)
    text = "\n".join(line.rstrip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


SHORT_FORMS = [
    ("OPR", r"\bOPR\b", "overnight policy rate"),
    ("base rate", r"\bbase rates?\b", "the benchmark rate banks price loans from"),
    ("BLR", r"\bBLR\b", "base lending rate, an older loan benchmark"),
    ("FD", r"\bFDs?\b", "fixed deposit: money locked in a bank for a set period"),
    ("CAGR", r"\bCAGR\b", "compound annual growth rate: the average yearly growth"),
    ("pp", r"\bpp\b", "percentage points: the simple gap between two percentages"),
    ("CPI", r"\bCPI\b", "consumer price index: the basket used to measure inflation"),
    ("one_oz", r"one_oz", "one troy ounce of gold, about 31.1 g"),
    ("Kijang Emas", r"Kijang Emas", "BNM's gold coin series"),
    ("BNM", r"\bBNM\b", "Bank Negara Malaysia, the central bank"),
    ("RM", r"\bRM(?=\d)", "ringgit Malaysia"),
]


def _short_forms(text):
    """Append definitions only for the short forms this answer actually used."""
    used = [(name, desc) for name, pat, desc in SHORT_FORMS if re.search(pat, text)]
    if not used:
        return ""
    lines = "\n".join(f"- **{name}** - {desc}" for name, desc in used)
    return f"**Short forms**\n{lines}"


def _format_sources(sources):
    lines = []
    for s in sources:
        kind = s.get("kind")
        if kind == "bnm_csv":
            lines.append(f"- BNM Open Data - {s.get('url')}")
        elif kind == "data.gov.my":
            lines.append(f"- data.gov.my - dataset `{s.get('id')}` ({s.get('url')})")
        elif kind == "local_kb":
            lines.append(f"- Local knowledge base - `{s.get('dir')}`")
        elif kind == "jina":
            lines.append(f"- Web page via Jina Reader - {s.get('url')}")
        elif kind == "formula":
            lines.append(f"- {s.get('name')} formula (computed in code)")
        else:
            lines.append(f"- {s}")
    return "\n".join(lines) if lines else "- (no external source retrieved)"


def respond(state):
    # Off-topic: answer without spending an LLM call or inventing sources.
    if state.get("intent") == "unknown" and not state.get("tool_results"):
        if _asks_date(state.get("question", "")):
            msg = f"Today is {_spoken_date()}."
            return {"answer": msg, "sources": [], "messages": [("ai", msg)]}
        msg = (
            "I'm DuitCheck - I answer Malaysian personal-finance questions using BNM and "
            "data.gov.my. Try asking about OPR or base rates, a loan instalment, gold vs a "
            "fixed deposit, inflation, or how household debt is split."
        )
        return {"answer": msg, "sources": [], "messages": [("ai", msg)]}

    llm = get_llm()
    evidence = _evidence(state)
    user = f"Question: {state['question']}\n\nEvidence:\n{evidence}"
    body = _format_brief(
        llm.invoke([("system", _today_line() + "\n" + RESPOND_SYSTEM), ("user", user)]).content.strip()
    )

    sources = _collect_sources(state)
    parts = [body]
    short = _short_forms(body)
    if short:
        parts.append(short)
    parts.append(f"**Sources**\n{_format_sources(sources)}")
    answer = "\n\n".join(parts)

    return {
        "answer": answer,
        "sources": sources,
        "messages": [("ai", answer)],
    }


# --------------------------------------------------------------------------- #
# conditional edges
# --------------------------------------------------------------------------- #
def route_after_planner(state):
    names = [c.get("name") for c in state.get("tool_calls", [])]
    if any(n in DATA_TOOLS for n in names):
        return "fetch_data"
    if state.get("needs_calc"):
        return "calculate"
    return "respond"


def _has_cpi(state):
    return any(
        r.get("tool") == "get_prices"
        and r.get("ok")
        and r.get("data", {}).get("dataset") == "cpi_headline"
        for r in state.get("tool_results", [])
    )


def route_after_fetch(state):
    if state.get("last_errors") and state.get("retry_count", 0) < MAX_RETRY:
        return "fetch_data"
    if state.get("needs_calc") or _has_cpi(state):
        return "calculate"
    return "respond"


def route_after_calc(state):
    if state.get("last_errors") and state.get("retry_count", 0) < MAX_RETRY:
        return "calculate"
    return "respond"


# --------------------------------------------------------------------------- #
# build + run
# --------------------------------------------------------------------------- #
def build_graph(db_path=None):
    conn = sqlite3.connect(str(db_path or config.DB_PATH), check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    builder = StateGraph(DuitState)
    builder.add_node("planner", planner)
    builder.add_node("fetch_data", fetch_data)
    builder.add_node("calculate", calculate)
    builder.add_node("respond", respond)

    builder.add_edge(START, "planner")
    builder.add_conditional_edges(
        "planner",
        route_after_planner,
        {"fetch_data": "fetch_data", "calculate": "calculate", "respond": "respond"},
    )
    builder.add_conditional_edges(
        "fetch_data",
        route_after_fetch,
        {"fetch_data": "fetch_data", "calculate": "calculate", "respond": "respond"},
    )
    builder.add_conditional_edges(
        "calculate",
        route_after_calc,
        {"calculate": "calculate", "respond": "respond"},
    )
    builder.add_edge("respond", END)

    return builder.compile(checkpointer=checkpointer)


def ask(graph, question, thread_id="demo"):
    """One user turn on a persistent thread."""
    cfg = {"configurable": {"thread_id": thread_id}}
    return graph.invoke({"messages": [("user", question)], "question": question}, cfg)


if __name__ == "__main__":
    import sys

    q = " ".join(sys.argv[1:]) or "Compare gold returns with a 12-month fixed deposit."
    g = build_graph()
    out = ask(g, q)
    print(out["answer"])
