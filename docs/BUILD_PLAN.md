# Build plan: Northwind Customer Swarm

A handoff for the agent building this app. Read all of it before writing code.
Hackathon: Databricks × Minerva, Dec 9 2026. Demos start at **5:30 PM**. Judging: (1) works live on **Databricks Apps**, (2) **Lakebase** reads AND writes real data, (3) useful, (4) wow.

---

## 1. What we are building (one paragraph)

A small website where a marketer at Northwind Naturals asks one question, e.g. *"We're raising Focus+ from $39 to $45 — how will our customers react?"*

An **orchestrator agent** does four things:
- rewrites the question as what a customer would actually see;
- launches a **swarm of 100 persona agents**: 100 parallel LLM calls, each acting as one real customer of a given archetype, in the same proportions as the real customer base;
- **aggregates** their structured answers, weighted by population and by revenue;
- writes a short verdict.

Everything (agents, questions, every agent's answer, the aggregate) is stored in **Lakebase (Postgres)**, and the History tab reads it back.

---

## 2. What is already done (use these files, don't recompute)

Folder: `swarm_seed/` (next to this file). Built from the 15 parquet files in `data/`.

| file | what it is |
|---|---|
| `swarm_seed/archetypes.json` | 10 archetypes, each with a description, size, population share, revenue share, number of agents in each mode, and behaviour stats (orders, days since last order, email sends/week, human open rate, click rate, median age, etc.) |
| `swarm_seed/roster_everyone.json` | **100 agents** sampled in proportion to the whole audience (all 10,316 known people). Each agent is seeded from one real lead in its archetype: `agent_id, archetype_id, seed_lead_id, weight, profile{...}` |
| `swarm_seed/roster_buyers.json` | **100 agents** sampled in proportion to buyers only (6,014 people who have ordered) |
| `swarm_seed/archetypes.sql` | The SQL that assigns each person to an archetype (DuckDB dialect), for regenerating or showing in a notebook |

Population shares use the README's sampling weights: enriched leads count 1, the rest count 2. Agent `weight` values sum to 1 within each roster.

### The 10 archetypes (as of 2026-12-08)

| id | archetype | people | share of everyone → agents | share of buyers → agents | share of lifetime revenue |
|---|---|---|---|---|---|
| A01 | Active Focus+ subscriber (subscription order in last 45 days) | 160 | 1.2% → 1 | 2.6% → 2 | 9.7% |
| A02 | Lapsed subscriber (subscribed before, none for 45+ days) | 1,016 | 7.5% → 7 | 15.9% → 16 | 33.9% |
| A03 | TikTok Shop repeat buyer | 257 | 2.3% → 2 | 5.0% → 5 | 6.3% |
| A04 | TikTok Shop one-time buyer | 1,186 | 10.7% → 11 | 22.6% → 23 | 9.5% |
| A05 | Repeat website buyer (2+ orders, never subscribed) | 429 | 3.2% → 3 | 6.7% → 7 | 11.9% |
| A06 | New one-time website buyer (ordered in last 90 days) | 224 | 1.6% → 2 | 3.5% → 3 | 2.7% |
| A07 | Lapsed one-time website buyer (one order, 90+ days ago) | 2,781 | 20.7% → 21 | 43.9% → 44 | 25.9% |
| A08 | Window shopper (browsed or started checkout, never bought) | 1,442 | 17.1% → 17 | — | 0% |
| A09 | Email-list subscriber, never bought or browsed | 860 | 10.6% → 11 | — | 0% |
| A10 | Dormant lead (no orders, browsing or emails in 12 months) | 2,013 | 25.1% → 25 | — | 0% |

Facts to keep the personas honest (all from the data):
- Median customer age is about 50; about 65% of enriched customers are male; most income bands are under $100K.
- People open only ~10% of emails (human opens) and click ~1%, the same in every archetype.
- 69% of buyers bought only once.
- Focus+ Capsules (nootropic) is 82% of everything sold. List price about **$39.01**; subscribe-and-save about **$31.21** (20% off, shipped every ~30 days).
- Other products and typical prices: Cold-Pressed Botanical Oil $44.99, Focus+ Liquid Drops $38.99, Focus + Restore Bundle $84.99, Northwind Restore Balm $51.99, Cellular Energy Complex $110.99.
- The business is shrinking: about 650 orders/month in Jan 2026, about 300/month in Nov 2026, mostly because new-customer acquisition collapsed (Meta ad costs about 2.2×; TikTok Shop new customers 42 → 1/month).

---

## 3. Architecture

```
 Browser (Databricks Apps login)
        │
 Streamlit app  ── app.py (UI)
        │
        ├── orchestrator.py
        │      1. frame(question)        → 1 LLM call (ORCH model)  → stimulus + answer options
        │      2. fan_out(100 agents)    → 100 parallel LLM calls (SWARM model), ThreadPoolExecutor(16–24)
        │      3. aggregate()            → pure Python, weighted (no LLM)
        │      4. summarize()            → 1 LLM call (ORCH model), may only quote numbers from the aggregate
        │
        ├── db.py  ── Lakebase Postgres (PGHOST/PGUSER/... injected by the app resource)
        │      swarm_archetypes, swarm_agents        (seeded from swarm_seed/*.json on first start)
        │      swarm_questions, swarm_responses, swarm_results   (written on every run)
        │
        └── llm.py ── Databricks Foundation Model API (OpenAI-compatible client from databricks-sdk)
```

---

## 4. Databricks setup (do this first: deploy a hello-world before writing features)

**Step 1. Lakebase database.** Compute → Lakebase → Create. Default settings; ready in about 1 minute. If the UI offers "Autoscaling project" vs "Provisioned", pick Autoscaling.

**Step 2. Pick the LLM endpoints.**
- Go to Serving → Foundation Model APIs and choose what is listed in *this* workspace:
  - `SWARM_MODEL`: a **fast, cheap** chat model for the 100 persona calls.
  - `ORCH_MODEL`: a **stronger** model for framing and the summary.
- One endpoint for both is fine.
- In the endpoint's "Query" tab, send one test prompt and make sure it answers **before** building anything.

**Step 3. Create the app.**
1. Apps → Create app → **Streamlit** template. Name it `northwind-swarm`.
2. **Keep the template's `app.yaml` start command.**
3. Under App resources, add:
   - **Database** → your Lakebase database. The app then gets `PGHOST, PGDATABASE, PGUSER, PGPORT` (and `PGSSLMODE`) automatically.
   - **Serving endpoint** → the SWARM model, permission **Can query**, resource key `serving-endpoint`.
   - If you use a second model, add it with resource key `orch-endpoint`.

**Step 4. `app.yaml`.** Keep the template's `command` and add the env block:
```yaml
command: ["streamlit", "run", "app.py"]   # keep whatever the template had
env:
  - name: SWARM_MODEL
    valueFrom: serving-endpoint
  - name: ORCH_MODEL
    valueFrom: orch-endpoint          # delete this entry if you use one model; code falls back to SWARM_MODEL
```

**Step 5. `requirements.txt`.** Don't pin streamlit (it's preinstalled):
```
databricks-sdk>=0.40
psycopg[binary]>=3.1
openai>=1.40
pandas
plotly
```

**Step 6. Deploy.**
- Upload the folder in the UI, or use the CLI:
  ```
  databricks sync ./northwind-swarm /Workspace/Users/<you>/northwind-swarm
  databricks apps deploy northwind-swarm --source-code-path /Workspace/Users/<you>/northwind-swarm
  ```
- Logs are at `<app-url>/logz`.
- `KeyError: PGHOST` means the database resource isn't attached. Attach it and redeploy.

**Step 7. Optional (only if ahead of schedule): show the lakehouse ↔ Lakebase loop.**
- Load the parquet files into Unity Catalog with the README snippet, and write the archetype tables as Delta.
- Create a **Synced table** (Snapshot mode, primary key `agent_id`) into Lakebase.
- Turn on **Lakebase CDF** for the app's schema so `swarm_responses` flows back to Delta.
- This isn't needed for the demo to work, because the app seeds itself from JSON. Don't start it before the core app works.

**Gotchas from the organizers:**
- The app runs as its own service principal and **can't see tables you created by hand**. The app must create its own tables (it does, in `init_schema`).
- The Lakebase password is a short-lived OAuth token, so open a fresh connection (with a fresh token) per operation.

### Connection code (from the organizer deck, works inside Databricks Apps)
```python
import os, psycopg
from databricks.sdk import WorkspaceClient
_w = WorkspaceClient()

def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"], dbname=os.environ["PGDATABASE"], user=os.environ["PGUSER"],
        port=os.environ.get("PGPORT", "5432"),
        password=_w.config.oauth_token().access_token, sslmode="require")
```

### LLM client
```python
from databricks.sdk import WorkspaceClient
client = WorkspaceClient().serving_endpoints.get_open_ai_client()   # OpenAI-compatible
resp = client.chat.completions.create(model=os.environ["SWARM_MODEL"], messages=[...],
                                      temperature=0.9, max_tokens=350)
```
- Ask for JSON in the prompt. Parse with `json.loads`; on failure, regex-extract the first `{...}` block, then retry once.
- Retry 429s and 5xx with exponential backoff (0.5s, 1s, 2s, 4s).
- Timeout 60s per call.
- Never let one bad agent crash the run: record it with `error` and move on.

---

## 5. Lakebase schema (`db.init_schema()` runs at app start)

```sql
CREATE TABLE IF NOT EXISTS swarm_archetypes (
  archetype_id text PRIMARY KEY, name text, description text, n_people int,
  share_everyone real, share_buyers real, revenue_share real,
  agents_everyone int, agents_buyers int, stats jsonb);

CREATE TABLE IF NOT EXISTS swarm_agents (
  agent_id text PRIMARY KEY, mode text,            -- 'everyone' | 'buyers'
  archetype_id text REFERENCES swarm_archetypes, seed_lead_id text,
  weight real, profile jsonb);

CREATE TABLE IF NOT EXISTS swarm_questions (
  question_id uuid PRIMARY KEY, asked_at timestamptz DEFAULT now(), asked_by text,
  mode text, question text, framing jsonb, swarm_model text, orch_model text, status text);

CREATE TABLE IF NOT EXISTS swarm_responses (
  question_id uuid REFERENCES swarm_questions, agent_id text REFERENCES swarm_agents,
  noticed boolean, sentiment int, action text, likelihood text, reason text, quote text,
  raw jsonb, latency_ms int, error text,
  PRIMARY KEY (question_id, agent_id));

CREATE TABLE IF NOT EXISTS swarm_results (
  question_id uuid PRIMARY KEY REFERENCES swarm_questions,
  aggregate jsonb, summary_md text, created_at timestamptz DEFAULT now());
```

**Seeding:**
- If `swarm_agents` is empty, insert from `seed/archetypes.json` and both roster files, using `INSERT ... ON CONFLICT DO NOTHING`.
- Put the whole archetype dict except the named columns into `stats`.
- Generate `question_id` with Python `uuid.uuid4()`.
- `asked_by` = `st.context.headers.get("X-Forwarded-Email")`, which Databricks Apps forwards for the logged-in user.

---

## 6. The orchestrator: exact prompts

### 6a. Framing call (ORCH model, temperature 0.2)
System:
```
You help a marketing team at Northwind Naturals, a direct-to-consumer wellness brand. Its main product is
Focus+ (nootropic capsules, about $39.01 a bottle, or about $31.21 on subscribe-and-save shipped every ~30 days).
Other products: Cold-Pressed Botanical Oil ($44.99), Focus+ Liquid Drops ($38.99), Focus + Restore Bundle ($84.99),
Northwind Restore Balm ($51.99), Cellular Energy Complex ($110.99). Customers buy on the website, through
subscriptions, and on TikTok Shop; the brand emails them roughly once a week.

Turn the team's question into a test we can show to simulated customers.
Rules:
- "stimulus": describe ONLY what a customer would actually see or experience (an email, a price on the
  product page, a TikTok Shop listing, a change to their subscription), in second person ("You..."),
  concrete and neutral. No marketing spin, no mention of the brand's goals.
- "options": 4–6 mutually exclusive things a real customer might do. ALWAYS include
  "Don't notice it / ignore it" and "Notice it but change nothing".
- If the question is internal and a customer would never see it (e.g. ad budget split, warehouse choice),
  set "customer_facing": false and propose the closest customer-facing version in "suggestion".
Return ONLY JSON:
{"customer_facing": true, "short_title": "...", "stimulus": "...", "options": ["..."], "suggestion": null}
```
User: the marketer's question.

### 6b. Persona call (SWARM model, temperature 0.9): one per agent, 100 in parallel
System prompt template. Fill it in from `archetypes.json` (archetype stats) and the agent's `profile`:
```
You are role-playing ONE real customer of Northwind Naturals, a direct-to-consumer wellness brand
(main product: Focus+ nootropic capsules, about $39.01 a bottle or about $31.21 on subscribe-and-save, monthly).

WHO YOU ARE (your real history with the brand, as of Dec 8 2026):
- Customer type: {archetype_name}: {archetype_description}
- Orders: {orders}; products bought: {products_bought or "none"}; ever subscribed: {ever_subscribed};
  orders via TikTok Shop: {tiktok_orders}; first order: {first_order or "never"};
  days since last order: {days_since_last_order or "never ordered"}; on the email list for {days_on_list} days.
- Emails from the brand in the last 12 months: received {emails_received_12mo}, actually read {emails_opened_12mo},
  clicked {emails_clicked_12mo}. Product-page visits / checkout starts: {site_browsing_events}.
- Background (may be blank): age {age}, gender {gender}, state {state}, income {income_band},
  {home}, children: {kids}, interests: {interests}.

HOW PEOPLE LIKE YOU ACTUALLY BEHAVE (real numbers for your customer type; stay consistent with them):
- People like you read about {human_open_rate:.0%} of the brand's emails and click about {click_rate:.1%}.
- {pct_ordered_last_90d:.0%} of people like you placed an order in the last 90 days.
- Most people ignore most brand news. Not noticing or not caring is a normal, frequent answer.

HOW TO ANSWER:
- React as this specific person would in real life, not as a helpful assistant. Don't be polite to the brand.
- Your purchase history matters far more than your demographics. Don't build your answer on age, gender or income.
- If you would plausibly never see this (you don't read their emails, you haven't visited in a year), say so.
Return ONLY JSON:
{"noticed": true|false,
 "sentiment": -2|-1|0|1|2,
 "action": "<exactly one of the options>",
 "likelihood": "much_less|less|same|more|much_more",   // your chance of buying in the next 60 days because of this
 "reason": "<1–2 sentences, first person>",
 "quote": "<one sentence you'd actually say to a friend or in a review>"}
```
User:
```
Here is what happens: {stimulus}
Your options: {options as a numbered list}
```
Rendering rules:
- Print missing fields as "unknown"; never invent values.
- For A08–A10 (never bought), the "% ordered in last 90 days" line becomes "People like you have never bought from the brand."
- For A10, the email line becomes "You haven't received or read any brand emails in the last 12 months."

### 6c. Aggregation: pure Python, no LLM
For each response, with `w_people` = agent `weight` from the roster:
- **People-weighted** results:
  - option shares: Σ w over agents choosing each option ÷ Σ w over successful agents;
  - mean sentiment;
  - % noticed;
  - likelihood distribution.
- **Revenue-weighted** results:
  - `w_rev = archetype.revenue_share / number of agents in that archetype in this run` (0 for A08–A10);
  - same metrics.
  - This is the key insight view: e.g. subscribers are a small share of people but a large share of revenue.
- **Per archetype:** n agents, mean sentiment, top action, % noticed, 2 best quotes (one most positive, one most negative).
- **Uncertainty:**
  - 300× bootstrap over agents gives a 90% interval for people-weighted mean sentiment and for the top option's share;
  - flag archetypes with fewer than 3 agents as "low confidence (n=1/2)".
- Store everything as one JSON in `swarm_results.aggregate`.

### 6d. Summary call (ORCH model, temperature 0.3)
System:
```
You are the head of customer insight at Northwind Naturals. You get the result of a simulated customer panel:
100 AI agents built from real customer records, in the same proportions as the real customer base.
Write for a busy marketer, at most 150 words, markdown:
1. **Verdict**: one line.
2. **Who likes it / who doesn't**: by customer type, with each type's share of people and of revenue.
3. **Biggest risk** and **one tweak** that would reduce it.
4. One line: "Simulated reactions, not a forecast."
Use ONLY numbers that appear in the JSON you are given. Do not invent numbers.
```
User: question, stimulus, the aggregate JSON (rounded), and 10–12 quotes from different archetypes.

**Optional "no invented numbers" check (+wow if time):** regex every number in the summary. Any number not present in the aggregate JSON (±0.5 after rounding) gets a ⚠ next to it in the UI.

---

## 7. The website (Streamlit, `app.py`)

**Header:** "Northwind Customer Swarm: ask 100 simulated customers before you ship it."

**Sidebar:**
- Mode toggle: **Everyone (10,316 people)** / **Buyers only (6,014)**. This selects the roster.
- Archetype legend: colour, name, % of people, number of agents.
- Model names in use.

**Tab 1: Ask**
1. Text box plus 5 example-question buttons (section 9).
2. On submit:
   - Show the framing ("What customers will see:" + options).
   - **Swarm grid**: 100 dots (10×10, plotly scatter) coloured by archetype. As each agent finishes, its dot turns green / grey / red for sentiment >0 / 0 / <0 and ✕ if not noticed.
   - Update the grid from the `as_completed` loop through an `st.empty()` placeholder.
   - Show a progress bar "37/100 agents answered".
3. **Results:**
   - The summary markdown.
   - Two side-by-side stacked bars: option shares **people-weighted** vs **revenue-weighted**.
   - A per-archetype table (sentiment, top action, % noticed, low-confidence flag).
   - A quote wall: 2 quotes per archetype with the archetype's colour.
4. **Agent inspector:** a selectbox of agents. Shows the profile (as a card), the full prompt, and the raw JSON answer, so judges can see the agents are grounded in real records.

**Tab 2: History.** Read `swarm_questions` joined to `swarm_results` from Lakebase, newest first. Clicking one re-renders its results without rerunning the swarm. This is the visible proof that Lakebase reads work.

**Tab 3: Our customers.**
- The archetype table from `swarm_archetypes`.
- A bar chart of share of people vs share of revenue per archetype.
- Shows that the swarm's proportions match the real base.

**Footer banner, always visible:** "Simulated reactions from AI agents built from real customer records. Use it to find objections and surprises, not as a sales forecast. Not validated for price sensitivity or email copy."

**Performance:**
- `ThreadPoolExecutor(max_workers=16)` (raise to 24 if no 429s).
- `max_tokens` 350 for personas.
- Expect 30–90 s for 100 agents.
- Add a "Quick run (30 agents)" checkbox that picks 30 agents spread across archetypes in proportion (same weights, rescaled) for rehearsals and as a rate-limit fallback.

---

## 8. Files

```
northwind-swarm/
  app.yaml            # template's, plus env block (section 4)
  requirements.txt
  app.py              # Streamlit UI (section 7)
  swarm/__init__.py
  swarm/db.py         # connect(), init_schema(), seed_if_empty(), save_question/responses/results, list_history()
  swarm/llm.py        # client, call_json(model, system, user, temperature, max_tokens) with retries + JSON repair
  swarm/prompts.py    # the three prompt templates (section 6), render_persona(agent, archetype)
  swarm/orchestrator.py  # frame(), fan_out(on_progress), aggregate(), summarize(), run(question, mode)
  seed/archetypes.json        # copy from swarm_seed/
  seed/roster_everyone.json
  seed/roster_buyers.json
```

---

## 9. Demo script (90 seconds) and example questions

1. "Every marketing team guesses how customers will react. We built a panel of 100 AI customers, each built from a real Northwind customer's record, in the exact proportions of the real base." (Tab 3: the shares.)
2. Ask a pre-run question (show it from History, which loads instantly from Lakebase), then **run one live**: dots light up.
3. Point at the **people-weighted vs revenue-weighted** bars: "Most *people* shrug, but the customers who carry the revenue push back. Lapsed subscribers alone are 34% of lifetime revenue."
4. Open one agent in the inspector: real order history, its prompt, its answer.
5. Close with the honest framing plus next steps (section 11).

Example questions (pre-run 3 of these before 5:20 so History is full):
- "We're raising Focus+ from $39 to $45 next month. How will customers react?"
- "We're bringing back TikTok Shop with 30% off the first order. Who responds?"
- "We'll send two extra promo emails a week through January."
- "We're launching an $85 'New Year Reset' bundle: Focus+ plus Restore Balm."
- "Subscriptions will require a 3-month minimum from now on."

---

## 10. Build order with time boxes (about 50 minutes; stop and fall back if a box overruns)

| time | task | fallback |
|---|---|---|
| 0–10 min | Steps 1–6 of section 4: hello-world app that runs `SELECT 1` on Lakebase and one LLM call, deployed | Ask a Databricks engineer on the floor right away |
| 10–25 | `db.py` (schema + seed), `llm.py`, `prompts.py`, `orchestrator.py`; test with 10 agents, print to the page | Fewer agents; one model for everything |
| 25–40 | Streamlit UI: Ask tab with live grid, results, History tab | Skip the grid animation; static grid after the run |
| 40–45 | Pre-run 3 demo questions, check History loads | — |
| 45–50 | Freeze code, rehearse, keep the app warm (open it at 5:25) | Screen recording of a good run as backup |

---

## 11. Honesty notes and next steps (for the pitch, and so the judges don't catch us out)

**What the data says, so don't overclaim:**
- In this dataset, a person's email opens and clicks behave like coin flips at each campaign's average rate, and demographics don't predict buying (AUC ≈ 0.5). The only strong signal is **order history**, which is why personas are anchored on order behaviour and real per-archetype base rates.
- Price and email-copy reactions **cannot be validated** with this data: the price never changed and the email text was randomized. Say so if asked.
- Minerva's Hidde builds "Personas tied to real customers and revenue, not made-up profiles". Lean into "each agent is a real customer record plus real base rates".

**Next steps (closing slide):**
1. **Backtest:** freeze the data on Nov 1 2026 and ask the swarm about Black Friday. Compare with what really happened: 203 of about 5,900 buyers ordered between Nov 1 and Dec 8 (38% of recently active subscribers, about 21% of recent one-time web buyers, under 3% of everyone inactive 60+ days).
2. **Prediction ledger:** every question is already saved in Lakebase; score it when real results arrive to build a track record.
3. **Real tests:** add random holdout groups to campaigns, so the swarm can be calibrated on how people actually react to offers.
4. **Minerva's 270M-person data:** spawn agents for *prospects* who look like the best customers ("how would 10,000 more people like our subscribers react?").
5. **Other industries (same engine):** sports season-ticket renewals, events, travel, estate planning. Ticketing and travel have real price variation, so price reactions *can* be validated there.
