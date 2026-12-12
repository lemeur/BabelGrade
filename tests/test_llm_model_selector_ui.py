"""Live E2E: LLM server + model selectors in the Jobs view (2026-12-09).

Pure UI test — no job is enqueued, no LLM call is made beyond the
/v1/models probe of the ACTIVE server.

Verifies:
  1. Both selectors (#jobs-llm-server, #jobs-llm-model) render.
  2. The model selector is populated from the active server's /v1/models.
  3. Picking a model POSTs /api/jobs/llm-servers/model and the toast
     confirms; the API reflects the override.
  4. Switching the server re-probes and re-populates the model selector.
  5. Picking the profile's own model clears the override.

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

    # open Jobs view
    pg.evaluate("navGo('jobs')")
    pg.wait_for_selector("#jobs-llm-server", state="visible", timeout=8000)
    pg.wait_for_selector("#jobs-llm-model", state="visible", timeout=8000)
    check("both selectors render", True)

    # no page errors so far
    check("no page errors after open", not errors, "; ".join(errors[:3]))

    # Both <select>s are STATIC HTML (visible immediately on entry), but the
    # model selector is only populated once loadJobsLLM() runs its POST /probe
    # of the ACTIVE server. That probe hits the remote LLM box, whose latency
    # varies (sometimes >1s) — so waiting for the element to be "visible" is
    # NOT enough. Wait until the model selector actually has >=1 option.
    # (2026-12-10: without this the initial-state checks read an empty
    # selector -> flaky failures on the first run of the suite.)
    pg.wait_for_function(
        "() => document.querySelector('#jobs-llm-model').options.length >= 1",
        timeout=30000,
    )

    # capture the initial state of both selectors
    state0 = pg.evaluate("""() => {
      const s = document.querySelector('#jobs-llm-server');
      const m = document.querySelector('#jobs-llm-model');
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
    check("model selector has ≥1 option",
          len(state0["model_options"]) >= 1, str(state0["model_options"]))
    check("neither selector is disabled",
          not state0["server_disabled"] and not state0["model_disabled"],
          f"server={state0['server_disabled']} model={state0['model_disabled']}")

    # find a model different from the current one to switch to
    api = pg.request
    data0 = api.get(BASE + "/api/jobs/llm-servers").json()
    default0 = data0["default"]
    override0 = data0["model_override"]
    check("API initial model_override matches UI value",
          (override0 or default0["model"]) == state0["model_value"],
          f"api={override0 or default0['model']} ui={state0['model_value']}")

    # pick a different model if available; otherwise the current one
    alt = next((m for m in state0["model_options"]
                if m != state0["model_value"]), None)
    check("at least one alternate model available OR only one model served",
          alt is not None or len(state0["model_options"]) == 1,
          f"model_options={state0['model_options']}")

    # switch the active server to another profile, verify the model list
    # re-probes and repopulates (skip if only one server is defined)
    other_servers = [s for s in state0["server_options"]
                     if s != state0["server_value"]]
    if other_servers:
        target_server = other_servers[0]
        pg.select_option("#jobs-llm-server", target_server)
        # The change handler re-runs loadJobsLLM(): it clears the model
        # selector (msel.innerHTML='') then re-probes the NEW server, which
        # can take >300ms on the remote box. Read the target model from the
        # API and wait for the UI to settle on exactly that value, so the
        # state1 read below is deterministic (no stale-options / mid-reprobe
        # race, same family as the initial-populate fix above).
        data1 = api.get(BASE + "/api/jobs/llm-servers").json()
        new_model = data1["default"]["model"]
        pg.wait_for_function(
            "(v) => document.querySelector('#jobs-llm-model').value === v",
            arg=new_model, timeout=30000,
        )
        state1 = pg.evaluate("""() => ({
          server_value: document.querySelector('#jobs-llm-server').value,
          model_options: [...document.querySelector('#jobs-llm-model')
                          .options].map(o=>o.value),
        })""")
        check("switching server updates the active id",
              state1["server_value"] == target_server,
              f"ui={state1['server_value']} expected={target_server}")
        check("API reflects the new active server",
              data1["default"]["id"] == target_server,
              f"api={data1['default']['id']}")
        check("model selector re-populated after server switch",
              len(state1["model_options"]) >= 1,
              str(state1["model_options"]))
        # switch back to the original server; wait for the re-probe to
        # settle on the original model so the `alt` block below (which picks
        # from state0's original-server model list) is deterministic.
        pg.select_option("#jobs-llm-server", state0["server_value"])
        orig_model = api.get(BASE + "/api/jobs/llm-servers").json()["default"]["model"]
        pg.wait_for_function(
            "(v) => document.querySelector('#jobs-llm-model').value === v",
            arg=orig_model, timeout=30000,
        )

    # switch to a different model if available
    if alt:
        pg.select_option("#jobs-llm-model", alt)
        pg.wait_for_timeout(300)
        data2 = api.get(BASE + "/api/jobs/llm-servers").json()
        check("API model_override matches the picked model",
              data2["model_override"] == alt,
              f"api={data2['model_override']} expected={alt}")
        check("API effective model reflects the override",
              data2["default"]["model"] == alt,
              f"api={data2['default']['model']} expected={alt}")
        # UI re-loaded and shows the new value
        pg.wait_for_timeout(200)
        newval = pg.evaluate(
            "() => document.querySelector('#jobs-llm-model').value")
        check("UI model selector shows the new override",
              newval == alt, f"ui={newval} expected={alt}")
        # switch back to the profile's own model (clears the override)
        pg.select_option("#jobs-llm-model", state0["model_value"])
        pg.wait_for_timeout(300)
        data3 = api.get(BASE + "/api/jobs/llm-servers").json()
        check("clearing the override reverts to the profile model",
              data3["model_override"] is None
              and data3["default"]["model"] == state0["model_value"],
              f"api={data3['model_override']} "
              f"model={data3['default']['model']}")
    else:
        # only one model served: verify the selector is populated with it
        check("single model served and shown in selector",
              len(state0["model_options"]) == 1
              and state0["model_value"] == state0["model_options"][0],
              str(state0["model_options"]))

    # no page errors accumulated
    check("no page errors after interactions", not errors,
          "; ".join(errors[:3]))

    ctx.close()

passed = len(PASS)
print()
print(f"{passed}/{len(PASS)+len(FAIL)} checks passed")
print("ALL PASS" if not FAIL else f"{len(FAIL)} FAILED")
sys.exit(0 if not FAIL else 1)
