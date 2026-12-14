"""LearnHarness as Drift's planning and teaching service.

LearnHarness runs unmodified as its own service (AGPL) on its own host. Drift talks to it over its
HTTP API and never copies its code. Two parts:

**Access gate.** LearnHarness has no login. Traefik puts a forward-auth middleware in front of it
that asks Drift (`GET /api/lh/gate`) about every request. The browser gets a gate cookie on the
LearnHarness host through a one-time handoff: Drift (where the browser is logged in) redirects to
`<lh>/__drift_gate?t=<one-time token>`; the gate answers that request itself with a redirect plus
`Set-Cookie` (Traefik passes non-2xx answers of the auth server through to the browser). Both
tokens are Fernet-encrypted references to the Drift session, so logging out of Drift also closes
LearnHarness. Drift's own server calls carry a service header instead.

**Sessions.** Drift creates a LearnHarness chat seeded with what it knows (subject, exam date,
material, existing topics, the learner's goal), the learner works in LearnHarness, and Drift reads
the finished plan tree back and converts it to the plan format for the normal import preview.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import DecryptionFailed, decrypt, encrypt
from app.models.base import utcnow
from app.models.document import Document
from app.models.learnharness import LhSession
from app.models.plan import Plan, PlanNode
from app.models.subject import Subject
from app.models.user import User, UserSession

GATE_PATH = "/__drift_gate"
GATE_COOKIE = "drift_lh"
SERVICE_HEADER = "x-drift-service"
HANDOFF_TTL = 120  # seconds a one-time handoff token is valid


class LearnHarnessError(RuntimeError):
    pass


class LearnHarnessOff(LearnHarnessError):
    pass


# ----------------------------------------------------------------------------- config


def public_url() -> str | None:
    url = get_settings().learnharness_url
    return url.rstrip("/") if url else None


def api_url() -> str | None:
    s = get_settings()
    url = s.learnharness_api_url or s.learnharness_url
    return url.rstrip("/") if url else None


def enabled() -> bool:
    return public_url() is not None


def chat_url(chat_id: str) -> str:
    base = public_url()
    if not base:
        raise LearnHarnessOff("LearnHarness is not configured.")
    return f"{base}/chat/{chat_id}"


# ----------------------------------------------------------------------------- gate tokens


def service_token() -> str:
    key = hashlib.sha256(f"drift:lh-service:{get_settings().secret_key}".encode()).digest()
    return hmac.new(key, b"learnharness", hashlib.sha256).hexdigest()


def is_service_request(value: str | None) -> bool:
    return bool(value) and hmac.compare_digest(value, service_token())


_used_handoffs: dict[str, float] = {}


def handoff_token(session_hash: str) -> str:
    return encrypt(f"handoff|{session_hash}|{secrets.token_urlsafe(12)}", "app")


def redeem_handoff(db: Session, token: str) -> str | None:
    """The Drift session hash for a fresh, unused handoff token, or None."""
    try:
        kind, session_hash, nonce = decrypt(token, "app", ttl=HANDOFF_TTL).split("|", 2)
    except (DecryptionFailed, ValueError):
        return None
    now = time.monotonic()
    for key, seen in list(_used_handoffs.items()):
        if now - seen > HANDOFF_TTL:
            del _used_handoffs[key]
    if kind != "handoff" or nonce in _used_handoffs or not _session_alive(db, session_hash):
        return None
    _used_handoffs[nonce] = now
    return session_hash


def gate_cookie(session_hash: str) -> str:
    return encrypt(f"gate|{session_hash}", "app")


def gate_cookie_valid(db: Session, value: str | None) -> bool:
    if not value:
        return False
    try:
        kind, session_hash = decrypt(value, "app").split("|", 1)
    except (DecryptionFailed, ValueError):
        return False
    return kind == "gate" and _session_alive(db, session_hash)


def _session_alive(db: Session, session_hash: str) -> bool:
    row = db.get(UserSession, session_hash)
    return row is not None and row.expires_at > utcnow()


def safe_next(target: str | None) -> str:
    """Only ever redirect to the LearnHarness origin."""
    base = public_url() or ""
    if target:
        parts, origin = urlsplit(target), urlsplit(base)
        if (parts.scheme, parts.netloc) == (
            origin.scheme,
            origin.netloc,
        ) and not parts.path.startswith(GATE_PATH):
            return target
    return base + "/"


def handoff_redirect(session_hash: str, target: str | None) -> str:
    query = urlencode({"t": handoff_token(session_hash), "next": safe_next(target)})
    return f"{public_url()}{GATE_PATH}?{query}"


# ----------------------------------------------------------------------------- HTTP client


def _client() -> httpx.Client:
    base = api_url()
    if not base:
        raise LearnHarnessOff("LearnHarness is not configured.")
    return httpx.Client(base_url=base, timeout=30, headers={SERVICE_HEADER: service_token()})


def _call(method: str, path: str, **kwargs: Any) -> Any:
    try:
        with _client() as client:
            r = client.request(method, path, **kwargs)
    except httpx.HTTPError as e:
        raise LearnHarnessError(f"LearnHarness is not reachable: {e}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("error") or r.text
        except ValueError:
            detail = r.text
        raise LearnHarnessError(f"LearnHarness answered {r.status_code}: {str(detail)[:300]}")
    return r.json() if r.content else None


def list_chats() -> dict[str, dict[str, Any]]:
    data = _call("GET", "/api/chats")
    return {c["id"]: c for c in (data or {}).get("chats", [])}


def get_chat(chat_id: str) -> dict[str, Any]:
    data = _call("GET", f"/api/chats/{chat_id}")
    return data.get("chat", data) if isinstance(data, dict) else {}


def _start_chat(title: str, prompt: str, kind: str) -> str:
    body: dict[str, Any] = {"title": title}
    if kind == "practice":
        body["kind"] = "practice"
    created = _call("POST", "/api/chats", json=body)
    chat_id = (created.get("chat") or created).get("id") if isinstance(created, dict) else None
    if not chat_id:
        raise LearnHarnessError("LearnHarness did not return a session id.")
    # The turn runs in the background inside LearnHarness; we do not wait for it.
    _call("POST", "/api/chat", json={"chatId": chat_id, "input": {"type": "text", "text": prompt}})
    return chat_id


# ----------------------------------------------------------------------------- seeding


def _exam(db: Session, subject: Subject) -> tuple[date | None, str | None]:
    plan = db.scalar(
        select(Plan)
        .where(Plan.subject_id == subject.id, Plan.exam_date.is_not(None))
        .order_by(Plan.exam_date)
        .limit(1)
    )
    return (plan.exam_date, plan.exam_name) if plan else (None, None)


MAX_DOCS = 40


def subject_documents(db: Session, subject: Subject, ids: list[int] | None) -> list[Document]:
    """The subject's documents to hand over: all (None), none ([]) or the chosen ones."""
    q = select(Document).where(Document.subject_id == subject.id).order_by(Document.title)
    docs = list(db.scalars(q))
    if ids is not None:
        unknown = set(ids) - {d.id for d in docs}
        if unknown:
            raise LookupError(f"Not a document of {subject.name}: {sorted(unknown)}")
        docs = [d for d in docs if d.id in set(ids)]
    return docs[:MAX_DOCS]


def _material_lines(docs: list[Document]) -> list[str]:
    """Paths when Drift's uploads are mounted into LearnHarness, else just the titles."""
    if not docs:
        return []
    root = get_settings().learnharness_docs_dir
    if not root:
        return ["", "Course material I have: " + "; ".join(d.title for d in docs) + "."]
    base = PurePosixPath(root)
    return [
        "",
        "Course material (PDFs you can read; use them where they help and cite pages):",
        *(f"- {d.title}: {base / d.path}" for d in docs),
    ]


def plan_prompt(db: Session, subject: Subject, goal: str, docs: list[Document]) -> str:
    exam_date, exam_name = _exam(db, subject)
    lines = [f"I am studying **{subject.name}** and want a study plan for it."]
    if exam_date:
        days = (exam_date - date.today()).days
        lines.append(
            f"Exam{f' ({exam_name})' if exam_name else ''}: {exam_date.isoformat()}, {days} days from today."
        )
    if goal.strip():
        lines += ["", f"My goal: {goal.strip()}"]
    if subject.description.strip():
        lines += ["", f"About the course: {subject.description.strip()}"]
    lines += _material_lines(docs)
    topics = db.scalars(
        select(PlanNode.title)
        .join(Plan)
        .where(Plan.subject_id == subject.id, PlanNode.archived.is_(False))
        .order_by(PlanNode.sort_order)
    ).all()
    if topics:
        lines += [
            "",
            "Topics already in my plan (keep, refine or restructure them): "
            + "; ".join(topics[:80])
            + ".",
        ]
    lines += [
        "",
        "Find out what I already know, then build the plan map. The map goes back into my study app "
        "(Drift) as a dependency plan, so keep node titles short and the edges honest.",
    ]
    return "\n".join(lines)


def learn_prompt(node: PlanNode, kind: str, docs: list[Document]) -> str:
    plan = node.plan
    subject = plan.subject.name if plan and plan.subject else ""
    lines = [
        f"{'Practise' if kind == 'practice' else 'Teach me'} **{node.title}**"
        + (f" ({subject}, plan “{plan.title}”)" if plan else "")
        + "."
    ]
    if node.description.strip():
        lines += ["", node.description.strip()]
    if node.objectives:
        lines += ["", "Objectives:"] + [f"- {o}" for o in node.objectives]
    prereqs = [p.prerequisite.title for p in node.prerequisites if p.prerequisite is not None]
    if prereqs:
        lines += ["", "It builds on: " + "; ".join(prereqs) + "."]
    if node.note and node.note.content.strip():
        lines += ["", "My notes so far:", node.note.content.strip()[:4000]]
    return "\n".join(lines + _material_lines(docs))


def start_session(
    db: Session,
    user: User,
    *,
    kind: str,
    subject: Subject | None = None,
    node: PlanNode | None = None,
    goal: str = "",
    document_ids: list[int] | None = None,
) -> LhSession:
    if not enabled():
        raise LearnHarnessOff("LearnHarness is not configured.")
    if kind == "plan":
        if subject is None:
            raise LearnHarnessError("A plan session needs a subject.")
        title = f"{subject.name}: study plan"
        prompt = plan_prompt(db, subject, goal, subject_documents(db, subject, document_ids))
    else:
        if node is None:
            raise LearnHarnessError("A learning session needs a topic.")
        subject = node.plan.subject
        title = f"{subject.name}: {node.title}" if subject else node.title
        docs = subject_documents(db, subject, document_ids) if subject else []
        prompt = learn_prompt(node, kind, docs)
        if goal.strip():
            prompt += f"\n\nWhat I want from this session: {goal.strip()}"
    chat_id = _start_chat(title[:200], prompt, kind)
    row = LhSession(
        user_id=user.id,
        chat_id=chat_id,
        kind=kind,
        subject_id=subject.id if subject else None,
        node_id=node.id if node else None,
        title=title[:200],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# ----------------------------------------------------------------------------- status + plan


@dataclass
class LiveState:
    reachable: bool
    phase: str | None = None
    busy: bool = False
    waiting_for_you: bool = False
    node_count: int = 0


def live_states(rows: list[LhSession]) -> dict[str, LiveState]:
    if not rows:
        return {}
    try:
        chats = list_chats()
    except LearnHarnessError:
        return {r.chat_id: LiveState(reachable=False) for r in rows}
    out = {}
    for r in rows:
        c = chats.get(r.chat_id)
        if c is None:
            out[r.chat_id] = LiveState(reachable=False)
            continue
        state = LiveState(
            reachable=True,
            phase=c.get("phase"),
            busy=bool(c.get("busy")),
            waiting_for_you=bool(c.get("pendingQuestion") or c.get("pendingProblem")),
        )
        if r.kind == "plan" and r.imported_plan_id is None and not state.busy:
            # The list has no tree; read it for plan sessions still waiting to be imported.
            try:
                state.node_count = len((get_chat(r.chat_id).get("tree") or {}).get("nodes", []))
            except LearnHarnessError:
                pass
        out[r.chat_id] = state
    return out


def _slug(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:120] or fallback


def tree_to_plan(
    tree: dict[str, Any],
    *,
    title: str,
    subject: str | None,
    chat_id: str,
    exam: tuple[date | None, str | None] = (None, None),
) -> dict[str, Any]:
    """LearnHarness plan tree → Drift plan format (see docs/plan-format.md)."""
    nodes_in = tree.get("nodes") or []
    if not nodes_in:
        raise LearnHarnessError("This session has no plan map yet.")
    ids: dict[str, str] = {}
    for i, n in enumerate(nodes_in):
        slug = _slug(str(n.get("id", "")), f"topic-{i + 1}")
        while slug in ids.values():
            slug = f"{slug}-{i + 1}"[:120]
        ids[str(n.get("id"))] = slug
    prereqs: dict[str, list[str]] = {slug: [] for slug in ids.values()}
    for e in tree.get("edges") or []:
        src, dst = ids.get(str(e.get("from"))), ids.get(str(e.get("to")))
        if src and dst and src != dst and src not in prereqs[dst]:
            prereqs[dst].append(src)
    plan: dict[str, Any] = {
        "schemaVersion": 1,
        "id": _slug(f"lh-{chat_id}", "lh-plan"),
        "title": title,
        "subject": subject,
        "description": "Built with LearnHarness after a short probe of what you already know.",
        "meta": {"generatedBy": "learnharness", "learnharnessChat": chat_id},
        "nodes": [
            {
                "id": ids[str(n.get("id"))],
                "title": str(n.get("title") or n.get("id"))[:200],
                "description": str(n.get("summary") or ""),
                "prerequisites": prereqs[ids[str(n.get("id"))]],
            }
            for n in nodes_in
        ],
    }
    if exam[0]:
        plan["exam"] = {"date": exam[0].isoformat(), "name": exam[1]}
    return plan


def session_plan(db: Session, row: LhSession) -> dict[str, Any]:
    if row.kind != "plan":
        raise LearnHarnessError("Only plan sessions produce a plan.")
    chat = get_chat(row.chat_id)
    subject = db.get(Subject, row.subject_id) if row.subject_id else None
    return tree_to_plan(
        chat.get("tree") or {},
        title=f"{subject.name} (LearnHarness)" if subject else row.title,
        subject=subject.name if subject else None,
        chat_id=row.chat_id,
        exam=_exam(db, subject) if subject else (None, None),
    )
