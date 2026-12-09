"""Orchestrator: frame -> fan_out (parallel persona calls) -> aggregate (pure Python) -> summarize."""
import json
import random
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import llm, prompts

IGNORE = "Don't notice it / ignore it"
NO_CHANGE = "Notice it but change nothing"
LIKELIHOODS = ["much_less", "less", "same", "more", "much_more"]


# ---------------------------------------------------------------- 1. frame
def frame(question):
    f, _ = llm.call_json(llm.orch_model(), prompts.FRAME_SYSTEM, question, temperature=0.2, max_tokens=700)
    opts = [str(o).strip() for o in (f.get("options") or []) if str(o).strip()]
    low = [o.lower() for o in opts]
    if not any("ignore" in o or "don't notice" in o for o in low):
        opts.insert(0, IGNORE)
    if not any("change nothing" in o or "nothing" in o and "notice" in o for o in low):
        opts.insert(1, NO_CHANGE)
    f["options"] = opts[:7]
    f.setdefault("customer_facing", True)
    f.setdefault("short_title", question[:60])
    f["stimulus"] = f.get("stimulus") or question
    return f


# ---------------------------------------------------------------- agent selection
def select_agents(agents, n=None, seed=7):
    """All agents, or n agents spread across archetypes in proportion (largest remainder), weights rescaled."""
    if not n or n >= len(agents):
        chosen = list(agents)
    else:
        by = defaultdict(list)
        for a in agents:
            by[a["archetype_id"]].append(a)
        total = len(agents)
        quota = {k: n * len(v) / total for k, v in by.items()}
        alloc = {k: int(q) for k, q in quota.items()}
        for k in sorted(quota, key=lambda k: quota[k] - alloc[k], reverse=True)[: n - sum(alloc.values())]:
            alloc[k] += 1
        rng = random.Random(seed)
        chosen = []
        for k, v in sorted(by.items()):
            chosen += rng.sample(v, min(alloc[k], len(v)))
    # weights: each archetype keeps its population share, split evenly over its chosen agents
    arch_share = defaultdict(float)
    for a in agents:
        arch_share[a["archetype_id"]] += float(a["weight"])
    counts = Counter(a["archetype_id"] for a in chosen)
    out = []
    for a in chosen:
        b = dict(a)
        b["w_people"] = arch_share[a["archetype_id"]] / counts[a["archetype_id"]]
        out.append(b)
    s = sum(a["w_people"] for a in out) or 1
    for a in out:
        a["w_people"] /= s
    return sorted(out, key=lambda a: a["agent_id"])


# ---------------------------------------------------------------- 2. fan out
def _match_option(action, options):
    if not action:
        return None
    a = str(action).strip().lower()
    m = re.match(r"^\s*(\d+)[.)]?\s*", a)
    if m and a[m.end():] == "" and 1 <= int(m.group(1)) <= len(options):
        return options[int(m.group(1)) - 1]
    a = re.sub(r"^\s*\d+[.)]\s*", "", a)
    for o in options:
        if a == o.lower():
            return o
    for o in options:
        if a in o.lower() or o.lower() in a:
            return o
    aw = set(re.findall(r"[a-z']+", a))
    best = max(options, key=lambda o: len(aw & set(re.findall(r"[a-z']+", o.lower()))))
    return best


def run_agent(agent, arch, framing, model=None):
    if model is None:
        pool = llm.swarm_pool()
        model = pool[int(agent["agent_id"][1:]) % len(pool)]
    system = prompts.render_persona(agent, arch)
    user = prompts.render_user(framing)
    t0 = time.time()
    out = {"agent_id": agent["agent_id"], "archetype_id": agent["archetype_id"], "model": model}
    try:
        parsed, raw = llm.call_json(model, system, user, temperature=0.9, max_tokens=350)
        sent = parsed.get("sentiment", 0)
        try:
            sent = max(-2, min(2, int(round(float(sent)))))
        except Exception:  # noqa: BLE001
            sent = 0
        lik = str(parsed.get("likelihood", "same")).strip().lower().replace(" ", "_")
        if lik not in LIKELIHOODS:
            lik = "same"
        noticed = parsed.get("noticed")
        if isinstance(noticed, str):
            noticed = noticed.strip().lower() in ("true", "yes", "1")
        out.update(noticed=bool(noticed), sentiment=sent,
                   action=_match_option(parsed.get("action"), framing["options"]) or framing["options"][0],
                   likelihood=lik, reason=str(parsed.get("reason", ""))[:600],
                   quote=str(parsed.get("quote", ""))[:400],
                   raw={"parsed": parsed, "text": raw, "model": model}, error=None)
    except Exception as e:  # noqa: BLE001  one bad agent never crashes the run
        out.update(noticed=None, sentiment=None, action=None, likelihood=None, reason=None, quote=None,
                   raw=None, error=f"{type(e).__name__}: {e}"[:500])
    out["latency_ms"] = int((time.time() - t0) * 1000)
    return out


def fan_out(agents, archetypes, framing, on_progress=None, workers=18, model=None):
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(run_agent, a, archetypes[a["archetype_id"]], framing, model): a for a in agents}
        for fut in as_completed(futs):
            r = fut.result()
            results[r["agent_id"]] = r
            if on_progress:
                on_progress(r, sum(1 for x in results.values() if not x.get("error")), len(agents))
        # second pass for agents that failed (usually rate limits), gentler concurrency
        failed = [a for a in agents if results[a["agent_id"]].get("error")]
        if failed:
            time.sleep(1.5)
            futs = {ex.submit(run_agent, a, archetypes[a["archetype_id"]], framing, model): a for a in failed}
            for fut in as_completed(futs):
                r = fut.result()
                if not r.get("error") or results[r["agent_id"]].get("error"):
                    results[r["agent_id"]] = r
                if on_progress:
                    on_progress(r, sum(1 for x in results.values() if not x.get("error")), len(agents))
    return [results[a["agent_id"]] for a in agents]


# ---------------------------------------------------------------- 3. aggregate
def _metrics(rows, options, wkey):
    tot = sum(r[wkey] for r in rows)
    if tot <= 0:
        return None
    shares = {o: 0.0 for o in options}
    lik = {k: 0.0 for k in LIKELIHOODS}
    sent = noticed = 0.0
    for r in rows:
        w = r[wkey] / tot
        shares[r["action"]] = shares.get(r["action"], 0) + w
        lik[r["likelihood"]] += w
        sent += w * r["sentiment"]
        noticed += w * (1 if r["noticed"] else 0)
    return {
        "option_shares_pct": {k: round(100 * v, 1) for k, v in shares.items()},
        "mean_sentiment": round(sent, 2),
        "noticed_pct": round(100 * noticed, 1),
        "likelihood_pct": {k: round(100 * v, 1) for k, v in lik.items()},
    }


def _pctile(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def aggregate(responses, agents, archetypes, framing, mode, n_boot=300, seed=11):
    options = framing["options"]
    agent_by = {a["agent_id"]: a for a in agents}
    ok = [r for r in responses if not r.get("error") and r.get("action")]
    n_in_arch = Counter(agent_by[r["agent_id"]]["archetype_id"] for r in ok)
    rows = []
    for r in ok:
        aid = agent_by[r["agent_id"]]["archetype_id"]
        arch = archetypes[aid]
        rows.append({**r, "archetype_id": aid, "w_people": agent_by[r["agent_id"]]["w_people"],
                     "w_rev": float(arch.get("revenue_share") or 0) / n_in_arch[aid]})

    people = _metrics(rows, options, "w_people")
    revenue = _metrics(rows, options, "w_rev")

    # bootstrap (people-weighted): mean sentiment and the top option's share
    ci = None
    if people and len(rows) >= 2:
        top_opt = max(people["option_shares_pct"], key=people["option_shares_pct"].get)
        rng = random.Random(seed)
        ms, ts = [], []
        for _ in range(n_boot):
            s = [rows[rng.randrange(len(rows))] for _ in rows]
            tot = sum(r["w_people"] for r in s) or 1
            ms.append(sum(r["w_people"] * r["sentiment"] for r in s) / tot)
            ts.append(100 * sum(r["w_people"] for r in s if r["action"] == top_opt) / tot)
        ci = {"top_option": top_opt,
              "mean_sentiment_90": [round(_pctile(ms, .05), 2), round(_pctile(ms, .95), 2)],
              "top_option_share_pct_90": [round(_pctile(ts, .05), 1), round(_pctile(ts, .95), 1)]}

    share_key = "share_everyone" if mode == "everyone" else "share_buyers"
    per = []
    for aid in sorted(archetypes):
        rs = [r for r in rows if r["archetype_id"] == aid]
        arch = archetypes[aid]
        n_sel = sum(1 for a in agents if a["archetype_id"] == aid)
        if not n_sel:
            continue
        entry = {"archetype_id": aid, "name": arch["name"], "n_agents": len(rs),
                 "share_of_people_pct": round(100 * float(arch.get(share_key) or 0), 1),
                 "share_of_revenue_pct": round(100 * float(arch.get("revenue_share") or 0), 1),
                 "low_confidence": len(rs) < 3}
        if rs:
            entry["mean_sentiment"] = round(sum(r["sentiment"] for r in rs) / len(rs), 2)
            entry["noticed_pct"] = round(100 * sum(1 for r in rs if r["noticed"]) / len(rs), 1)
            entry["top_action"] = Counter(r["action"] for r in rs).most_common(1)[0][0]
            pos = max(rs, key=lambda r: (r["sentiment"], len(r.get("quote") or "")))
            neg = min(rs, key=lambda r: (r["sentiment"], -len(r.get("quote") or "")))
            qs = [{"agent_id": pos["agent_id"], "sentiment": pos["sentiment"], "quote": pos["quote"]}]
            if neg["agent_id"] != pos["agent_id"]:
                qs.append({"agent_id": neg["agent_id"], "sentiment": neg["sentiment"], "quote": neg["quote"]})
            entry["quotes"] = qs
        per.append(entry)

    return {
        "mode": mode, "options": options,
        "n_agents": len(responses), "n_ok": len(rows), "n_errors": len(responses) - len(rows),
        "people_weighted": people, "revenue_weighted": revenue,
        "uncertainty": ci, "per_archetype": per,
    }


# ---------------------------------------------------------------- 4. summarize
def _round_for_prompt(agg):
    a = json.loads(json.dumps(agg))
    for e in a.get("per_archetype", []):
        e.pop("quotes", None)
    return a


def pick_quotes(responses, agents, k=12):
    agent_by = {a["agent_id"]: a for a in agents}
    by = defaultdict(list)
    for r in responses:
        if r.get("quote") and not r.get("error"):
            by[agent_by[r["agent_id"]]["archetype_id"]].append(r)
    out = []
    while len(out) < k and any(by.values()):
        for aid in sorted(by):
            if by[aid] and len(out) < k:
                rs = sorted(by[aid], key=lambda r: abs(r["sentiment"] or 0), reverse=True)
                r = rs[0]
                by[aid].remove(r)
                out.append({"archetype_id": aid, "sentiment": r["sentiment"], "quote": r["quote"]})
    return out


def summarize(question, framing, agg, responses, agents):
    user = (f"Question from the marketing team: {question}\n\n"
            f"What customers saw: {framing['stimulus']}\n\n"
            f"Aggregate results (JSON; percentages are 0-100; sentiment is -2..+2):\n"
            f"{json.dumps(_round_for_prompt(agg))}\n\n"
            f"Quotes from different customer types:\n"
            f"{json.dumps(pick_quotes(responses, agents))}")
    sys = prompts.SUMMARY_SYSTEM.format(n=agg["n_ok"])
    return llm.chat(llm.orch_model(), sys, user, temperature=0.3, max_tokens=600).strip()


# ---------------------------------------------------------------- "no invented numbers" check
_NUM = re.compile(r"(?<![\w.])[-+]?\$?\d+(?:,\d{3})*(?:\.\d+)?%?")


def _numbers_in(obj, acc):
    if isinstance(obj, bool):
        return acc
    if isinstance(obj, (int, float)):
        acc.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers_in(v, acc)
    elif isinstance(obj, str):
        for m in _NUM.findall(obj):
            try:
                acc.add(float(m.replace("$", "").replace(",", "").rstrip("%")))
            except ValueError:
                pass
    return acc


def check_numbers(summary_md, agg, extra_text=""):
    """Returns summary with a warning sign after any number not found in the aggregate (±0.5)."""
    known = _numbers_in(agg, set())
    _numbers_in(extra_text, known)
    known |= {float(x) for x in range(0, 11)} | {100.0, 150.0}
    flagged = []

    def repl(m):
        s = m.group(0)
        start = m.start()
        line_start = summary_md.rfind("\n", 0, start) + 1
        if summary_md[line_start:start].strip() == "" and summary_md[m.end():m.end() + 1] == ".":
            return s  # list numbering "1."
        try:
            v = float(s.replace("$", "").replace(",", "").rstrip("%"))
        except ValueError:
            return s
        if any(abs(abs(v) - abs(k)) <= 0.5 for k in known):
            return s
        flagged.append(s)
        return s + " ⚠"

    return _NUM.sub(repl, summary_md), flagged
