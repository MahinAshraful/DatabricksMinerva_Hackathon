# Next steps: making the swarm representative and diverse (research notes for the pitch)

Two research passes, Dec 9 2026. Links were checked by the research agents; items marked "unverified" are abstract- or snippet-level only.

## The two problems judges will ask about
1. **Fidelity:** do agents represent real customers?
2. **Diversity:** agents of one archetype answer almost identically. In our runs, every lapsed subscriber says "cancel, -2", and when the stimulus is an email almost everyone says "ignore it". **Raising the temperature does not fix this.**

## What the research says (short)
- **Raising the temperature doesn't add real variety.** Instruct models have much lower answer entropy than real groups (Santurkar et al. 2023, https://arxiv.org/abs/2303.17548). Persona prompts make agents polarized, more extreme as the persona gets more faithful, and "sampling more personas cannot mitigate the collapse" (Xiao et al. 2026, https://arxiv.org/abs/2604.24698).
- **Ask for a probability over the options instead of one picked answer.** Meister et al., NAACL 2025 (https://arxiv.org/abs/2411.05403), measured with total-variation distance, lower is better. For Llama 3 70B, a verbalized distribution scores 0.244 and sampled answers 0.328, about 25% lower error; a human baseline scores about 0.25. Persona steering gives stereotyped extremes, and few-shot examples beat persona descriptions. Verbalized Sampling (https://arxiv.org/abs/2510.01171) gives 1.6–2.1× more diversity.
- **Ground each agent in its own behaviour, not demographics.** Generative Agents of 1,000 People (Park et al. 2024, https://arxiv.org/abs/2411.10109), General Social Survey accuracy: demographic-only 60.4%, interview-grounded 69.4%, interview plus survey 72.8%, human test-retest ceiling 79.5%. There was **no gain on incentivized economic choices**. In our data demographics have AUC ≈ 0.5, and only order history predicts buying, which is why our agents are anchored on order history.
- **Map free text to scores (Semantic Similarity Rating).** PyMC Labs/Colgate, 57 surveys, 9,300 people (https://arxiv.org/abs/2510.08338). Distribution similarity (KS) with humans is 0.80–0.88 with free text scored by embeddings, vs 0.26–0.39 when the model gives a 1–5 number directly.
- **Calibrate on a few real outcomes.** Calibrating on 1–10 gold examples improves distributional alignment by 16% on average (https://arxiv.org/abs/2507.00439). Rectification with a small real holdout keeps bias under 5% (ACL 2026, unverified).
- **Price questions need "unblinding".** Changing the price in the prompt silently changes who the agent thinks it is (Gui & Toubia, https://arxiv.org/abs/2312.15524). Tell the agent it is a randomized price test with everything else held constant. Some LLM willingness-to-pay estimates are close to human ones, and others have the wrong sign (Brand, Israeli & Ngwe, HBS 23-062).
- **Be honest about the limits.** A mega-study of digital twins (19 studies, https://arxiv.org/abs/2509.19088) found individual-level correlation with real behaviour of only about r ≈ 0.2. The swarm is a tool for exploring and finding objections, not a forecaster, until it is calibrated.
- Flattening and caricature: Wang et al. https://arxiv.org/abs/2402.01908, CoMPosT https://aclanthology.org/2023.emnlp-main.669.

## Recommended next step (ship first)
**Agents report "how likely" instead of "pick one".** Each agent returns probabilities over the options and over sentiment, with at least 5% on any action it could realistically imagine taking. The population estimate is the mean of these mixtures. The dot shown in the grid is one draw from that agent's distribution, done in code. This costs no extra calls and has the strongest evidence behind it.

Prompt sketch:
```
People like you don't all react the same way, and you yourself are not certain.
Estimate how likely YOU are to take each action. Probabilities must sum to 1; give at least 5%
to any action you can realistically imagine yourself taking. Also give a probability for each sentiment -2..+2.
Return JSON: {"options":{"1":p,...},"sentiment":{"-2":p,...,"2":p},"why":"<1 sentence>"}
```

## How we'd prove it (backtest)
1. Freeze the data on Nov 1 2026 and give the real Black Friday campaign as the stimulus.
2. Compare five arms against real orders (203 of about 5,900 buyers ordered Nov 1 – Dec 8):
   - (a) archetype base rates
   - (b) an order-history model alone
   - (c) the raw swarm
   - (d) the calibrated swarm
   - (e) a blend of (b) and (d)
3. Score them with:
   - Brier score and AUC per person;
   - error on total conversion and revenue;
   - rank correlation of conversion across archetypes.
4. **Kill rule:** if the swarm doesn't beat the order-history model, the LLM becomes the "why" layer (objections and quotes), not the forecaster.

## Slide bullets ("Next steps")
- **From "pick one" to "how likely".** Agents report their own probabilities. Published benchmarks show about 25% lower error against real answer distributions than with sampled answers.
- **Calibrated on real Northwind outcomes.** A handful of past campaigns calibrates the swarm to observed response rates (about +16% alignment in the literature). We backtest blind on Black Friday.
- **Measured, not assumed.** Every saved question in Lakebase is a prediction we score when real results arrive, so we report the swarm's distance from reality as a number.
- **Honest limits.** Price and copy reactions are directional until a live A/B test. Behaviour-grounded, not demographic, personas: research shows demographic personas flatten people.
