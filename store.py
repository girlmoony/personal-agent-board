"""Local message board. Callers choose an actor; this module never runs a task."""

from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time


from roster import AGENTS

ACTORS = ("me", *AGENTS)
STATUSES = ("queued", "doing", "blocked", "done", "cancelled")
_FIELDS = {
    "message": {"text", "to", "reply_to", "task_id"},
    "task": {"title", "text", "to", "parent_id", "worker", "status"},
    "update": {"task_id", "status", "text"},
    "request": {"text", "task_id", "to"},
    "decision": {"reply_to", "status", "text"},
}
_INVALID = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    owner TEXT NOT NULL,
    worker TEXT NOT NULL,
    parent_id INTEGER REFERENCES tasks(id),
    status TEXT NOT NULL,
    created INTEGER NOT NULL,
    updated INTEGER NOT NULL,
    last TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    actor TEXT NOT NULL,
    "to" TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    title TEXT NOT NULL,
    task_id INTEGER REFERENCES tasks(id),
    reply_to INTEGER REFERENCES events(id),
    status TEXT NOT NULL,
    worker TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS single_decision ON events(reply_to)
    WHERE kind = 'decision';
"""


def _text(raw, label, limit, required=False, *, multiline=False):
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raise ValueError(f"{label}必须是文字。")
    raw = raw.replace("\r\n", "\n")
    if _INVALID.search(raw) or (not multiline and ("\n" in raw or "\t" in raw)):
        raise ValueError(f"{label}包含不支持的控制字符。")
    if len(raw) > limit:
        raise ValueError(f"{label}不能超过 {limit} 个字符。")
    value = raw.strip()
    if required and not value:
        raise ValueError(f"{label}不能为空。")
    return value


def _lookup(db, table, number):
    # table is supplied only by the fixed call sites below.
    name = "任务" if table == "tasks" else "消息"
    if type(number) is not int or not 1 <= number < 2**63:
        raise ValueError(f"{name}编号必须是正整数。")
    row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (number,)).fetchone()
    if row is None:
        raise ValueError(f"找不到编号为 {number} 的{name}。")
    return row


class Board:
    """One connection per operation lets the web server and local clients coexist."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def snapshot(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            return {
                "events": [dict(row) for row in db.execute("SELECT * FROM events ORDER BY id")],
                "tasks": [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY id")],
                "now": int(time.time()),
            }

    def post(self, actor, payload):
        if actor not in ACTORS or not isinstance(payload, dict):
            raise ValueError("发言人或消息格式无效。")
        kind = payload.get("kind")
        if not isinstance(kind, str) or kind not in _FIELDS:
            raise ValueError("请选择有效的消息类型。")
        if set(payload) - _FIELDS[kind] - {"kind"}:
            raise ValueError("消息含有该类型不支持的字段。")
        text = _text(payload.get("text"), "正文", 8000,
                     required=kind in ("message", "update", "request"), multiline=True)
        with closing(self._connect()) as db, db:
            # Serialize validation, mutation and the corresponding event in one transaction.
            db.execute("BEGIN IMMEDIATE")
            ts = int(time.time())
            to = payload.get("to", "me" if kind == "request" else "all")
            if to not in (*ACTORS, "all"):
                raise ValueError("收件人无效。")
            reply_id = payload.get("reply_to")
            task_id = payload.get("task_id")
            status = payload.get("status", "")
            if reply_id is not None or kind == "decision":
                original = _lookup(db, "events", reply_id)
                if task_id is None:
                    task_id = original["task_id"]
                elif original["task_id"] is not None and task_id != original["task_id"]:
                    raise ValueError("回复与原消息所属的任务不一致。")

            if kind == "task":
                if to not in AGENTS:
                    raise ValueError("请为任务指定一名主 Agent。")
                title = _text(payload.get("title"), "任务标题", 120, True)
                worker = _text(payload.get("worker"), "子 Agent 名称", 50)
                parent_id = payload.get("parent_id")
                status = payload.get("status", "queued")
                if status != "queued" and not (status == "doing" and actor == to):
                    raise ValueError("新任务默认排队，只有负责人可以直接开始。")
                if parent_id is not None:
                    parent = _lookup(db, "tasks", parent_id)
                if worker and (parent_id is None or parent["owner"] != to or actor not in ("me", to)):
                    raise ValueError("子 Agent 必须由本人或所属负责人登记，并关联同一负责人的父任务。")
                task_id = db.execute(
                    """INSERT INTO tasks(title, text, owner, worker, parent_id, status, created, updated)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (title, text, to, worker, parent_id, status, ts, ts),
                ).lastrowid

            task = _lookup(db, "tasks", task_id) if task_id is not None or kind == "update" else None
            if kind == "update":
                if actor not in ("me", task["owner"]):
                    raise ValueError("只有任务负责人或本人可以更新该任务。")
                if status not in STATUSES:
                    raise ValueError("任务状态无效。")
                db.execute("UPDATE tasks SET status=?, updated=?, last=? WHERE id=?",
                           (status, ts, text, task_id))
            elif kind == "request":
                if actor not in AGENTS or to != "me":
                    raise ValueError("只有 Agent 可以向本人提请审批。")
            elif kind == "decision":
                if actor != "me" or original["kind"] != "request":
                    raise ValueError("只有本人可以对审批请求作决定。")
                if status not in ("approved", "rejected"):
                    raise ValueError("请选择同意或拒绝。")
                if db.execute("SELECT 1 FROM events WHERE kind='decision' AND reply_to=?", (reply_id,)).fetchone():
                    raise ValueError("该请求已有决定，请勿重复审批。")
                to = original["actor"]
            event = {
                "ts": ts, "actor": actor, "to": to, "kind": kind, "text": text,
                "title": task["title"] if task else "", "task_id": task_id,
                "reply_to": reply_id, "status": status, "worker": task["worker"] if task else "",
            }
            event["id"] = db.execute(
                """INSERT INTO events(ts, actor, "to", kind, text, title, task_id, reply_to, status, worker)
                   VALUES (:ts, :actor, :to, :kind, :text, :title, :task_id, :reply_to, :status, :worker)""",
                event,
            ).lastrowid
            return event
