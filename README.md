# Northwind Customer Swarm

**Ask 100 simulated customers before you ship it.** Built at the Databricks × Minerva NYC hackathon (Dec 9 2026) on Databricks Apps + Lakebase.

A marketer types a plan ("We're raising Focus+ from $39 to $45"). An orchestrator LLM turns it into what a customer would actually see, then **100 AI agents**, each seeded from one real customer record and sampled in the real proportions of the customer base, react in parallel. Results are weighted **by people** and **by revenue**, summarized, and stored in **Lakebase**.

## How it works
1. **Frame**: orchestrator model turns the question into a customer-facing stimulus + 4–6 options.
2. **Swarm**: 100 parallel persona calls (one real customer record + real base rates for its type each) return JSON: noticed, sentiment −2..+2, action, likelihood, reason, quote.
3. **Aggregate**: pure Python, people-weighted and revenue-weighted, per customer type, 90% bootstrap intervals.
4. **Summarize**: orchestrator writes a ≤150-word verdict; any number not in the aggregate gets a ⚠.

## Databricks
| piece | role |
|---|---|
| **Databricks Apps** | hosts the Streamlit site, built-in login, runs as its own service principal |
| **Lakebase (Postgres)** | reads agents/archetypes/history, writes every question, all 100 answers and results |
| **Foundation Model APIs** | orchestrator: Llama 4 Maverick; swarm split across Qwen3-Next 80B, Llama 3.3 70B, Llama 4 Maverick (spreads per-endpoint rate limits) |

## Repo layout
```
northwind-swarm/        the app (deploy this folder)
  app.py                Streamlit UI: Ask, History, Our customers
  app.yaml              start command + env (model endpoints)
  swarm/db.py           Lakebase connection, schema, seeding, reads/writes
  swarm/llm.py          OpenAI-compatible client, retries, JSON repair, model pool
  swarm/prompts.py      framing / persona / summary prompts
  swarm/orchestrator.py frame → fan_out → aggregate → summarize
  seed/                 10 archetypes + two 100-agent rosters
swarm_seed/             archetypes.sql (how customers are grouped) + generated seed files
docs/                   build plan, next steps (plain + research with sources)
```

## Deploy
1. Create a Lakebase database and an app (Streamlit template) named `northwind-swarm`.
2. Add app resources: the Lakebase database, serving endpoint `serving-endpoint` (swarm model), `orch-endpoint` (orchestrator) and any extra models listed in `SWARM_POOL` in `app.yaml`.
3. Deploy:
   ```
   databricks sync ./northwind-swarm /Workspace/Users/<you>/northwind-swarm
   databricks apps deploy northwind-swarm --source-code-path /Workspace/Users/<you>/northwind-swarm
   ```
The app creates its own tables and seeds 200 agents on first start.

## Data
Uses Minerva's synthetic *Northwind Naturals* dataset (fictional brand, synthetic people). The raw dataset is not included in this repo.

## Honest limits
Simulated reactions, not a forecast. Price and email-copy reactions can't be validated with this data. See [docs/NEXT_STEPS.md](docs/NEXT_STEPS.md) for how we'd calibrate and backtest.
