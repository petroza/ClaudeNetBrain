# -*- coding: utf-8 -*-
"""Panel of a single job: http://127.0.0.1:<port>/ - it only reads the shared folder."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

APP = Path(__file__).resolve().parent


def serve(path: Path, port, cnb):
    cnb.job_info(path)

    def state():
        info = cnb.job_info(path)
        tasks = cnb.load_tasks(path)
        previews = {p.stem: int(p.stat().st_mtime) for p in (path / "previews").glob("*.png")}
        for u in tasks:
            u["part"] = cnb.part_exists(path, info, u["id"])
            u["preview"] = previews.get(u["id"])
            if info.get("reviewer"):
                u["review"] = "ok" if cnb.extras.review_valid(path, info, u["id"]) else "pending"
            k = path / "previews" / f"{u['id']}.check.json"
            if k.exists():
                try:
                    v = json.loads(k.read_text(encoding="utf-8"))
                    u["check"] = {"errors": v["errors"], "warnings": v["warnings"], "summary": v.get("summary", "")}
                except Exception:
                    pass
        d = path / "log.md"
        lines = d.read_text(encoding="utf-8").splitlines()[-40:] if d.exists() else []
        t = cnb.job_type(info)
        try:
            sigs = [{"what": w, "ok": s == "ok", "text": "" if s == "ok" else s} for w, s, _ in cnb.verify_all(path, info)]
        except Exception as e:
            sigs = [{"what": "key", "ok": False, "text": str(e)}]
        log = path / "previews" / "assembly.log"
        return {"job": {x: info.get(x) for x in ("name", "team", "lead", "reviewer")}, "signatures": sigs,
                "type": t, "tasks": tasks, "previews": previews,
                "assembly": log.read_text(encoding="utf-8")[-4000:] if log.exists() else "",
                "log": [r[2:] for r in reversed(lines) if r.startswith("- ")],
                "files": {f: (path / f).exists() for f in
                          ("brief.md", "rules.md", "rules.json", cnb.ROUGH_BUILD[t],
                           {"code": "result", "template": "output"}.get(t, "scene.blend"))}}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, ctype, data):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = unquote(self.path.split("?")[0])
            if url == "/":
                self.send(200, "text/html; charset=utf-8", (APP / "panel.html").read_bytes())
            elif url == "/api/state":
                self.send(200, "application/json; charset=utf-8",
                          json.dumps(state(), ensure_ascii=False).encode("utf-8"))
            elif url.startswith("/preview/"):
                p = path / "previews" / (Path(url[9:]).name)
                if p.suffix == ".png" and p.exists():
                    self.send(200, "image/png", p.read_bytes())
                else:
                    self.send(404, "text/plain", b"not found")
            else:
                self.send(404, "text/plain", b"not found")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Panel of job {path.name}: http://127.0.0.1:{port}/   (Ctrl+C stops it)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
