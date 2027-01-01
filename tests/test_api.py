"""Exercise browser and CLI interop on a temporary loopback port."""
import concurrent.futures
import http.client
import json
import threading

if __package__:
    from ._support import BoardCase
else:
    from _support import BoardCase


class ApiTests(BoardCase):
    def setUp(self):
        super().setUp()
        self.srv = self.load("server").LocalServer(0, self.db)
        self.addCleanup(self.srv.server_close)
        self.assertEqual(self.srv.board.path, self.db)
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        self.listener = threading.Thread(target=self.srv.serve_forever, args=(0.05,), daemon=True)
        self.listener.start()
        self.addCleanup(self.finish_if_alive)
        status, state = self.read()
        self.assertEqual(status, 200)
        self.assertEqual(state["events"], [])
        self.key = state["key"]

    def finish_if_alive(self):
        if self.listener.is_alive():
            self.srv.shutdown()
            self.listener.join(2)

    def send(self, method, url, headers, payload=None):
        h = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=20)
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
            h.request(method, url, body=body, headers={k: v for k, v in headers.items() if v is not None})
            r = h.getresponse()
            content = r.read()
            return r.status, json.loads(content) if content else None
        finally:
            h.close()

    def read(self, **overrides):
        headers = {"Host": self.srv.host_header, "X-Board": "ui", "Origin": self.srv.origin}
        return self.send("GET", "/api/state", {**headers, **overrides})

    def post(self, data, url="/api/post", **overrides):
        headers = {"Host": self.srv.host_header, "X-Board-Key": self.key, "Content-Type": "application/json",
                   "Origin": self.srv.origin, "Sec-Fetch-Site": "same-origin"}
        return self.send("POST", url, {**headers, **overrides}, data)

    def test_local_and_identity_policy(self):
        not_allowed = [
            {"Host": "example.invalid"}, {"Origin": "https://example.invalid"},
            {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}
        ]
        for options in not_allowed + [{"X-Board": None}]:
            self.assertIn(self.read(**options)[0], [403, 404])
        msg = {"kind": "message", "text": "test"}
        for options in not_allowed + [{"Origin": None}, {"X-Board-Key": None},
                                      {"X-Board-Key": "wrong"}, {"Content-Type": "text/plain"}]:
            self.assertEqual(self.post(msg, **options)[0], 403)
            self.assertEqual(self.post({}, url="/api/stop", **options)[0], 403)
        for bad in [{**msg, "actor": "gemini"}, {**msg, "id": 1}, {"kind": "request", "text": "ask"}]:
            self.assertEqual(self.post(bad)[0], 400)
        self.assertEqual(self.read()[1]["events"], [])
        self.assertEqual(self.read(**{"X-Cursor": f"{self.key}.0"})[0], 204)
        status, event = self.post(msg)
        self.assertEqual(status, 201)
        self.assertEqual(event["actor"], "me")
        self.assertEqual(self.read(**{"X-Cursor": f"{self.key}.0"})[0], 200)
        self.assertEqual(self.read(**{"X-Cursor": f"{self.key}.1"})[0], 204)
        self.assertEqual(self.post({}, url="/api/stop"), (200, {"stopping": True}))
        self.listener.join(timeout=2)
        self.assertFalse(self.listener.is_alive())

    def test_task_and_decision(self):
        status, task = self.post({"kind": "task", "to": "claude", "title": "Mock report"})
        self.assertEqual(status, 201)
        tid = task["task_id"]
        self.assertEqual(self.cli("claude", "read", "--mine")["tasks"][0]["id"], tid)
        self.cli("claude", "update", tid, "doing", "正在排查")
        child = self.cli("claude", "start", "核对日期", "--worker", "复核", "--parent", tid)
        self.cli("claude", "update", child["task_id"], "done", "已确认")
        for outcome in ("approved", "rejected"):
            req = self.cli("claude", "request", "只作记录", "--task", tid)
            decision = {"kind": "decision", "reply_to": req["id"], "status": outcome, "text": "已查阅"}
            status, event = self.post(decision)
            self.assertEqual(status, 201)
            self.assertEqual((event["actor"], event["to"], event["task_id"]), ("me", "claude", tid))
            self.assertEqual(self.post(decision)[0], 400)
            self.assertEqual(self.cli("claude", "read", "--mine", "--after", req["id"])["events"], [event])
        snap = self.read()[1]
        self.assertEqual([t["status"] for t in snap["tasks"]], ["doing", "done"])
        self.assertEqual(len(snap["events"]), 8)
        self.assertEqual(snap["tasks"][1]["parent_id"], tid)

    def test_four_writers(self):
        def send(i):
            if i % 4 == 3:
                status, event = self.post({"kind": "message", "text": str(i)})
                self.assertEqual(status, 201)
                return event
            actor = ["codex", "claude", "gemini"][i % 4]
            return self.cli(actor, "say", str(i))

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(send, range(24)))
        snapshot = self.read()[1]["events"]
        self.assertEqual(sorted(responses, key=lambda e: e["id"]), snapshot)
        self.assertEqual({e["actor"] for e in snapshot}, {"me", "codex", "claude", "gemini"})
        self.assertEqual([e["id"] for e in snapshot], list(range(1, 25)))
