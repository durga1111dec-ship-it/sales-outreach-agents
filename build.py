"""Build docs/index.html: runs every sample prospect through the real LangGraph
workflow in offline mode, records the agent trace, and inlines it into the demo."""
import json
import os
import tempfile

from outreach import data
from outreach.graph import Runner

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO_DATE = "2026-12-14"
ORDER = ["harbor-pine-realty", "brightline-hvac", "lumen-legal", "copperleaf-marketing", "northgate-manufacturing"]


def record_runs():
    offer = data.load_offer()
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        runner = Runner(llm=None, outbox_path=os.path.join(tmp, "outbox.jsonl"))
        for pid in ORDER:
            prospect = data.load_prospect(pid)
            s = runner.start(pid, prospect, offer, today=DEMO_DATE)
            run = {"id": pid, "prospect": prospect, "offer": offer, "status": s["status"],
                   "facts": s.get("facts", []), "fit": s["fit"], "draft": s.get("draft"),
                   "trace": [{k: v for k, v in t.items() if k in ("agent", "summary", "facts", "fit")} for t in s["trace"]]}
            if s["awaiting_approval"]:
                sent = runner.decide(pid, {"action": "approve"})["sent"]
                run["send_preview"] = {"to": sent["to"], "sent_on": sent["sent_on"],
                                       "followups": [f["send_on"] for f in sent["followups"]],
                                       "summary": sent and "Queued email to %s; follow-ups on %s." % (
                                           sent["to"], " and ".join(f["send_on"] for f in sent["followups"]))}
            runs.append(run)
    return runs


def build_html():
    with open(os.path.join(BASE, "web", "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(BASE, "web", "reviewer.js"), encoding="utf-8") as f:
        reviewer = f.read()
    runs = json.dumps(record_runs()).replace("</", "<\\/")
    html = html.replace("/*RUNS*/", runs)
    return html.replace('<script src="reviewer.js"></script>', "<script>\n" + reviewer + "\n</script>")


if __name__ == "__main__":
    os.makedirs(os.path.join(BASE, "docs"), exist_ok=True)
    out = os.path.join(BASE, "docs", "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html())
    print("wrote", out)
