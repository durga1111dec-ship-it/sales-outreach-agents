<p align="center">
  <img src="docs/images/banner.svg" alt="Sales Outreach Agents" width="100%">
</p>

<p align="center">
  <a href="https://durga1111dec-ship-it.github.io/sales-outreach-agents/"><img alt="Live demo" src="https://img.shields.io/badge/demo-live-f5a524?style=for-the-badge"></a>
  <a href="https://github.com/durga1111dec-ship-it/sales-outreach-agents/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/durga1111dec-ship-it/sales-outreach-agents/tests.yml?branch=main&label=tests&style=for-the-badge"></a>
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-multi--agent-1C3C3C?style=for-the-badge">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-7c8cff?style=for-the-badge">
</p>

<p align="center">
  <b>A team of AI agents that researches a company, decides if it's worth contacting, writes a personalized email and follow-ups, checks its own work — and never sends anything without a human's approval.</b><br>
  <a href="https://durga1111dec-ship-it.github.io/sales-outreach-agents/">Try the live demo</a> ·
  <a href="#-run-it">Run it</a> ·
  <a href="#-hire-me">Hire me</a>
</p>

---

## 🤖 The agents

| Agent | Job | Guardrail |
|---|---|---|
| 🔎 **Researcher** | Reads the company's pages (about, careers, reviews, news) and pulls out buying signals: slow lead response, missed calls, intake hiring, lead volume, growth. | Every fact is a sentence that really exists on the site. The LLM may only *select*, never invent. |
| 📊 **Analyst** | Scores fit (industry, size, signals) out of 100 and picks the strongest angle. | Poor-fit companies stop here, so no email is written for them. |
| ✍️ **Writer** | Writes the subject, a short email that quotes real research, and day-3 and day-7 follow-ups. | Works offline with rules, or with OpenAI when a key is set. |
| 🧐 **Reviewer** | Checks length, subject, greeting, personalization, research use, spam phrases, **invented numbers**, opt-out line and placeholders. | Failed drafts go back to the Writer with feedback (max 2 revisions). |
| 🙋 **Human** | Approves, edits or rejects. Human edits are re-reviewed but never silently rewritten. | Built on LangGraph `interrupt()`, so the graph pauses until a person decides. |
| 📤 **Sender** | Queues the approved email and schedules the follow-ups. | Only reachable through an explicit "approve". |

<p align="center"><img src="docs/images/outreach-run.png" alt="Agents researching Harbor & Pine Realty and drafting an email" width="100%"></p>

## 🧭 The graph

```mermaid
flowchart LR
    S([Start]) --> R[Researcher]
    R --> Q{Analyst<br/>fit score}
    Q -->|not a fit| X([Stop - no email])
    Q -->|qualified| W[Writer]
    W --> V{Reviewer}
    V -->|issues, < 2 revisions| W
    V -->|passed| H[/Human approval<br/>interrupt/]
    H -->|edit| V
    H -->|reject| Z([End - nothing sent])
    H -->|approve| O[Sender<br/>email + follow-ups]
```

## ✨ Highlights

- **Real multi-agent orchestration** with LangGraph: shared typed state, conditional routing, a self-correcting critic loop and a checkpointed human-in-the-loop pause.
- **Grounded personalization.** Hooks quote the prospect's own reviews, job posts and news, so there's no made-up flattery.
- **No hallucinated claims.** Any number in an email must appear in the research or the offer, otherwise the Reviewer blocks it.
- **Safe by design.** Nothing is sent without approval, bad-fit leads are filtered out, every email has an opt-out line, and the outbox is dry-run by default.
- **Works without an API key.** Offline mode is fully deterministic, which makes it perfect for tests and demos. Add `OPENAI_API_KEY` to have an LLM do the research and writing, and the same guardrails still apply.
- **The offer lives in config.** Edit `data/offer.json` (product, value props, CTA, target industries) to point the agents at a different business.

## 🚀 Run it

```bash
pip install -r requirements.txt

python -m outreach harbor-pine-realty        # CLI: watch the agents, then approve or reject
uvicorn server:app --port 8000               # REST API + demo at http://localhost:8000
```

| Endpoint | What it does |
|---|---|
| `POST /runs` `{"prospect_id": "..."}` | Runs the agents until they need human approval |
| `GET /runs/{id}` | State, draft, review results and the full agent trace |
| `POST /runs/{id}/decision` `{"action": "approve" \| "edit" \| "reject"}` | Resumes the graph |
| `GET /outbox` | Approved emails and scheduled follow-ups |

Optional: copy `.env.example` to `.env` and set `OPENAI_API_KEY`. Keys are never committed.

## ✅ Tests

```bash
pip install -r requirements-dev.txt && playwright install chromium
python -m pytest -q
```

**35 tests**, run on every push:

- **Grounding:** research is verbatim from the site, and an LLM can't add facts.
- **Reviewer rules:** every rule is covered, numbers from the research are allowed and invented stats are blocked.
- **Graph paths:** critic loop, capped revisions with a stubborn LLM, approve, reject, human edits that are re-reviewed rather than rewritten, and the disqualified path.
- **Safety:** the outbox stays empty until a human approves.
- **API and LLM:** the REST API flow, and the OpenAI client with mocked responses (valid, malformed, server error).
- **Browser:** the demo runs in headless Chromium, and the JS reviewer gives exactly the same results as the Python one.

## 🗂️ Layout

```
outreach/agents.py   researcher, analyst, writer, reviewer (offline + LLM paths)
outreach/graph.py    LangGraph workflow with interrupt-based human approval
outreach/llm.py      optional OpenAI layer with output validation
server.py            FastAPI REST API
data/                sample prospects (fictional) + offer config
web/ · build.py      demo page, built from recorded offline runs
tests/               pytest + Playwright
```

## 💼 Hire me

I'm **Durga Kishor**, an Agentic AI engineer working with LangGraph, RAG and multi-agent systems. I build AI agents that find, qualify and respond to leads for real businesses.

[![LinkedIn](https://img.shields.io/badge/LinkedIn-durga1111-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/durga1111)
[![Portfolio](https://img.shields.io/badge/More_projects-GitHub-181717?style=for-the-badge&logo=github)](https://github.com/durga1111dec-ship-it)

---

<sub>Sample companies are fictional. MIT License © 2026 Durga Kishor</sub>
