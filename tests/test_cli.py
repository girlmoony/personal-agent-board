"""Roster configuration, CLI actor boundaries and inbox pagination."""
import json

if __package__:
    from ._support import BoardCase
else:
    from _support import BoardCase


class CliTests(BoardCase):
    def test_custom_roster(self):
        config = {"agents": {"editor": "Editor", "qa_2": "复核员"}}
        (self.root / "board.json").write_text(json.dumps(config), encoding="utf-8-sig")
        self.assertEqual(self.load("roster").AGENTS, ("editor", "qa_2"))
        task = self.cli("editor", "assign", "qa_2", "Check the draft")
        reply = self.cli("qa_2", "update", task["task_id"], "doing", "Checking")
        self.assertEqual(reply["actor"], "qa_2")
        self.assertNotEqual(self.run_agent("codex", "read").returncode, 0)
        self.assertNotEqual(self.run_agent("editor", "assign", "claude", "example").returncode, 0)

    def test_roster_rejects_unsafe_ids_and_invalid_names(self):
        parse = self.load("roster").read_roster
        path = self.root / "board.json"
        invalid_ids = ("me", "all", "prototype", "constructor", "__proto__", "Mixed",
                       "un expected", "x/agent", "0agent", "x" * 33, "")
        invalid = [{key: "Demo"} for key in invalid_ids]
        invalid.extend([
            {}, {"a": ""}, {"a": "me"}, {"a": "所有人"}, {"a": "x\nx"},
            {"a": "Worker", "b": "worker"}, {f"id{i}": str(i) for i in range(33)},
        ])
        for agents in invalid:
            with self.subTest(agents=agents), self.assertRaises(ValueError):
                path.write_text(json.dumps({"agents": agents}), encoding="utf-8")
                parse(path)
        path.write_text('{"agents":{"a":"one","a":"two"}}', encoding="utf-8")
        with self.assertRaises(ValueError):
            parse(path)
        self.assertNotEqual(self.run_agent("codex", "read").returncode, 0)
        self.assertFalse(self.db.exists())

    def test_cli_cannot_act_as_user(self):
        self.assertNotEqual(self.run_agent("me", "say", "example").returncode, 0)
        self.assertNotEqual(self.run_agent("codex", "decision", "1", "approved").returncode, 0)
        self.assertEqual(self.cli("codex", "read")["events"], [])

    def test_inbox_cursor_filters_and_utf8_stdin(self):
        body = "例子\nLine two"
        first = self.cli("claude", "say", "-", "--to", "gemini", text=body)
        self.assertEqual(first["text"], body)
        self.cli("claude", "say", "Other message", "--to", "codex")
        final = self.cli("gemini", "say", "Checked", "--reply", first["id"], "--to", "claude")
        page = self.cli("gemini", "read", "--mine", "--limit", 1, "--after", 0)
        self.assertEqual(page["events"], [first])
        self.assertTrue(page["has_more"])
        next_page = self.cli("gemini", "read", "--mine", "--after", page["next_after"])
        self.assertEqual(next_page["events"], [final])
        self.assertFalse(next_page["has_more"])
        wait = self.cli("gemini", "wait", "--after", next_page["next_after"], "--timeout", 0)
        self.assertEqual(wait["events"], [])
