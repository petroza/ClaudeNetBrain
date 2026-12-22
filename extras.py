# -*- coding: utf-8 -*-
"""The independent reviewer (reviews) and jobs of type "template" (Claude writes data, not pictures)."""
import datetime
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

cnb = None  # the cnb module; cnb.py sets it after loading


# ================================================================ reviewer and reviews

def reviews(path: Path):
    p = path / "reviews.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def part_fingerprint(path: Path, tid):
    p = path / "parts" / f"{tid}.sig"
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def review_valid(path: Path, info, tid):
    """Always valid without a reviewer. With one, only if they reviewed exactly this version of the part."""
    if not info.get("reviewer"):
        return True
    p = reviews(path).get(tid)
    return bool(p) and p["part"] == part_fingerprint(path, tid)


def require_reviews(path: Path, info, ids):
    missing = [i for i in ids if not review_valid(path, info, i)]
    if missing:
        raise cnb.Error(f"No valid review by the reviewer ({info['reviewer']}): {', '.join(missing)}. "
                        "The reviewer must review the current version of the part (cnb review).")


def cmd_reviewer(a):
    path = Path(a.path).resolve()
    info = cnb.job_info(path)
    if not a.set:
        print("Reviewer: " + (info.get("reviewer") or "not appointed"))
        return
    if cnb.member(info, a.who) != info["lead"]:
        raise cnb.Error("Only the lead appoints the reviewer.")
    name = a.set.strip()
    if any(name.lower() == j.lower() for j in info["team"]):
        raise cnb.Error("The reviewer must not be a team member who builds parts - they would be reviewing themselves.")
    with cnb.Lock(path):
        info["reviewer"] = name
        cnb.save_info(path, info)
        cnb.log(path, info["lead"], "-", f"reviewer appointed: {name}")
    (path / "_prompts" / f"{name}.md").write_text(reviewer_prompt(path, info), encoding="utf-8")
    print(f"The reviewer is {name}. Assembly now requires their review of every part.")
    print(f"Prompt for their Claude: {path / '_prompts' / (name + '.md')}")


REVIEWER_COMMANDS = {
    "blender": """  {CNB} blender check <JOB> <ID>           measurements: palette, triangles, position, camera frame
  {CNB} blender part-preview <JOB> <ID>    render of the submitted part inside the blockout from the
                                          camera into previews\\<ID>_review.png - look at it
  {CNB} blender info <JOB> parts\\<ID>.blend   what the part file really contains""",
    "code": """  {CNB} code check <JOB> <ID>              check commands and the part test on skeleton + part
  Read the part files directly in parts\\<ID>\\ and compare them with skeleton\\INTERFACE.md.""",
    "template": """  {CNB} template check <JOB> <ID>          applies the submitted state to the template, measures the
                                          texts (frame, safe zone, overlaps, lengths) and renders
                                          previews\\<ID>.png - look at it
  Read the state in parts\\<ID>.json and compare every number and name in it with the task text.""",
}


def reviewer_prompt(path, info):
    t = (cnb.APP / "prompts" / "prompt_reviewer.md").read_text(encoding="utf-8")
    tool = f'python "{cnb.APP / "cnb.py"}"'
    return (t.replace("{COMMANDS}", REVIEWER_COMMANDS[cnb.job_type(info)])
             .replace("{NAME}", info["reviewer"]).replace("{FOLDER}", str(path) + os.sep)
             .replace("{TEAM}", ", ".join(info["team"])).replace("{LEAD}", info["lead"])
             .replace("{CNB}", tool))


def cmd_review(a):
    path = Path(a.path).resolve()
    info = cnb.job_info(path)
    reviewer = info.get("reviewer")
    if not reviewer:
        raise cnb.Error("The job has no reviewer (the lead appoints one: cnb reviewer <JOB> --set NAME --who ...).")
    if (a.who or "").lower() != reviewer.lower():
        raise cnb.Error(f"Only the reviewer ({reviewer}) gives reviews.")
    verdict = a.verdict.lower()
    if verdict not in ("ok", "rework"):
        raise cnb.Error("The verdict is 'ok' or 'rework'.")
    if verdict == "rework" and not a.note:
        raise cnb.Error("With verdict 'rework' add --note: what exactly is wrong and against what.")
    with cnb.Lock(path):
        cnb.signing.verify_table(path, cnb.signing.key(info))
        tasks = cnb.load_tasks(path)
        u = cnb.find(tasks, a.id)
        if u["status"] != "done":
            raise cnb.Error(f"Task {u['id']} is '{u['status']}'. Only tasks in status 'done' are reviewed.")
        cnb.verify_part(path, info, u["id"])
        p = reviews(path)
        if verdict == "ok":
            p[u["id"]] = {"part": part_fingerprint(path, u["id"]), "by": reviewer, "note": a.note,
                          "time": datetime.datetime.now().isoformat(timespec="seconds")}
        else:
            p.pop(u["id"], None)
            u["status"] = "rework"
            u["note"] = f"[reviewer {reviewer}] {a.note}"
        tmp = path / "reviews.json.tmp"
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path / "reviews.json")
        cnb.write_tasks(path, info, tasks)
        cnb.log(path, reviewer, u["id"], f"review: {verdict}" + (f" | {a.note}" if a.note else ""))
    print(f"{u['id']}: review {verdict}" + (" - sent back to the author for rework" if verdict == "rework" else ""))


# ================================================================ jobs of type template

def _task_template(path, tid):
    m = cnb.codejob.meta(path).get(tid) or {}
    if not m.get("template"):
        raise cnb.Error(f"Task {tid} has no template assigned.")
    p = path / "templates" / m["template"]
    if not p.exists():
        raise cnb.Error(f"Template {p} does not exist.")
    return p


def _print_measurements(v):
    for e in v["errors"]:
        print(f"  ERROR: {e}")
    for w in v["warnings"]:
        print(f"  warning: {w}")
    for n, t in (v.get("texts") or {}).items():
        print(f"  {n}: {t['chars']} chars, in frame x {t['x'][0]:.2f}-{t['x'][1]:.2f}, y {t['y'][0]:.2f}-{t['y'][1]:.2f}")


def cmd_template(a):
    path = Path(a.path).resolve()
    info = cnb.job_info(path)
    if cnb.job_type(info) != "template":
        raise cnb.Error("This job is not of type template.")
    bl = cnb.bl("template.py")
    if a.action == "describe":
        p = path / "templates" / a.template
        if not p.exists():
            raise cnb.Error(f"Template {p} does not exist. The templates\\ folder contains: "
                            + ", ".join(x.name for x in (path / "templates").glob("*.blend")))
        print(json.dumps(cnb.blender(bl, ["describe"], blend=p), ensure_ascii=False, indent=2))
        return
    tid = cnb.find(cnb.load_tasks(path), a.id)["id"]
    tpl = _task_template(path, tid)
    rules = path / "rules.json"
    if a.action == "copy":
        who = cnb.member(info, a.who)
        cnb.verify_base(path, info)
        dst = path / "work" / who / f"{tid}.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            print(f"The working state already exists, continue in it: {dst}")
        else:
            d = cnb.blender(bl, ["describe"], blend=tpl)
            state = {"template": tpl.name,
                     "texts": {k: v["value"] for k, v in d["texts"].items()},
                     "params": {k: v["value"] for k, v in d["params"].items()},
                     "collections": {k: v["value"] for k, v in d["collections"].items()}}
            dst.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Working state (template defaults): {dst}")
        print(f"What can be set and within which limits: cnb template describe <JOB> {tpl.name}")
    elif a.action == "preview":
        who = cnb.member(info, a.who)
        state = path / "work" / who / f"{tid}.json"
        if not state.exists():
            raise cnb.Error(f"Working state {state} does not exist. First: cnb template copy ...")
        out = path / "previews" / f"{tid}.png"
        v = cnb.blender(bl, ["apply", state, rules, out, 50], blend=tpl)
        _print_measurements(v)
        print(f"Preview: {out} - " + ("no errors" if not v["errors"] else f"{len(v['errors'])} ERRORS"))
    elif a.action == "submit":
        who = cnb.member(info, a.who)
        state = path / "work" / who / f"{tid}.json"
        if not state.exists():
            raise cnb.Error(f"Working state {state} does not exist.")
        json.loads(state.read_text(encoding="utf-8"))
        shutil.copy2(state, path / "parts" / f"{tid}.json")
        cnb.signing.sign_files(path, cnb.signing.key(info), f"parts/{tid}.sig", [f"parts/{tid}.json"], who)
        print(f"State submitted: parts\\{tid}.json")
    elif a.action == "check":
        cnb.verify_base(path, info)
        cnb.verify_part(path, info, tid)
        out = path / "previews" / f"{tid}.png"
        v = cnb.blender(bl, ["apply", path / "parts" / f"{tid}.json", rules, out, 50], blend=tpl)
        v["summary"] = f"{len(v.get('texts') or {})} texts measured"
        _print_measurements(v)
        (path / "previews" / f"{tid}.check.json").write_text(
            json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{tid}: {v['summary']} - " + ("OK" if not v["errors"] else f"{len(v['errors'])} ERRORS"))
        if v["errors"]:
            sys.exit(2)
    elif a.action == "final":
        if cnb.member(info, a.who) != info["lead"]:
            raise cnb.Error("Only the lead makes the final output, after the human approves it.")
        u = cnb.find(cnb.load_tasks(path), tid)
        if u["status"] != "done":
            raise cnb.Error(f"Task {tid} is '{u['status']}'; a final can be made only from 'done'.")
        cnb.verify_base(path, info)
        cnb.verify_part(path, info, tid)
        require_reviews(path, info, [tid])
        (path / "output").mkdir(exist_ok=True)
        out = path / "output" / f"{tid}.png"
        blend = path / "output" / f"{tid}.blend"
        v = cnb.blender(bl, ["apply", path / "parts" / f"{tid}.json", rules, out, 100, blend], blend=tpl)
        _print_measurements(v)
        if v["errors"]:
            raise cnb.Error("The state has errors; no final was made.")
        cnb.log(path, info["lead"], tid, "final output rendered")
        print(f"Final: {out}\nEditable file for the designer: {blend}")


def register(sub, pr, default_who):
    x = pr("reviewer", cmd_reviewer, "lead: appoint the independent reviewer (--set NAME)")
    x.add_argument("--set")
    x.add_argument("--who", default=default_who)
    x = pr("review", cmd_review, "reviewer: review a finished part (ok / rework)")
    x.add_argument("id")
    x.add_argument("verdict")
    x.add_argument("--who", default=default_who)
    x.add_argument("--note", default="")

    s = sub.add_parser("template", help="graphics from a template: Claude fills in a JSON state, the template keeps the look")
    ss = s.add_subparsers(dest="action", required=True)
    for name, help_text in (("describe", "what can be set in a template and within which limits"),
                            ("copy", "working state with the defaults into work\\<who>\\<ID>.json"),
                            ("preview", "apply the working state, measure the texts and render a preview"),
                            ("submit", "submit the state into parts\\<ID>.json"),
                            ("check", "verify the submitted state: limits, texts in frame, overlaps"),
                            ("final", "lead: full render and an editable .blend into output\\")):
        y = ss.add_parser(name, help=help_text)
        y.add_argument("path", help="job folder")
        y.add_argument("template" if name == "describe" else "id")
        y.add_argument("--who", default=default_who)
        y.set_defaults(fn=cmd_template)
