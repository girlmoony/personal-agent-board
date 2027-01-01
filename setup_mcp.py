"""Create opt-in, machine-local MCP configuration for this checkout only."""

import argparse
from importlib.util import find_spec
import json
from pathlib import Path
import sys

from roster import AGENTS


ROOT = Path(__file__).resolve().parent
CLIENTS = {
    "codex": Path(".codex/config.toml"),
    "claude": Path(".mcp.json"),
    "gemini": Path(".agents/mcp_config.json"),
}


def config(client: str, agent: str) -> str:
    # Resolving a venv interpreter's symlink would bypass its installed packages.
    command = str(Path(sys.executable).absolute())
    args = ["-B", "-X", "utf8", str(ROOT / "board_mcp.py"), agent]
    if client == "codex":
        return (
            "[mcp_servers.personal_board]\n"
            f"command = {json.dumps(command, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}\n"
            "startup_timeout_sec = 30\n"
            "tool_timeout_sec = 60\n"
        )
    server = {"command": command, "args": args}
    return json.dumps({"mcpServers": {"personal_board": server}},
                      ensure_ascii=False, indent=2) + "\n"


def write_new(relative: Path, content: str) -> None:
    dest = ROOT / relative
    if dest.parent.resolve() != dest.parent:
        raise OSError(f"Refusing redirected directory: {relative.parent}")
    dest.parent.mkdir(exist_ok=True)
    try:
        with dest.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    except FileExistsError:
        print(f"Skipped existing {relative}. Use --dry-run to review and merge manually.")
    else:
        print(f"Created {relative}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate project-scoped MCP configs with the current Python interpreter.",
        epilog="Generated files and preview output contain local paths. Keep them private.",
    )
    parser.add_argument("clients", nargs="*", metavar="CLIENT",
                        help="codex, claude, gemini (Antigravity). Default: all three.")
    parser.add_argument("--dry-run", action="store_true", help="Print proposed configs only.")
    parser.add_argument("--as-agent", choices=AGENTS, help="Use a different roster ID for one client.")
    args = parser.parse_args()
    clients = list(dict.fromkeys(args.clients or CLIENTS))
    if args.as_agent and len(clients) != 1:
        parser.error("--as-agent requires exactly one client")
    if not (ROOT / "board_mcp.py").is_file():
        parser.error("board_mcp.py must be beside this script")
    for client in clients:
        if client not in CLIENTS:
            parser.error(f"unknown client {client!r}. Choose from {', '.join(CLIENTS)}")
        if (args.as_agent or client) not in AGENTS:
            parser.error(f"{client!r} is missing from the roster. Select one client and use --as-agent.")

    if find_spec("mcp") is None:
        print("Warning: install the optional mcp package in this environment before connecting.",
              file=sys.stderr)
    for client in clients:
        relative = CLIENTS[client]
        text = config(client, args.as_agent or client)
        if args.dry_run:
            print(f"--- {relative} ---\n{text}")
        else:
            try:
                write_new(relative, text)
            except OSError as exc:
                parser.error(str(exc))


if __name__ == "__main__":
    main()
