import json

import pytest

from outreach import agents, data
from outreach.graph import MAX_REVISIONS, Runner

OFFER = data.load_offer()
TARGETS = ["harbor-pine-realty", "brightline-hvac", "lumen-legal", "copperleaf-marketing"]


@pytest.fixture
def outbox(tmp_path):
    return tmp_path / "outbox.jsonl"


@pytest.fixture
def runner(outbox):
    return Runner(outbox_path=str(outbox))


def outbox_lines(path):
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


# ------------------------------------------------------------------ agents ----
@pytest.mark.parametrize("pid", data.list_prospects())
def test_research_is_grounded(pid):
    p = data.load_prospect(pid)
    for f in agents.research(p):
        assert f["text"] in p["pages"][f["source"]], "facts must be verbatim from the site"


def test_hiring_signal_needs_an_intake_role():
    assert agents.classify("Now hiring a dispatcher and a customer service rep to answer calls.") == "hiring_intake"
    assert agents.classify("Hiring CNC machinists and quality engineers for our second shift.") is None


def test_qualify_scores_and_disqualifies():
    good = data.load_prospect("harbor-pine-realty")
    fit = agents.qualify(good, agents.research(good), OFFER)
    assert fit["qualified"] and fit["score"] == 100 and fit["angle"] == "slow_response"
    bad = data.load_prospect("northgate-manufacturing")
    fit = agents.qualify(bad, agents.research(bad), OFFER)
    assert not fit["qualified"] and fit["score"] == 0


def make_context(pid="harbor-pine-realty"):
    p = data.load_prospect(pid)
    facts = agents.research(p)
    fit = agents.qualify(p, facts, OFFER)
    return p, facts, fit


def codes(draft, pid="harbor-pine-realty"):
    p, facts, _ = make_context(pid)
    return {i["code"] for i in agents.review(draft, p, facts, OFFER)["issues"]}


def test_reviewer_flags_every_rule():
    good = 'Hi Megan,\n\nA review said it took two days to hear back after I filled out the form. We fix that.\n\nReply "no thanks" to opt out.'
    assert codes({"subject": "Harbor & Pine leads", "body": good}) == set()
    assert "no_greeting" in codes({"subject": "Harbor", "body": good.replace("Hi Megan", "Hello there")})
    assert "no_research" in codes({"subject": "Harbor", "body": 'Hi Megan,\n\nWe build agents.\n\nReply "no thanks".'})
    assert "spam_phrase" in codes({"subject": "Harbor", "body": good + " Results guaranteed!!"})
    assert "ungrounded_number" in codes({"subject": "Harbor", "body": good + " Our clients see 3x more deals."})
    assert "missing_opt_out" in codes({"subject": "Harbor", "body": good.replace('no thanks', 'ok')})
    assert "placeholder" in codes({"subject": "Harbor", "body": good + " {calendar_link}"})
    assert "subject_too_long" in codes({"subject": "x" * 61 + " Harbor", "body": good})
    assert "too_long" in codes({"subject": "Harbor", "body": good + " word" * 120})
    assert "not_personalized" in codes({"subject": "Hello", "body": good.replace("Harbor", "")}, "brightline-hvac")


def test_numbers_from_research_are_allowed():
    body = ('Hi Megan,\n\nCongrats on closing 410 transactions last year and the top 10 ranking. '
            'I saw it took two days to hear back after I filled out the form.\n\nReply "no thanks" to opt out.')
    assert "ungrounded_number" not in codes({"subject": "Harbor & Pine", "body": body})


def test_reviser_fixes_flagged_issues():
    p, facts, fit = make_context()
    draft = agents.write(p, facts, fit, OFFER)
    bad = dict(draft, body=draft["body"].replace('reply "no thanks"', "reply"))
    issues = agents.review(bad, p, facts, OFFER)["issues"]
    fixed = agents.revise(bad, issues, p, OFFER)
    assert agents.review(fixed, p, facts, OFFER)["passed"]


# ------------------------------------------------------------------- graph ----
@pytest.mark.parametrize("pid", TARGETS)
def test_every_target_reaches_approval_with_a_clean_draft(runner, outbox, pid):
    s = runner.start(pid, data.load_prospect(pid), OFFER, today="2026-12-14")
    assert s["status"] == "awaiting_approval" and s["awaiting_approval"]
    assert s["review"]["passed"]
    assert s["draft"]["body"].startswith("Hi ")
    assert len(s["draft"]["followups"]) == 2
    assert outbox_lines(outbox) == [], "nothing may be sent before a human approves"


def test_critic_loop_revises_the_draft(runner):
    s = runner.start("hp", data.load_prospect("harbor-pine-realty"), OFFER)
    agents_seen = [t["agent"] for t in s["trace"]]
    assert agents_seen == ["Researcher", "Analyst", "Writer", "Reviewer", "Writer", "Reviewer"]
    assert s["revisions"] == 1


def test_approve_queues_email_and_followups(runner, outbox):
    runner.start("t1", data.load_prospect("brightline-hvac"), OFFER, today="2026-12-14")
    s = runner.decide("t1", {"action": "approve"})
    assert s["status"] == "sent"
    [mail] = outbox_lines(outbox)
    assert mail["to"] == "dan@brightlinehvac.example"
    assert [f["send_on"] for f in mail["followups"]] == ["2026-12-17", "2026-12-21"]


def test_reject_sends_nothing(runner, outbox):
    runner.start("t2", data.load_prospect("lumen-legal"), OFFER)
    s = runner.decide("t2", {"action": "reject"})
    assert s["status"] == "rejected" and outbox_lines(outbox) == []


def test_human_edit_is_reviewed_not_rewritten(runner, outbox):
    s = runner.start("t3", data.load_prospect("lumen-legal"), OFFER)
    bad_body = s["draft"]["body"] + "\n\nResults guaranteed for 30 days!!"
    s = runner.decide("t3", {"action": "edit", "body": bad_body})
    assert s["awaiting_approval"] and not s["review"]["passed"]
    assert s["draft"]["body"] == bad_body, "the agent must not silently rewrite the human's text"
    assert {"spam_phrase", "ungrounded_number"} <= {i["code"] for i in s["review"]["issues"]}
    fixed = bad_body.replace("\n\nResults guaranteed for 30 days!!", "\n\nHappy to work around your schedule.")
    s = runner.decide("t3", {"action": "edit", "body": fixed})
    assert s["review"]["passed"]
    s = runner.decide("t3", {"action": "approve"})
    assert outbox_lines(outbox)[0]["body"] == fixed


def test_disqualified_prospect_gets_no_email(runner, outbox):
    s = runner.start("t4", data.load_prospect("northgate-manufacturing"), OFFER)
    assert s["status"] == "disqualified" and not s["awaiting_approval"]
    assert "draft" not in s or s["draft"] is None
    assert outbox_lines(outbox) == []


class StubbornLLM:
    """An LLM that keeps inventing a statistic: the loop must stop after MAX_REVISIONS."""
    def __init__(self):
        self.calls = 0

    def extract_facts(self, prospect, candidates):
        return None

    def write_email(self, prospect, facts, fit, offer, feedback=None, previous=None):
        self.calls += 1
        return {"subject": "Harbor & Pine leads",
                "body": 'Hi Megan,\n\nIt took two days to hear back after I filled out the form. '
                        'Clients see 47% more deals.\n\nReply "no thanks" to opt out.',
                "followups": [{"day": 3, "body": "a"}, {"day": 7, "body": "b"}], "facts_used": ["F1"]}


def test_revision_loop_is_capped_and_issues_reach_the_human(outbox):
    llm = StubbornLLM()
    r = Runner(llm=llm, outbox_path=str(outbox))
    s = r.start("t5", data.load_prospect("harbor-pine-realty"), OFFER)
    assert llm.calls == 1 + MAX_REVISIONS
    assert s["awaiting_approval"] and not s["review"]["passed"]
    assert s["review"]["issues"][0]["code"] == "ungrounded_number"


def test_llm_research_cannot_invent_facts():
    class FakeLLM:
        def extract_facts(self, prospect, candidates):
            return [(candidates[0]["text"], "growth"), ("Totally made up sentence.", "growth")]
    p = data.load_prospect("harbor-pine-realty")
    facts = agents.research(p, llm=FakeLLM())
    assert [f["text"] for f in facts] == [p["pages"]["about"].split(". ")[0] + "."]
