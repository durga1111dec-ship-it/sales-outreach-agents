"""LangGraph workflow:

    research -> qualify --(not a fit)--> END
                   |
                 write <--(issues, max 2 revisions)-- review
                   |                                    |
                   +------------> review --(passed)--> approve (human, interrupt)
                                                         |  approve -> send -> END
                                                         |  edit    -> review -> approve
                                                         |  reject  -> END
Nothing is ever sent without an explicit human "approve".
"""
import datetime as dt
import json
import operator
import os
from typing import Annotated, Any, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import agents

MAX_REVISIONS = 2


class State(TypedDict, total=False):
    prospect: dict
    offer: dict
    facts: list
    fit: dict
    draft: dict
    review: dict
    revisions: int
    human_edited: bool
    decision: dict
    status: str
    sent: dict
    today: str
    trace: Annotated[list, operator.add]


def step(agent, summary, **detail):
    return [{"agent": agent, "summary": summary, **detail}]


def build_graph(llm=None, outbox_path=None, checkpointer=None):
    outbox_path = outbox_path or os.getenv("OUTBOX_FILE", "outbox.jsonl")

    def research(s: State):
        facts = agents.research(s["prospect"], llm=llm)
        return {"facts": facts, "trace": step("Researcher", "Read %d pages and found %d buying signals."
                                              % (len(s["prospect"]["pages"]), len(facts)), facts=facts)}

    def qualify(s: State):
        fit = agents.qualify(s["prospect"], s["facts"], s["offer"])
        verdict = "Qualified" if fit["qualified"] else "Not a fit"
        return {"fit": fit, "trace": step("Analyst", "%s: fit score %d/100." % (verdict, fit["score"]), fit=fit)}

    def write(s: State):
        prev = s.get("draft") if s.get("review") and not s["review"]["passed"] else None
        feedback = s["review"]["issues"] if prev else None
        draft = agents.write(s["prospect"], s["facts"], s["fit"], s["offer"],
                             feedback=feedback, previous=prev, llm=llm)
        n = s.get("revisions", 0) + (1 if prev else 0)
        msg = "Revised the draft to fix: " + ", ".join(i["code"] for i in feedback) if prev \
            else "Drafted email + 2 follow-ups using " + ", ".join(draft.get("facts_used", []))
        return {"draft": draft, "revisions": n, "trace": step("Writer", msg, draft=draft)}

    def review(s: State):
        r = agents.review(s["draft"], s["prospect"], s["facts"], s["offer"])
        msg = "Passed all checks (%d words)." % r["words"] if r["passed"] else \
            "Found %d issue(s): %s" % (len(r["issues"]), "; ".join(i["message"] for i in r["issues"]))
        return {"review": r, "trace": step("Reviewer", msg, review=r)}

    def approve(s: State):
        decision = interrupt({"draft": s["draft"], "review": s["review"], "fit": s["fit"]})
        action = decision.get("action")
        out = {"decision": decision,
               "trace": step("Human", {"approve": "Approved the email.", "edit": "Edited the email.",
                                       "reject": "Rejected the email."}.get(action, "Unknown decision."))}
        if action == "edit":
            out["draft"] = dict(s["draft"], subject=decision.get("subject", s["draft"]["subject"]),
                                body=decision.get("body", s["draft"]["body"]))
            out["human_edited"] = True
        if action == "reject":
            out["status"] = "rejected"
        return out

    def send(s: State):
        today = dt.date.fromisoformat(s.get("today") or dt.date.today().isoformat())
        p = s["prospect"]
        record = {
            "to": p["contact"]["email"], "company": p["company"],
            "subject": s["draft"]["subject"], "body": s["draft"]["body"],
            "sent_on": today.isoformat(),
            "followups": [{"send_on": (today + dt.timedelta(days=f["day"])).isoformat(), "body": f["body"]}
                          for f in s["draft"]["followups"]],
            "mode": "dry-run outbox",
        }
        with open(outbox_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        return {"sent": record, "status": "sent",
                "trace": step("Sender", "Queued email to %s; follow-ups on %s." %
                              (record["to"], " and ".join(x["send_on"] for x in record["followups"])))}

    def disqualified(s: State):
        return {"status": "disqualified",
                "trace": step("Analyst", "Stopped: " + "; ".join(s["fit"]["reasons"]))}

    g = StateGraph(State)
    for name, fn in [("research", research), ("qualify", qualify), ("write", write), ("review", review),
                     ("approve", approve), ("send", send), ("disqualified", disqualified)]:
        g.add_node(name, fn)
    g.add_edge(START, "research")
    g.add_edge("research", "qualify")
    g.add_conditional_edges("qualify", lambda s: "write" if s["fit"]["qualified"] else "disqualified")
    g.add_edge("write", "review")

    def after_review(s: State):
        if s["review"]["passed"] or s.get("human_edited") or s.get("revisions", 0) >= MAX_REVISIONS:
            return "approve"
        return "write"

    g.add_conditional_edges("review", after_review)

    def after_approve(s: State):
        a = s["decision"].get("action")
        return {"approve": "send", "edit": "review"}.get(a, END)

    g.add_conditional_edges("approve", after_approve)
    g.add_edge("send", END)
    g.add_edge("disqualified", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


class Runner:
    """Small wrapper: start a run, read the pending approval, resume with a decision."""

    def __init__(self, llm=None, outbox_path=None):
        self.graph = build_graph(llm=llm, outbox_path=outbox_path)

    def start(self, thread_id, prospect, offer, today=None):
        cfg = {"configurable": {"thread_id": thread_id}}
        self.graph.invoke({"prospect": prospect, "offer": offer, "revisions": 0,
                           "today": today, "trace": []}, cfg)
        return self.state(thread_id)

    def decide(self, thread_id, decision):
        from langgraph.types import Command
        cfg = {"configurable": {"thread_id": thread_id}}
        self.graph.invoke(Command(resume=decision), cfg)
        return self.state(thread_id)

    def state(self, thread_id):
        cfg = {"configurable": {"thread_id": thread_id}}
        snap = self.graph.get_state(cfg)
        v = dict(snap.values)
        pending = None
        for t in snap.tasks:
            for i in t.interrupts:
                pending = i.value
        v["awaiting_approval"] = pending is not None
        v["status"] = v.get("status") or ("awaiting_approval" if pending else "running")
        return v
