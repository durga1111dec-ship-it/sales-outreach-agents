/* Browser port of outreach.agents.review() so human edits in the demo are
 * re-checked with the same rules. tests/test_parity.py keeps them identical. */
(function (root) {
  "use strict";
  const SPAM = ["guaranteed", "act now", "risk-free", "limited time", "click here", "100%", "!!", "no obligation"];
  const MAX_WORDS = 120, MAX_SUBJECT = 60;

  function trigrams(text) {
    const w = text.toLowerCase().match(/[a-z0-9']+/g) || [];
    const out = [];
    for (let i = 0; i + 2 < w.length; i++) out.push(w[i] + " " + w[i + 1] + " " + w[i + 2]);
    return out;
  }
  function usesFact(body, facts) {
    const b = new Set(trigrams(body));
    return facts.some((f) => trigrams(f.text).filter((t, i, a) => a.indexOf(t) === i && b.has(t)).length >= 2);
  }

  function review(draft, prospect, facts, offer) {
    const issues = [];
    const body = draft.body, subject = draft.subject;
    const words = (body.match(/\b\w[\w'-]*\b/g) || []).length;
    if (words > MAX_WORDS) issues.push({ code: "too_long", message: `Body is ${words} words (max ${MAX_WORDS}).` });
    if (subject.length > MAX_SUBJECT) issues.push({ code: "subject_too_long", message: `Subject is ${subject.length} characters (max ${MAX_SUBJECT}).` });
    const First = prospect.contact.name.split(" ")[0], first = First.toLowerCase();
    const lb = body.toLowerCase();
    if (!["hi ", "hello ", "hey "].some((g) => lb.startsWith(g + first))) issues.push({ code: "no_greeting", message: `Greeting doesn't use ${First}'s name.` });
    if (!(body + subject).toLowerCase().includes(prospect.company.split(" ")[0].toLowerCase())) issues.push({ code: "not_personalized", message: "Company name not mentioned." });
    if (!usesFact(body, facts)) issues.push({ code: "no_research", message: "Email doesn't reference anything from the research." });
    const hits = SPAM.filter((w) => lb.includes(w));
    if (hits.length) issues.push({ code: "spam_phrase", message: "Spam-trigger phrases: " + hits.join(", "), values: hits });
    const allowed = facts.map((f) => f.text).concat(Object.values(offer.value_props), [offer.one_liner, offer.cta, offer.demo_url, prospect.company]).join(" ");
    const allowedNums = new Set(allowed.match(/\d+/g) || []);
    const nums = [...new Set((body.match(/\d+/g) || []).filter((n) => !allowedNums.has(n)))].sort();
    if (nums.length) issues.push({ code: "ungrounded_number", message: "Numbers not backed by research: " + nums.join(", "), values: nums });
    if (!lb.includes("no thanks") && !lb.includes("unsubscribe")) issues.push({ code: "missing_opt_out", message: "No opt-out line." });
    if (/\{[^}]*\}|\[[A-Z ]+\]/.test(body + subject)) issues.push({ code: "placeholder", message: "Unfilled placeholder in the email." });
    return { passed: issues.length === 0, issues: issues, words: words };
  }

  const api = { review, MAX_WORDS, MAX_SUBJECT };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Reviewer = api;
})(typeof window !== "undefined" ? window : globalThis);
