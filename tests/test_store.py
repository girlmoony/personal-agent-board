"""Persistence, workflow, validation, and transactional behavior."""
from concurrent.futures import ThreadPoolExecutor

if __package__:
    from ._support import BoardCase
else:
    from _support import BoardCase


class StoreTests(BoardCase):
    def setUp(self):
        super().setUp()
        self.Board = self.load("store").Board
        self.board = self.Board(self.db)

    def emit(self, actor, kind, **fields):
        return self.board.post(actor, dict(kind=kind, **fields))

    def test_multiline_and_persistence(self):
        self.assertEqual(self.board.snapshot()["events"], [])
        msg = self.emit("me", "message", text="示例 📣\r\nRelease '01'")
        self.assertEqual(msg["text"], "示例 📣\nRelease '01'")
        self.assertEqual(msg["to"], "all")
        reply = self.emit("codex", "message", text="Ready", reply_to=msg["id"], to="me")
        self.assertEqual(reply["reply_to"], msg["id"])
        self.assertEqual(self.Board(self.db).snapshot()["events"], [msg, reply])

    def test_worker_progress_and_replies(self):
        task = self.emit("me", "task", title="Main", to="gemini", text="Details")
        self.assertEqual(task["status"], "queued")
        self.emit("gemini", "update", task_id=task["task_id"], status="doing", text="Starting")
        sub = self.emit("gemini", "task", to="gemini", title="Review", worker="Research",
                        status="doing", parent_id=task["task_id"])
        for status in ("blocked", "doing", "done", "queued", "cancelled", "doing", "done"):
            ev = self.emit("gemini", "update", task_id=sub["task_id"], status=status, text=status)
            self.assertEqual(ev["worker"], "Research")
        reply = self.emit("claude", "message", text="Checked", reply_to=sub["id"])
        self.assertEqual(reply["task_id"], sub["task_id"])
        self.emit("me", "update", task_id=task["task_id"], status="done", text="Verified")
        main, child = self.board.snapshot()["tasks"]
        self.assertEqual((main["status"], main["last"], main["text"]), ("done", "Verified", "Details"))
        self.assertEqual((child["status"], child["parent_id"]), ("done", main["id"]))

    def test_invalid_posts_leave_no_changes(self):
        task = self.emit("codex", "task", title="Main", to="codex")
        request = self.emit("gemini", "request", text="Review?")
        before = self.board.snapshot()
        invalid = [
            ("unknown", {"kind": "message", "text": "x"}),
            ("me", {"kind": [], "text": "x"}),
            ("codex", {"kind": "message", "actor": "me", "text": "x"}),
            ("claude", {"kind": "message", "text": "x", "to": "unknown"}),
            ("claude", {"kind": "message", "text": "x", "task_id": True}),
            ("codex", {"kind": "message", "text": "x", "task_id": 2**64}),
            ("claude", {"kind": "message", "text": "x", "reply_to": -3}),
            ("claude", {"kind": "message", "text": "x", "reply_to": 99}),
            ("me", {"kind": "request", "text": "x"}),
            ("codex", {"kind": "request", "text": "x", "to": "claude"}),
            ("codex", {"kind": "decision", "status": "rejected", "reply_to": request["id"]}),
            ("me", {"kind": "decision", "status": "approved", "reply_to": task["id"]}),
            ("me", {"kind": "decision", "status": "unknown", "reply_to": request["id"]}),
            ("me", {"kind": "task", "title": "x" * 121, "to": "codex"}),
            ("me", {"kind": "task", "title": "x", "to": "codex", "status": "doing"}),
            ("me", {"kind": "task", "title": "x", "to": "gemini", "worker": "y", "parent_id": 1}),
            ("gemini", {"kind": "task", "title": "x", "to": "codex", "worker": "y", "parent_id": 1}),
            ("codex", {"kind": "task", "title": "x", "to": "codex", "worker": "y" * 51, "parent_id": 1}),
            ("codex", {"kind": "task", "title": "x", "to": "codex", "parent_id": 999}),
            ("claude", {"kind": "update", "text": "x", "task_id": 1, "status": "done"}),
            ("me", {"kind": "update", "text": "x", "status": "done"}),
            ("me", {"kind": "update", "text": "x", "status": "unknown", "task_id": 1}),
        ]
        for text in ("x" * 8001, 5, " ", None, {}, [], "\x00", "\x1b", "\ud800"):
            invalid.append(("me", {"kind": "message", "text": text}))
        for i, (actor, fields) in enumerate(invalid):
            with self.subTest(case=i), self.assertRaises(ValueError):
                self.board.post(actor, fields)
        after = self.board.snapshot()
        for field in ("events", "tasks"):
            self.assertEqual(before[field], after[field])

    def test_concurrent_posts_and_single_decision(self):
        def start(i):
            board = self.Board(self.db)
            ev = board.post("claude", dict(kind="task", title=f"Task {i}", to="claude"))
            snap = board.snapshot()
            self.assertEqual([e["task_id"] for e in snap["events"]], [t["id"] for t in snap["tasks"]])
            return ev["id"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(start, range(24)))
        self.assertEqual(sorted(ids), list(range(1, 25)))
        request = self.emit("claude", "request", task_id=1, text="Confirm?")
        self.assertEqual(request["to"], "me")

        def decide(status):
            try:
                return self.emit("me", "decision", reply_to=request["id"], status=status)
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            decisions = list(filter(None, pool.map(decide, ["approved", "rejected"] * 4)))
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["to"], "claude")
        self.assertEqual(decisions[0]["task_id"], 1)
        self.assertEqual(self.board.snapshot()["tasks"][0]["status"], "queued")
