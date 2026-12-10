# Demo recording script

Target length: **3 minutes**. One thread, three turns, then the two data tabs.

For a part-by-part recording guide (8 short clips, easier to edit in Canva),
see `docs/DEMO_PARTS.md`.

## Before you record

- App running: `python3 -m streamlit run app.py` → `http://127.0.0.1:8501`
- Click **New conversation** so the thread is empty.
- Close unrelated tabs. Zoom the browser to ~110% so the trace text is legible.
- Have the terminal visible only if you want to show `smoke_llm.py` (optional).

## Shot list

| Time | Do | Say / point at |
| :--- | :--- | :--- |
| 0:00 | Show the Chat tab | "DuitCheck answers Malaysian personal-finance questions from BNM and data.gov.my, with sources." Open "What can I ask?" to show the six supported areas. |
| 0:15 | Click the gold-vs-FD chip | "It plans first: fetch two datasets, then compute." |
| 0:35 | Let the answer render | Point at the **bold** figures, the **LaTeX** CAGR block, the green **9.19 pp** gap, the small **Annual return** chart, the **Short forms** list, and the **ELI5** summary. Open "How this answer was produced". |
| 1:00 | Ask: `What if I only held the gold for 2 years?` | "No gold or amount in this question, but it remembers the thread." Point at **16.34%** and the 2024–2026 date range. |
| 1:30 | Ask: `Try the BNM dataset base_rate and tell me the base rate.` | "Here I deliberately ask for a dataset id that 404s." |
| 1:50 | Answer renders | Point at **3.46%** and the note that the direct fetch failed. |
| 2:05 | Open **Trace** | Show the tool rows, the 404 error, `retries 1`, and the sources. |
| 2:25 | Open **Dashboard** | "Same public data, charted: OPR, retail rates, gold, household debt, CPI." |
| 2:45 | Back to Chat | "Code computes; the model only plans and writes. Sources are appended by the code." |

## Exact prompts

1. `Compare the annualised return of Kijang Emas gold over its full available history with the latest 12-month fixed deposit rate.`
2. `What if I only held the gold for 2 years?`
3. `Try the BNM dataset base_rate and tell me the base rate.`

## Expected numbers

| Turn | Key result |
| :--- | :--- |
| 1 | Gold CAGR **11.36%**, FD **2.17%**, gap **+9.19 pp** |
| 2 | 2-year gold CAGR **16.34%**, gap **+14.17 pp** |
| 3 | `base_rate` **3.46%**, after a 404 retry |

## After recording

- Upload to YouTube (unlisted) or Google Drive.
- Add the link to `README.md` under **Demo**.
- Keep the video under 5 minutes, the three turns are the core.
