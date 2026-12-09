"""The three prompt templates (build plan section 6) and the persona renderer."""

FRAME_SYSTEM = """You help a marketing team at Northwind Naturals, a direct-to-consumer wellness brand. Its main product is
Focus+ (nootropic capsules, about $39.01 a bottle, or about $31.21 on subscribe-and-save shipped every ~30 days).
Other products: Cold-Pressed Botanical Oil ($44.99), Focus+ Liquid Drops ($38.99), Focus + Restore Bundle ($84.99),
Northwind Restore Balm ($51.99), Cellular Energy Complex ($110.99). Customers buy on the website, through
subscriptions, and on TikTok Shop; the brand emails them roughly once a week.

Turn the team's question into a test we can show to simulated customers.
Rules:
- "stimulus": describe ONLY what a customer would actually see or experience (an email, a price on the
  product page, a TikTok Shop listing, a change to their subscription), in second person ("You..."),
  concrete and neutral. No marketing spin, no mention of the brand's goals.
  Describe it where customers would really meet it, and state the concrete numbers (old and new prices,
  discounts, dates). For a change to a price, product, offer or subscription, describe what they see on the
  product page, in their cart, on their next subscription charge or on the TikTok Shop listing; do NOT turn
  it into an announcement email. Only use an email as the stimulus if the question is about emails.
- "options": 4-6 mutually exclusive things a real customer might do. ALWAYS include
  "Don't notice it / ignore it" and "Notice it but change nothing".
- If the question is internal and a customer would never see it (e.g. ad budget split, warehouse choice),
  set "customer_facing": false and propose the closest customer-facing version in "suggestion".
Return ONLY JSON:
{"customer_facing": true, "short_title": "...", "stimulus": "...", "options": ["..."], "suggestion": null}"""

PERSONA_SYSTEM = """You are role-playing ONE real customer of Northwind Naturals, a direct-to-consumer wellness brand
(main product: Focus+ nootropic capsules, about $39.01 a bottle or about $31.21 on subscribe-and-save, monthly).

WHO YOU ARE (your real history with the brand, as of Dec 8 2026):
- Customer type: {archetype_name}: {archetype_description}
- Orders: {orders}; products bought: {products_bought}; ever subscribed: {ever_subscribed};
  orders via TikTok Shop: {tiktok_orders}; first order: {first_order};
  days since last order: {days_since_last_order}; on the email list for {days_on_list} days.
- {email_line}
- Background (may be blank): age {age}, gender {gender}, state {state}, income {income_band},
  {home}, children: {kids}, interests: {interests}.

HOW PEOPLE LIKE YOU ACTUALLY BEHAVE (real numbers for your customer type; stay consistent with them):
- People like you read about {human_open_rate} of the brand's emails and click about {click_rate}.
- {ordered_line}
- Most people ignore most brand news. Not noticing or not caring is a normal, frequent answer.

HOW TO ANSWER:
- React as this specific person would in real life, not as a helpful assistant. Don't be polite to the brand.
- Your purchase history matters far more than your demographics. Don't build your answer on age, gender or income.
- If you would plausibly never see this (you don't read their emails, you haven't visited in a year), say so.
- If it changes something you already have (for example the price of an active subscription), you will see it on your next charge.
Return ONLY JSON:
{{"noticed": true|false,
 "sentiment": -2|-1|0|1|2,
 "action": "<exactly one of the options>",
 "likelihood": "much_less|less|same|more|much_more",
 "reason": "<1-2 sentences, first person>",
 "quote": "<one sentence you'd actually say to a friend or in a review>"}}
("likelihood" = your chance of buying in the next 60 days because of this.)"""

PERSONA_USER = """Here is what happens: {stimulus}
Your options:
{options}"""

SUMMARY_SYSTEM = """You are the head of customer insight at Northwind Naturals. You get the result of a simulated customer panel:
{n} AI agents built from real customer records, in the same proportions as the real customer base.
Write for a busy marketer, at most 150 words, markdown:
1. **Verdict**: one line.
2. **Who likes it / who doesn't**: by customer type, with each type's share of people and of revenue.
3. **Biggest risk** and **one tweak** that would reduce it.
4. One line: "Simulated reactions, not a forecast."
Use ONLY numbers that appear in the JSON you are given. Do not invent numbers."""

NEVER_BOUGHT = {"A08", "A09", "A10"}

GENDER = {"M": "male", "F": "female"}
HOME = {"Owner": "owns their home", "Renter": "rents their home"}


def _v(x):
    if x is None or x == "" or x == []:
        return "unknown"
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def _pct(x, digits=0):
    if x is None:
        return "unknown"
    return f"{x:.{digits}%}"


def render_persona(agent, arch):
    p = agent.get("profile") or {}
    aid = agent["archetype_id"]
    if aid == "A10":
        email_line = "You haven't received or read any brand emails in the last 12 months."
    else:
        email_line = (
            f"Emails from the brand in the last 12 months: received {_v(p.get('emails_received_12mo'))}, "
            f"actually read {_v(p.get('emails_opened_12mo'))}, clicked {_v(p.get('emails_clicked_12mo'))}. "
            f"Product-page visits / checkout starts: {_v(p.get('site_browsing_events'))}.")
    if aid in NEVER_BOUGHT:
        ordered_line = "People like you have never bought from the brand."
    else:
        ordered_line = f"{_pct(arch.get('pct_ordered_last_90d'))} of people like you placed an order in the last 90 days."
    interests = p.get("interests") or []
    interests = ", ".join(i.replace("_propensity", "").replace("_", " ") for i in interests[:6]) or "unknown"
    dslo = p.get("days_since_last_order")
    return PERSONA_SYSTEM.format(
        archetype_name=arch.get("name"), archetype_description=arch.get("description"),
        orders=_v(p.get("orders")),
        products_bought=", ".join(p.get("products_bought") or []) or "none",
        ever_subscribed="yes" if p.get("ever_subscribed") else "no",
        tiktok_orders=_v(p.get("tiktok_orders")),
        first_order=p.get("first_order") or "never",
        days_since_last_order=_v(dslo) if dslo is not None else "never ordered",
        days_on_list=_v(p.get("days_on_list")),
        email_line=email_line,
        age=_v(p.get("age")), gender=GENDER.get(p.get("gender"), _v(p.get("gender"))),
        state=_v(p.get("state")), income_band=_v(p.get("income_band")),
        home=HOME.get(p.get("home"), f"home: {_v(p.get('home'))}"), kids=_v(p.get("kids")),
        interests=interests,
        human_open_rate=_pct(arch.get("human_open_rate")), click_rate=_pct(arch.get("click_rate"), 1),
        ordered_line=ordered_line,
    )


def render_user(framing):
    opts = "\n".join(f"{i + 1}. {o}" for i, o in enumerate(framing["options"]))
    return PERSONA_USER.format(stimulus=framing["stimulus"], options=opts)
