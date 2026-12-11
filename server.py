"""REST API for the outreach agents.

POST /runs                 {"prospect_id": "harbor-pine-realty"}   -> runs until human approval
GET  /runs/{run_id}        current state, draft, review and agent trace
POST /runs/{run_id}/decision {"action": "approve" | "edit" | "reject", "subject"?, "body"?}
GET  /prospects            available prospects
GET  /outbox               emails queued after approval
"""
import json
import os
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from outreach import data
from outreach.graph import Runner
from outreach.llm import from_env

BASE = os.path.dirname(os.path.abspath(__file__))
OUTBOX = os.getenv("OUTBOX_FILE", os.path.join(BASE, "outbox.jsonl"))

app = FastAPI(title="Multi-Agent Sales Outreach")
runner = Runner(llm=from_env(), outbox_path=OUTBOX)
RUNS = {}


class NewRun(BaseModel):
    prospect_id: str


class Decision(BaseModel):
    action: str
    subject: str | None = None
    body: str | None = None


def public(state):
    keep = ("status", "awaiting_approval", "facts", "fit", "draft", "review", "revisions", "sent", "trace")
    return {k: state.get(k) for k in keep}


@app.get("/prospects")
def prospects():
    return [{k: p[k] for k in ("id", "company", "industry", "location", "employees")}
            for p in map(data.load_prospect, data.list_prospects())]


@app.post("/runs")
def new_run(body: NewRun):
    try:
        prospect = data.load_prospect(body.prospect_id)
    except KeyError:
        raise HTTPException(404, "unknown prospect")
    run_id = uuid.uuid4().hex[:12]
    RUNS[run_id] = body.prospect_id
    return {"run_id": run_id, **public(runner.start(run_id, prospect, data.load_offer()))}


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    if run_id not in RUNS:
        raise HTTPException(404, "unknown run")
    return {"run_id": run_id, **public(runner.state(run_id))}


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, d: Decision):
    if run_id not in RUNS:
        raise HTTPException(404, "unknown run")
    if d.action not in ("approve", "edit", "reject"):
        raise HTTPException(422, "action must be approve, edit or reject")
    if not runner.state(run_id)["awaiting_approval"]:
        raise HTTPException(409, "run is not waiting for approval")
    return {"run_id": run_id, **public(runner.decide(run_id, d.model_dump(exclude_none=True)))}


@app.get("/outbox")
def outbox():
    if not os.path.exists(OUTBOX):
        return []
    with open(OUTBOX, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


@app.get("/")
def index():
    path = os.path.join(BASE, "docs", "index.html")
    if not os.path.exists(path):
        raise HTTPException(404, "run python build.py first")
    return FileResponse(path)


@app.get("/health")
def health():
    return {"ok": True, "llm": runner is not None and from_env() is not None}
