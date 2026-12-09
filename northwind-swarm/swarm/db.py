"""Lakebase (Postgres) access. A fresh connection (and fresh OAuth token) per operation."""
import json
import os
import uuid
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"

_w = None


def _ws():
    global _w
    if _w is None:
        from databricks.sdk import WorkspaceClient
        _w = WorkspaceClient()
    return _w


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        dbname=os.environ.get("PGDATABASE", "databricks_postgres"),
        user=os.environ["PGUSER"],
        port=os.environ.get("PGPORT", "5432"),
        password=_ws().config.oauth_token().access_token,
        sslmode=os.environ.get("PGSSLMODE", "require"),
        connect_timeout=20,
    )


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS swarm_archetypes (
  archetype_id text PRIMARY KEY, name text, description text, n_people int,
  share_everyone real, share_buyers real, revenue_share real,
  agents_everyone int, agents_buyers int, stats jsonb);

CREATE TABLE IF NOT EXISTS swarm_agents (
  agent_id text PRIMARY KEY, mode text,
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
"""

ARCH_COLS = ["archetype_id", "name", "description", "n_people", "share_everyone",
             "share_buyers", "revenue_share", "agents_everyone", "agents_buyers"]


def ping():
    with connect() as c:
        return c.execute("SELECT 1, current_user, version()").fetchone()


def init_schema():
    with connect() as c:
        c.execute(SCHEMA_SQL)


def seed_if_empty():
    with connect() as c:
        n = c.execute("SELECT count(*) FROM swarm_agents").fetchone()[0]
        if n >= 200:
            return n
        archs = json.loads((SEED_DIR / "archetypes.json").read_text())
        with c.cursor() as cur:
            for a in archs:
                stats = {k: v for k, v in a.items() if k not in ARCH_COLS}
                cur.execute(
                    "INSERT INTO swarm_archetypes VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING",
                    [a[k] for k in ARCH_COLS] + [Jsonb(stats)])
            for mode in ("everyone", "buyers"):
                roster = json.loads((SEED_DIR / f"roster_{mode}.json").read_text())
                cur.executemany(
                    "INSERT INTO swarm_agents VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    [(r["agent_id"], mode, r["archetype_id"], r["seed_lead_id"], r["weight"],
                      Jsonb(r["profile"])) for r in roster])
        return c.execute("SELECT count(*) FROM swarm_agents").fetchone()[0]


def load_archetypes():
    with connect() as c, c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        rows = cur.execute("SELECT * FROM swarm_archetypes ORDER BY archetype_id").fetchall()
    out = {}
    for r in rows:
        d = dict(r)
        d.update(d.pop("stats") or {})
        out[d["archetype_id"]] = d
    return out


def load_agents(mode):
    with connect() as c, c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        rows = cur.execute(
            "SELECT agent_id, mode, archetype_id, seed_lead_id, weight, profile "
            "FROM swarm_agents WHERE mode=%s ORDER BY agent_id", [mode]).fetchall()
    return [dict(r) for r in rows]


def save_question(question_id, asked_by, mode, question, framing, swarm_model, orch_model, status):
    with connect() as c:
        c.execute(
            "INSERT INTO swarm_questions (question_id, asked_by, mode, question, framing, swarm_model, "
            "orch_model, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (question_id) DO UPDATE SET framing=EXCLUDED.framing, status=EXCLUDED.status",
            [question_id, asked_by, mode, question, Jsonb(framing), swarm_model, orch_model, status])


def set_status(question_id, status):
    with connect() as c:
        c.execute("UPDATE swarm_questions SET status=%s WHERE question_id=%s", [status, question_id])


def save_responses(question_id, responses):
    rows = []
    for r in responses:
        rows.append((question_id, r["agent_id"], r.get("noticed"), r.get("sentiment"), r.get("action"),
                     r.get("likelihood"), r.get("reason"), r.get("quote"), Jsonb(r.get("raw")),
                     r.get("latency_ms"), r.get("error")))
    with connect() as c, c.cursor() as cur:
        cur.executemany(
            "INSERT INTO swarm_responses VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (question_id, agent_id) DO NOTHING", rows)


def save_results(question_id, aggregate, summary_md):
    with connect() as c:
        c.execute(
            "INSERT INTO swarm_results (question_id, aggregate, summary_md) VALUES (%s,%s,%s) "
            "ON CONFLICT (question_id) DO UPDATE SET aggregate=EXCLUDED.aggregate, "
            "summary_md=EXCLUDED.summary_md",
            [question_id, Jsonb(aggregate), summary_md])


def list_history(limit=50):
    with connect() as c, c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        return cur.execute(
            "SELECT q.question_id::text AS question_id, q.asked_at, q.asked_by, q.mode, q.question, "
            "q.framing, q.status, q.swarm_model, r.aggregate, r.summary_md, "
            "(SELECT count(*) FROM swarm_responses s WHERE s.question_id=q.question_id) AS n_responses "
            "FROM swarm_questions q LEFT JOIN swarm_results r USING (question_id) "
            "ORDER BY q.asked_at DESC LIMIT %s", [limit]).fetchall()


def load_responses(question_id):
    with connect() as c, c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        return cur.execute(
            "SELECT * FROM swarm_responses WHERE question_id=%s ORDER BY agent_id",
            [question_id]).fetchall()


def new_id():
    return str(uuid.uuid4())
