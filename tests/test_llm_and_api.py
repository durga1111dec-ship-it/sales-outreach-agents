import json

import httpx
import pytest
from fastapi.testclient import TestClient

from outreach import data
from outreach.llm import OpenAILLM


def fake_client(payload, status=200):
    def handler(request):
        assert request.headers["authorization"] == "Bearer test-key"
        return httpx.Response(status, json={"choices": [{"message": {"content": json.dumps(payload)}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_openai_writer_parses_valid_json():
    payload = {"subject": "S", "body": "B", "followups": [{"day": 3, "body": "x"}, {"day": 7, "body": "y"}], "facts_used": ["F1"]}
    llm = OpenAILLM("test-key", client=fake_client(payload))
    p = data.load_prospect("lumen-legal")
    out = llm.write_email(p, [], {"angle": "slow_response"}, data.load_offer())
    assert out["subject"] == "S" and [f["day"] for f in out["followups"]] == [3, 7]


@pytest.mark.parametrize("payload,status", [({"subject": "only"}, 200), ({}, 500)])
def test_openai_writer_rejects_bad_output(payload, status):
    llm = OpenAILLM("test-key", client=fake_client(payload, status))
    assert llm.write_email(data.load_prospect("lumen-legal"), [], {"angle": "x"}, data.load_offer()) is None


def test_openai_fact_picker_maps_indexes():
    llm = OpenAILLM("test-key", client=fake_client({"facts": [{"n": 1, "signal": "growth"}, {"n": 99}]}))
    cands = [{"text": "a", "source": "about"}, {"text": "b", "source": "news"}]
    assert llm.extract_facts({}, cands) == [("b", "growth")]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OUTBOX_FILE", str(tmp_path / "outbox.jsonl"))
    import importlib
    import server
    importlib.reload(server)
    return TestClient(server.app)


def test_api_full_flow(client):
    assert len(client.get("/prospects").json()) == 5
    r = client.post("/runs", json={"prospect_id": "harbor-pine-realty"}).json()
    assert r["status"] == "awaiting_approval" and r["review"]["passed"]
    run_id = r["run_id"]
    assert client.get("/outbox").json() == []
    assert client.post("/runs/%s/decision" % run_id, json={"action": "launch"}).status_code == 422
    r = client.post("/runs/%s/decision" % run_id, json={"action": "approve"}).json()
    assert r["status"] == "sent"
    assert client.get("/outbox").json()[0]["company"] == "Harbor & Pine Realty"
    assert client.post("/runs/%s/decision" % run_id, json={"action": "approve"}).status_code == 409


def test_api_errors(client):
    assert client.post("/runs", json={"prospect_id": "nope"}).status_code == 404
    assert client.get("/runs/missing").status_code == 404
    r = client.post("/runs", json={"prospect_id": "northgate-manufacturing"}).json()
    assert r["status"] == "disqualified"
    assert client.post("/runs/%s/decision" % r["run_id"], json={"action": "approve"}).status_code == 409
