"""Verifies the hosted Supabase setup. No LLM calls, no secrets printed.

    python -m backend.db.check_supabase
"""
import socket
import sys
from urllib.parse import urlparse

import httpx

from backend.config import settings

PROBE = "__setup_check__"


def main() -> int:
    url, key = settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY
    if not url or not key:
        print("FAIL  SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set in .env")
        return 1

    host = urlparse(url).hostname or ""
    ref = host.split(".")[0]
    print(f"URL   {url}  (project ref has {len(ref)} chars; Supabase refs are 20)")
    try:
        socket.gethostbyname(host)
        print("OK    DNS resolves")
    except OSError:
        print("FAIL  DNS does not resolve: copy the Project URL again from "
              "Supabase -> Project Settings -> Data API")
        return 1

    if key.startswith("sb_publishable_"):
        print("WARN  this looks like a public key; use the secret / service_role key")
    h = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    ok = True
    with httpx.Client(base_url=f"{url}/rest/v1", headers=h, timeout=20) as c:
        for table in ("beta_sessions", "resume_jobs", "feedback_submissions"):
            r = c.get(f"/{table}", params={"select": "*", "limit": 1})
            if r.status_code == 200:
                print(f"OK    table {table}")
            else:
                ok = False
                hint = " (run backend/db/schema.sql)" if r.status_code == 404 or "PGRST205" in r.text else ""
                print(f"FAIL  table {table}: HTTP {r.status_code} {r.text[:160]}{hint}")
        if not ok:
            return 1

        # Round trip: create probe session, +1 / -1 via the RPC, delete it.
        r = c.post("/beta_sessions", json={"session_token": PROBE, "generation_count": 0},
                   headers={"Prefer": "resolution=merge-duplicates,return=representation"})
        print(("OK  " if r.status_code in (200, 201) else "FAIL") + f"  write  (HTTP {r.status_code})")
        up = c.post("/rpc/adjust_generation_count", json={"p_session_token": PROBE, "p_delta": 1})
        down = c.post("/rpc/adjust_generation_count", json={"p_session_token": PROBE, "p_delta": -1})
        rpc_ok = up.status_code == 200 and down.status_code == 200 and up.json() == 1 and down.json() == 0
        print(("OK  " if rpc_ok else "FAIL") + f"  quota RPC (HTTP {up.status_code}/{down.status_code}: {up.text[:80]})")
        d = c.delete("/beta_sessions", params={"session_token": f"eq.{PROBE}"})
        print(("OK  " if d.status_code in (200, 204) else "FAIL") + f"  delete (HTTP {d.status_code})")
        ok = ok and r.status_code in (200, 201) and rpc_ok and d.status_code in (200, 204)

    print("\nSupabase is ready." if ok else "\nSupabase setup incomplete (see FAIL lines).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
