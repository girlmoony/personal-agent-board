"""Shared local board. This CLI is for posting reports, never for executing them."""
import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

from store import Board
from roster import AGENTS

DATABASE = Path(__file__).resolve().parent / "data" / "board.sqlite3"


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("请使用正整数 ID")
    return number


def arguments():
    parser = argparse.ArgumentParser(
        prog="agent.py",
        description="读取或发布本机协作动态。指定自己的主 Agent 身份；子任务用 --parent 和 --worker 标明。",
        epilog="任务编号用 task_id，回复和增量读取用事件 id。消息正文可用 - 从标准输入读取。",
    )
    parser.add_argument("actor", choices=AGENTS)
    commands = parser.add_subparsers(dest="action", required=True)
    read = commands.add_parser("read", help="查看动态和任务。默认显示最近 50 条动态")
    wait = commands.add_parser("wait", help="短暂等待新动态。默认从调用时的最新位置开始")
    for command in (read, wait):
        command.add_argument("--after", type=int, help="只返回此事件编号之后的动态，用 next_after 继续")
        command.add_argument("--limit", type=int, default=50, help="每次返回 1 至 200 条动态")
        command.add_argument("--mine", action="store_true", help="只看本人任务及与本人相关或发给全体的动态")
    wait.add_argument("--timeout", type=int, default=30, help="等待秒数，0 至 120，默认 30")
    say = commands.add_parser("say", help="发消息或回复，不执行外部操作")
    say.add_argument("text")
    say.add_argument("--to", choices=("all", "me", *AGENTS), default="all")
    say.add_argument("--reply", type=positive, help="回复的事件编号")
    say.add_argument("--task", type=positive)
    start = commands.add_parser("start", help="登记本人或子 Agent 已开始的工作")
    start.add_argument("title")
    start.add_argument("--details", default="")
    start.add_argument("--parent", type=positive, help="父任务编号")
    start.add_argument("--worker", help="子 Agent 名称，应和 --parent 一起使用")
    assign = commands.add_parser("assign", help="登记待接手的任务，不唤醒或调用模型")
    assign.add_argument("owner", choices=AGENTS)
    assign.add_argument("title")
    assign.add_argument("--details", default="")
    update = commands.add_parser("update", help="报告任务的状态与进展")
    update.add_argument("task", type=positive)
    update.add_argument("status", choices=("doing", "blocked", "done", "cancelled"))
    update.add_argument("text")
    request = commands.add_parser("request", help="请用户在消息板确认一次具体操作")
    request.add_argument("text")
    request.add_argument("--task", type=positive)
    args = parser.parse_args()
    if args.action in ("read", "wait"):
        if args.after is not None and args.after < 0:
            parser.error("--after 不能小于 0")
        if not 1 <= args.limit <= 200:
            parser.error("--limit 范围为 1 至 200")
        if args.action == "wait" and not 0 <= args.timeout <= 120:
            parser.error("--timeout 范围为 0 至 120 秒")
    if args.action == "start" and args.worker is not None and not args.parent:
        parser.error("子 Agent 名称 --worker 需要搭配 --parent 父任务编号")
    return args


def report(args):
    if args.action in ("start", "assign"):
        payload = dict(kind="task", title=args.title, text=args.details)
        if args.action == "start":
            payload.update(to=args.actor, status="doing", parent_id=args.parent, worker=args.worker)
        else:
            payload.update(to=args.owner, status="queued")
    else:
        text = args.text if args.text != "-" else sys.stdin.read(8001)
        payload = dict(text=text, task_id=args.task)
        if args.action == "say":
            payload.update(kind="message", to=args.to, reply_to=args.reply)
        elif args.action == "update":
            payload.update(kind="update", status=args.status)
        else:
            payload.update(kind="request")
    return {k: v for k, v in payload.items() if v is not None}


def read_events(board, args):
    deadline = time.monotonic() + getattr(args, "timeout", 0)
    after = args.after
    while True:
        snapshot = board.snapshot()
        events, tasks = snapshot["events"], snapshot["tasks"]
        latest = events[-1]["id"] if events else 0
        if args.action == "wait" and after is None:
            after = latest
        if args.mine:
            tasks = [t for t in tasks if t["owner"] == args.actor]
            owned = {t["id"] for t in tasks}
            authored = {e["id"] for e in events if e["actor"] == args.actor}
            events = [
                e for e in events
                if e["actor"] == args.actor or e["to"] in ("all", args.actor)
                or e["task_id"] in owned or e["reply_to"] in authored
            ]
        if after is not None:
            events = [e for e in events if e["id"] > after]
        remaining = deadline - time.monotonic()
        if events or remaining <= 0:
            break
        time.sleep(min(0.8, remaining))
    more = after is not None and len(events) > args.limit
    page = events[:args.limit] if after is not None else events[-args.limit:]
    return {
        "now": snapshot["now"], "latest_id": latest,
        "next_after": page[-1]["id"] if more else latest, "has_more": more,
        "events": page, "tasks": tasks,
    }


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    args = arguments()
    try:
        board = Board(DATABASE)
        if args.action in ("read", "wait"):
            result = read_events(board, args)
        else:
            result = board.post(args.actor, report(args))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
