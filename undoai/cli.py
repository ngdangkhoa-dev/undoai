"""Command-line interface for UndoAI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core import (
    UndoAIError,
    apply_restore,
    diff_snapshot,
    human_size,
    list_snapshots,
    plan_restore,
    take_snapshot,
)


def _project() -> Path:
    return Path.cwd()


def cmd_snap(args: argparse.Namespace) -> int:
    data = take_snapshot(_project(), message=args.message or "")
    print(f"Snapshot {data['id']} created")
    print(f"  files: {data['file_count']}")
    print(f"  size:  {human_size(data['total_size'])}")
    if data["message"]:
        print(f"  note:  {data['message']}")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    snaps = list_snapshots(_project())
    if not snaps:
        print("No snapshots yet. Create one with: undoai snap")
        return 0
    for s in snaps:
        note = s.get("message", "")
        line = (
            f"{s['id']}  {s.get('created', '')}  "
            f"{s.get('file_count', 0)} files  {human_size(s.get('total_size', 0))}"
        )
        if note:
            line += f"  — {note}"
        print(line)
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    result = diff_snapshot(_project(), args.id)
    changed, added, deleted = result["changed"], result["added"], result["deleted"]
    if not (changed or added or deleted):
        print(f"No differences from snapshot {args.id}.")
        return 0
    for path in changed:
        print(f"  changed: {path}")
    for path in added:
        print(f"  added:   {path}")
    for path in deleted:
        print(f"  deleted: {path}")
    print(
        f"{len(changed)} changed, {len(added)} added, "
        f"{len(deleted)} deleted vs snapshot {args.id}"
    )
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    project = _project()
    plan = plan_restore(project, args.id)
    print(f"Restore plan for snapshot {args.id}:")
    print(f"  files to write back: {len(plan['to_write'])}")
    for path in plan["to_write"]:
        print(f"    write:  {path}")
    print(f"  files to delete (not in snapshot): {len(plan['to_delete'])}")
    for path in plan["to_delete"]:
        print(f"    delete: {path}")
    result = apply_restore(project, plan)
    print(
        f"Restored snapshot {args.id}: "
        f"{result['written']} files written, {result['deleted']} files deleted."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="undoai",
        description="Snapshot your project before the AI edits it — "
        "restore in one command when it wrecks things.",
    )
    parser.add_argument("--version", action="version", version=f"undoai {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_snap = sub.add_parser("snap", help="take a snapshot of the current directory")
    p_snap.add_argument("-m", "--message", default="", help="note for this snapshot")
    p_snap.set_defaults(func=cmd_snap)

    p_list = sub.add_parser("list", help="list snapshots")
    p_list.set_defaults(func=cmd_list)

    p_diff = sub.add_parser("diff", help="compare a snapshot with the current tree")
    p_diff.add_argument("id", help="snapshot id")
    p_diff.set_defaults(func=cmd_diff)

    p_restore = sub.add_parser(
        "restore", help="restore the tree to a snapshot (destructive)"
    )
    p_restore.add_argument("id", help="snapshot id")
    p_restore.set_defaults(func=cmd_restore)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UndoAIError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
