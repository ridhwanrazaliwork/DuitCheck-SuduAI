# Demo recording guide - 8 short parts

Record the demo as **8 separate clips**, then assemble them in Canva. This is
easier than one long take because you can skip the spinner waits and re-record
only the part that went wrong.

**Target final length:** 3:00-3:15.

## Before you record

- [ ] App running: `python3 -m streamlit run app.py` -> `http://127.0.0.1:8501`
- [ ] Click **New conversation** so the thread is empty.
- [ ] Close unrelated tabs. Hide the bookmarks bar (`Ctrl+Shift+B`).
- [ ] Browser zoom **125%** (150% may wrap the layout). Maximise the window.
- [ ] Recorder: 1920x1080, 30 fps, window capture of the browser.
- [ ] Close Slack/Discord/notifications. Silence your phone.
- [ ] Put this script on your phone or a second screen - **not** on the recorded screen.
- [ ] Record a 10-second test and check the text is readable on playback.

## Continuity rules

- Do **not** click **New conversation** between Parts 2 and 8.
- Do **not** reload the browser or restart the app between parts.
- The sidebar **Thread ID** must stay the same from Part 2 to Part 8.
- The sidebar counter should go `1/10 -> 2/10 -> 3/10`. That is expected.
- Record in order. Turn 2 depends on Turn 1's context.
- If the app restarts, redo from Part 2.

## Part list

| # | File name | Content | Target |
| :--- | :--- | :--- | :--- |
| 1 | `01-intro.mp4` | Title/opening, topic guide | 12s |
| 2 | `02-turn1-question.mp4` | Gold vs FD question + spinner | 15s |
| 3 | `03-turn1-answer.mp4` | Answer, LaTeX, chart, sources | 45s |
| 4 | `04-turn2.mp4` | "What if 2 years" + answer | 35s |
| 5 | `05-turn3-question.mp4` | `base_rate` question + spinner | 15s |
| 6 | `06-turn3-answer-trace.mp4` | 3.46% answer + Trace | 45s |
| 7 | `07-dashboard.mp4` | Dashboard charts | 20s |
| 8 | `08-close.mp4` | Design rule + close | 10s |

---

## Part 1 - Intro

**File:** `01-intro.mp4` - **Target:** 12s
**Start state:** Chat tab, empty thread, sidebar shows `0/10`.

**DO**
- Click **What can I ask?** to open the six topic groups.
- Move the mouse slowly down the list once.

**SAY**
> "Hi, this is DuitCheck. It's a Malaysian personal-finance research agent. You ask a question; it plans which official datasets to fetch, pulls them from Bank Negara and data.gov.my, does the maths in Python, and writes a short answer with sources. It covers rates, loans, gold, inflation, household debt, and the concepts behind them."

**SHOW:** sidebar, six topic groups, six chips.

**End:** hold 2 seconds, stop recording.

---

## Part 2 - Turn 1 question

**File:** `02-turn1-question.mp4` - **Target:** 15s
**Start state:** same empty thread.

**DO**
- Close **What can I ask?**.
- Click the gold chip:
  **Compare the annualised return of Kijang Emas gold over its full available history with the latest 12-month fixed deposit rate.**
- Let the question bubble and spinner appear.
- Stop once the spinner is visible. **Do not wait for the answer.**

**SAY**
> "First question: compare gold's annualised return over its full history with the latest 12-month fixed deposit rate. The planner chooses two tools - one for the Kijang Emas gold price, one for the monthly interest-rate series. Then a separate calculate node computes the CAGR. The model doesn't do the arithmetic."

**SHOW:** question bubble, spinner.

**End:** hold 2 seconds, stop. Wait for the answer to finish rendering before Part 3.

---

## Part 3 - Turn 1 answer

**File:** `03-turn1-answer.mp4` - **Target:** 45s
**Start state:** answer fully rendered; same thread.

**DO**
- Scroll to **2. What the data says**.
- Point at **RM1,088**, **RM16,698**, **11.36%**, **2.17%**, **9.19 pp**.
- Scroll to **3. Computation**; point at the LaTeX block.
- Scroll to **5. ELI5**; point at it.
- Scroll to the **Annual return** chart.
- Scroll to **Short forms** and **Sources**; point briefly.
- Stop.

**SAY**
> "Gold went from RM1,088 in July 2001 to RM16,698 in December 2026. That's 11.36% a year. The 12-month fixed deposit is 2.17%, so gold beat it by 9.19 percentage points. The formula is rendered as a display block. The chart uses the same numbers the tools returned. Below that, the code appends the short forms and the actual dataset sources, so the model can't invent a citation."

**End:** hold 2 seconds, stop.

---

## Part 4 - Turn 2: state across turns

**File:** `04-turn2.mp4` - **Target:** 35-45s
**Start state:** same thread, Turn 1 answer on screen.

**DO**
- Click the chat input.
- Type exactly:

```text
What if I only held the gold for 2 years?
```

- Send it.
- Record through the spinner and the answer.
- When the answer appears, point at **35.31%**, **16.34%**, **14.17 pp**, and the date range **2024-12-09 -> 2026-12-08**.
- Stop.

If the wait is very long, stop after sending and record the answer as
`04b-turn2-answer.mp4`. Keep the thread untouched.

**SAY**
> "Now a follow-up: what if I only held the gold for two years? There's no gold and no amount in this question. It remembers the previous thread - the gold series, the fixed deposit, the comparison - and only changes the holding window. For the last two years, gold returned 35.31% in total, or 16.34% a year, against 2.17% for the fixed deposit. The gap is 14.17 percentage points."

**SHOW:** question bubble, date range, 35.31%, 16.34%, 14.17 pp, second chart.

**End:** hold 2 seconds, stop.

---

## Part 5 - Turn 3 question

**File:** `05-turn3-question.mp4` - **Target:** 15s
**Start state:** same thread.

**DO**
- Type exactly:

```text
Try the BNM dataset base_rate and tell me the base rate.
```

- Send it.
- Stop once the spinner is visible. **Do not wait for the answer.**

**SAY**
> "Third question is deliberately awkward. I'm asking for a BNM dataset called base_rate. That dataset id doesn't exist; the series is inside interest_rates_monthly. Let's see what the graph does."

**SHOW:** question bubble, spinner.

**End:** hold 2 seconds, stop. Wait for the answer.

---

## Part 6 - Turn 3 answer + Trace

**File:** `06-turn3-answer-trace.mp4` - **Target:** 45s
**Start state:** answer fully rendered.

**DO**
- Point at **3.46%**, **3.35%**, **6.43%**.
- Open the **Trace** tab.
- Point at:
  - the failed `base_rate` attempt
  - `retries 1`
  - the fallback to `interest_rates_monthly`
  - the tool table and sources
- Stop.

**SAY**
> "The direct fetch returns a 404. The graph retries and falls back to interest_rates_monthly, and still answers: the base rate is 3.46% on 1 October 2026. The Trace tab shows the failed attempt, the retry count of one, the fallback, latency, and the sources."

**SHOW:** 3.46%, Trace table, 404, `retries 1`, fallback name.

**End:** hold 2 seconds, stop.

---

## Part 7 - Dashboard

**File:** `07-dashboard.mp4` - **Target:** 20s
**Start state:** Trace tab.

**DO**
- Open the **Dashboard** tab.
- Wait for the KPI row.
- Scroll slowly once through the charts.
- Stop.

**SAY**
> "These are the same public datasets, charted: the OPR at 2.75%, retail rates, Kijang Emas, household loans by purpose, and CPI inflation at 1.92%."

**SHOW:** KPI row, OPR chart, retail rates, gold, household loans, CPI.

**End:** hold 2 seconds, stop.

---

## Part 8 - Close

**File:** `08-close.mp4` - **Target:** 10s
**Start state:** Dashboard.

**DO**
- Go back to **Chat**.
- Show the last answer, or open **How this answer was produced**.
- Hold for 2 seconds.
- Stop.

**SAY**
> "The design rule is simple: the model plans and writes, but the code fetches and computes. Sources are appended by code, so they can't be invented. The repo is linked below."

**End:** stop.

---

## Canva assembly

1. Create a **1920x1080** video design.
2. Upload the eight files.
3. Put them in order: `01` -> `08`.
4. Trim 1 second from the start/end of each clip.
5. Remove spinner dead air by splitting and deleting.
6. Add a **3-second title card**:
   - Background `#0D1712`
   - "DuitCheck" in `#D4AF37`
   - "Malaysian personal finance, from BNM + data.gov.my" in `#F7F1DE`
7. Add a **4-second end card**:
   - `github.com/ridhwanrazaliwork/DuitCheck-SuduAI`
8. Captions:
   - If you narrated, Canva auto-captions will work.
   - If you recorded silent, add 5-6 text labels manually.
9. Optional: soft background music at low volume.
10. Export **MP4, 1080p**.
11. Upload to YouTube unlisted or Google Drive.
12. Put the link in `README.md` under `## Demo`.

## Numbers cheat sheet

| Turn | What to point at |
| :--- | :--- |
| 1 | Gold **RM1,088** (2001-07-23) -> **RM16,698** (2026-12-08); **11.36%** CAGR; FD **2.17%**; gap **9.19 pp** |
| 2 | **35.31%** total; **16.34%** CAGR; FD **2.17%**; gap **14.17 pp**; range **2024-12-09 -> 2026-12-08** |
| 3 | Base rate **3.46%** (2026-10-01); weighted base rate **3.35%**; BLR **6.43%**; 404 -> retry -> fallback; `retries 1` |
| Dashboard | OPR **2.75%**; CPI YoY **1.92%**; Kijang Emas **RM16,698** |

## If something goes wrong

- **Long spinner:** keep narrating. Say what it is fetching. Do not click send again.
- **Wrong answer:** pause, say "take two", ask again. Cut the bad block.
- **Typo in the question:** fix it before sending. If already sent, ask again cleanly and cut.
- **App error:** pause, say "take two", repeat the block. Do not debug on camera.
- **You stumble on a word:** pause, repeat the sentence, keep going.
- **You click the wrong thing:** pause, say "take two", redo from the start of that block.
