"""Optional stdio integration test. No model, network, or credentials required."""
import asyncio
from contextlib import AsyncExitStack
import importlib.util
import json
import sys
import unittest

if __package__:
    from ._support import BoardCase
else:
    from _support import BoardCase


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is not installed")
class McpTests(BoardCase):
    def test_stdio_clients_share_a_custom_roster(self):
        agents = {"planner": "Planner", "writer": "Writer", "checker": "Checker"}
        (self.root / "board.json").write_text(json.dumps({"agents": agents}), encoding="utf-8")
        asyncio.run(self.exercise_clients())

    async def exercise_clients(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        tools = {"board_say", "board_read", "board_start", "board_update",
                 "board_wait", "board_assign", "board_request"}
        async with AsyncExitStack() as stack:
            async def connect(actor):
                params = StdioServerParameters(
                    command=sys.executable,
                    args=["-B", "-X", "utf8", str(self.root / "board_mcp.py"), actor],
                    cwd=str(self.root),
                )
                streams = await stack.enter_async_context(stdio_client(params))
                client = await stack.enter_async_context(ClientSession(*streams))
                info = await client.initialize()
                self.assertEqual(info.serverInfo.name, "personal-board-" + actor)
                methods = (await client.list_tools()).tools
                self.assertEqual({item.name for item in methods}, tools)
                for method in methods:
                    self.assertNotIn("actor", method.inputSchema["properties"])
                return client

            async def ok(client, name, **fields):
                result = await client.call_tool("board_" + name, fields)
                self.assertFalse(result.isError, result)
                return result.structuredContent

            planner = await connect("planner")
            writer = await connect("writer")
            checker = await connect("checker")
            self.assertEqual((await ok(planner, "read"))["events"], [])
            task = await ok(planner, "assign", owner="writer", title="Draft")
            self.assertEqual(task["status"], "queued")
            tid = task["task_id"]
            wrong = await checker.call_tool("board_update", dict(task_id=tid, status="done", text="x"))
            self.assertTrue(wrong.isError)
            await ok(writer, "update", task_id=tid, status="doing", text="Started")
            sub = await ok(writer, "start", title="校对", parent_id=tid, worker="校对员")
            self.assertEqual(sub["worker"], "校对员")
            msg = await ok(writer, "say", text="Please review", to="checker")
            answer = await ok(checker, "say", text="Done", to="writer", reply_to=msg["id"])
            self.assertEqual(answer["reply_to"], msg["id"])
            request = await ok(checker, "request", text="Confirm this draft?")
            self.assertEqual(request["to"], "me")
            self.assertTrue((await writer.call_tool("board_wait", {"timeout": 31})).isError)
            self.assertTrue((await writer.call_tool("board_read", {"limit": 201})).isError)
            pending = asyncio.create_task(ok(planner, "wait", after=request["id"], timeout=5))
            done = await ok(writer, "update", task_id=sub["task_id"], status="done", text="Checked")
            self.assertEqual((await pending)["events"], [done])
            self.assertEqual(self.cli("planner", "read")["latest_id"], done["id"])
