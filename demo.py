"""Run a local, disposable board with a fictional handoff and an approval."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import webbrowser

from roster import AGENTS
from server import LocalServer


def populate(board):
    """Use the configured IDs. This function is only called on a new temp DB."""
    lead, reviewer, editor = (AGENTS * 3)[:3]
    post = board.post
    post("me", dict(kind="message", to="all",
                    text="周末读书会还剩两个准备事项，帮我整理活动清单和通知草稿。请先别发出去。"))
    task = post("me", dict(kind="task", to=lead, title="准备周末读书会", text="整理物料，确认时间和地点。"))
    tid = task["task_id"]
    post(lead, dict(kind="update", task_id=tid, status="doing", text="我来整理清单，并请另外两位核对细节。"))
    child = post(lead, dict(kind="task", to=lead, parent_id=tid, worker="清单整理",
                            title="检查茶点与座位", status="doing"))
    post(lead, dict(kind="update", task_id=child["task_id"], status="done",
                    text="已备好 12 个座位和茶水，预留 2 把折叠椅。"))
    check = post(lead, dict(kind="task", to=reviewer, title="核对场地开放时间"))
    draft = post(lead, dict(kind="task", to=editor, title="起草活动通知"))
    post(reviewer, dict(kind="update", task_id=check["task_id"], status="done",
                        text="阅览室周六 14 点开放，原定 13 点半无法入场。"))
    handoff = post(lead, dict(kind="message", to=editor, task_id=draft["task_id"],
                              text="请按 14 点入场、14 点半开始讨论来写。"))
    post(editor, dict(kind="update", task_id=draft["task_id"], status="doing",
                      text="已接手通知，正在核对讨论环节。"))
    post(editor, dict(kind="message", to=lead, reply_to=handoff["id"],
                      text="周六 14:00 在一楼阅览室见。请带一本想推荐的书，14:30 开始分享。"))
    post(lead, dict(kind="request", task_id=tid,
                    text="是否将这份通知作为最终草稿？仅在本机保留，不联系参加者。"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="board-demo-") as directory:
        with LocalServer(0, Path(directory) / "demo.sqlite3") as httpd:
            httpd.demo = True
            populate(httpd.board)
            print(httpd.origin, flush=True)
            if args.open:
                webbrowser.open(httpd.origin)
            try:
                httpd.serve_forever(poll_interval=0.3)
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
