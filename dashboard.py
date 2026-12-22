# -*- coding: utf-8 -*-
"""Dashboard: one page over a whole folder of jobs. Who is involved where and what they work on.

It only reads the shared folder. It listens on 127.0.0.1, so everyone runs it on their own computer.
"""
import datetime
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

APP = Path(__file__).resolve().parent
MAIN_PREVIEWS = ("scene", "blockout")


# ------------------------------------------------------------------ presence

def write_presence(path: Path, info, who, activity, signing):
    """Called by cnb after every command: a signed mark "I am here and doing this"."""
    try:
        k = signing.key(info)
    except Exception:
        return
    body = {"who": who, "computer": os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME", "?"),
            "activity": activity, "time": datetime.datetime.now().isoformat(timespec="seconds")}
    d = path / "presence"
    d.mkdir(exist_ok=True)
    canon = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    tmp = d / f"{who}.tmp"
    tmp.write_text(json.dumps({"body": body, "signature": signing.mac(k, canon)}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / f"{who}.json")


def read_presence(path: Path, info, signing):
    out = {}
    try:
        k = signing.key(info)
    except Exception:
        k = None
    for p in (path / "presence").glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            body = d["body"]
            canon = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
            body["verified"] = bool(k) and signing.hmac.compare_digest(d["signature"], signing.mac(k, canon))
            out[body["who"]] = body
        except Exception:
            continue
    return out


# ------------------------------------------------------------------ data

def _log(path: Path, count=60):
    p = path / "log.md"
    out = []
    if not p.exists():
        return out
    for r in p.read_text(encoding="utf-8").splitlines():
        if not r.startswith("- "):
            continue
        parts = [x.strip() for x in r[2:].rsplit(" | #", 1)[0].split(" | ", 3)]
        if len(parts) == 4:
            out.append({"time": parts[0], "who": parts[1], "task": parts[2], "text": parts[3]})
    return out[-count:]


class Data:
    def __init__(self, root: Path, cnb):
        self.root, self.cnb, self._sigs = root, cnb, {}

    def jobs(self):
        if (self.root / "job.json").exists():
            return [self.root]
        return sorted(p.parent for p in self.root.glob("*/job.json"))

    def signatures(self, path, info):
        """Verification hashes every part, so it runs at most once per half minute."""
        m = self._sigs.get(path)
        if m and time.time() - m[0] < 30:
            return m[1]
        try:
            v = [{"what": w, "ok": s == "ok", "text": "" if s == "ok" else s} for w, s, _ in self.cnb.verify_all(path, info)]
        except Exception as e:
            v = [{"what": "job key", "ok": False, "text": str(e)}]
        self._sigs[path] = (time.time(), v)
        return v

    def one(self, path: Path):
        cnb = self.cnb
        try:
            info = cnb.job_info(path)
        except Exception as e:
            return {"folder": path.name, "name": path.name, "error": str(e), "team": [], "tasks": [], "log": [],
                    "signatures": [{"what": "job", "ok": False, "text": str(e)}], "previews": {}, "presence": {}}
        tasks = cnb.load_tasks(path)
        previews = {p.stem: int(p.stat().st_mtime) for p in (path / "previews").glob("*.png")}
        for u in tasks:
            u["preview"] = previews.get(u["id"]) and u["id"]
            u["part"] = cnb.part_exists(path, info, u["id"])
            if info.get("reviewer") and u["status"] == "done":
                u["review"] = "ok" if cnb.extras.review_valid(path, info, u["id"]) else "pending"
            k = path / "previews" / f"{u['id']}.check.json"
            if k.exists():
                try:
                    v = json.loads(k.read_text(encoding="utf-8"))
                    u["check"] = {"errors": len(v["errors"]), "summary": v.get("summary", "")}
                except Exception:
                    pass
        main = next((n for n in MAIN_PREVIEWS if n in previews), None)
        if not main and previews:
            main = max(previews, key=previews.get)
        return {"folder": path.name, "name": info["name"], "type": cnb.job_type(info), "team": info["team"],
                "lead": info["lead"], "reviewer": info.get("reviewer"), "created": info.get("created"),
                "tasks": tasks, "previews": previews, "main": main, "log": _log(path),
                "signatures": self.signatures(path, info), "presence": read_presence(path, info, cnb.signing)}

    def overview(self):
        jobs = [self.one(c) for c in self.jobs()]
        people = {}
        for z in jobs:
            names = [(j, "lead" if j == z.get("lead") else "member") for j in z["team"]]
            if z.get("reviewer"):
                names.append((z["reviewer"], "reviewer"))
            for j, role in names:
                c = people.setdefault(j, {"name": j, "jobs": [], "working": [], "waiting": 0, "done": 0,
                                          "last": None, "activity": "", "computer": None, "verified": True})
                c["jobs"].append({"folder": z["folder"], "name": z["name"], "role": role})
                for u in z["tasks"]:
                    if u["who"] != j:
                        continue
                    if u["status"] == "working":
                        c["working"].append({"id": u["id"], "what": u["what"], "job": z["name"], "folder": z["folder"]})
                    elif u["status"] in ("open", "rework", "waiting"):
                        c["waiting"] += 1
                    elif u["status"] == "done":
                        c["done"] += 1
                if role == "reviewer":
                    c["waiting"] += sum(1 for u in z["tasks"] if u.get("review") == "pending")
                last = next((d for d in reversed(z["log"]) if d["who"] == j), None)
                if last and (not c["last"] or last["time"] > c["last"]):
                    c["last"] = last["time"]
                    c["activity"] = f"{last['task']}: {last['text']}" if last["task"] != "-" else last["text"]
                p = z["presence"].get(j)
                if p:
                    t = p["time"].replace("T", " ")
                    if not c["last"] or t >= c["last"]:
                        c["last"], c["activity"] = t, f"{p['activity']} ({z['name']})"
                    c["computer"] = p["computer"]
                    c["verified"] = c["verified"] and p["verified"]
        for z in jobs:
            z.pop("presence", None)
        return {"now": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "root": str(self.root),
                "jobs": jobs, "people": sorted(people.values(), key=lambda c: c["name"])}


# ------------------------------------------------------------------ server

def serve(root: Path, port, cnb):
    data = Data(root, cnb)
    if not data.jobs():
        raise cnb.Error(f"There is no job in {root} (looking for subfolders with job.json).")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, ctype, body):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = unquote(self.path.split("?")[0])
            if url == "/":
                self.send(200, "text/html; charset=utf-8", (APP / "dashboard.html").read_bytes())
            elif url == "/api/overview":
                self.send(200, "application/json; charset=utf-8",
                          json.dumps(data.overview(), ensure_ascii=False).encode("utf-8"))
            elif url.startswith("/img/"):
                parts = url[5:].split("/")
                jobs = {c.name: c for c in data.jobs()}
                if len(parts) == 2 and parts[0] in jobs:
                    p = jobs[parts[0]] / "previews" / (Path(parts[1]).name)
                    if p.suffix == ".png" and p.exists():
                        return self.send(200, "image/png", p.read_bytes())
                self.send(404, "text/plain", b"not found")
            else:
                self.send(404, "text/plain", b"not found")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Dashboard over {root}: http://127.0.0.1:{port}/   (Ctrl+C stops it)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
