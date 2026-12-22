#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Claude Net Brain (cnb) - coordinates several Claudes working over one shared job folder.

Guards the task table tasks.md (lock, allowed status transitions, log), runs Blender
in the background (working copy, preview, part submission, check, scene assembly)
and serves a dashboard showing who is involved where and what they are working on.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import codejob  # noqa: E402
import signing  # noqa: E402
import extras  # noqa: E402
import dashboard  # noqa: E402

STATUSES = ["waiting", "open", "working", "done", "rework"]
HEADER = "| ID | What to build | Who | Status | Note |"
SEPARATOR = "|---|---|---|---|---|"


class Error(Exception):
    pass


# ---------------------------------------------------------------- job

def load_config():
    p = APP / "cnb.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def job_info(path: Path):
    p = path / "job.json"
    if not p.exists():
        raise Error(f"{path} is not a job folder (job.json is missing). Create one: cnb new <path> --team A,B,C")
    info = json.loads(p.read_text(encoding="utf-8"))
    if signing.has_key(info):
        signing.verify_job(path, signing.key(info))
    return info


def save_info(path: Path, info):
    (path / "job.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    signing.sign_job(path, signing.key(info))


ROUGH_BUILD = {"blender": "blockout.blend", "code": "skeleton", "template": "templates"}
PROMPT_FILE = {"blender": "prompt_blender.md", "code": "prompt_code.md", "template": "prompt_template.md"}


def job_type(info):
    return info.get("type", "blender")


def base_items(info):
    return ["brief.md", "rules.md", "rules.json", ROUGH_BUILD[job_type(info)]]


def part_item(info, tid):
    return f"parts/{tid}" + {"code": "", "blender": ".blend", "template": ".json"}[job_type(info)]


def verify_base(path, info):
    signing.verify_files(path, signing.key(info), "base.sig", "Job base (brief, rules, "
                         + ROUGH_BUILD[job_type(info)] + ")")


def verify_part(path, info, tid):
    return signing.verify_files(path, signing.key(info), f"parts/{tid}.sig", f"Part {tid}")


def part_exists(path, info, tid):
    return (path / part_item(info, tid)).exists()


def member(info, who):
    if not who:
        raise Error("--who is missing (or the CNB_WHO variable): your name from the task table.")
    for j in info["team"]:
        if j.lower() == who.lower():
            return j
    raise Error(f"'{who}' is not on the job team ({', '.join(info['team'])}).")


# ---------------------------------------------------------------- lock + table

class Lock:
    """A lock file - works on a network share too (creating a file is atomic)."""

    def __init__(self, path: Path, wait=30, stale=120):
        self.file = path / "tasks.md.lock"
        self.wait, self.stale = wait, stale

    def __enter__(self):
        end = time.time() + self.wait
        while True:
            try:
                fd = os.open(self.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.environ.get('COMPUTERNAME', '?')} {os.getpid()}".encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.file.stat().st_mtime > self.stale:
                        self.file.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > end:
                    raise Error("tasks.md has been locked by someone else for more than 30 s. Try again.")
                time.sleep(0.2)

    def __exit__(self, *a):
        try:
            self.file.unlink()
        except FileNotFoundError:
            pass


def clean(text):
    return " ".join(str(text or "").replace("|", "/").split())


def load_tasks(path: Path):
    p = path / "tasks.md"
    tasks = []
    if not p.exists():
        return tasks
    for line in p.read_text(encoding="utf-8").splitlines():
        r = line.strip()
        if not r.startswith("|") or r.startswith("|--") or r.startswith("| ID") or r.startswith("|ID"):
            continue
        b = [x.strip() for x in r.strip("|").split("|")]
        if len(b) < 4:
            continue
        b += [""] * (5 - len(b))
        tasks.append({"id": b[0], "what": b[1], "who": b[2], "status": b[3], "note": b[4]})
    return tasks


def write_tasks(path: Path, info, tasks):
    lines = [f"# Tasks - {info['name']}", "",
             "Do not edit this table by hand. The `cnb status` command changes it (it locks the file so that "
             "several computers do not overwrite each other).",
             "Statuses: waiting -> open -> working -> done; the lead may send done -> rework.", "",
             HEADER, SEPARATOR]
    for u in tasks:
        lines.append(f"| {u['id']} | {clean(u['what'])} | {u['who']} | {u['status']} | {clean(u['note'])} |")
    tmp = path / "tasks.md.tmp"
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, path / "tasks.md")
    signing.sign_table(path, signing.key(info))


def log(path: Path, who, tid, text):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    signing.log_append(path, signing.key(job_info(path)), f"{now} | {who} | {tid} | {clean(text)}")


def find(tasks, tid):
    for u in tasks:
        if u["id"].lower() == tid.lower():
            return u
    raise Error(f"Task '{tid}' is not in tasks.md. Existing: {', '.join(u['id'] for u in tasks) or 'none'}")


def print_tasks(tasks):
    if not tasks:
        print("(no tasks)")
        return
    s = [max(len(u[k]) for u in tasks) for k in ("id", "who", "status")]
    for u in tasks:
        print(f"{u['id']:<{s[0]}}  {u['who']:<{s[1]}}  {u['status']:<{s[2]}}  {u['what']}"
              + (f"\n{'':<{s[0]}}  -> note: {u['note']}" if u["note"] else ""))


# ---------------------------------------------------------------- commands: job and tasks

def cmd_new(a):
    path = Path(a.path).resolve()
    team = [j.strip() for j in a.team.split(",") if j.strip()]
    if len(team) < 2:
        raise Error("--team needs at least two comma-separated names; the first one is the lead.")
    if (path / "job.json").exists():
        raise Error(f"A job already exists in {path}.")
    for d in ("parts", "previews", "work", "_prompts") + {"code": ("skeleton",), "template": ("templates", "output")}.get(a.type, ()):
        (path / d).mkdir(parents=True, exist_ok=True)
    if a.type == "template":
        for s in (APP / "templates").glob("*.blend"):
            shutil.copy2(s, path / "templates" / s.name)
    info = {"name": path.name, "type": a.type, "team": team, "lead": team[0],
            "created": datetime.date.today().isoformat(), "id": signing.secrets.token_hex(8)}
    info["fingerprint"] = signing.fingerprint(signing.new_key(info["id"]))
    save_info(path, info)
    write_tasks(path, info, [])
    log(path, team[0], "-", "job created")
    brief = Path(a.brief).read_text(encoding="utf-8") if a.brief else "[PASTE THE BRIEF HERE]"
    for j in team:
        (path / "_prompts" / f"{j}.md").write_text(build_prompt(path, info, j, brief), encoding="utf-8")
    print(f"Job created ({a.type}): {path}")
    print(f"Lead: {team[0]}, helpers: {', '.join(team[1:])}")
    print(f"Ready-made prompts for each Claude: {path / '_prompts'}")
    print("The job key is stored on this computer only. Hand it to the others over a secure channel:")
    print(f"  here:  cnb key \"{path}\" --show      there:  cnb key \"{path}\" --store <KEY>")


def build_prompt(path, info, who, brief):
    t = (APP / "prompts" / PROMPT_FILE[job_type(info)]).read_text(encoding="utf-8")
    lead = who == info["lead"]
    team = ", ".join(f"{j} (lead)" if j == info["lead"] else j for j in info["team"])
    tool = f'python "{APP / "cnb.py"}"'
    return (t.replace("{ROLE}", "LEAD" if lead else "HELPER")
             .replace("{NAME}", who).replace("{FOLDER}", str(path) + os.sep)
             .replace("{TEAM}", team).replace("{CNB}", tool).replace("{COUNT}", str(len(info["team"])))
             .replace("{BRIEF}", brief.strip() if lead else "(only the lead gets it - read brief.md)"))


def cmd_prompt(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    who = member(info, a.who)
    brief = Path(a.brief).read_text(encoding="utf-8") if a.brief else "[PASTE THE BRIEF HERE]"
    print(build_prompt(path, info, who, brief))


def cmd_tasks(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    tasks = load_tasks(path)
    try:
        signing.verify_table(path, signing.key(info))
    except signing.SignatureError as e:
        print(f"WARNING, the table is not verified: {e}", file=sys.stderr)
    if a.mine:
        who = member(info, a.who)
        tasks = [u for u in tasks if u["who"].lower() == who.lower()]
    if info.get("reviewer"):
        for u in tasks:
            if u["status"] == "done":
                u["review"] = "ok" if extras.review_valid(path, info, u["id"]) else "pending"
                u["status"] += f" (review {u['review']})"
    if a.json:
        print(json.dumps(tasks, ensure_ascii=False, indent=2))
    else:
        print_tasks(tasks)


def cmd_add(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    who = member(info, a.who)
    if who != info["lead"]:
        raise Error("Only the lead creates tasks.")
    owner = member(info, a.to)
    tid = a.id.strip()
    if not tid.replace("_", "").isalnum() or tid.upper() == "BLOCKOUT" or tid.startswith("_"):
        raise Error("A task ID may contain only letters, digits and underscores and must not be BLOCKOUT.")
    paths = [codejob.norm(c) for c in (a.paths or "").split(",") if c.strip()]
    if job_type(info) == "code" and not paths:
        raise Error("In a code job a task needs --paths: the folders/files it owns (comma-separated).")
    with Lock(path):
        signing.verify_table(path, signing.key(info))
        tasks = load_tasks(path)
        if any(u["id"].lower() == tid.lower() for u in tasks):
            raise Error(f"Task {tid} already exists.")
        if job_type(info) == "code":
            m = codejob.meta(path)
            for other, x in m.items():
                for c in paths:
                    for d in x["paths"]:
                        if c == d or c.startswith(d + "/") or d.startswith(c + "/"):
                            raise Error(f"Path '{c}' overlaps with task {other} ('{d}'). A file may be owned by one task only.")
            m[tid] = {"paths": paths, "test": a.test or ""}
            codejob.write_meta(path, m)
        if job_type(info) == "template":
            if not a.template or not (path / "templates" / a.template).exists():
                raise Error("In a template job a task needs --template: a file name from the templates\\ folder ("
                            + ", ".join(x.name for x in (path / "templates").glob("*.blend")) + ").")
            m = codejob.meta(path)
            m[tid] = {"template": a.template}
            codejob.write_meta(path, m)
        tasks.append({"id": tid, "what": a.what, "who": owner, "status": "waiting", "note": ""})
        write_tasks(path, info, tasks)
        log(path, who, tid, f"task created for {owner}")
    print(f"Task {tid} created for {owner} (status waiting).")


def cmd_release(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    who = member(info, a.who)
    if who != info["lead"]:
        raise Error("Only the lead releases tasks (after the human approves the plan).")
    for f in base_items(info):
        if not (path / f).exists() or ((path / f).is_dir() and not any((path / f).iterdir())):
            raise Error(f"Cannot release: {f} is missing in the job folder.")
    with Lock(path):
        signing.verify_table(path, signing.key(info))
        tasks = load_tasks(path)
        n = 0
        for u in tasks:
            if u["status"] == "waiting":
                u["status"] = "open"
                n += 1
        write_tasks(path, info, tasks)
        count = signing.sign_files(path, signing.key(info), "base.sig", base_items(info), who)
        log(path, who, "-", f"released {n} tasks (waiting -> open), base signed ({count} files)")
    print(f"Released {n} tasks. Job base signed ({count} files); run release again after every change to it.")


def cmd_status(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    who = member(info, a.who)
    new = a.status.lower()
    if new not in STATUSES:
        raise Error(f"Unknown status '{a.status}'. Allowed: {', '.join(STATUSES)}")
    with Lock(path):
        signing.verify_table(path, signing.key(info))
        tasks = load_tasks(path)
        u = find(tasks, a.id)
        old, mine, boss = u["status"], u["who"].lower() == who.lower(), who == info["lead"]
        if new == "working":
            if not mine:
                raise Error(f"Task {u['id']} belongs to {u['who']}. Do not change other people's tasks.")
            if old not in ("open", "rework", "working"):
                raise Error(f"Task {u['id']} is '{old}'. Work can start only from 'open' or 'rework'.")
        elif new == "done":
            if not mine:
                raise Error(f"Task {u['id']} belongs to {u['who']}. Do not change other people's tasks.")
            if old != "working":
                raise Error(f"Task {u['id']} is '{old}'; 'done' can be set only from 'working'.")
            if not part_exists(path, info, u["id"]):
                raise Error(f"Part {u['id']} is not in the parts folder yet. Submit it first (submit) and check it (check).")
            verify_part(path, info, u["id"])
            if not a.note:
                raise Error("With 'done' add --note: one sentence with what the lead needs to know.")
        elif new == "rework":
            if not boss:
                raise Error("Only the lead sends a task back for rework.")
            if old != "done":
                raise Error(f"Task {u['id']} is '{old}'; only 'done' can be sent back for rework.")
            if not a.note:
                raise Error("With 'rework' add --note: what exactly is wrong.")
        else:
            if not boss:
                raise Error(f"Only the lead sets status '{new}'.")
        u["status"] = new
        if a.note:
            u["note"] = a.note
        write_tasks(path, info, tasks)
        log(path, who, u["id"], f"{old} -> {new}" + (f" | {a.note}" if a.note else ""))
    print(f"{u['id']}: {old} -> {new}")


# ---------------------------------------------------------------- Blender

def find_blender():
    cfg = load_config()
    candidates = [os.environ.get("CNB_BLENDER"), cfg.get("blender")]
    root = Path(r"C:\Program Files\Blender Foundation")
    if root.exists():
        candidates += sorted((str(p) for p in root.glob("*/blender.exe")), reverse=True)
    candidates += [shutil.which("blender")]
    for k in candidates:
        if k and Path(k).exists():
            return k
    raise Error("blender executable not found. Put its path into cnb.json: {\"blender\": \"C:\\\\...\\\\blender.exe\"}")


def blender(script, args, blend=None, cwd=None, show_output=False):
    command = [find_blender(), "-b", "--factory-startup"]
    if blend:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(script), "--"] + [str(x) for x in args]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run(command, capture_output=True, cwd=cwd, env=env)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    result = None
    lines = []
    for line in out.splitlines():
        if line.startswith("CNB_JSON:"):
            result = json.loads(line[9:])
        elif not line.startswith(("Blender ", "Read blend:", "Fra:", "Saved:", " Time:", "Info: ", "fake_module:", "TBBmalloc:")) and line.strip():
            lines.append(line)
    if r.returncode != 0:
        print("\n".join(lines[-40:]))
        raise Error(f"Blender ended with an error (exit code {r.returncode}).")
    if show_output and lines:
        print("\n".join(lines[-60:]))
    return result


def bl(name):
    return APP / "blender" / name


def cmd_blender(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    if job_type(info) != "blender":
        raise Error(f"This job is of type {job_type(info)} - 'cnb blender ...' commands are for blender jobs only.")
    action = a.action
    if action == "script":
        script = Path(a.script)
        if not script.is_absolute() and not script.exists():
            script = path / script          # relative to the job folder
        script = script.resolve()
        if not script.exists():
            raise Error(f"Script {script} does not exist.")
        blend = (path / a.blend).resolve() if a.blend else None
        if blend and not blend.exists():
            raise Error(f"File {blend} does not exist.")
        blender(script, [], blend=blend, cwd=path, show_output=True)
        print("Script finished.")
    elif action == "copy":
        who = member(info, a.who)
        verify_base(path, info)
        (path / "work" / who).mkdir(parents=True, exist_ok=True)
        v = blender(bl("work_copy.py"), [path, a.id, who], blend=path / "blockout.blend")
        print(json.dumps(v, ensure_ascii=False, indent=2))
    elif action == "preview":
        blend = (path / a.blend).resolve()
        out = path / "previews" / (Path(a.name).stem + ".png")
        v = blender(bl("preview.py"), [out, a.percent], blend=blend)
        print(f"Preview saved: {out}  ({v['width']}x{v['height']}, {v['engine']})")
    elif action == "submit":
        who = member(info, a.who)
        work = path / "work" / who / f"{a.id}.blend"
        if not work.exists():
            raise Error(f"Working copy {work} does not exist. First: cnb blender copy ...")
        v = blender(bl("save_part.py"), [path, a.id], blend=work)
        signing.sign_files(path, signing.key(info), f"parts/{a.id}.sig", [part_item(info, a.id)], who)
        print(f"Part submitted: parts\\{a.id}.blend  ({v['objects']} objects)")
    elif action == "check":
        verify_base(path, info)
        verify_part(path, info, a.id)
        v = blender(bl("check_part.py"), [path, a.id], blend=path / "blockout.blend")
        v["summary"] = f"{v['triangles']} triangles, {v['objects']} objects"
        for e in v["errors"]:
            print(f"  ERROR: {e}")
        for w in v["warnings"]:
            print(f"  warning: {w}")
        print(f"{a.id}: {v['summary']} - " + ("OK" if not v["errors"] else f"{len(v['errors'])} ERRORS"))
        (path / "previews" / f"{a.id}.check.json").write_text(
            json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
        if v["errors"]:
            sys.exit(2)
    elif action == "assemble":
        tasks = load_tasks(path)
        unfinished = [u["id"] for u in tasks if u["status"] != "done"]
        if unfinished and not a.allow_unfinished:
            raise Error(f"Not done yet: {', '.join(unfinished)}. (For a trial run: --allow-unfinished)")
        ids = [u["id"] for u in tasks if (path / "parts" / f"{u['id']}.blend").exists()]
        verify_base(path, info)
        for i in ids:
            verify_part(path, info, i)
        extras.require_reviews(path, info, ids)
        v = blender(bl("assemble_scene.py"), [path] + ids, blend=path / "blockout.blend")
        print(f"scene.blend assembled: {len(v['linked'])} parts via Link ({', '.join(v['linked'])})")
        if v["missing"]:
            print(f"  warning, collection missing in the file: {', '.join(v['missing'])}")
        print(f"Test render: {path / 'previews' / 'scene.png'}")
    elif action == "part-preview":
        verify_part(path, info, a.id)
        out = path / "previews" / f"{a.id}_review.png"
        blender(bl("part_preview.py"), [path, a.id, out], blend=path / "blockout.blend")
        print(f"Preview of the submitted part: {out}")
    elif action == "info":
        blend = (path / a.blend).resolve()
        v = blender(bl("info.py"), [], blend=blend)
        print(json.dumps(v, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- security

def cmd_key(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    if a.store:
        k = a.store.strip().lower()
        try:
            matches = signing.fingerprint(k) == info["fingerprint"]
        except ValueError:
            matches = False
        if not matches:
            raise Error("This key does not belong to the job (fingerprint mismatch). Check that it is complete.")
        signing.save_key(info["id"], k)
        print("Key stored on this computer. It is not in the shared folder.")
    elif a.show:
        print(signing.key(info).hex())
        print("Hand it to the team members over a secure channel (not through the shared folder).", file=sys.stderr)
    else:
        print("Job key on this computer: " + ("YES" if signing.has_key(info) else "MISSING"))


def verify_all(path, info):
    """Returns a list of (what, 'ok' | error text, detail)."""
    k = signing.key(info)
    res = []

    def attempt(what, fn):
        try:
            res.append((what, "ok", fn()))
        except signing.SignatureError as e:
            res.append((what, str(e), None))
    attempt("team and roles (job.json)", lambda: signing.verify_job(path, k))
    attempt("task table and reviews", lambda: signing.verify_table(path, k))
    attempt("log", lambda: f"{signing.verify_log(path, k)} entries")
    if (path / "base.sig").exists():
        attempt("job base", lambda: verify_base(path, info))
    else:
        res.append(("job base", "ok", "not signed yet - the lead signs it on release"))
    for u in load_tasks(path):
        if part_exists(path, info, u["id"]):
            attempt(f"part {u['id']}", lambda u=u: "submitted by " + verify_part(path, info, u["id"])["by"]
                    + ("" if not info.get("reviewer") else
                       ", review ok" if extras.review_valid(path, info, u["id"]) else ", review pending"))
    return res


def cmd_verify(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    bad = 0
    for what, state, note in verify_all(path, info):
        if state == "ok":
            print(f"  ok        {what}" + (f" ({note})" if isinstance(note, str) else ""))
        else:
            bad += 1
            print(f"  MISMATCH  {what}: {state}")
    print("Signatures: " + ("all ok" if not bad else f"{bad} problems"))
    if bad:
        sys.exit(2)


# ---------------------------------------------------------------- code

def cmd_code(a):
    path = Path(a.path).resolve()
    info = job_info(path)
    if job_type(info) != "code":
        raise Error(f"This job is of type {job_type(info)} - 'cnb code ...' commands are for code jobs only.")
    if a.action == "copy":
        verify_base(path, info)
        codejob.copy(path, find(load_tasks(path), a.id)["id"], member(info, a.who), Error)
    elif a.action == "submit":
        tid, who = find(load_tasks(path), a.id)["id"], member(info, a.who)
        codejob.submit(path, tid, who, Error)
        signing.sign_files(path, signing.key(info), f"parts/{tid}.sig", [part_item(info, tid)], who)
    elif a.action == "check":
        verify_base(path, info)
        tid = find(load_tasks(path), a.id)["id"]
        verify_part(path, info, tid)
        if not codejob.check(path, tid, Error):
            sys.exit(2)
    elif a.action == "assemble":
        if member(info, a.who) != info["lead"]:
            raise Error("Only the lead assembles the project.")
        verify_base(path, info)
        present = [u["id"] for u in load_tasks(path) if part_exists(path, info, u["id"])]
        for tid in present:
            verify_part(path, info, tid)
        extras.require_reviews(path, info, present)
        if not codejob.assemble(path, load_tasks(path), a.allow_unfinished, Error):
            sys.exit(2)


# ---------------------------------------------------------------- web

def cmd_panel(a):
    import panel
    panel.serve(Path(a.path).resolve(), a.port, sys.modules[__name__])


def cmd_dashboard(a):
    dashboard.serve(Path(a.path).resolve(), a.port, sys.modules[__name__])


def presence_mark(a):
    """After every command that carries a name, writes a signed mark that the person (their Claude) is at work."""
    who = getattr(a, "who", None)
    path = Path(a.path).resolve()
    if not who or not (path / "job.json").exists():
        return
    try:
        info = job_info(path)
        names = info["team"] + ([info["reviewer"]] if info.get("reviewer") else [])
        who = next((j for j in names if j.lower() == who.lower()), None)
        if who:
            activity = " ".join(str(x) for x in (a.command, getattr(a, "action", ""), getattr(a, "id", ""),
                                                  getattr(a, "status", "")) if x)
            dashboard.write_presence(path, info, who, activity, signing)
    except Exception:
        pass


# ---------------------------------------------------------------- main

def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    default_who = os.environ.get("CNB_WHO")
    p = argparse.ArgumentParser(prog="cnb", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)

    def pr(name, fn, help_text):
        x = sub.add_parser(name, help=help_text)
        x.add_argument("path", help="job folder")
        x.set_defaults(fn=fn)
        return x

    x = pr("new", cmd_new, "create a job folder and the prompts for the team")
    x.add_argument("--team", required=True, help="comma-separated names, the first one is the lead")
    x.add_argument("--brief", help="text file with the brief (goes into the lead's prompt)")
    x.add_argument("--type", choices=["blender", "code", "template"], default="blender",
                   help="blender = a 3D scene built from parts, code = a programming project, "
                        "template = graphics from ready-made templates (Claude writes data only)")
    x = pr("prompt", cmd_prompt, "print the filled-in prompt for a team member")
    x.add_argument("--who", default=default_who)
    x.add_argument("--brief")
    x = pr("tasks", cmd_tasks, "print the task table")
    x.add_argument("--who", default=default_who)
    x.add_argument("--mine", action="store_true", help="only the tasks of --who")
    x.add_argument("--json", action="store_true")
    x = pr("add", cmd_add, "lead: create a task")
    x.add_argument("id")
    x.add_argument("--what", required=True)
    x.add_argument("--to", required=True)
    x.add_argument("--paths", help="code jobs only: folders/files the task owns, comma-separated")
    x.add_argument("--test", help="code jobs only: command that verifies the part (run in the project root)")
    x.add_argument("--template", help="template jobs only: a file from the templates\\ folder")
    x.add_argument("--who", default=default_who)
    x = pr("release", cmd_release, "lead: after approval switch waiting -> open and sign the base")
    x.add_argument("--who", default=default_who)
    x = pr("status", cmd_status, "change a task status (working / done / rework)")
    x.add_argument("id")
    x.add_argument("status")
    x.add_argument("--who", default=default_who)
    x.add_argument("--note", default="")
    x = pr("key", cmd_key, "job key on this computer (--show / --store)")
    x.add_argument("--show", action="store_true")
    x.add_argument("--store")
    x = pr("verify", cmd_verify, "verify the signatures of the table, log, base and parts")
    x = pr("panel", cmd_panel, "panel of a single job in the browser")
    x.add_argument("--port", type=int, default=8765)
    x = pr("dashboard", cmd_dashboard, "dashboard with the live neural map: who is involved where and working on "
                                       "what (path = folder that contains the jobs)")
    x.add_argument("--port", type=int, default=8770)

    b = sub.add_parser("blender", help="work with Blender in the background")
    bs = b.add_subparsers(dest="action", required=True)

    def bp(name, help_text):
        y = bs.add_parser(name, help=help_text)
        y.add_argument("path", help="job folder")
        y.set_defaults(fn=cmd_blender)
        return y

    y = bp("script", "run your bpy script (optionally on a .blend file); the script must save by itself")
    y.add_argument("script")
    y.add_argument("--blend", help="file relative to the job folder")
    y = bp("copy", "working copy of the blockout for a task: work\\<who>\\<ID>.blend")
    y.add_argument("id")
    y.add_argument("--who", default=default_who)
    y = bp("preview", "render from the camera into previews\\<name>.png")
    y.add_argument("blend", help="file relative to the job folder")
    y.add_argument("name")
    y.add_argument("--percent", type=int, default=50)
    y = bp("submit", "save parts\\<ID>.blend from the working copy, containing only the part's collection")
    y.add_argument("id")
    y.add_argument("--who", default=default_who)
    y = bp("check", "check a part against rules.json and the blockout")
    y.add_argument("id")
    y = bp("assemble", "lead: assemble scene.blend (Link) and make a test render")
    y.add_argument("--allow-unfinished", action="store_true")
    y = bp("part-preview", "reviewer: render the submitted part inside the blockout from the camera")
    y.add_argument("id")
    y = bp("info", "list objects, collections and the camera in a .blend file")
    y.add_argument("blend")

    extras.cnb = sys.modules[__name__]
    extras.register(sub, pr, default_who)
    k = sub.add_parser("code", help="programming project: working copy, part submission, check, assembly")
    ks = k.add_subparsers(dest="action", required=True)
    for name, help_text in (("copy", "working copy of the skeleton into work\\<who>\\<ID>\\"),
                            ("submit", "submit the files from the task paths into parts\\<ID>\\"),
                            ("check", "verify a part: paths, check commands and the part test"),
                            ("assemble", "lead: assemble result\\ and run the full test")):
        y = ks.add_parser(name, help=help_text)
        y.add_argument("path", help="job folder")
        if name != "assemble":
            y.add_argument("id")
        else:
            y.add_argument("--allow-unfinished", action="store_true")
        y.add_argument("--who", default=default_who)
        y.set_defaults(fn=cmd_code)

    a = p.parse_args()
    try:
        a.fn(a)
        presence_mark(a)
    except (Error, signing.SignatureError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
