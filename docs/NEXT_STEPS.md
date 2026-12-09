# Next steps: realistic and varied agents (plain version)

## Summary
Judges will ask: are our agents like real customers, and why do they all answer the same? Research says more randomness doesn't help; asking each agent for the chance of each action does. We'd prove it by replaying Black Friday against real orders.

## Problem 1: are the agents realistic?
**What research found**
- Demographic personas (age, income) flatten people into stereotypes. Agents built from a person's own answers got 73% of survey answers right, vs 60% from demographics (people repeating their own survey reach 80%).
- That gain vanished for money decisions, and a big "digital twin" study found only a weak match per person.

**What we do already**
- Each agent is built from a real customer's order history. In our data, demographics predict buying no better than a coin flip; only order history does.
- Results are weighted by people and by revenue, and saved in Lakebase.

## Problem 2: why agents all answer the same, and the fix
Every lapsed subscriber says "cancel"; for an email, almost everyone says "ignore it". Raising temperature (the randomness dial) doesn't help: AI answers are far less varied than real people, and detailed personas make agents more extreme.

**The fix:** ask each agent for chances, not one pick (e.g. "40% ignore, 35% open, 25% buy"). This lands about 25% closer to how real people answered.

## What we'd build next
1. **"How likely", not "pick one".** Each agent gives chances per option (at least 5% on anything realistic). We average them; each on-screen dot is one random draw. No extra AI calls.
2. **Calibrate (tune the numbers) on past Northwind campaigns.** Just 1–10 real examples improve the match about 16%.
3. **Fair price tests.** Tell the agent it's a random price test, all else equal; otherwise a new price quietly changes who it thinks it is.
4. **Score every question.** Every question saved in Lakebase is a prediction we check against real results.

## How we'd prove it works
- Freeze data on Nov 1 2026; run the real Black Friday campaign through the swarm.
- Compare to real orders (203 of about 5,900 buyers, by Dec 8): simple averages vs an order-history model vs raw swarm vs calibrated swarm vs a mix.
- **Kill rule:** if the swarm can't beat the order-history model, it explains *why* (objections, quotes), not *how many*.

## 30-second answer for judges
"Each agent is built from a real customer's order history, because demographics predict nothing in our data. AI agents tend to say the same thing, and more randomness doesn't fix it. So we ask each agent for chances, not one answer, which research shows is about 25% closer to real people. We tune on past campaigns and test blind on Black Friday. Honestly, we can't check price reactions with this data; today it finds objections, it doesn't forecast."

## Sources
- Santurkar et al. 2023, https://arxiv.org/abs/2303.17548 — AI answers are far less varied than real groups.
- Xiao et al. 2026, https://arxiv.org/abs/2604.24698 — personas make agents extreme; more personas don't fix it.
- Meister et al. 2025, https://arxiv.org/abs/2411.05403 — asking for chances gets about 25% closer to real answers.
- Verbalized Sampling, https://arxiv.org/abs/2510.01171 — 1.6–2.1x more variety.
- Park et al. 2024, https://arxiv.org/abs/2411.10109 — a person's own interview beats demographics; no gain on money choices.
- PyMC Labs/Colgate, https://arxiv.org/abs/2510.08338 — scoring free-text answers matches real surveys far better than asking for a 1–5 number.
- Calibration study, https://arxiv.org/abs/2507.00439 — 1–10 real examples improve the match by about 16%.
- Gui & Toubia, https://arxiv.org/abs/2312.15524 — changing the price silently changes who the agent thinks it is.
- Brand, Israeli & Ngwe, HBS 23-062 — some AI price estimates match humans; some point the wrong way.
- Digital twins mega-study, https://arxiv.org/abs/2509.19088 — only a weak match with each person's real behaviour.
- Wang et al., https://arxiv.org/abs/2402.01908 — AI personas flatten people.
- CoMPosT, https://aclanthology.org/2023.emnlp-main.669 — AI personas drift into caricature.
