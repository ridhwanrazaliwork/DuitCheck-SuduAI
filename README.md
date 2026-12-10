# DuitCheck

A Malaysian personal-finance **research agent**. Give it a topic, it plans, pulls
official data, does the maths deterministically, and writes a short cited brief.
Conversation state persists across turns, and a failed dataset fetch is retried
with a fallback instead of crashing.


## Demo

**Live demo:** https://duitcheck.streamlit.app/

Video: _link TBD_. `docs/DEMO.md` has the shot list and `docs/DEMO_PARTS.md` has the
same demo split into 8 short clips for easier editing. Three turns in one thread:

1. `Compare the annualised return of Kijang Emas gold over its full available history with the latest 12-month fixed deposit rate.`
2. `What if I only held the gold for 2 years?`
3. `Try the BNM dataset base_rate and tell me the base rate.`

The third deliberately triggers a 404, which the graph retries with a fallback.

## What it does

- **Research topic in, brief out** - planner -> fetch -> calculate -> respond.
  The brief is five sections: question, data, computation, caveat, and an ELI5
  summary in plain language.
- **6 tools** over keyless public data: BNM CSV, data.gov.my prices, a loan
  calculator, CAGR, a page reader, and BM25 retrieval over local notes.
- **State across turns** - "what if I only held it 2 years?" reuses the previous
  gold/FD context.
- **A real clock** - the current date is injected into the prompt on every turn,
  so "today" resolves to the newest published row and names its date, a bare
  date question is answered deterministically from code, not the model's
  training cutoff.
- **Real sources** - the code appends the Sources block, so citations are never
  invented by the model.
- **Readable brief** - headline figures are bold with thousands separators, the
  CAGR or loan formula renders as a LaTeX display block, a pp gap is coloured
  green/red, and an assumption becomes an `ASSUMPTION` badge. Section 5 is a
  plain-language ELI5, followed by a short-forms list for abbreviations the
  answer actually used (FD, CAGR, pp, one_oz, BNM, RM).
- **Chart with the answer** - the app plots the numbers the graph already
  returned (gold vs FD, instalment, CPI, household split) inside the chat
  bubble. Presentation only: the graph and CLI stay text-only.
- **Guided topics** - a "What can I ask?" guide covers the six supported areas,
  with six one-click example questions.
- **Demo guards** - session and daily question caps, an input limit, and a
  short retry message on `429`, so a public link cannot quietly burn the key.
- **Graceful failure** - a bad dataset id 404s, the graph retries with a
  fallback, then reports honestly if it still fails.

## Architecture

```mermaid
flowchart TD
    START([START]) --> planner

    planner -->|"route_after_planner: tools planned"| fetch_data
    planner -->|"no tools, needs calc"| calculate
    planner -->|"nothing to do"| respond

    fetch_data -->|"route_after_fetch: error and retry < 2"| fetch_data
    fetch_data -->|"needs_calc or CPI"| calculate
    fetch_data -->|"no calc"| respond

    calculate -->|"route_after_calc: error and retry < 2"| calculate
    calculate -->|"ok"| respond

    respond --> END([END])
```

| Node | Job | LLM? |
| :--- | :--- | :--- |
| `planner` | intent + tool calls + params | yes |
| `fetch_data` | run the data/retrieval tools | no |
| `calculate` | loan maths, CAGR, CPI YoY, shares | no |
| `respond` | write the brief, append real sources | yes |

See `docs/architecture.mmd` for the annotated version and
`docs/architecture_raw.mmd` for the LangGraph-generated one.

## Requirements

Python 3.10+ and the packages in `requirements.txt`. Notebooks 01 and 02 use
only the standard library.

## Setup

No environment is committed. Install the dependencies yourself from
`requirements.txt` (plain `pip`, or `uv pip install --system` if you have uv).

```bash
cd sudu_ai
python3 -m pip install -r requirements.txt
cp .env.example .env
```

Fill three values in `.env` (Microsoft Foundry / OpenAI-compatible v1 surface):

```env
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_BASE_URL=https://<resource>.services.ai.azure.com/openai/v1
AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-5-mini
```

Then check the endpoint, key, and deployment in one shot:

```bash
python3 smoke_llm.py
```

It should print `OK - endpoint, key and deployment all work.`

## Run

CLI (one question):

```bash
python3 -m duitcheck.graph "What is the latest CPI inflation rate?"
```

Streamlit demo:

```bash
python3 -m streamlit run app.py
```

Three tabs: **Chat** (plan + answer + a chart), **Dashboard** (the same data,
charted), **Trace** (tools, latency, errors, sources, checkpoint stats).

The look is set in `.streamlit/config.toml` (a parchment/forest/gold "Hyrule"
theme with light and dark variants); no custom CSS.

Notebooks (already executed, outputs included):

```bash
cd notebooks
python3 -m nbconvert --to notebook --execute --inplace 01_problem_and_sources.ipynb
python3 -m nbconvert --to notebook --execute --inplace 02_tools.ipynb
python3 -m nbconvert --to notebook --execute --inplace 03_graph.ipynb
```

## Demo limits

Because the app spends a real API key, `app.py` adds four cheap guards. Tune
them with environment variables (Streamlit Cloud secrets work too); `0` turns a
cap off.

| Variable | Default | What it does |
| :--- | :--- | :--- |
| `DEMO_MAX_TURNS` | `10` | questions per browser session |
| `DEMO_MAX_DAILY` | `200` | questions per day across all sessions |
| `DEMO_MAX_CHARS` | `400` | input length cap |
| `DEMO_COOLDOWN_S` | `2` | seconds between questions |

The session cap lives in `st.session_state`; the daily cap is an atomic SQLite
counter at `data/usage.sqlite` (gitignored), so extra tabs share it. Both fail
open if the counter cannot be written - the Azure deployment TPM limit is the
backstop. Hitting a cap disables the topic chips and chat input and explains
why. An LLM outage or a `429` becomes a short "model busy" reply instead of a
traceback.

## Data

| Source | Dataset | Used for |
| :--- | :--- | :--- |
| BNM | `opr_decisions` | OPR history |
| BNM | `interest_rates_monthly` | base rate, BLR, FD, savings |
| BNM | `kijang_emas_daily` | gold vs FD |
| BNM | `household_loans_purpose_monthly` | debt composition |
| data.gov.my | `cpi_headline` | inflation |
| data.gov.my | `fuelprice` | fuel prices |

All are keyless CSV/JSON downloads. The BNM token API is left as an explicit
future stub (`get_bnm_dataset(..., source="api")`) and is not required.

The trust rule: **retrieved != assumed**. Every retrieved number carries a
dataset id and as-of date; every assumed number (e.g. a mortgage spread) is
labelled `ASSUMPTION`.

## Project layout

```
sudu_ai/
  duitcheck/
    config.py      paths + env
    tools.py       6 tools, registry, dispatch
    llm.py         Foundry client
    state.py       graph state + planner schema
    graph.py       4 nodes, 3 conditional edges, SQLite checkpointer
  notebooks/
    01_problem_and_sources.ipynb
    02_tools.ipynb
    03_graph.ipynb
  knowledge/       12 markdown notes for BM25
  app.py           Streamlit UI
  smoke_llm.py     one-call credential check
  requirements.txt
  docs/
    architecture.mmd / architecture_raw.mmd
    WRITEUP.md
```

## The error case

`base_rate` is not a BNM dataset id - the series lives inside
`interest_rates_monthly`. A user (or the planner) can ask for it anyway. The
fetch returns `404`, `route_after_fetch` sends the graph back to `fetch_data`,
and a fallback map swaps in `interest_rates_monthly`. The answer still quotes
the real 3.46% and says the direct fetch failed.

## Mapping to the brief

| Requirement | Where |
| :--- | :--- |
| research topic in | Chat input / `duitcheck.graph` CLI |
| >= 2 tools | 6 tools in `duitcheck/tools.py` |
| conversation state across turns | `messages` + `params` on one thread |
| sources | appended `Sources` block |
| LangGraph >= 3 nodes | 4 nodes |
| conditional edges | 3 (`route_after_*`) |
| state | `DuitState` TypedDict |
| error case handled | 404 retry + fallback, plus 6 tool-level error cases in notebook 02 |
| persistence | `SqliteSaver`, proven across a process restart |
| Python | yes, stdlib + LangGraph |
| simple tool calling | name -> function registry + JSON schemas |

## Limitations

- The mortgage **spread** is an assumption, labelled as such.
- No household debt-service-ratio dataset exists; the external DSR is not used
  as a household metric.
- Gold is a nominal price series; it ignores storage, spreads, and tax.
- Data update cadence differs by dataset (some monthly, some daily).

## Submission checklist

- [x] Research topic in, cited brief out
- [x] 6 tools (2+ required)
- [x] 4 nodes, 3 conditional edges, typed state
- [x] State across turns
- [x] SQLite persistence, proven across a process restart
- [x] Real 404 handled with a retry + fallback
- [x] Sources on every answer
- [x] `requirements.txt`, README, write-up (`docs/WRITEUP.md`)
- [ ] Demo video recorded and linked above
- [ ] Pushed to GitHub
