"""Core snapshot / list / diff / restore logic for UndoAI.

Standard library only. A snapshot is a plain file copy of the project tree
(minus excluded directories and basic .gitignore matches) stored under
``.undoai/snaps/<id>/`` together with a ``manifest.json`` describing every
captured file (relative path, size, sha256).
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

STORE_DIR = ".undoai"
SNAPS_DIR = "snaps"
MANIFEST_NAME = "manifest.json"

# Directories that are never captured, restored into, or deleted from.
ALWAYS_EXCLUDE_DIRS = {
    ".undoai",
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
}


class UndoAIError(Exception):
    """User-facing error (bad id, no snapshots, unsafe path, ...)."""


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def load_gitignore_patterns(root: Path) -> list[str]:
    """Read simple patterns from the project's .gitignore.

    Supported (basic level): blank lines and ``#`` comments are skipped;
    a pattern may be a plain name (matches any path component), a file
    name, or a glob such as ``*.log``. Negations (``!``) and leading ``/``
    anchoring are *not* supported and such lines are ignored.
    """
    patterns: list[str] = []
    gi = root / ".gitignore"
    if gi.is_file():
        for raw in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            patterns.append(line.strip("/"))
    return [p for p in patterns if p]


def _is_excluded(rel: Path, patterns: list[str]) -> bool:
    parts = rel.parts
    if any(part in ALWAYS_EXCLUDE_DIRS for part in parts):
        return True
    posix = rel.as_posix()
    for pat in patterns:
        if fnmatch.fnmatch(rel.name, pat):
            return True
        if fnmatch.fnmatch(posix, pat):
            return True
        if pat in parts:
            return True
    return False


def iter_project_files(root: Path, patterns: list[str]):
    """Yield relative paths of every capturable file under *root*."""
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        rel_dir = current.relative_to(root)
        dirnames[:] = [
            d
            for d in dirnames
            if d not in ALWAYS_EXCLUDE_DIRS
            and not _is_excluded(rel_dir / d, patterns)
        ]
        for name in sorted(filenames):
            rel = Path(name) if rel_dir == Path(".") else rel_dir / name
            if not _is_excluded(rel, patterns):
                yield rel


def _safe_join(base: Path, rel: str) -> Path:
    """Join *rel* onto *base*, refusing anything that escapes *base*."""
    target = (base / rel).resolve()
    if not target.is_relative_to(base.resolve()):
        raise UndoAIError(f"unsafe path in manifest: {rel!r}")
    return target


# --------------------------------------------------------------------------
# snapshot storage
# --------------------------------------------------------------------------

def snaps_root(project: Path) -> Path:
    return project / STORE_DIR / SNAPS_DIR


def list_snapshots(project: Path) -> list[dict]:
    """Return snapshot metadata dicts, oldest first."""
    root = snaps_root(project)
    out: list[dict] = []
    if not root.is_dir():
        return out
    for entry in sorted(root.iterdir()):
        manifest = entry / MANIFEST_NAME
        if entry.is_dir() and manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            out.append(data)
    return out


def load_snapshot(project: Path, snap_id: str) -> tuple[Path, dict]:
    snap_dir = snaps_root(project) / snap_id
    manifest_path = snap_dir / MANIFEST_NAME
    if not snap_dir.is_dir() or not manifest_path.is_file():
        raise UndoAIError(
            f"snapshot not found: {snap_id!r} "
            f"(run `undoai list` to see available snapshots)"
        )
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UndoAIError(f"snapshot {snap_id!r} has a corrupt manifest: {exc}")
    return snap_dir, data


def take_snapshot(project: Path, message: str = "") -> dict:
    project = project.resolve()
    patterns = load_gitignore_patterns(project)
    files = list(iter_project_files(project, patterns))

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snap_id = stamp
    suffix = 2
    root = snaps_root(project)
    while (root / snap_id).exists():
        snap_id = f"{stamp}-{suffix}"
        suffix += 1
    snap_dir = root / snap_id
    snap_dir.mkdir(parents=True)

    entries = []
    total = 0
    for rel in files:
        src = project / rel
        dst = snap_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        size = src.stat().st_size
        total += size
        entries.append(
            {"path": rel.as_posix(), "size": size, "sha256": sha256_of(src)}
        )

    data = {
        "id": snap_id,
        "created": datetime.now().isoformat(timespec="seconds"),
        "message": message,
        "file_count": len(entries),
        "total_size": total,
        "files": entries,
    }
    (snap_dir / MANIFEST_NAME).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return data


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------

def diff_snapshot(project: Path, snap_id: str) -> dict:
    """Compare snapshot *snap_id* against the current tree."""
    project = project.resolve()
    _snap_dir, data = load_snapshot(project, snap_id)
    patterns = load_gitignore_patterns(project)

    snap_files = {e["path"]: e for e in data["files"]}
    current: dict[str, Path] = {}
    for rel in iter_project_files(project, patterns):
        current[rel.as_posix()] = project / rel

    changed, added, deleted = [], [], []
    for path, entry in snap_files.items():
        cur = current.get(path)
        if cur is None:
            deleted.append(path)
        elif sha256_of(cur) != entry["sha256"]:
            changed.append(path)
    for path in current:
        if path not in snap_files:
            added.append(path)
    return {
        "id": snap_id,
        "changed": sorted(changed),
        "added": sorted(added),
        "deleted": sorted(deleted),
    }


# --------------------------------------------------------------------------
# restore
# --------------------------------------------------------------------------

def plan_restore(project: Path, snap_id: str) -> dict:
    """Compute what a restore would do, without touching anything."""
    project = project.resolve()
    snap_dir, data = load_snapshot(project, snap_id)
    patterns = load_gitignore_patterns(project)

    snap_paths = set()
    to_write = []
    for entry in data["files"]:
        rel = entry["path"]
        # Validate every manifest path before planning any writes.
        _safe_join(project, rel)
        _safe_join(snap_dir, rel)
        snap_paths.add(rel)
        cur = project / rel
        if not cur.is_file() or sha256_of(cur) != entry["sha256"]:
            to_write.append(rel)

    to_delete = []
    for rel in iter_project_files(project, patterns):
        if rel.as_posix() not in snap_paths:
            to_delete.append(rel.as_posix())

    return {
        "id": snap_id,
        "snap_dir": snap_dir,
        "data": data,
        "to_write": sorted(to_write),
        "to_delete": sorted(to_delete),
    }


def apply_restore(project: Path, plan: dict) -> dict:
    """Execute a plan produced by :func:`plan_restore`."""
    project = project.resolve()
    snap_dir: Path = plan["snap_dir"]
    data = plan["data"]

    written = 0
    for entry in data["files"]:
        rel = entry["path"]
        src = _safe_join(snap_dir, rel)
        dst = _safe_join(project, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        written += 1

    deleted = 0
    for rel in plan["to_delete"]:
        target = _safe_join(project, rel)
        if target.is_file():
            target.unlink()
            deleted += 1

    # Prune directories left empty by deletions (never the root itself,
    # never an excluded directory).
    for dirpath, _dirnames, _filenames in os.walk(project, topdown=False):
        current = Path(dirpath)
        if current == project:
            continue
        rel = current.relative_to(project)
        if any(part in ALWAYS_EXCLUDE_DIRS for part in rel.parts):
            continue
        try:
            current.rmdir()  # only succeeds when empty
        except OSError:
            pass

    return {"written": written, "deleted": deleted}
