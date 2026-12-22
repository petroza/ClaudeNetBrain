# -*- coding: utf-8 -*-
"""Jobs of type "code": a part = the files a task owns.

skeleton\\           shared base made by the lead (structure, interfaces, empty modules, tests)
work\\<who>\\<ID>\\   working copy of the skeleton in which a member builds
parts\\<ID>\\        submitted part - only files from the paths the task owns
result\\             skeleton + all parts, assembled by the lead
"""
import filecmp
import json
import os
import shutil
import subprocess
from pathlib import Path

IGNORE = {"__pycache__", "node_modules", ".git", ".venv", "venv", ".pytest_cache", ".mypy_cache",
          "dist", "build", ".idea", ".vscode"}


def meta(path: Path):
    p = path / "tasks.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def write_meta(path: Path, data):
    tmp = path / "tasks.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path / "tasks.json")


def norm(p):
    return str(p).replace("\\", "/").strip("/")


def files(root: Path):
    for d, dirs, names in os.walk(root):
        dirs[:] = [s for s in dirs if s not in IGNORE]
        for j in names:
            if not j.endswith((".pyc", ".tmp")):
                yield norm(Path(d, j).relative_to(root))


def owns(rel, paths):
    return any(rel == c or rel.startswith(c + "/") for c in paths)


def rules(path: Path):
    p = path / "rules.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def commands(value):
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def run(command, cwd, limit=900):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        r = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, timeout=limit, env=env)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, f"(the command ran longer than {limit} s and was stopped)"


def overlay(src: Path, dst: Path):
    for rel in files(src):
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, dst / rel)


def remove(p: Path):
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


# ------------------------------------------------------------------ commands

def copy(path: Path, tid, who, Error):
    m = meta(path).get(tid)
    if not m:
        raise Error(f"Task {tid} has no paths recorded (tasks.json).")
    dst = path / "work" / who / tid
    if dst.exists():
        print(f"The working copy already exists, continue in it: {dst}")
    else:
        shutil.copytree(path / "skeleton", dst, ignore=shutil.ignore_patterns(*IGNORE))
        print(f"Working copy of the skeleton: {dst}")
    print(f"Your paths (the only ones you may change): {', '.join(m['paths'])}")
    if m.get("test"):
        print(f"Part test (run in the project root): {m['test']}")


def submit(path: Path, tid, who, Error):
    m = meta(path).get(tid)
    work = path / "work" / who / tid
    if not m or not work.exists():
        raise Error(f"Working copy {work} does not exist. First: cnb code copy ...")
    skeleton = path / "skeleton"
    mine, foreign = [], []
    for rel in files(work):
        if owns(rel, m["paths"]):
            mine.append(rel)
        elif not (skeleton / rel).exists() or not filecmp.cmp(work / rel, skeleton / rel, shallow=False):
            foreign.append(rel)
    if foreign:
        raise Error("You changed files outside the paths of your task: " + ", ".join(foreign[:10])
                    + ". Restore them to the skeleton state; what you need from others goes into the note.")
    if not mine:
        raise Error(f"There are no files in the task paths ({', '.join(m['paths'])}).")
    tmp = path / "parts" / (tid + ".tmp")
    remove(tmp)
    for rel in mine:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / rel, tmp / rel)
    dst = path / "parts" / tid
    remove(dst)
    os.replace(tmp, dst)
    print(f"Part submitted: parts\\{tid}\\  ({len(mine)} files)")


def check(path: Path, tid, Error):
    m = meta(path).get(tid)
    part = path / "parts" / tid
    if not m:
        raise Error(f"Task {tid} has no paths recorded (tasks.json).")
    if not part.exists():
        raise Error(f"Part parts\\{tid}\\ does not exist.")
    rl = rules(path)
    errors, warnings, outputs = [], [], []
    listing = list(files(part))
    foreign = [r for r in listing if not owns(r, m["paths"])]
    if foreign:
        errors.append("The part contains files outside the task paths: " + ", ".join(foreign[:10]))
    if not listing:
        errors.append("The part is empty.")
    limit = rl.get("file_line_limit")
    if limit:
        for r in listing:
            try:
                n = sum(1 for _ in open(part / r, encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if n > limit:
                warnings.append(f"{r}: {n} lines (the rules allow at most {limit}).")
    # skeleton + this part; the other modules stay as they are in the skeleton
    build = path / "work" / "_check" / tid
    remove(build)
    shutil.copytree(path / "skeleton", build, ignore=shutil.ignore_patterns(*IGNORE))
    overlay(part, build)
    for c in commands(rl.get("check")) + commands(m.get("test")):
        code, out = run(c, build)
        outputs.append({"command": c, "code": code, "output": out[-3000:]})
        if code != 0:
            errors.append(f"Command failed (exit code {code}): {c}")
    remove(build)
    v = {"errors": errors, "warnings": warnings, "summary": f"{len(listing)} files, {len(outputs)} commands",
         "commands": outputs}
    (path / "previews" / f"{tid}.check.json").write_text(
        json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
    for x in outputs:
        if x["code"] != 0:
            print(f"--- {x['command']} (exit code {x['code']}) ---\n{x['output']}")
    for e in errors:
        print(f"  ERROR: {e}")
    for w in warnings:
        print(f"  warning: {w}")
    print(f"{tid}: {v['summary']} - " + ("OK" if not errors else f"{len(errors)} ERRORS"))
    return not errors


def assemble(path: Path, tasks, allow_unfinished, Error):
    unfinished = [u["id"] for u in tasks if u["status"] != "done"]
    if unfinished and not allow_unfinished:
        raise Error(f"Not done yet: {', '.join(unfinished)}. (For a trial run: --allow-unfinished)")
    out_dir = path / "result"
    remove(out_dir)
    shutil.copytree(path / "skeleton", out_dir, ignore=shutil.ignore_patterns(*IGNORE))
    origin, collisions, assembled = {}, [], []
    for u in tasks:
        part = path / "parts" / u["id"]
        if not part.exists():
            continue
        for rel in files(part):
            if rel in origin:
                collisions.append(f"{rel} ({origin[rel]} and {u['id']})")
            origin[rel] = u["id"]
        overlay(part, out_dir)
        assembled.append(u["id"])
    log = [f"Assembled: {', '.join(assembled)}"]
    ok = not collisions
    if collisions:
        log.append("COLLISION - the same file in two parts: " + "; ".join(collisions))
    rl = rules(path)
    for c in commands(rl.get("check")) + commands(rl.get("full_test")):
        code, out = run(c, out_dir)
        log.append(f"\n--- {c} (exit code {code}) ---\n{out[-6000:]}")
        ok = ok and code == 0
    log.append("\nRESULT: " + ("OK" if ok else "SOMETHING IS WRONG"))
    text = "\n".join(log)
    (path / "previews" / "assembly.log").write_text(text, encoding="utf-8")
    print(text)
    print(f"\nAssembled project: {out_dir}\nRecord: {path / 'previews' / 'assembly.log'}")
    return ok
