"""The five agents. Each works offline (deterministic rules) and, when an LLM is
configured, uses it for extraction and writing; every LLM output is validated
by the same rules before it is accepted."""
import re

from . import data

SIGNAL_PRIORITY = ["slow_response", "missed_calls", "hiring_intake", "lead_volume", "growth"]
SIGNALS = {
    "slow_response": ["hear back", "called me back", "call me back", "took two days", "until tuesday",
                      "follow up with all", "fast enough", "waited"],
    "missed_calls": ["voicemail", "after hours", "after-hours", "evenings", "saturday", "weekend", "24/7"],
    "hiring_intake": [],  # detected by rule below
    "lead_volume": ["leads", "lead generation", "campaigns", "inquiry", "inquiries"],
    "growth": ["opened", "second office", "added", "expanded", "launched", "new office", "top 10", "vans"],
}
HIRING = ["hiring", "looking for"]
INTAKE_ROLES = ["coordinator", "dispatcher", "customer service", "sdr", "intake", "receptionist",
                "answer calls", "answer phones", "respond to"]
SPAM = ["guaranteed", "act now", "risk-free", "limited time", "click here", "100%", "!!", "no obligation"]
MAX_WORDS = 120
MAX_SUBJECT = 60


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def classify(sentence):
    low = sentence.lower()
    if any(h in low for h in HIRING) and any(r in low for r in INTAKE_ROLES):
        return "hiring_intake"
    for sig in SIGNAL_PRIORITY:
        if any(k in low for k in SIGNALS[sig]):
            return sig
    return None


# ------------------------------------------------------------- researcher ----
def research(prospect, llm=None):
    """Return grounded facts: [{id, text, source, signal}]. Every fact is a
    sentence that exists on the prospect's own pages."""
    pages = prospect["pages"]
    candidates = []
    for source, text in pages.items():
        for s in sentences(text):
            candidates.append({"text": s, "source": source, "signal": classify(s)})
    if llm:
        picked = llm.extract_facts(prospect, candidates)
        if picked:
            known = {c["text"]: c for c in candidates}
            # keep only facts that are verbatim on the site (no invented facts)
            candidates = [dict(known[t], signal=sig or known[t]["signal"])
                          for t, sig in picked if t in known]
    facts = [c for c in candidates if c["signal"]]
    rank = {"reviews": 0, "careers": 1, "news": 2, "about": 3}
    facts.sort(key=lambda f: (SIGNAL_PRIORITY.index(f["signal"]), rank.get(f["source"], 9)))
    for i, f in enumerate(facts, 1):
        f["id"] = "F%d" % i
    return facts


# ---------------------------------------------------------------- analyst ----
def qualify(prospect, facts, offer):
    score, reasons = 0, []
    if prospect["industry"] in offer["target_industries"]:
        score += 40
        reasons.append("target industry: " + prospect["industry"])
    else:
        reasons.append("outside target industries (" + prospect["industry"] + ")")
    lo, hi = offer["ideal_size"]
    if lo <= prospect["employees"] <= hi:
        score += 20
        reasons.append("%d employees, inside ideal size" % prospect["employees"])
    else:
        reasons.append("%d employees, outside ideal size" % prospect["employees"])
    kinds = []
    for f in facts:
        if f["signal"] not in kinds:
            kinds.append(f["signal"])
    score += min(40, 10 * len(kinds))
    if kinds:
        reasons.append("buying signals: " + ", ".join(k.replace("_", " ") for k in kinds))
    angle = kinds[0] if kinds else None
    return {"score": score, "qualified": score >= 50 and angle is not None,
            "angle": angle, "signals": kinds, "reasons": reasons}


# ----------------------------------------------------------------- writer ----
def you_form(text, company):
    t = text
    for a, b in [("We are ", "you're "), ("We're ", "you're "), ("Now hiring", "you're hiring"),
                 ("Our ", "your "), (" our ", " your "), ("We ", "you ")]:
        t = t.replace(a, b)
    t = t.replace(company + " ", "")
    return t[:1].lower() + t[1:]


def hook_for(fact, company):
    text = fact["text"].rstrip(".")
    if fact["source"] == "reviews":
        words = text.split()
        quote = " ".join(words[:16]) + ("..." if len(words) > 16 else "")
        return 'One of your recent reviews said: "%s"' % quote
    if fact["source"] == "news":
        return "Congrats! I saw that %s" % (text if text.startswith(company) else you_form(text, company)) + "."
    return "I noticed %s." % you_form(text, company)


SUBJECTS = {
    "slow_response": "Faster replies to {company} leads",
    "missed_calls": "After-hours calls at {company}",
    "hiring_intake": "Before you hire for intake at {company}",
    "lead_volume": "Following up on every {company} lead",
    "growth": "Lead handling as {company} grows",
}


def write(prospect, facts, fit, offer, feedback=None, previous=None, llm=None):
    if llm:
        draft = llm.write_email(prospect, facts, fit, offer, feedback, previous)
        if draft:
            return draft
    if previous and feedback:
        return revise(previous, feedback, prospect, offer)
    first = prospect["contact"]["name"].split()[0]
    company = prospect["company"]
    angle = fit["angle"]
    main = next(f for f in facts if f["signal"] == angle)
    second_sig = next((s for s in fit["signals"] if s != angle), None)
    second = next((f for f in facts if f["signal"] == second_sig), None) if second_sig else None
    vp = offer["value_props"]
    paras = [
        "Hi %s," % first,
        hook_for(main, company),
        "I build %s for teams like yours: it %s." % (offer["product"], vp[angle]),
    ]
    if second:
        paras.append("%s It also %s." % (hook_for(second, company), vp[second_sig]))
    paras.append("You can try a live demo here: %s" % offer["demo_url"])
    paras.append(offer["cta"])
    paras.append("Best,\n%s\n%s" % (offer["sender_name"], offer["sender_title"]))
    paras.append(offer["opt_out"])
    body = "\n\n".join(paras)
    return {
        "subject": SUBJECTS[angle].format(company=company),
        "body": body,
        "followups": followups(first, company, angle, offer),
        "facts_used": [main["id"]] + ([second["id"]] if second else []),
    }


def followups(first, company, angle, offer):
    vp = offer["value_props"][angle]
    return [
        {"day": 3, "body": "Hi %s, bumping this in case it got buried. The short version: an AI agent that %s. "
                           "Happy to set it up on one of %s's real leads so you can see it working.\n\n%s"
                           % (first, vp, company, offer["sender_name"])},
        {"day": 7, "body": "Hi %s, last note from me. If faster lead response isn't a priority right now, no problem. "
                           "If it is, reply with a good time and I'll show you the demo live.\n\n%s\n\n%s"
                           % (first, offer["sender_name"], offer["opt_out"])},
    ]


def revise(draft, issues, prospect, offer):
    """Offline reviser: fixes exactly what the reviewer flagged."""
    paras = draft["body"].split("\n\n")
    codes = {i["code"] for i in issues}
    if "too_long" in codes:
        # drop the optional second-signal paragraph first, then the demo line
        paras = [p for p in paras if " It also " not in p] if any(" It also " in p for p in paras) \
            else [p for p in paras if not p.startswith("You can try")]
    if "ungrounded_number" in codes:
        bad = {n for i in issues if i["code"] == "ungrounded_number" for n in i["values"]}
        paras = [p for p in paras if not any(re.search(r"\b%s\b" % re.escape(n), p) for n in bad)]
    if "spam_phrase" in codes:
        for i in issues:
            if i["code"] == "spam_phrase":
                for w in i["values"]:
                    paras = [re.sub(re.escape(w), "", p, flags=re.I) for p in paras]
    if "missing_opt_out" in codes:
        paras.append(offer["opt_out"])
    subject = draft["subject"]
    if "subject_too_long" in codes:
        subject = subject[:MAX_SUBJECT].rsplit(" ", 1)[0]
    return dict(draft, subject=subject, body="\n\n".join(paras))


# --------------------------------------------------------------- reviewer ----
def review(draft, prospect, facts, offer):
    """Deterministic compliance + quality gate. Applies to offline drafts, LLM
    drafts and human edits alike."""
    issues = []
    body, subject = draft["body"], draft["subject"]
    words = len(re.findall(r"\b\w[\w'-]*\b", body))
    if words > MAX_WORDS:
        issues.append({"code": "too_long", "message": "Body is %d words (max %d)." % (words, MAX_WORDS)})
    if len(subject) > MAX_SUBJECT:
        issues.append({"code": "subject_too_long", "message": "Subject is %d characters (max %d)." % (len(subject), MAX_SUBJECT)})
    first = prospect["contact"]["name"].split()[0]
    if not body.lower().startswith(("hi " + first.lower(), "hello " + first.lower(), "hey " + first.lower())):
        issues.append({"code": "no_greeting", "message": "Greeting doesn't use %s's name." % first})
    if prospect["company"].split()[0].lower() not in (body + subject).lower():
        issues.append({"code": "not_personalized", "message": "Company name not mentioned."})
    if not uses_fact(body, facts):
        issues.append({"code": "no_research", "message": "Email doesn't reference anything from the research."})
    low = body.lower()
    hits = [w for w in SPAM if w in low]
    if hits:
        issues.append({"code": "spam_phrase", "message": "Spam-trigger phrases: " + ", ".join(hits), "values": hits})
    allowed = " ".join([f["text"] for f in facts] + list(offer["value_props"].values())
                       + [offer["one_liner"], offer["cta"], offer["demo_url"], prospect["company"]])
    allowed_nums = set(re.findall(r"\d+", allowed))
    nums = [n for n in re.findall(r"\d+", body) if n not in allowed_nums]
    if nums:
        issues.append({"code": "ungrounded_number", "message": "Numbers not backed by research: " + ", ".join(sorted(set(nums))),
                       "values": sorted(set(nums))})
    if "no thanks" not in low and "unsubscribe" not in low:
        issues.append({"code": "missing_opt_out", "message": "No opt-out line."})
    if re.search(r"\{[^}]*\}|\[[A-Z ]+\]", body + subject):
        issues.append({"code": "placeholder", "message": "Unfilled placeholder in the email."})
    return {"passed": not issues, "issues": issues, "words": words}


def uses_fact(body, facts):
    b = set(_trigrams(body))
    return any(len(b & set(_trigrams(f["text"]))) >= 2 for f in facts)


def _trigrams(text):
    w = re.findall(r"[a-z0-9']+", text.lower())
    return [" ".join(w[i:i + 3]) for i in range(len(w) - 2)]
