# Cutting a release (end to end)

Example with `v0.1.0`; replace it with the version you want (`vMAJOR.MINOR.PATCH`).
Repository: <https://github.com/lemeur/BabelGrade>

## 1. Prerequisites

- Docker (with `docker compose`) to test the bundle.
- Write access to the repository, and a **public** repository if the URL must be downloadable without signing in.
- Optional: GitHub CLI — `brew install gh && gh auth login`.

## 2. Check before publishing

```bash
git switch main && git pull
git status                      # must be clean
ruff check .                    # same check as CI
```

Also make sure CI is green on `main` (*Actions* tab).

### 2b. If the release changes the DB schema

Any release that adds or modifies a migration in `app/db/migrations.py`
(schema change, data backfill, table rebuild) must pass this checklist
**before** the tag — the safety net is exactly what protects remote
installations we cannot reach:

1. **Regenerate the era fixtures** (synthetic data only — rule of content):
   `python3 scripts/make_fixture_db.py`.
2. **Convergence on old-era bases**: `python tests/test_db_migrations.py` —
   the v0.1.0-era fixture must converge to the new `SCHEMA_VERSION` with its
   data intact, and a second boot must be a strict no-op (idempotence).
3. **Snapshot + restore**: `python tests/test_db_restore.py` — a pre-migration
   snapshot is taken on boot, a corrupted DB restores to exactly the snapshot
   state (`.pre-restore-*` kept, verify ok), and a future-dated snapshot is
   refused with 409.
4. **Destructive migrations** (`Migration(..., destructive=True)`): additionally
   run the prod guardrail on a **copy** of a real database — copy
   `data/babelgrade.db` to a scratch volume, point `BABELGRADE_DB_PATH` at the
   copy, boot the new image, then `verify()` and compare the object counts
   before/after. **Never against the live database.**
5. **Smoke the admin panel**: boot the new image on a fixture-era copy, open
   *Data → Database integrity* — schema version must show the new version and
   the pre-migration snapshot must be listed.

If the migration is purely additive and the three in-process suites above are
green, that is enough for the release (the snapshot hook runs automatically on
every real boot of an old base — lot 2).

**PostgreSQL backend (since the db-portability work, plan
`docs/plan-db-portability.md`)** — the CI job `test-postgres` (service
`postgres:16`) already runs the boot / snapshot-restore / migration-chain
suites on PG for every commit, so a schema change landing on `main` is
verified on both backends by the time the tag is cut. Locally, add to the
checklist above when a migration ships:

```bash
# same three suites, re-pointed at a scratch PG database (dev container
# bg-pg-probe on 127.0.0.1:5433, or any postgres:16 you can reach):
export BABELGRADE_DB_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/babelgrade"
python tests/test_db_portability_pg.py
python tests/test_db_restore_pg.py
python tests/test_db_migrations_pg.py
```

The shipped image carries `psycopg` (via `requirements.txt`) so the
`compose.prod.yml --profile postgres` install works out of the box; no extra
package is needed on the target machine. The bundle test in §4 stays on the
SQLite default (a clean folder, no PG service) — that is the behaviour every
existing install has.

## 3. Build the archive

```bash
scripts/make_bundle.sh 0.1.0    # -> dist/babelgrade-bundle.tar.gz
tar tzf dist/babelgrade-bundle.tar.gz | head
```

The archive contains `docker-compose.yml`, `compose.prod.yml`, `.env.example`, `Dockerfile`, `.dockerignore`,
`requirements.txt`, `run.sh`, `app/`, `static/`, `docs/` (without images), `README.md`,
`LICENSE` and `QUICKSTART.txt`. No real `.env`, no user data. `dist/` is git-ignored.

## 4. Test the archive (clean folder, no real .env)

```bash
rm -rf /tmp/bg-verify && mkdir /tmp/bg-verify
tar xzf dist/babelgrade-bundle.tar.gz -C /tmp/bg-verify
cd /tmp/bg-verify/babelgrade-bundle
cp .env.example .env
BABELGRADE_PORT=8191 docker compose -p bgverify up -d --build
sleep 20 && curl -s localhost:8191/api/health   # {"ok":true,...}
docker compose -p bgverify ps                   # STATUS: healthy
docker compose -p bgverify down -v              # clean up
```

`llm.ok:false` in `/api/health` is expected when no LLM server is running.

## 5. Tag

```bash
git tag -a v0.1.0 -m "BabelGrade v0.1.0"
git push origin v0.1.0
```

Fix a wrong tag (before publishing):
`git tag -d v0.1.0 && git push origin :refs/tags/v0.1.0`.

## 5b. Docker image on GHCR (automatic)

Pushing a `v*` tag triggers `.github/workflows/docker-publish.yml`, which
builds `linux/amd64` + `linux/arm64` (QEMU cross-build) and pushes to
`ghcr.io/lemeur/babelgrade:<tag>` where `<tag>` keeps its `v` prefix
(e.g. `v0.5.0` → `ghcr.io/lemeur/babelgrade:v0.5.0`). Pushes to `main`
publish `:latest` (and a `sha-<short>` tag). Use the *Actions* tab to watch
the run; the `docker/metadata-action` step lists the exact tags it will
produce.

**First time only — set the package public (manual step, not automatable
with the current token permissions):**
1. Open <https://github.com/users/lemeur/packages/container/babelgrade>.
2. *Package settings* → *Visibility* → **Public**.

While the package stays private, end users need a fine-grained token or
`gh`-authenticated `docker login ghcr.io` to pull; public makes
`docker pull ghcr.io/lemeur/babelgrade:latest` work with zero
credentials, which is the goal of `compose.prod.yml`.

Verify after the run:

```bash
# The version tag KEEPS its "v" prefix (metadata-action event=tag): pull the
# tag AS PUSHED. `:0.5.0` (no v) does NOT exist — it 404s.
docker pull ghcr.io/lemeur/babelgrade:v0.1.0        # no credentials = public
docker compose -f compose.prod.yml config          # dry-run the end-user file

# Optional: list exactly which tags the run published (multi-arch index = OK)
curl -s "https://ghcr.io/token?scope=repository:lemeur/babelgrade:pull" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])" > /tmp/t
TK=$(cat /tmp/t)
curl -s -H "Authorization: Bearer $TK" \
  "https://ghcr.io/v2/lemeur/babelgrade/tags/list?n=100"
# expect: ["latest", "sha-…", "v0.1.0"]  (note the "v" on the version tag)
```

## 6. Publish the release

### Option A — GitHub CLI

```bash
gh release create v0.1.0 dist/babelgrade-bundle.tar.gz \
  --title "BabelGrade v0.1.0" \
  --notes "Docker bundle: tar xzf babelgrade-bundle.tar.gz && cd babelgrade-bundle && docker compose up -d --build"
# or: --generate-notes for automatic notes, --draft to review first
```

Replace the archive of an existing release:
`gh release upload v0.1.0 dist/babelgrade-bundle.tar.gz --clobber`.

### Option B — Web UI

1. Open <https://github.com/lemeur/BabelGrade/releases/new>.
2. *Choose a tag*: select `v0.1.0` (pushed in step 5), or type it — it will be created on `main`.
3. *Release title*: `BabelGrade v0.1.0`; describe the changes (or click *Generate release notes*).
4. Drag `dist/babelgrade-bundle.tar.gz` into the *Attach binaries* area.
5. Click *Publish release* (or *Save draft* to review first).

## 7. Get the URL

| Purpose | URL |
|---|---|
| Release page | `https://github.com/lemeur/BabelGrade/releases/tag/v0.1.0` |
| **Direct download (the one to submit)** | `https://github.com/lemeur/BabelGrade/releases/download/v0.1.0/babelgrade-bundle.tar.gz` |
| Always the latest version | `https://github.com/lemeur/BabelGrade/releases/latest/download/babelgrade-bundle.tar.gz` |

With the CLI: `gh release view v0.1.0 --json url,assets --jq '.url, .assets[].url'`.
In the UI: right-click `babelgrade-bundle.tar.gz` in the *Assets* section → *Copy link address*.

Final check:

```bash
curl -IL https://github.com/lemeur/BabelGrade/releases/download/v0.1.0/babelgrade-bundle.tar.gz   # final 200
```

## 8. Next release

Run `scripts/make_bundle.sh X.Y.Z`, then repeat steps 2–7 with a new tag.
