"""Phase 2: LearnHarness as a service (gate, sessions, plan round trip). LearnHarness is faked."""

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services import learnharness as lh
from tests.conftest import load_fixture

LH = "https://lh.example.test"


class FakeLearnHarness:
    def __init__(self):
        self.chats: dict[str, dict] = {}
        self.inputs: list[dict] = []
        self.service_headers: list[str | None] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.service_headers.append(request.headers.get(lh.SERVICE_HEADER))
        path = request.url.path
        if request.method == "POST" and path == "/api/chats":
            body = json.loads(request.content)
            cid = f"chat_{len(self.chats) + 1}"
            self.chats[cid] = {
                "id": cid,
                "title": body["title"],
                "kind": body.get("kind"),
                "phase": None,
                "tree": None,
            }
            return httpx.Response(200, json={"chat": {"id": cid}})
        if request.method == "POST" and path == "/api/chat":
            self.inputs.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})
        if request.method == "GET" and path == "/api/chats":
            listed = [
                {
                    "id": c["id"],
                    "phase": c["phase"],
                    "busy": False,
                    "pendingQuestion": c["phase"] == "probe",
                }
                for c in self.chats.values()
            ]
            return httpx.Response(200, json={"chats": listed})
        if request.method == "GET" and path.startswith("/api/chats/"):
            return httpx.Response(200, json={"chat": self.chats[path.rsplit("/", 1)[1]]})
        return httpx.Response(404, json={"error": "nope"})


@pytest.fixture
def fake_lh(monkeypatch: pytest.MonkeyPatch):
    from app.core import config

    monkeypatch.setenv("LEARNHARNESS_URL", LH + "/")
    config.get_settings.cache_clear()
    fake = FakeLearnHarness()
    real_client = lh._client

    def client():
        c = real_client()
        return httpx.Client(
            base_url=c.base_url, headers=c.headers, transport=httpx.MockTransport(fake.handler)
        )

    monkeypatch.setattr(lh, "_client", client)
    lh._used_handoffs.clear()
    yield fake


def _plan(client: TestClient) -> dict:
    r = client.post("/api/plans/import", json={"content": load_fixture("signals_v1.json")})
    assert r.status_code == 200, r.text
    return client.get(f"/api/plans/{r.json()['plan_id']}").json()


def test_off_by_default(auth_client: TestClient):
    assert auth_client.get("/api/lh/status").json() == {"enabled": False, "url": None}
    assert auth_client.get("/api/lh/sessions").json() == []
    r = auth_client.post("/api/lh/sessions", json={"kind": "plan", "subject_id": 1})
    assert r.status_code == 503


def test_plan_session_round_trip(fake_lh: FakeLearnHarness, auth_client: TestClient):
    plan = _plan(auth_client)
    sid = plan["subject_id"]
    assert auth_client.get("/api/lh/status").json() == {"enabled": True, "url": LH}

    r = auth_client.post(
        "/api/lh/sessions", json={"kind": "plan", "subject_id": sid, "goal": "Pass with a 2"}
    )
    assert r.status_code == 201, r.text
    session = r.json()
    assert session["url"] == f"{LH}/chat/chat_1"
    seed = fake_lh.inputs[0]["input"]["text"]
    assert "Pass with a 2" in seed and "Topics already in my plan" in seed
    assert all(h == lh.service_token() for h in fake_lh.service_headers)

    fake_lh.chats["chat_1"]["phase"] = "probe"
    listed = auth_client.get(f"/api/lh/sessions?subject_id={sid}").json()
    assert listed[0]["waiting_for_you"] is True and listed[0]["node_count"] == 0
    assert auth_client.get(f"/api/lh/sessions/{session['id']}/plan").status_code == 409

    fake_lh.chats["chat_1"].update(
        phase="teach",
        tree={
            "nodes": [
                {"id": "fourier-basics", "title": "Fourier basics", "summary": "Periodic signals."},
                {"id": "parseval", "title": "Parseval"},
                {"id": "Odd Id!", "title": "Odd id"},
            ],
            "edges": [
                {"from": "fourier-basics", "to": "parseval"},
                {"from": "parseval", "to": "Odd Id!"},
            ],
            "version": 3,
        },
    )
    assert auth_client.get(f"/api/lh/sessions?subject_id={sid}").json()[0]["node_count"] == 3

    content = auth_client.get(f"/api/lh/sessions/{session['id']}/plan").json()["content"]
    converted = json.loads(content)
    assert [n["id"] for n in converted["nodes"]] == ["fourier-basics", "parseval", "odd-id"]
    assert converted["nodes"][1]["prerequisites"] == ["fourier-basics"]
    assert converted["nodes"][2]["prerequisites"] == ["parseval"]

    # The converted plan passes Drift's own import preview and imports as a new plan.
    preview = auth_client.post(
        "/api/plans/import/preview", json={"content": content, "subject_id": sid}
    ).json()
    assert preview["ok"], preview["issues"]
    imported = auth_client.post(
        "/api/plans/import", json={"content": content, "subject_id": sid}
    ).json()
    r = auth_client.post(
        f"/api/lh/sessions/{session['id']}/imported", json={"plan_id": imported["plan_id"]}
    )
    assert r.status_code == 204
    assert auth_client.get("/api/lh/sessions").json()[0]["imported_plan_id"] == imported["plan_id"]


def test_learn_session_seeds_topic(fake_lh: FakeLearnHarness, auth_client: TestClient):
    plan = _plan(auth_client)
    node = plan["nodes"][1]
    r = auth_client.post("/api/lh/sessions", json={"kind": "practice", "node_id": node["id"]})
    assert r.status_code == 201, r.text
    assert fake_lh.chats["chat_1"]["kind"] == "practice"
    assert node["title"] in fake_lh.inputs[0]["input"]["text"]
    assert auth_client.get(f"/api/lh/sessions?node_id={node['id']}").json()[0]["kind"] == "practice"
    assert (
        auth_client.post("/api/lh/sessions", json={"kind": "learn", "node_id": 999999}).status_code
        == 404
    )


def test_sessions_hand_over_chosen_documents(
    fake_lh: FakeLearnHarness, auth_client: TestClient, db_session, monkeypatch
):
    from app.core import config
    from app.models.document import Document

    plan = _plan(auth_client)
    sid, node = plan["subject_id"], plan["nodes"][1]
    docs = [
        Document(
            subject_id=sid,
            filename=f"{name}.pdf",
            title=name,
            path=f"{sid}/{name}.pdf",
            sha256=name * 8,
            size_bytes=1,
            page_count=1,
        )
        for name in ("Lecture notes", "Old exam")
    ]
    db_session.add_all(docs)
    db_session.commit()
    notes, old = docs

    def seed(body: dict) -> str:
        r = auth_client.post("/api/lh/sessions", json=body)
        assert r.status_code == 201, r.text
        return fake_lh.inputs[-1]["input"]["text"]

    # Without the mount: titles only, all documents by default.
    text = seed({"kind": "plan", "subject_id": sid})
    assert "Course material I have: Lecture notes; Old exam." in text

    monkeypatch.setenv("LEARNHARNESS_DOCS_DIR", "/drift-docs")
    config.get_settings.cache_clear()
    text = seed({"kind": "learn", "node_id": node["id"]})
    assert f"- Lecture notes: /drift-docs/{sid}/Lecture notes.pdf" in text
    assert f"- Old exam: /drift-docs/{sid}/Old exam.pdf" in text

    # A chosen subset leaves the others out entirely; [] hands over none.
    text = seed({"kind": "learn", "node_id": node["id"], "document_ids": [old.id]})
    assert "Old exam" in text and "Lecture notes" not in text
    text = seed({"kind": "plan", "subject_id": sid, "document_ids": []})
    assert "Course material" not in text

    # Documents of another subject are refused.
    other = auth_client.post("/api/subjects", json={"name": "Other"}).json()["id"]
    r = auth_client.post(
        "/api/lh/sessions", json={"kind": "plan", "subject_id": other, "document_ids": [notes.id]}
    )
    assert r.status_code == 422


def test_unreachable_learnharness_is_reported(fake_lh, auth_client: TestClient, monkeypatch):
    plan = _plan(auth_client)

    def down(request):
        raise httpx.ConnectError("refused")

    real = lh._client
    monkeypatch.setattr(
        lh, "_client", lambda: httpx.Client(base_url=LH, transport=httpx.MockTransport(down))
    )
    r = auth_client.post(
        "/api/lh/sessions", json={"kind": "plan", "subject_id": plan["subject_id"]}
    )
    assert r.status_code == 502 and "not reachable" in r.json()["detail"]
    monkeypatch.setattr(lh, "_client", real)


# ----------------------------------------------------------------------------- gate


def _gate(client: TestClient, uri: str = "/", cookie: str | None = None, **headers):
    h = {
        "x-forwarded-host": "lh.example.test",
        "x-forwarded-proto": "https",
        "x-forwarded-uri": uri,
        **headers,
    }
    cookies = {lh.GATE_COOKIE: cookie} if cookie else {}
    return client.get("/api/lh/gate", headers=h, cookies=cookies, follow_redirects=False)


def test_gate_flow(fake_lh, client: TestClient):
    # Anonymous page load on the LearnHarness host -> Drift handoff.
    r = _gate(client, "/chat/chat_1", accept="text/html")
    assert r.status_code == 302 and "/api/lh/handoff?next=" in r.headers["location"]
    # Anonymous API call -> 401, no redirect.
    assert _gate(client, "/api/chats").status_code == 401
    # Drift's own server calls pass with the service header.
    assert _gate(client, "/api/chats", **{lh.SERVICE_HEADER: lh.service_token()}).status_code == 204
    assert _gate(client, "/api/chats", **{lh.SERVICE_HEADER: "wrong"}).status_code == 401

    # Handoff without a Drift session -> Drift login, which comes back to the handoff.
    r = client.get("/api/lh/handoff", params={"next": f"{LH}/chat/chat_1"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith(
        "/login?next=%2Fapi%2Flh%2Fhandoff"
    )

    assert client.post("/api/auth/login", json={"password": "test-password"}).status_code == 200
    r = client.get("/api/lh/handoff", params={"next": f"{LH}/chat/chat_1"}, follow_redirects=False)
    target = urlsplit(r.headers["location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == f"{LH}{lh.GATE_PATH}"
    query = parse_qs(target.query)
    assert query["next"] == [f"{LH}/chat/chat_1"]

    # The gate redeems the one-time token: redirect + gate cookie.
    uri = f"{lh.GATE_PATH}?{target.query}"
    r = _gate(client, uri)
    assert r.status_code == 302 and r.headers["location"] == f"{LH}/chat/chat_1"
    cookie = r.cookies.get(lh.GATE_COOKIE)
    assert cookie and "HttpOnly" in r.headers["set-cookie"]
    assert _gate(client, uri).status_code == 403, "handoff tokens are single-use"

    client.cookies.delete(lh.GATE_COOKIE)  # the test client kept it; send it explicitly instead
    assert _gate(client, "/api/chats", cookie=cookie).status_code == 204
    assert _gate(client, "/api/chats", cookie="garbage").status_code == 401

    # Logging out of Drift closes LearnHarness too.
    client.post("/api/auth/logout")
    assert _gate(client, "/api/chats", cookie=cookie).status_code == 401


def test_handoff_never_redirects_elsewhere(fake_lh, auth_client: TestClient):
    r = auth_client.get(
        "/api/lh/handoff", params={"next": "https://evil.example/x"}, follow_redirects=False
    )
    assert parse_qs(urlsplit(r.headers["location"]).query)["next"] == [f"{LH}/"]


def test_gate_uses_public_url_for_the_handoff(fake_lh, client: TestClient, monkeypatch):
    from app.core import config

    monkeypatch.setenv("PUBLIC_URL", "https://study.example.test/")
    config.get_settings.cache_clear()
    r = _gate(client, "/chat/chat_1", accept="text/html")
    assert r.headers["location"].startswith("https://study.example.test/api/lh/handoff?next=")
