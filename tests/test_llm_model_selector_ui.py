"""Live E2E: AI settings modal — LLM server + model + profile editing
(2026-12-28; the two selectors that used to live in the Jobs view moved to
the ⚙ Paramètres menu → "Paramètres IA" modal, which now ALSO edits the
profile file incl. the per-profile "options" pairs).

Pure UI test — no job is enqueued; LLM traffic is limited to the /v1/models
probes of the servers involved.

Verifies:
  1. The Jobs view no longer exposes #jobs-llm-server / #jobs-llm-model.
  2. The ⚙ Paramètres menu opens and exposes the "Paramètres IA" entry.
  3. The modal renders both selects; the model select is populated from
     the active server's /v1/models (+ a "profile default" row).
  4. Picking a model POSTs /api/jobs/llm-servers/model; the API reflects
     the override; picking "the profile's own model" clears it.
  5. Switching the active server re-probes and re-populates the model
     select (when ≥2 profiles are defined).
  6. Creating a profile with an options pair persists it (API + file
     list), and deleting it removes it again.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_llm_model_selector_ui.py
"""
import _testpw as TESTPW
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []


def check(n, c, x=""):
    (PASS if c else FAIL).append(n)
    print(("PASS " if c else "FAIL ") + n + (f" | {x}" if x and not c else ""))


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", TESTPW.USERNAME)
    pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)


with sync_playwright() as pw:
    ctx = pw.chromium.launch(headless=True).new_context(
        viewport={"width": 1280, "height": 800}, locale="fr-FR")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
    login(pg)

    # API calls through the BROWSER context (shares the session cookie —
    # bare urllib would 401 on the auth-gated endpoints).
    def get_json(path):
        return pg.request.get(BASE + path, timeout=30_000).json()

    # 1. Jobs view: the LLM selectors are GONE (moved to the AI settings
    #    modal). The simultaneous-jobs select stays.
    pg.evaluate("navGo('jobs')")
    pg.wait_for_selector("#jobs", state="visible", timeout=8000)
    check("Jobs view: #jobs-llm-server removed",
          pg.locator("#jobs-llm-server").count() == 0)
    check("Jobs view: #jobs-llm-model removed",
          pg.locator("#jobs-llm-model").count() == 0)
    check("Jobs view: simultaneous-jobs select kept",
          pg.locator("#jobs-max-workers").count() == 1)

    # 2. open the modal: ⚙ Paramètres menu → « Paramètres IA »
    pg.click("#menu-data-btn")
    pg.wait_for_selector("#menu-data:not(.hide)", timeout=5000)
    check("menu shows the Paramètres IA entry",
          pg.locator("#menu-data [data-act=ai]").count() == 1)
    pg.click("#menu-data [data-act=ai]")
    pg.wait_for_selector("#ai-overlay:not(.hide)", timeout=5000)
    check("modal opens", True)

    # 3. both selects render + populate (the model select waits on the
    #    active server's /v1/models probe — remote latency up to a few s).
    pg.wait_for_function(
        "() => document.querySelector('#ai-model').options.length >= 1",
        timeout=30000)
    state0 = pg.evaluate("""() => {
      const s = document.querySelector('#ai-server');
      const m = document.querySelector('#ai-model');
      return {
        server_options: [...s.options].map(o=>o.value),
        server_value: s.value,
        server_disabled: s.disabled,
        model_options: [...m.options].map(o=>o.value),
        model_value: m.value,
        model_disabled: m.disabled,
      };
    }""")
    check("server selector has ≥1 option",
          len(state0["server_options"]) >= 1, str(state0["server_options"]))
    check("model selector has the 'profile default' row (value '')",
          "" in state0["model_options"], str(state0["model_options"]))
    check("model selector has ≥2 options (profile row + ≥1 model)",
          len(state0["model_options"]) >= 2, str(state0["model_options"]))
    check("neither selector is disabled",
          not state0["server_disabled"] and not state0["model_disabled"],
          f"server={state0['server_disabled']} model={state0['model_disabled']}")

    data0 = get_json("/api/jobs/llm-servers")
    override0 = data0["model_override"]
    active0 = data0["default"]
    # the UI model select mirrors the GLOBAL OVERRIDE: empty = the
    # profile's own model.
    check("UI model select mirrors the API override",
          state0["model_value"] == (override0 or ""),
          f"ui={state0['model_value']} api={override0}")

    # 4. pick a real model (any probed id) → override; then back to the
    #    profile's own model (value '') → override cleared.
    probe_models = [m for m in state0["model_options"] if m != ""]
    if probe_models:
        alt = next((m for m in probe_models if m != active0["model"]),
                   probe_models[0])
        pg.select_option("#ai-model", alt)
        pg.wait_for_timeout(400)
        data2 = get_json("/api/jobs/llm-servers")
        check("API model_override matches the picked model",
              data2["model_override"] == alt,
              f"api={data2['model_override']} expected={alt}")
        pg.wait_for_function(
            "(v) => document.querySelector('#ai-model').value === v",
            arg=alt, timeout=15000)
        check("UI model select shows the new override",
              pg.evaluate("() => document.querySelector('#ai-model').value")
              == alt)
        pg.select_option("#ai-model", "")
        pg.wait_for_timeout(400)
        data3 = get_json("/api/jobs/llm-servers")
        check("picking 'the profile's own model' clears the override",
              data3["model_override"] is None,
              f"api={data3['model_override']}")
    else:
        check("probe returned no models (server down) — select kept the "
              "profile row", True)

    # 5. switching the active server re-probes + re-populates (≥2 profiles)
    other = [s for s in state0["server_options"] if s and s != state0["server_value"]]
    if other:
        target = other[0]
        pg.select_option("#ai-server", target)
        data1 = get_json("/api/jobs/llm-servers")
        check("API reflects the new active server",
              data1["default"]["id"] == target,
              f"api={data1['default']['id']} expected={target}")
        # the model select must settle on a value again after the re-probe.
        # fillModels() first CLEARS the select, then probes the new server —
        # so wait for the option set to change from the old server's list
        # (a bare ">=1 option" check passes on the still-present old options
        # and can read the select mid-clear → flaky []).
        pg.wait_for_function(
            """(old) => {
              const o = [...document.querySelector('#ai-model')
                        .options].map(x => x.value);
              return o.length && JSON.stringify(o) !== JSON.stringify(old);
            }""",
            arg=state0["model_options"], timeout=30000)
        state1 = pg.evaluate("""() => ({
          server_value: document.querySelector('#ai-server').value,
          model_options: [...document.querySelector('#ai-model')
                          .options].map(o=>o.value),
        })""")
        check("server switch: UI active id updated",
              state1["server_value"] == target,
              f"ui={state1['server_value']} expected={target}")
        check("server switch: model select re-populated",
              len(state1["model_options"]) >= 1, str(state1["model_options"]))
        # switch back so later checks run against the original server
        pg.select_option("#ai-server", state0["server_value"])
        pg.wait_for_function(
            "(v) => document.querySelector('#ai-server').value === v",
            arg=state0["server_value"], timeout=15000)

    # 6. profile creation with an options pair, then deletion.
    prof_id = "zia-test-probe"
    pg.click("#ai-prof-new-btn")
    pg.wait_for_selector("#ai-prof-overlay:not(.hide)", timeout=5000)
    pg.fill("#ai-prof-id", prof_id)
    pg.fill("#ai-prof-name", "Zia test probe (ephemeral)")
    pg.fill("#ai-prof-base", "http://127.0.0.1:1/v1")
    pg.fill("#ai-prof-model", "mock-model")
    pg.click("#ai-prof-opt-add")
    pg.wait_for_selector("#ai-prof-opts .ai-opt-k", state="visible",
                         timeout=5000)
    pg.fill("#ai-prof-opts .ai-opt-k", "reasoning_effort")
    pg.fill("#ai-prof-opts .ai-opt-v", "none")
    pg.click("#ai-prof-save")
    # the editor closes on save success (the overlay gets .hide back).
    pg.wait_for_selector("#ai-prof-overlay", state="hidden", timeout=15000)
    data_p = get_json("/api/jobs/llm-servers")
    created = [s for s in data_p["servers"] if s["id"] == prof_id]
    check("profile created via the modal", len(created) == 1,
          str([s["id"] for s in data_p["servers"]]))
    if created:
        check("profile options persisted verbatim",
              created[0]["options"] == {"reasoning_effort": "none"},
              str(created[0]["options"]))
        check("modal list shows the new profile",
              pg.locator("#ai-prof-list [data-ai-prof-edit='"+prof_id+"']")
              .count() == 1)
        # the new profile must also be selectable in the server select
        check("new profile selectable in the server select",
              prof_id in pg.evaluate(
                  "() => [...document.querySelectorAll('#ai-server option')]"
                  ".map(o=>o.value)"))
        # delete it again (confirm dialog)
        pg.on("dialog", lambda d: d.accept())
        pg.click("#ai-prof-list [data-ai-prof-del='"+prof_id+"']")
        pg.wait_for_timeout(800)
        data_q = get_json("/api/jobs/llm-servers")
        check("profile deleted via the modal",
              not any(s["id"] == prof_id for s in data_q["servers"]),
              str([s["id"] for s in data_q["servers"]]))
    # no orphan override pointing at the deleted profile: the active server
    # must be a surviving profile (or built-in).
    active_now = get_json("/api/jobs/llm-servers")["default"]
    check("active server is not the deleted profile",
          active_now.get("id") != prof_id, str(active_now.get("id")))

    # close the modal (Esc) — the editor closed first when it was open
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#ai-overlay", state="hidden", timeout=5000)
    check("Esc closes the modal", True)

    # no page errors accumulated
    check("no page errors after interactions", not errors,
          "; ".join(errors[:3]))

    ctx.close()

passed = len(PASS)
print()
print(f"{passed}/{len(PASS)+len(FAIL)} checks passed")
print("ALL PASS" if not FAIL else f"{len(FAIL)} FAILED")
sys.exit(0 if not FAIL else 1)
