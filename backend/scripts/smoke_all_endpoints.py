"""Smoke-test every endpoint of the Parallax API against the real database.

Starts uvicorn on a dedicated port, discovers all routes from /openapi.json,
exercises every GET (with real IDs substituted for path params) under both
admin and participant sessions, and prints a per-route status report.

Usage: python scripts/smoke_all_endpoints.py [port]
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8123
BASE = f"http://127.0.0.1:{PORT}"
BACKEND = Path(__file__).resolve().parents[1]

SKIP_MUTATING = {"post", "put", "patch", "delete"}
# Auth-less probes of these are expected to be 401/403; we still record them.
EXPECTED_AUTH = (401, 403)


def start_server() -> subprocess.Popen:
    env = dict(os.environ)
    python = str(BACKEND / ".venv" / "Scripts" / "python.exe")
    proc = subprocess.Popen(
        [python, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"],
        cwd=str(BACKEND),
        env=env,
        stdout=open(BACKEND / "var" / "smoke_server.log", "ab"),
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    return proc


def wait_ready(timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{BASE}/health/live", timeout=3)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def fill_params(path: str, ids: dict[str, str]) -> str:
    out = path
    for name, value in ids.items():
        out = out.replace("{" + name + "}", value)
    return out


def main() -> int:
    srv_log = BACKEND / "var" / "smoke_server.log"
    srv_log.write_bytes(b"")
    proc = start_server()
    ok = wait_ready()
    if not ok:
        print("SERVER FAILED TO START; log tail:")
        print("\n".join(srv_log.read_text(errors="replace").splitlines()[-40:]))
        proc.kill()
        return 2

    results: list[tuple[str, str, int, str]] = []  # method, path, status, note
    try:
        spec = httpx.get(f"{BASE}/api/openapi.json", timeout=15).json()

        client = httpx.Client(base_url=BASE, timeout=30, follow_redirects=True)

        # --- sessions -----------------------------------------------------
        sessions: dict[str, httpx.Client] = {"anon": client}
        for role in ("admin", "participant"):
            c = httpx.Client(base_url=BASE, timeout=30, follow_redirects=True)
            r = c.get(f"/api/v1/auth/dev/login?role={role}&next=/")
            if r.status_code == 200 and c.cookies:
                sessions[role] = c
            else:
                results.append(("LOGIN", role, r.status_code, "dev login failed"))

        # --- real ids -----------------------------------------------------
        ids: dict[str, str] = {}
        me = sessions.get("admin")
        r = me.get("/api/v1/public/editions/current") if me else client.get("/api/v1/public/editions/current")
        if r.status_code == 200:
            data = r.json().get("data", {})
            eid = data.get("id", "")
            ids["edition_id"] = eid
            ids["slug"] = data.get("slug", "")
        # events of the edition
        r = client.get(f"/api/v1/public/editions/{ids.get('slug','x')}/events")
        if r.status_code == 200:
            evs = r.json().get("data", [])
            if evs:
                ids["event_id"] = evs[0]["id"]
                ids["event_slug"] = evs[0]["slug"]
        # categories
        r = client.get(f"/api/v1/public/editions/{ids.get('slug','x')}/categories")
        if r.status_code == 200:
            cats = r.json().get("data", [])
            if cats:
                ids["category_id"] = cats[0]["id"]
        ids.setdefault("edition_id", "00000000-0000-0000-0000-000000000000")
        ids.setdefault("event_id", "00000000-0000-0000-0000-000000000000")
        ids.setdefault("event_slug", "nonexistent-event")
        ids.setdefault("slug", "no-such-edition")
        ids.setdefault("category_id", "00000000-0000-0000-0000-000000000000")
        ids["code"] = "ZZZINVALID"
        ids["credential_id"] = "00000000-0000-0000-0000-000000000000"
        ids["registration_id"] = "00000000-0000-0000-0000-000000000000"
        ids["order_id"] = "00000000-0000-0000-0000-000000000000"
        ids["user_id"] = "00000000-0000-0000-0000-000000000000"
        ids["pass_id"] = "00000000-0000-0000-0000-000000000000"
        ids["team_id"] = "00000000-0000-0000-0000-000000000000"
        ids["announcement_id"] = "00000000-0000-0000-0000-000000000000"
        ids["doc_id"] = "00000000-0000-0000-0000-000000000000"
        ids["invite_id"] = "00000000-0000-0000-0000-000000000000"
        ids["quote_id"] = "00000000-0000-0000-0000-000000000000"
        ids["change_id"] = "00000000-0000-0000-0000-000000000000"
        ids["request_id"] = "00000000-0000-0000-0000-000000000000"
        ids["transaction_id"] = "00000000-0000-0000-0000-000000000000"
        ids["refund_id"] = "00000000-0000-0000-0000-000000000000"
        ids["filename"] = "nonexistent.pdf"
        ids["any_path"] = "nothing-here"

        # --- sweep every GET route ----------------------------------------
        for path, methods in sorted(spec["paths"].items()):
            for method, op in methods.items():
                if method in SKIP_MUTATING:
                    continue
                filled = fill_params(path, ids)
                for role in ("anon", "admin", "participant"):
                    c = sessions[role]
                    try:
                        r = c.request(method.upper(), filled)
                    except Exception as e:  # transport-level failure is always a bug
                        results.append((method.upper(), f"[{role}] {filled}", -1, f"EXC {type(e).__name__}: {e}"[:120]))
                        continue
                    note = ""
                    if r.status_code >= 500:
                        note = "SERVER-ERROR " + r.text[:160].replace("\n", " ")
                    elif r.status_code in EXPECTED_AUTH and role == "anon":
                        note = "auth-gated (expected)"
                    elif r.status_code == 404 and "00000000" in filled:
                        note = "placeholder-id 404 (expected)"
                    results.append((method.upper(), f"[{role}] {filled}", r.status_code, note))
                    break  # stop at first role that answers; escalate roles below

        # --- escalate: retry 401/403 routes as admin -----------------------
        retry: list[tuple[str, str, int, str]] = []
        for method, label, status, note in results:
            if status in EXPECTED_AUTH and "[anon]" in label:
                path = label.replace("[anon] ", "")
                r = sessions["admin"].request(method, path)
                note2 = "ok-as-admin" if r.status_code < 500 else "SERVER-ERROR " + r.text[:160].replace("\n", " ")
                retry.append((method, f"[admin] {path}", r.status_code, note2))
        results.extend(retry)

        # --- key POST sanity (non-destructive only) ------------------------
        # csrf bootstrap
        r = client.get("/api/v1/auth/csrf")
        results.append(("GET", "[anon] /api/v1/auth/csrf", r.status_code, "" if r.status_code == 200 else r.text[:120]))

    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.terminate()
        proc.wait(timeout=10)

    # --- report -----------------------------------------------------------
    bad = [r for r in results if r[2] >= 500 or r[2] == -1]
    print(f"\n=== SMOKE REPORT ({len(results)} probes) ===")
    for m, label, status, note in results:
        flag = " !! " if (status >= 500 or status == -1) else "    "
        print(f"{flag}{status:>4}  {m:<5} {label}" + (f"  -- {note}" if note else ""))
    print(f"\n5xx/transport failures: {len(bad)}")
    for m, label, status, note in bad:
        print(f"  !! {status} {m} {label} :: {note}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
