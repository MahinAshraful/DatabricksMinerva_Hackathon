import json
import math
import traceback

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from swarm import db, llm, orchestrator as orch, prompts

st.set_page_config(page_title="Northwind Customer Swarm", page_icon="🐝", layout="wide")

COLORS = {
    "A01": "#1f77b4", "A02": "#aec7e8", "A03": "#ff7f0e", "A04": "#ffbb78", "A05": "#2ca02c",
    "A06": "#98df8a", "A07": "#9467bd", "A08": "#c5b0d5", "A09": "#8c564b", "A10": "#c49c94",
}
SENT_COLOR = {1: "#2e9e44", 0: "#9a9a9a", -1: "#d62728"}
EXAMPLES = [
    "We're raising Focus+ from $39 to $45 next month. How will customers react?",
    "We're bringing back TikTok Shop with 30% off the first order. Who responds?",
    "We'll send two extra promo emails a week through January.",
    "We're launching an $85 'New Year Reset' bundle: Focus+ plus Restore Balm.",
    "Subscriptions will require a 3-month minimum from now on.",
]
MODE_LABEL = {"everyone": "Everyone (10,316 people)", "buyers": "Buyers only (6,014)"}
DISCLAIMER = ("Simulated reactions from AI agents built from real customer records. Use it to find objections "
              "and surprises, not as a sales forecast. Not validated for price sensitivity or email copy.")


# ------------------------------------------------------------------ setup
@st.cache_resource(show_spinner="Connecting to Lakebase and seeding the panel…")
def bootstrap():
    db.init_schema()
    n = db.seed_if_empty()
    return n


@st.cache_data(ttl=600, show_spinner=False)
def archetypes():
    return db.load_archetypes()


@st.cache_data(ttl=600, show_spinner=False)
def agents(mode):
    return db.load_agents(mode)


try:
    n_agents_db = bootstrap()
    ARCH = archetypes()
except Exception as e:  # noqa: BLE001
    st.error(f"Could not reach Lakebase: {type(e).__name__}: {e}")
    st.code(traceback.format_exc())
    st.stop()

st.markdown(
    """<style>
    .banner {position: fixed; bottom: 0; left: 0; right: 0; z-index: 999; background: #fff7e0;
             border-top: 1px solid #e6c65c; padding: 6px 16px; font-size: 0.82rem; color: #5a4a00;}
    .block-container {padding-bottom: 4rem;}
    .quote {border-left: 6px solid var(--c); padding: 6px 10px; margin: 6px 0; background: #fafafa;
            border-radius: 4px; font-size: 0.92rem;}
    .quote small {color: #666;}
    </style>""", unsafe_allow_html=True)
st.markdown(f'<div class="banner">⚠️ {DISCLAIMER}</div>', unsafe_allow_html=True)

st.title("🐝 Northwind Customer Swarm")
st.caption("Ask 100 simulated customers before you ship it. Each agent is seeded from a real customer record, "
           "in the same proportions as the real customer base. Everything is stored in Lakebase.")

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    mode = st.radio("Panel", ["everyone", "buyers"], format_func=MODE_LABEL.get)
    quick = st.checkbox("Quick run (30 agents)", value=False,
                        help="30 agents spread across archetypes in proportion; for rehearsals or rate limits")
    st.markdown("**Customer types in this panel**")
    roster = agents(mode)
    cnt = pd.Series([a["archetype_id"] for a in roster]).value_counts()
    share_key = "share_everyone" if mode == "everyone" else "share_buyers"
    for aid, a in ARCH.items():
        if cnt.get(aid, 0) == 0:
            continue
        st.markdown(
            f"<span style='color:{COLORS[aid]};font-size:1.2em'>●</span> **{aid}** {a['name']} · "
            f"{100 * float(a[share_key] or 0):.1f}% of people · {cnt.get(aid, 0)} agents",
            unsafe_allow_html=True)
    st.divider()
    st.caption(f"Swarm models: " + ", ".join(f"`{m}`" for m in llm.swarm_pool()) + f"  \nOrchestrator: `{llm.orch_model()}`  \n"
               f"Agents in Lakebase: {n_agents_db}")


# ------------------------------------------------------------------ rendering helpers
def esc(t):
    """Stop Streamlit from rendering $39 ... $45 as LaTeX math."""
    return (t or "").replace("$", "\\$")


def grid_fig(agent_list, status):
    """10x10 dot grid; colour = archetype until answered, then sentiment."""
    xs, ys, colors, symbols, lines, texts = [], [], [], [], [], []
    ncol = 10
    for i, a in enumerate(agent_list):
        xs.append(i % ncol)
        ys.append(-(i // ncol))
        r = status.get(a["agent_id"])
        arch_c = COLORS[a["archetype_id"]]
        name = ARCH[a["archetype_id"]]["name"]
        if r is None:
            colors.append(arch_c); symbols.append("circle"); lines.append("#ffffff")
            texts.append(f"{a['agent_id']} · {name}<br>thinking…")
        elif r.get("error"):
            colors.append("#000000"); symbols.append("x-thin-open"); lines.append("#000000")
            texts.append(f"{a['agent_id']} · {name}<br>error")
        else:
            s = r["sentiment"]
            c = SENT_COLOR[1 if s > 0 else -1 if s < 0 else 0]
            colors.append(c)
            symbols.append("circle" if r["noticed"] else "x")
            lines.append(arch_c)
            texts.append(f"{a['agent_id']} · {name}<br>sentiment {s:+d} · {r['action']}<br>"
                         f"“{(r.get('quote') or '')[:90]}”")
    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="markers", hovertext=texts, hoverinfo="text",
        marker=dict(size=26, color=colors, symbol=symbols, line=dict(width=3, color=lines))))
    fig.update_layout(height=330, margin=dict(l=5, r=5, t=5, b=5), showlegend=False,
                      xaxis=dict(visible=False), yaxis=dict(visible=False, scaleanchor="x"),
                      plot_bgcolor="white")
    return fig


def option_bars(agg):
    opts = agg["options"]
    palette = ["#bdbdbd", "#7f7f7f", "#2e9e44", "#1f77b4", "#ff7f0e", "#d62728", "#9467bd"]
    fig = go.Figure()
    for i, o in enumerate(opts):
        vals = []
        for key in ("people_weighted", "revenue_weighted"):
            m = agg.get(key)
            vals.append(m["option_shares_pct"].get(o, 0) if m else 0)
        fig.add_bar(y=["By people", "By revenue"], x=vals, name=o, orientation="h",
                    marker_color=palette[i % len(palette)], text=[f"{v:.0f}%" if v >= 4 else "" for v in vals],
                    textposition="inside")
    fig.update_layout(barmode="stack", height=260, margin=dict(l=5, r=5, t=30, b=5),
                      xaxis=dict(range=[0, 100], ticksuffix="%"),
                      legend=dict(orientation="h", y=-0.25), title="What customers would do")
    return fig


def render_results(question, framing, agg, summary_md, responses=None, agent_list=None):
    st.subheader(esc(framing.get("short_title") or question))
    checked, flagged = orch.check_numbers(summary_md or "", agg, question + " " + framing.get("stimulus", ""))
    st.markdown(esc(checked))
    if flagged:
        st.caption(f"⚠ = number not found in the aggregate data ({', '.join(flagged)}).")
    else:
        st.caption("✓ Every number in this summary was checked against the aggregate data.")

    pw, rw = agg.get("people_weighted") or {}, agg.get("revenue_weighted") or {}
    c1, c2, c3, c4 = st.columns(4)
    unc = agg.get("uncertainty") or {}
    ci = unc.get("mean_sentiment_90")
    c1.metric("Mean sentiment (people)", f"{pw.get('mean_sentiment', 0):+.2f}",
              help="-2 … +2", delta=f"90% CI {ci[0]:+.2f} … {ci[1]:+.2f}" if ci else None, delta_color="off")
    c2.metric("Mean sentiment (revenue)", f"{rw.get('mean_sentiment', 0):+.2f}" if rw else "n/a")
    c3.metric("Noticed it (people)", f"{pw.get('noticed_pct', 0):.0f}%")
    c4.metric("Agents answered", f"{agg['n_ok']}/{agg['n_agents']}")
    st.plotly_chart(option_bars(agg), use_container_width=True)
    if unc.get("top_option"):
        lo, hi = unc["top_option_share_pct_90"]
        st.caption(f"Top choice by people: “{esc(unc['top_option'])}”, 90% interval {lo:.0f}%–{hi:.0f}% "
                   f"(bootstrap over agents).")

    per = agg.get("per_archetype", [])
    if per:
        df = pd.DataFrame([{
            "type": f"{e['archetype_id']} {e['name']}",
            "% people": e["share_of_people_pct"], "% revenue": e["share_of_revenue_pct"],
            "agents": e["n_agents"], "sentiment": e.get("mean_sentiment"),
            "% noticed": e.get("noticed_pct"), "top action": e.get("top_action"),
            "confidence": f"low (n={e['n_agents']})" if e["low_confidence"] else "ok",
        } for e in per])
        st.markdown("**By customer type**")
        st.dataframe(df, hide_index=True, use_container_width=True,
                     column_config={"sentiment": st.column_config.NumberColumn(format="%+.2f")})

        st.markdown("**Quote wall**")
        cols = st.columns(2)
        i = 0
        for e in per:
            for q in e.get("quotes", []):
                if not q.get("quote"):
                    continue
                with cols[i % 2]:
                    st.markdown(
                        f"<div class='quote' style='--c:{COLORS[e['archetype_id']]}'>“{esc(q['quote'])}”<br>"
                        f"<small>{q['agent_id']} · {e['name']} · sentiment {q['sentiment']:+d}</small></div>",
                        unsafe_allow_html=True)
                i += 1

    if responses and agent_list:
        inspector(responses, agent_list, framing)


def inspector(responses, agent_list, framing):
    with st.expander("🔎 Agent inspector: see the real record, the prompt and the raw answer", expanded=False):
        by = {r["agent_id"]: r for r in responses}
        ids = [a["agent_id"] for a in agent_list if a["agent_id"] in by]
        aid = st.selectbox("Agent", ids, format_func=lambda i: next(
            f"{i} · {ARCH[a['archetype_id']]['name']}" for a in agent_list if a["agent_id"] == i),
            key=f"insp_{id(responses)}")
        a = next(x for x in agent_list if x["agent_id"] == aid)
        r = by[aid]
        c1, c2 = st.columns([1, 1])
        with c1:
            st.markdown(f"**{aid}** · seeded from real lead `{a['seed_lead_id']}` · "
                        f"{ARCH[a['archetype_id']]['name']}")
            st.json(a["profile"], expanded=True)
        with c2:
            st.markdown("**Answer**")
            model_used = r.get("model") or ((r.get("raw") or {}).get("model") if isinstance(r.get("raw"), dict) else None)
            st.json({"model": model_used, **{k: r.get(k) for k in ("noticed", "sentiment", "action", "likelihood",
                                                                   "reason", "quote", "latency_ms", "error")}})
            raw = r.get("raw")
            if raw:
                with st.popover("Raw model output"):
                    st.code(raw.get("text") if isinstance(raw, dict) else json.dumps(raw), language="json")
        st.markdown("**Full prompt (system)**")
        st.code(prompts.render_persona(a, ARCH[a["archetype_id"]]), language="text")
        st.markdown("**User message**")
        st.code(prompts.render_user(framing), language="text")


# ------------------------------------------------------------------ tabs
tab_ask, tab_hist, tab_cust = st.tabs(["Ask the swarm", "History (from Lakebase)", "Our customers"])

with tab_ask:
    if "q" not in st.session_state:
        st.session_state.q = EXAMPLES[0]
    bcols = st.columns(len(EXAMPLES))
    for i, ex in enumerate(EXAMPLES):
        if bcols[i].button(ex[:38] + "…", key=f"ex{i}", help=ex, use_container_width=True):
            st.session_state.q = ex
    question = st.text_area("Your question", key="q", height=80)
    go_btn = st.button("🐝 Ask the swarm", type="primary")

    if go_btn and question.strip():
        asked_by = None
        try:
            asked_by = st.context.headers.get("X-Forwarded-Email")
        except Exception:  # noqa: BLE001
            pass
        qid = db.new_id()
        with st.status("Orchestrator is framing the question…", expanded=False) as s:
            framing = orch.frame(question)
            s.update(label="Framed", state="complete")
        if not framing.get("customer_facing", True):
            st.warning(f"Customers would never see this directly. Closer customer-facing test: "
                       f"{esc(str(framing.get('suggestion')))}")
        st.markdown(f"**What customers will see:** {esc(framing['stimulus'])}")
        st.markdown("**Their options:** " + " · ".join(f"`{o}`" for o in framing["options"]))
        db.save_question(qid, asked_by, mode, question, framing, llm.swarm_model(), llm.orch_model(), "running")

        panel = orch.select_agents(roster, 30 if quick else None)
        status = {}
        prog = st.progress(0.0, text=f"0/{len(panel)} agents answered")
        grid = st.empty()
        grid.plotly_chart(grid_fig(panel, status), use_container_width=True, key="grid_0")
        st.caption("Dots: archetype colour while thinking → green / grey / red for positive / neutral / negative; "
                   "✕ = didn't notice it.")

        tick = {"n": 0}

        def on_progress(r, done, total):
            status[r["agent_id"]] = r
            tick["n"] += 1
            prog.progress(min(done / total, 1.0), text=f"{done}/{total} agents answered")
            if tick["n"] % 3 == 0 or done == total:
                grid.plotly_chart(grid_fig(panel, status), use_container_width=True, key=f"grid_{tick['n']}")

        responses = orch.fan_out(panel, ARCH, framing, on_progress)
        grid.plotly_chart(grid_fig(panel, status), use_container_width=True, key="grid_final")
        db.save_responses(qid, responses)
        agg = orch.aggregate(responses, panel, ARCH, framing, mode)
        with st.spinner("Orchestrator is writing the verdict…"):
            try:
                summary = orch.summarize(question, framing, agg, responses, panel)
            except Exception as e:  # noqa: BLE001
                summary = f"_Summary failed: {e}_"
        db.save_results(qid, agg, summary)
        db.set_status(qid, "done")
        st.session_state.last = dict(question=question, framing=framing, agg=agg, summary=summary,
                                     responses=responses, panel=panel)
        st.success(f"Saved to Lakebase as question {qid[:8]}… ({agg['n_ok']} answers, {agg['n_errors']} errors)")

    last = st.session_state.get("last")
    if last:
        st.divider()
        render_results(last["question"], last["framing"], last["agg"], last["summary"],
                       last["responses"], last["panel"])

with tab_hist:
    try:
        hist = db.list_history()
    except Exception as e:  # noqa: BLE001
        hist = []
        st.error(f"History read failed: {e}")
    if not hist:
        st.info("No questions yet. Ask one in the first tab.")
    else:
        st.caption(f"{len(hist)} questions stored in Lakebase (`swarm_questions` ⨝ `swarm_results`), newest first.")
        labels = {h["question_id"]: f"{h['asked_at']:%b %d %H:%M} · {h['mode']} · {esc(h['question'][:80])} "
                                    f"({h['n_responses']} answers, {h['status']})" for h in hist}
        pick = st.radio("Pick a question", list(labels), format_func=labels.get, label_visibility="collapsed")
        h = next(x for x in hist if x["question_id"] == pick)
        st.caption(f"Asked by {h['asked_by'] or 'unknown'} · swarm model `{h['swarm_model']}`")
        if h["aggregate"]:
            resp = [dict(r) for r in db.load_responses(pick)]
            hist_agents = {a["agent_id"]: a for a in agents(h["mode"])}
            panel = orch.select_agents([hist_agents[r["agent_id"]] for r in resp if r["agent_id"] in hist_agents])
            render_results(h["question"], h["framing"] or {}, h["aggregate"], h["summary_md"], resp, panel)
        else:
            st.warning("This run has no results (it may have been interrupted).")

with tab_cust:
    st.markdown("The swarm is sampled from these customer types, in these proportions "
                "(from `swarm_archetypes` in Lakebase).")
    df = pd.DataFrame([{
        "id": aid, "customer type": a["name"], "people": a["n_people"],
        "% of everyone": round(100 * float(a["share_everyone"] or 0), 1),
        "% of buyers": round(100 * float(a["share_buyers"] or 0), 1),
        "% of revenue": round(100 * float(a["revenue_share"] or 0), 1),
        "agents (everyone)": a["agents_everyone"], "agents (buyers)": a["agents_buyers"],
        "avg orders": round(float(a.get("avg_orders") or 0), 1),
        "email open rate": f"{100 * float(a.get('human_open_rate') or 0):.0f}%",
        "description": a["description"],
    } for aid, a in ARCH.items()])
    fig = go.Figure()
    fig.add_bar(x=df["customer type"], y=df["% of everyone"], name="% of people", marker_color="#9ecae1")
    fig.add_bar(x=df["customer type"], y=df["% of revenue"], name="% of lifetime revenue", marker_color="#08519c")
    fig.update_layout(barmode="group", height=380, yaxis=dict(ticksuffix="%"), margin=dict(t=30, b=5),
                      title="Share of people vs share of revenue", legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(df, hide_index=True, use_container_width=True)
