# UndoAI

**Snapshot your project before the AI edits it. Restore in one command when it wrecks things.**

Every vibe coder knows the moment: the AI assistant was "just refactoring a
small thing", and twenty minutes later half your project is rewritten, two
files are gone, and something that worked yesterday no longer even starts.
`git` helps — if you committed. UndoAI is for the much more common case:
you didn't.

Run `undoai snap` before you hand the keyboard to the AI. If the session
goes sideways, `undoai restore <id>` puts every file back exactly as it was
— and deletes the files the AI invented along the way.

## Origin

UndoAI was born in a real vibe-coding workflow at K-tech, where an AI team
builds a game (DYNO LAB) under a human boss who reviews everything by eye.
After one too many "the AI confidently broke it" incidents, the rule became:
*nothing edits the project without a snapshot first.* UndoAI is that rule as
a tool. It is the second tool in the series, after
[BossEye](https://github.com/ngdangkhoa-dev/bosseyes), a visual acceptance
gate for vibe coding.

## Install

```bash
pip install git+https://github.com/ngdangkhoa-dev/undoai.git
```

Or from a clone:

```bash
git clone https://github.com/ngdangkhoa-dev/undoai.git
cd undoai
pip install .
```

Python 3.9+, standard library only — no dependencies.

## Quickstart

```bash
cd my-project

undoai snap -m "before asking the AI to refactor auth"
# Snapshot 20261126-201500 created
#   files: 128
#   size:  3.4 MB
#   note:  before asking the AI to refactor auth

# ... the AI edits your project. It does not go well. ...

undoai diff 20261126-201500
#   changed: src/auth.py
#   added:   src/auth_new_final_v2.py
#   deleted: src/session.py
# 1 changed, 1 added, 1 deleted vs snapshot 20261126-201500

undoai restore 20261126-201500
# Restore plan for snapshot 20261126-201500:
#   files to write back: 2
#     write:  src/auth.py
#     write:  src/session.py
#   files to delete (not in snapshot): 1
#     delete: src/auth_new_final_v2.py
# Restored snapshot 20261126-201500: 3 files written, 1 files deleted.
```

## Commands

| Command | What it does |
| --- | --- |
| `undoai snap [-m "note"]` | Copy the current tree into `.undoai/snaps/<id>/` with a manifest (path, size, sha256 per file). Prints the snapshot id, file count and total size. |
| `undoai list` | List snapshots: id, time, note, file count. |
| `undoai diff <id>` | Compare a snapshot with the current tree: changed / added / deleted files. |
| `undoai restore <id>` | Print the restore plan, then write back every file from the snapshot and delete current files the snapshot doesn't have. |

Unknown snapshot ids and missing snapshots produce a clear error and a
non-zero exit code.

## How it works

- A snapshot is a **plain file copy** under `.undoai/snaps/<YYYYMMDD-HHMMSS>/`,
  plus a `manifest.json` recording each file's relative path, size and
  sha256. Diffing is done by re-hashing the current tree and comparing
  against the manifest.
- **Always excluded:** `.undoai/`, `.git/`, `node_modules/`, `.venv/`,
  `venv/`, `__pycache__/`, `dist/`, `build/`. These are never captured,
  never restored into, and never deleted from.
- **Basic `.gitignore` support:** simple patterns (plain names, file names,
  globs like `*.log`) from the project root `.gitignore` are respected.
  Negations (`!pattern`) and anchored patterns are not supported.
- **Safety:** restore validates every path in the manifest resolves inside
  the project directory before writing anything, so a corrupted or hostile
  manifest can't write outside your project. Restore prints its full plan
  (files to write, files to delete) before it changes anything.

## Honest limitations

- **UndoAI is not a replacement for git.** It has no history graph, no
  branches, no merging, no remote. Use git for version control; use UndoAI
  for the five minutes before an AI session.
- Snapshots are full copies, so they cost real disk space — roughly the
  size of your source tree per snapshot (dependencies are excluded, which
  keeps this sane for most projects).
- Only the project root `.gitignore` is read, and only basic patterns.
- Restore deletes files that are not in the snapshot (within the
  non-excluded scope). That is the point of the tool — but read the printed
  plan before you rely on it.

## Development

```bash
pip install pytest
python -m pytest tests/
```

## License

MIT — © 2026 Nguyen Dang Khoa / K-tech.

---

## Tiếng Việt

**UndoAI — chụp lại dự án trước khi cho AI sửa code, hỏng thì khôi phục bằng một lệnh.**

Chạy `undoai snap` trước mỗi phiên làm việc với AI. Nếu AI sửa nát dự án,
`undoai restore <id>` đưa mọi file về nguyên trạng và xoá các file AI tự
bịa ra. Công cụ chỉ dùng thư viện chuẩn của Python, tự động bỏ qua
`node_modules`, `.venv`, `dist`... và tôn trọng `.gitignore` ở mức cơ bản.
UndoAI không thay thế git — nó là nút "hoàn tác" cho đúng khoảnh khắc bạn
trao bàn phím cho AI. Đây là tool thứ hai trong series vibe coding của
K-tech, sau [BossEye](https://github.com/ngdangkhoa-dev/bosseyes).
