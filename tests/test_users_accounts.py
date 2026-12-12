"""Account management test (2026-12-12, in-process, temp DB).

Covers the admin account surface shipped in the same commit:
* first account auto-promoted to admin; role column visible on /api/auth/me
* GET/POST /api/users (+ duplicate 409, weak password 422, role validation)
* non-admin -> 403 on every account route
* admin password reset (no 'current'), login with the new password
* role promote/demote: last-admin guard, self-demotion refused (409)
* delete account:
    - 'wipe'    -> owned rows + media files gone, owner's other data intact,
      the wiped login 401s afterwards
    - 'orphan'  -> rows kept with owner_id NULL (invisible to everyone,
      including a re-created account with the same login)
    - last admin cannot be deleted; self-delete refused (409)
"""
import sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app.db as db

TMP = Path(tempfile.mkdtemp(prefix="elt_acct_test_"))
db.DB_PATH = TMP / "test.db"

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

from fastapi.testclient import TestClient
import app.main as m

app = m.create_app()
ok = True


def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name +
          (f"  [{extra}]" if extra and not cond else ""))
    ok &= cond


c1 = TestClient(app, raise_server_exceptions=True)

# --- first account = admin ---------------------------------------------------
r = c1.post("/api/auth/register", json={"username": "tibo",
                                        "password": "tibo-pw-acc-1"})
check("first register -> 200", r.status_code == 200, r.text[:200])
me = c1.get("/api/auth/me").json()["user"]
check("first account is admin", me and me.get("role") == "admin",
      str(me))

# tibo's baseline data (must survive the wipe of another account)
c1.post("/api/students", json={"name": "Tibo Pupil", "classroom": "T-CLASS"})

# --- list / create -----------------------------------------------------------
r = c1.get("/api/users")
check("admin GET /api/users", r.status_code == 200 and
      len(r.json()["users"]) == 1, r.text[:200])

r = c1.post("/api/users", json={"username": "marie",
                                "password": "marie-pw-acc-1",
                                "role": "user"})
check("create marie (user)", r.status_code == 200, r.text[:200])
marie_id = r.json()["id"]

r = c1.post("/api/users", json={"username": "joe",
                                "password": "joe-pw-acc-1",
                                "role": "admin"})
check("create joe (admin)", r.status_code == 200, r.text[:200])
joe_id = r.json()["id"]

check("duplicate username -> 409",
      c1.post("/api/users", json={"username": "marie",
                                  "password": "marie-pw-acc-1"}).status_code
      == 409)
check("weak password -> 422",
      c1.post("/api/users", json={"username": "tiny",
                                  "password": "abc"}).status_code == 422)
check("bad username chars -> 422",
      c1.post("/api/users", json={"username": "a b",
                                  "password": "whatever-123"}).status_code
      == 422)

# --- role gate: a plain user sees 403 on every route -------------------------
c2 = TestClient(app, raise_server_exceptions=True)
c2.post("/api/auth/login", json={"username": "marie",
                                 "password": "marie-pw-acc-1"})
check("user GET /api/users -> 403", c2.get("/api/users").status_code == 403)
check("user POST /api/users -> 403",
      c2.post("/api/users", json={"username": "eve",
                                  "password": "eve-pw-acc-1"}).status_code
      == 403)
check("user delete self -> 403",
      c2.delete(f"/api/users/{marie_id}").status_code == 403)
# and anonymous
check("anon GET /api/users -> 401",
      TestClient(app).get("/api/users").status_code == 401)

# --- marie's data (for the wipe below) ---------------------------------------
c2.post("/api/students", json={"name": "Alice", "classroom": "M-CLASS"})
r = c1.post("/api/analyze",
            files={"image": ("pg.png", b"\x89PNG fake", "image/png")},
            data={"kind": "written", "written_text": "Ligne un.",
                  "rubric_id": "att-exp-ecrite"})
check("tibo analyze", r.status_code == 200, r.text[:200])
r = c2.post("/api/analyze",
            files={"image": ("pg2.png", b"\x89PNG fake", "image/png")},
            data={"kind": "written", "written_text": "Marie copy.",
                  "rubric_id": "att-exp-ecrite"})
check("marie analyze", r.status_code == 200, r.text[:200])
pgs = [f.name for f in cfg.UPLOAD_DIR.iterdir()
       if f.name.startswith("pg-")]
check("two photos staged", len(pgs) == 2, str(pgs))

# --- wipe marie ---------------------------------------------------------------
r = c1.delete(f"/api/users/{marie_id}", params={"data": "wipe"})
check("wipe marie -> 200", r.status_code == 200, r.text[:200])
remaining = [f.name for f in cfg.UPLOAD_DIR.iterdir()
             if f.name.startswith("pg-")]
check("marie's media gone, tibo's kept", len(remaining) == 1, str(remaining))
check("tibo's data intact",
      len(c1.get("/api/students").json()) == 1 and
      len(c1.get("/api/analyses").json()) >= 1)
check("wiped login -> 401",
      TestClient(app).post("/api/auth/login",
                           json={"username": "marie",
                                 "password": "marie-pw-acc-1"}).status_code
      == 401)

# --- password reset -----------------------------------------------------------
c1.post("/api/users", json={"username": "marie", "password": "marie-pw-acc-1"})
mid2 = [u for u in c1.get("/api/users").json()["users"]
        if u["username"] == "marie"][0]["id"]
r = c1.post(f"/api/users/{mid2}/password", json={"password": "marie-new-123"})
check("admin reset password", r.status_code == 200, r.text[:120])
check("login with new password",
      TestClient(app).post("/api/auth/login",
                           json={"username": "marie",
                                 "password": "marie-new-123"}).status_code
      == 200)
check("old password rejected",
      TestClient(app).post("/api/auth/login",
                           json={"username": "marie",
                                 "password": "marie-pw-acc-1"}).status_code
      == 401)
check("short new password -> 422",
      c1.post(f"/api/users/{mid2}/password",
              json={"password": "abc"}).status_code == 422)
check("reset unknown user -> 404",
      c1.post("/api/users/9999/password",
              json={"password": "whatever-123"}).status_code == 404)

# --- roles: promote / demote ---------------------------------------------------
r = c1.post(f"/api/users/{joe_id}/role", json={"role": "user"})
check("demote joe ok", r.status_code == 200, r.text[:120])
r = c1.post("/api/users/1/role", json={"role": "user"})
check("demote SELF refused", r.status_code == 409, r.text[:120])
r = c1.post(f"/api/users/{joe_id}/role", json={"role": "super"})
check("invalid role -> 422", r.status_code == 422, str(r.status_code))
r = c1.post(f"/api/users/{joe_id}/role", json={"role": "admin"})
check("re-promote joe", r.status_code == 200, r.text[:120])

# --- last-admin protection ------------------------------------------------------
# two admins exist: deleting one is fine (the other survives).
r = c1.delete(f"/api/users/{joe_id}", params={"data": "orphan"})
check("delete a non-last admin ok", r.status_code == 200, r.text[:120])
# tibo is now the ONLY admin:
r = c1.delete("/api/users/1", params={"data": "orphan"})
check("self-delete -> 409 (route)", r.status_code == 409, r.text[:120])
# the auth-layer guard (defense in depth): deleting the last admin must
# raise even when called directly.
import app.auth as _auth
try:
    _auth.delete_user(1, data="orphan")
    check("last-admin guard (direct call)", False, "no exception")
except ValueError as e:
    check("last-admin guard (direct call)", "last admin" in str(e), str(e))

r = c1.delete("/api/users/9999", params={"data": "orphan"})
check("unknown user delete -> 404", r.status_code == 404, str(r.status_code))
check("bad data param -> 422",
      c1.delete(f"/api/users/{mid2}", params={"data": "nada"}).status_code
      == 422)

# --- orphan path ----------------------------------------------------------------
c3 = TestClient(app, raise_server_exceptions=True)
c3.post("/api/auth/login", json={"username": "marie",
                                 "password": "marie-new-123"})
c3.post("/api/students", json={"name": "Bob", "classroom": ""})
r = c1.delete(f"/api/users/{mid2}", params={"data": "orphan"})
check("orphan delete marie", r.status_code == 200, r.text[:120])
with db._LOCK:
    n = db._conn().execute(
        "SELECT COUNT(*) FROM students WHERE owner_id IS NULL").fetchone()[0]
check("orphaned row kept (owner NULL)", n >= 1, str(n))
# re-create the SAME login: its session is fresh, and the orphaned rows
# (owner_id NULL) must stay invisible to it
c1.post("/api/users", json={"username": "marie",
                            "password": "marie-pw-acc-2"})
c5 = TestClient(app, raise_server_exceptions=True)
c5.post("/api/auth/login", json={"username": "marie",
                                 "password": "marie-pw-acc-2"})
check("orphaned data invisible to the re-created same login",
      len(c5.get("/api/students").json()) == 0)
# a fresh account created by an admin does NOT re-attach the orphans either
c4 = TestClient(app, raise_server_exceptions=True)
c4.post("/api/auth/login", json={"username": "tibo",
                                 "password": "tibo-pw-acc-1"})
check("admin sees no orphaned rows either",
      len(c4.get("/api/students").json()) == 1 and
      c4.get("/api/students").json()[0]["name"] == "Tibo Pupil")

# sessions pruned with the user (FK cascade)
with db._LOCK:
    dangling = db._conn().execute(
        "SELECT COUNT(*) FROM sessions s LEFT JOIN users u "
        "ON u.id = s.user_id WHERE u.id IS NULL").fetchone()[0]
check("no dangling sessions", dangling == 0, str(dangling))

print()
print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
