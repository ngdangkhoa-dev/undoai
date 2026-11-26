"""Tests for UndoAI. Run with: python -m pytest tests/"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from undoai import cli, core


@pytest.fixture()
def project(tmp_path, monkeypatch):
    """A small fake project in a temp dir, cwd pointed at it."""
    (tmp_path / "app.py").write_text("print('hello')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# fake project\n", encoding="utf-8")
    sub = tmp_path / "src"
    sub.mkdir()
    (sub / "main.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def tree_state(root: Path) -> dict:
    """Map of relative path -> content for every non-.undoai file."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and ".undoai" not in p.parts and ".git" not in p.parts:
            out[p.relative_to(root).as_posix()] = p.read_text(
                encoding="utf-8", errors="replace"
            )
    return out


# ---------------------------------------------------------------- snap

def test_snap_creates_manifest(project):
    data = core.take_snapshot(project, message="before AI")
    snap_dir = project / ".undoai" / "snaps" / data["id"]
    assert (snap_dir / "manifest.json").is_file()
    assert (snap_dir / "app.py").is_file()
    assert (snap_dir / "src" / "main.py").is_file()
    assert data["file_count"] == 3
    assert data["message"] == "before AI"
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    paths = {e["path"] for e in manifest["files"]}
    assert paths == {"app.py", "README.md", "src/main.py"}
    for entry in manifest["files"]:
        assert len(entry["sha256"]) == 64
        assert entry["size"] > 0


def test_snap_excludes_dirs(project):
    nm = project / "node_modules" / "pkg"
    nm.mkdir(parents=True)
    (nm / "index.js").write_text("module.exports = 1\n", encoding="utf-8")
    venv = project / ".venv" / "lib"
    venv.mkdir(parents=True)
    (venv / "junk.py").write_text("junk\n", encoding="utf-8")
    cache = project / "__pycache__"
    cache.mkdir()
    (cache / "app.cpython-312.pyc").write_bytes(b"\x00\x01")
    dist = project / "dist"
    dist.mkdir()
    (dist / "bundle.js").write_text("bundled\n", encoding="utf-8")

    data = core.take_snapshot(project)
    paths = {e["path"] for e in data["files"]}
    assert paths == {"app.py", "README.md", "src/main.py"}


def test_gitignore_basic(project):
    (project / ".gitignore").write_text(
        "# a comment\n*.log\nsecret.txt\n\n", encoding="utf-8"
    )
    (project / "debug.log").write_text("log\n", encoding="utf-8")
    (project / "secret.txt").write_text("shh\n", encoding="utf-8")
    (project / "keep.txt").write_text("keep\n", encoding="utf-8")

    data = core.take_snapshot(project)
    paths = {e["path"] for e in data["files"]}
    assert "debug.log" not in paths
    assert "secret.txt" not in paths
    assert "keep.txt" in paths
    assert ".gitignore" in paths


# ---------------------------------------------------------------- diff

def test_diff_detects_changes(project):
    data = core.take_snapshot(project)
    (project / "app.py").write_text("print('broken by AI')\n", encoding="utf-8")
    (project / "new_file.py").write_text("surprise\n", encoding="utf-8")
    (project / "README.md").unlink()

    result = core.diff_snapshot(project, data["id"])
    assert result["changed"] == ["app.py"]
    assert result["added"] == ["new_file.py"]
    assert result["deleted"] == ["README.md"]


def test_diff_clean_tree(project):
    data = core.take_snapshot(project)
    result = core.diff_snapshot(project, data["id"])
    assert result["changed"] == []
    assert result["added"] == []
    assert result["deleted"] == []


# ---------------------------------------------------------------- restore

def test_restore_roundtrip(project):
    before = tree_state(project)
    data = core.take_snapshot(project)

    # The "AI" wrecks the project.
    (project / "app.py").write_text("totally rewritten\n", encoding="utf-8")
    (project / "src" / "main.py").write_text("x = 999\n", encoding="utf-8")
    (project / "README.md").unlink()
    (project / "hallucinated.py").write_text("invented\n", encoding="utf-8")

    plan = core.plan_restore(project, data["id"])
    assert "hallucinated.py" in plan["to_delete"]
    core.apply_restore(project, plan)

    assert tree_state(project) == before


def test_restore_does_not_touch_excluded(project):
    nm_file = project / "node_modules" / "pkg" / "index.js"
    nm_file.parent.mkdir(parents=True)
    nm_file.write_text("original\n", encoding="utf-8")
    data = core.take_snapshot(project)
    nm_file.write_text("changed after snap\n", encoding="utf-8")

    plan = core.plan_restore(project, data["id"])
    assert all("node_modules" not in p for p in plan["to_delete"])
    core.apply_restore(project, plan)
    # Excluded content is left exactly as it was after the snapshot.
    assert nm_file.read_text(encoding="utf-8") == "changed after snap\n"


# ---------------------------------------------------------------- errors / CLI

def test_restore_unknown_id_errors(project):
    core.take_snapshot(project)
    with pytest.raises(core.UndoAIError):
        core.plan_restore(project, "19990101-000000")
    with pytest.raises(core.UndoAIError):
        core.diff_snapshot(project, "nope")


def test_cli_restore_unknown_id_exit_code(project, capsys):
    assert cli.main(["snap"]) == 0
    rc = cli.main(["restore", "19990101-000000"])
    assert rc != 0
    assert "error" in capsys.readouterr().err


def test_cli_full_flow(project, capsys):
    assert cli.main(["snap", "-m", "before the AI wakes up"]) == 0
    out = capsys.readouterr().out
    snap_id = out.split()[1]

    assert cli.main(["list"]) == 0
    assert snap_id in capsys.readouterr().out

    (project / "app.py").write_text("broken\n", encoding="utf-8")
    assert cli.main(["diff", snap_id]) == 0
    assert "app.py" in capsys.readouterr().out

    assert cli.main(["restore", snap_id]) == 0
    assert (project / "app.py").read_text(encoding="utf-8") == "print('hello')\n"


def test_manifest_path_traversal_refused(project):
    data = core.take_snapshot(project)
    snap_dir = project / ".undoai" / "snaps" / data["id"]
    manifest_path = snap_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"].append(
        {"path": "../escape.txt", "size": 1, "sha256": "0" * 64}
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(core.UndoAIError):
        core.plan_restore(project, data["id"])
