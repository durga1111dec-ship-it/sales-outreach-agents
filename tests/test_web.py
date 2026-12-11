"""Demo page: JS reviewer parity with Python, and end-to-end UI in headless Chromium."""
import json
import os
import subprocess

import pytest

from build import build_html
from outreach import agents, data

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OFFER = data.load_offer()
SHOTS = os.path.join(ROOT, "tests", "screenshots")


def drafts():
    out = []
    for pid in ["harbor-pine-realty", "brightline-hvac", "lumen-legal", "copperleaf-marketing"]:
        p = data.load_prospect(pid)
        facts = agents.research(p)
        fit = agents.qualify(p, facts, OFFER)
        d = agents.write(p, facts, fit, OFFER)
        for body in [d["body"], d["body"] + " guaranteed!! 99", d["body"].replace("no thanks", "ok"),
                     "Hello\n\n{x}", d["body"] + " word" * 50]:
            out.append({"prospect": p, "facts": facts, "draft": {"subject": d["subject"], "body": body}})
    return out


def test_js_reviewer_matches_python():
    cases = drafts()
    node = ("const R=require(process.argv[1]+'/web/reviewer.js');const fs=require('fs');"
            "const c=JSON.parse(fs.readFileSync(0,'utf8'));const o=JSON.parse(c.offer);"
            "process.stdout.write(JSON.stringify(c.cases.map(x=>R.review(x.draft,x.prospect,x.facts,o))));")
    res = subprocess.run(["node", "-e", node, ROOT], input=json.dumps({"cases": cases, "offer": json.dumps(OFFER)}),
                         capture_output=True, text=True, check=True)
    js = json.loads(res.stdout)
    for c, j in zip(cases, js):
        py = agents.review(c["draft"], c["prospect"], c["facts"], OFFER)
        assert j == py


pw = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    path = os.path.join(ROOT, "docs", "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_html())
    os.makedirs(SHOTS, exist_ok=True)
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
        pg.goto("file://" + path)
        pg.evaluate("window.__fastDemo = true")
        pg.errors = errors
        yield pg
        b.close()


def run_company(pg, pid):
    pg.click('#pick button[data-id="%s"]' % pid)
    pg.click("#runBtn")


def test_run_shows_trace_research_and_clean_draft(page):
    run_company(page, "harbor-pine-realty")
    page.wait_for_selector("#draftUi:not([hidden])")
    log = page.inner_text("#log")
    for agent in ["Researcher", "Analyst", "Writer", "Reviewer"]:
        assert agent in log
    assert "Found 1 issue" in log and "Passed all checks" in log
    assert page.locator(".fact").count() == 5
    assert page.locator("#checks li.fail").count() == 0
    assert page.is_enabled("#approveBtn")
    page.screenshot(path=os.path.join(SHOTS, "outreach-run.png"), full_page=True)


def test_bad_edit_blocks_approval_until_fixed(page):
    body = page.input_value("#body")
    page.fill("#body", body + "\n\nResults guaranteed!!")
    assert page.locator('#checks li.fail[data-code="spam_phrase"]').count() == 1
    assert page.is_disabled("#approveBtn")
    page.fill("#body", body)
    assert page.is_enabled("#approveBtn")


def test_approve_queues_with_followups(page):
    page.click("#approveBtn")
    text = page.inner_text("#outbox")
    assert "megan@harborpinerealty.example" in text and "2026-12-17" in text
    assert page.is_disabled("#body")


def test_reject_flow(page):
    run_company(page, "brightline-hvac")
    page.wait_for_selector("#draftUi:not([hidden])")
    page.click("#rejectBtn")
    assert "Nothing was sent" in page.inner_text("#editNote")
    assert not page.locator("#outbox.show").count()


def test_disqualified_company(page):
    run_company(page, "northgate-manufacturing")
    page.wait_for_function("document.getElementById('draftEmpty').textContent.includes('not a fit') || document.getElementById('draftEmpty').textContent.includes(\"isn't a fit\")")
    assert page.locator("#draftUi[hidden]").count() == 1
    assert "Not a fit" in page.inner_text("#fitBox")


def test_mobile_layout(page):
    page.set_viewport_size({"width": 390, "height": 844})
    run_company(page, "lumen-legal")
    page.wait_for_selector("#draftUi:not([hidden])")
    assert page.evaluate("document.documentElement.scrollWidth") <= 392
    page.screenshot(path=os.path.join(SHOTS, "outreach-mobile.png"), full_page=True)
    page.set_viewport_size({"width": 1280, "height": 900})


def test_no_js_errors(page):
    assert page.errors == []
