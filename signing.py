# -*- coding: utf-8 -*-
"""Signatures over the shared folder (HMAC-SHA256 with the team key).

The job key never lives in the shared folder. Every computer keeps its own copy in
%USERPROFILE%\\.claudenetbrain\\keys.json (or in the folder named by CNB_KEYS).
Without the key nobody can validly write to the task table or the log, or submit
a part, and any change made outside the cnb tool is noticed by everyone else.

Signing is not encryption: anyone with access to the folder can read the files.
The key is shared by the team, so it proves "a team member did this", not which one.
"""
import datetime
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

IGNORE = {"__pycache__", "node_modules", ".git", ".venv", "venv", ".pytest_cache", ".mypy_cache",
          "dist", "build", ".idea", ".vscode"}


class SignatureError(Exception):
    pass


def _store() -> Path:
    d = Path(os.environ.get("CNB_KEYS") or Path.home() / ".claudenetbrain")
    d.mkdir(parents=True, exist_ok=True)
    return d / "keys.json"


def _load_store():
    p = _store()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def fingerprint(key_hex):
    return hashlib.sha256(bytes.fromhex(key_hex)).hexdigest()[:12]


def new_key(job_id):
    k = secrets.token_hex(32)
    save_key(job_id, k)
    return k


def save_key(job_id, key_hex):
    s = _load_store()
    s[job_id] = key_hex
    p = _store()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def has_key(info):
    k = _load_store().get(info.get("id", ""))
    return bool(k) and fingerprint(k) == info.get("fingerprint")


def key(info) -> bytes:
    k = _load_store().get(info.get("id", ""))
    if not k:
        raise SignatureError("This computer does not have the job key. The lead shows it with "
                             "'cnb key <JOB> --show'; store it here with: cnb key <JOB> --store <KEY>")
    if fingerprint(k) != info.get("fingerprint"):
        raise SignatureError("The stored key does not belong to this job (fingerprint mismatch).")
    return bytes.fromhex(k)


def mac(k: bytes, data: bytes) -> str:
    return hmac.new(k, data, hashlib.sha256).hexdigest()


# ------------------------------------------------------------------ job.json (team, lead, reviewer)

def sign_job(path: Path, k: bytes):
    (path / "job.sig").write_text(mac(k, (path / "job.json").read_bytes()), encoding="ascii")


def verify_job(path: Path, k: bytes):
    p = path / "job.sig"
    if not p.exists() or not hmac.compare_digest(p.read_text(encoding="ascii").strip(),
                                                 mac(k, (path / "job.json").read_bytes())):
        raise SignatureError("The signature of job.json does not match: someone changed the team, the lead "
                             "or the reviewer outside the cnb tool. Stop and tell your human.")


# ------------------------------------------------------------------ task table

def _table(path: Path) -> bytes:
    data = b""
    for f in ("tasks.md", "tasks.json"):
        p = path / f
        data += f.encode() + b"\0" + (p.read_bytes() if p.exists() else b"") + b"\0"
    p = path / "reviews.json"
    if p.exists():
        data += b"reviews.json\0" + p.read_bytes() + b"\0"
    return data


def sign_table(path: Path, k: bytes):
    (path / "tasks.sig").write_text(mac(k, _table(path)), encoding="ascii")


def verify_table(path: Path, k: bytes):
    p = path / "tasks.sig"
    if not p.exists() or not hmac.compare_digest(p.read_text(encoding="ascii").strip(), mac(k, _table(path))):
        raise SignatureError("The signature of the task table does not match: tasks.md or tasks.json was changed "
                             "outside the cnb tool (or without the key). Stop and tell your human.")


# ------------------------------------------------------------------ log (signature chain)

def log_append(path: Path, k: bytes, line: str):
    p = path / "log.md"
    previous = ""
    if p.exists():
        for r in reversed(p.read_text(encoding="utf-8").splitlines()):
            if r.startswith("- ") and " | #" in r:
                previous = r.rsplit(" | #", 1)[1]
                break
    sig = mac(k, (previous + "\n" + line).encode("utf-8"))[:20]
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"- {line} | #{sig}\n")


def verify_log(path: Path, k: bytes):
    p = path / "log.md"
    previous, n = "", 0
    if not p.exists():
        return 0
    for i, r in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not r.startswith("- "):
            continue
        if " | #" not in r:
            raise SignatureError(f"log.md, line {i}: entry without a signature.")
        line, sig = r[2:].rsplit(" | #", 1)
        if not hmac.compare_digest(sig, mac(k, (previous + "\n" + line).encode("utf-8"))[:20]):
            raise SignatureError(f"log.md, line {i}: signature mismatch (entry changed, inserted, or another one is missing).")
        previous, n = sig, n + 1
    return n


# ------------------------------------------------------------------ file manifests (parts, base)

def _files(path: Path, items):
    for item in items:
        p = path / item
        if p.is_file():
            yield item.replace("\\", "/")
        elif p.is_dir():
            for d, dirs, names in os.walk(p):
                dirs[:] = sorted(s for s in dirs if s not in IGNORE)
                for j in sorted(names):
                    if not j.endswith((".pyc", ".tmp")):
                        yield str(Path(d, j).relative_to(path)).replace("\\", "/")


def _hash(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sign_files(path: Path, k: bytes, sig_file: str, items, who, when=None):
    body = {"by": who, "time": when or datetime.datetime.now().isoformat(timespec="seconds"),
            "items": list(items),
            "files": {r: _hash(path / r) for r in _files(path, items)}}
    canon = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    (path / sig_file).write_text(
        json.dumps({"body": body, "signature": mac(k, canon)}, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(body["files"])


def verify_files(path: Path, k: bytes, sig_file: str, what="files"):
    p = path / sig_file
    if not p.exists():
        raise SignatureError(f"{what}: signature is missing ({sig_file}).")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        body = d["body"]
        canon = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
        valid = hmac.compare_digest(d["signature"], mac(k, canon))
    except Exception:
        valid = False
    if not valid:
        raise SignatureError(f"{what}: the signature in {sig_file} is invalid.")
    now = {r: _hash(path / r) for r in _files(path, body["items"])}
    changed = sorted(r for r in now if r in body["files"] and now[r] != body["files"][r])
    extra = sorted(set(now) - set(body["files"]))
    missing = sorted(set(body["files"]) - set(now))
    if changed or extra or missing:
        parts = [f"changed: {', '.join(changed[:6])}" if changed else "",
                 f"added: {', '.join(extra[:6])}" if extra else "",
                 f"missing: {', '.join(missing[:6])}" if missing else ""]
        raise SignatureError(f"{what}: content does not match the signature by {body['by']} from {body['time']} ("
                             + "; ".join(c for c in parts if c) + ").")
    return body
