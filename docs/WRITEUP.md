# DuitCheck - write-up

## 1. Problem and scope

Malaysians asking "is gold better than a fixed deposit?" or "can I afford a
RM500k house?" get answers from social media, not from the institutions that
publish the numbers. DuitCheck is a research agent over **official** sources:
Bank Negara Malaysia (BNM) Open Data and data.gov.my.

Scope is deliberately narrow: personal finance, Malaysian data, cited answers.
It is not a licensed adviser and does not predict rates. The output is a short
brief: question, what the data says, the computation, the trade-off, an ELI5
summary, and sources. The UI renders the brief with a LaTeX display block for
the maths, bold headline figures, a coloured pp gap, and an assumption badge,
defines the short forms the answer used, and plots the returned numbers as a
small chart next to the text.

## 2. Architecture

```mermaid
flowchart TD
    START([START]) --> planner
    planner -->|tools planned| fetch_data
    planner -->|needs calc, no tools| calculate
    planner -->|nothing to do| respond
    fetch_data -->|"error and retry < 2"| fetch_data
    fetch_data -->|"needs_calc or CPI"| calculate
    fetch_data -->|no calc| respond
    calculate -->|"error and retry < 2"| calculate
    calculate -->|ok| respond
    respond --> END([END])
```

Four nodes: `planner` (LLM), `fetch_data` (tools), `calculate` (pure Python),
`respond` (LLM). Three conditional edges decide the route and implement the
retry loop. State is a `TypedDict`; `messages` is append-only via
`add_messages`. The checkpointer is SQLite, keyed by `thread_id`.

The important split is **LLM plans and writes; code computes**. The planner
returns structured output (intent, tool calls, params). The calculation node
owns all arithmetic, so the model can never invent an instalment or a CAGR.

## 3. Decisions and trade-offs

| Decision | Alternative | Why |
| :--- | :--- | :--- |
| Keyless CSV downloads | BNM token API (`kijang_...`) | Same data, no auth, full history. API left as a stub. |
| BM25 over 12 local notes | Embeddings + vector DB | Corpus is tiny; lexical search is offline, deterministic, free. |
| SQLite checkpointer | Postgres / Supabase | No free-tier pause, no network, survives a process restart. |
| Deterministic maths | Let the LLM calculate | A wrong number is worse than a slow one. |
| GPT-5-mini on Foundry v1 | gpt-4o-mini | `gpt-4o-mini` is deprecated; GPT-5-mini is GA and cheap. |
| Streamlit | Next.js | Three tabs in one file; the demo matters more than the frontend. |
| Chart built by the app from `tool_results` | A chart agent/node | Charts are presentation, not reasoning. The graph stays deterministic and the CLI stays text-only. |
| Prompt rules + a small post-formatter | Let the model format freely | LaTeX display blocks, thousands separators, colours, the assumption badge, and the short-forms list come out consistent without another LLM call. |
| Inject `date.today()` into the prompt | Trust the model's training date | The model has a cutoff, not a clock. "Today" then resolves to the newest published row, and a bare date question is answered from code. |
| Tools return `{ok, data|error}` | Raise exceptions | The graph branches on failure instead of crashing. |

Persistence was tested for real: turn 1 runs, the process exits, a **new
process** asks turn 2 on the same `thread_id`, and the turn counter and message
history continue (8 messages, turn 4 after four questions).

## 4. The challenge: "12-month" meant two different things

The hardest bug was semantic, not technical. Asked to *"compare gold returns
with a 12-month fixed deposit"*, the planner treated **"12-month"** as a
12-month **gold holding window** and set `window_years=1`. The calculation then
honestly reported gold at **-9.07%**, while the full-history answer is
**+11.36% CAGR**. Every layer "worked"; the interpretation was wrong.

Two fixes:

1. A prompt rule: a *12-month fixed deposit* is the FD product's tenure, not
   the gold holding window. Only set `window_years` for an explicit holding
   period ("if I held it 2 years").
2. A code guard: the gold-window helper deliberately ignores a generic `years`
   param, because `years` is a loan tenure everywhere else.

This is the lesson of the project: the deterministic layer has to defend
against the planner's plausible-but-wrong reading, not just against bad JSON.
A second, smaller instance: on a follow-up the planner sometimes emits a terse
`get_bnm_dataset` call with no id. `fetch_data` now auto-adds the datasets the
intent requires rather than trusting every call.

## 5. What the data says (verified)

| Metric | Value |
| :--- | :--- |
| OPR | 2.75% |
| Base rate / BLR | 3.46% / 6.43% |
| 12-month FD | 2.17% |
| Gold 1 oz, 2001 -> 2026 | RM1,088 -> RM16,698 |
| Gold CAGR vs FD | 11.36% vs 2.17% (+9.19 pp/year) |
| RM500k, 30y, BR+1.20% | RM2,581.18/month; +RM75.49 on +0.25% |
| Household loans (Oct 2026) | RM925.2bn housing, RM221.7bn cars, RM50.2bn cards |
| CPI headline YoY | 1.92% |

## 6. Improvements

- **Streaming** the plan and answer token-by-token.
- **More official series**: GDP, unemployment, wage index.
- **Evaluation harness**: a set of questions with expected numbers, run on every
  prompt change (the 12-month bug would have been caught).
- **Prompt-injection defence** for `read_source`: treat page text as data, never
  as instructions.
- **Cloud deployment**: swap the checkpointer factory to Postgres behind an env
  var; the graph code does not change.
- **Cost and rate limits** per thread for a public demo.

## 7. One-line summary

DuitCheck shows that a small LangGraph with a strict "LLM plans, code computes"
split, keyless official data, and a SQLite checkpointer can answer Malaysian
personal-finance questions with real citations, remember the conversation, and
fail gracefully - without a vector database or a paid data vendor.
