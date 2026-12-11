"""Optional LLM layer (OpenAI). Turned on by OPENAI_API_KEY; without it every
agent runs in deterministic offline mode.

Guardrails around the LLM:
- Researcher: the LLM may only *select* sentences that exist on the site.
- Writer: output must be JSON with subject/body/followups; it then goes through
  the same deterministic Reviewer as any other draft.
- Any error or malformed output falls back to the offline agent.
"""
import json
import os

import httpx

WRITER_RULES = (
    "Write a short, specific B2B cold email. Max 110 words. Use the contact's first name. "
    "Reference at least one research fact in your own words. Only use numbers that appear in the "
    "facts or offer. No hype or spam words. End with the provided CTA, sign-off and opt-out line. "
    "Return JSON: {\"subject\": str (max 55 chars), \"body\": str, "
    "\"followups\": [{\"day\": 3, \"body\": str}, {\"day\": 7, \"body\": str}], \"facts_used\": [fact ids]}"
)


class OpenAILLM:
    def __init__(self, api_key, model="gpt-4o-mini", client=None):
        self.api_key = api_key
        self.model = model
        self.client = client or httpx.Client(timeout=20)

    def _json(self, system, user):
        r = self.client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": "Bearer " + self.api_key},
            json={"model": self.model, "temperature": 0.4,
                  "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        )
        r.raise_for_status()
        return json.loads(r.json()["choices"][0]["message"]["content"])

    def extract_facts(self, prospect, candidates):
        try:
            out = self._json(
                "You are a B2B sales researcher. From the numbered sentences, pick the ones that show a "
                "need for faster lead response, missed calls, intake hiring, high lead volume or growth. "
                "Return JSON {\"facts\": [{\"n\": number, \"signal\": one of slow_response|missed_calls|"
                "hiring_intake|lead_volume|growth}]}.",
                "\n".join("%d. [%s] %s" % (i, c["source"], c["text"]) for i, c in enumerate(candidates)))
            picked = []
            for f in out.get("facts", []):
                n = int(f["n"])
                if 0 <= n < len(candidates):
                    picked.append((candidates[n]["text"], f.get("signal")))
            return picked or None
        except Exception:
            return None

    def write_email(self, prospect, facts, fit, offer, feedback=None, previous=None):
        try:
            user = {
                "contact": prospect["contact"], "company": prospect["company"], "industry": prospect["industry"],
                "facts": [{k: f[k] for k in ("id", "text", "source", "signal")} for f in facts],
                "angle": fit["angle"], "offer": offer,
            }
            if previous:
                user["previous_draft"] = previous
                user["fix_these_issues"] = [i["message"] for i in feedback or []]
            out = self._json(WRITER_RULES, json.dumps(user))
            if not isinstance(out.get("subject"), str) or not isinstance(out.get("body"), str):
                return None
            fus = out.get("followups") or []
            if len(fus) != 2 or not all(isinstance(f.get("body"), str) for f in fus):
                return None
            return {"subject": out["subject"].strip(), "body": out["body"].strip(),
                    "followups": [{"day": int(f.get("day", d)), "body": f["body"]} for f, d in zip(fus, (3, 7))],
                    "facts_used": [x for x in out.get("facts_used", []) if isinstance(x, str)]}
        except Exception:
            return None


def from_env():
    key = os.getenv("OPENAI_API_KEY")
    return OpenAILLM(key, os.getenv("OPENAI_MODEL", "gpt-4o-mini")) if key else None
