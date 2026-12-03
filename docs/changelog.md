# Changelog — BabelGrade

Historique des livraisons (features, refactors, UX/a11y). Pour le travail **encore
à faire**, voir [../TODO.md](../TODO.md). Ce fichier est interne — il n'est pas
publié sur le site GitHub Pages (`scripts/build_site.py` ne l'importe pas).

> Règle : quand une vague/item est livrée, sa description détaillée migre ici
> (dans le skill `devops/babelgrade` pour les détails de reprise) et ne reste
> que le pointeur dans `TODO.md`.

## 2026-11-24 — UX / a11y audit, 5 vagues (toutes shipped)

Plan de 5 vagues issu de l'audit ergonomics/a11y du 2026-11-23
(`docs/ux-audit-2026-11-23.md`). Prism : 3 sessions concurrentes possibles
(photo mobile + validation critère-par-critère + gestion desktop).

- **Wave 1 (P0 bugs + a11y, commit `af33fe0`)** — 8 items : pastille niveau B2
  vide dans le bottom-sheet mobile (règle `.lvl-sheet-btn.on .ls-lv` retirée) ;
  contraste pastilles A1/A2/B1 → teintes 700 (AA) ; piège de focus modales
  (`FOCUS_TRAP` + MutationObserver sur les 7 overlays) ; `<html lang>` suit la
  langue UI ; `role=status`/`aria-live` sur `#toast` + `#run-chip-label` ;
  `<label for>` ×7 + `aria-required` sur `#rubric` ; anneaux `:focus-visible`
  globaux (radial inclus) ; champs requis signalés textuellement
  (`aria-describedby="req-note"`). Bonus : `@media (prefers-reduced-motion)`.
  Test `tests/test_a11y_foundations.py` 22/22 live.
- **Wave 2 (a11y structurelle, commit `7b0da2e`)** — clavier sur le menu radial
  home (`#pie-center` `tabindex=0`, `role=menu` + `aria-selected` par niveau) ;
  clés i18n `a11y.*` ×4 + `applyI18n` gère `[data-i18n-aria]`/`[data-i18n-title]`
  sur les 8 boutons icon-only ; `scope="col"` sur les 49 `<th>` + `<caption>`
  sur les 6 tables clés. Test `tests/test_a11y_structure.py` 13/13.
- **Wave 3 (ergonomie desktop)** — CTAs différenciés (`#run` solide /
  `#run-eval` ghost + tooltips) ; 5 actions de ligne Sujets en une ligne ;
  stepper 4 étapes = summary honnête (○/✓/● via `::before`) ; tooltips
  « ◂ Simplifié » + « ⚙ Données » + pastille Whisper mutée en canal écrit ;
  nits Sujets. Test `tests/test_ux_desktop_ergonomics.py` 25/25. *Side-fix nav :*
  `_navTypedTo()` bypassait `navApplyView()` → le radial restait ouvert par-dessus
  l'évaluateur/ststats après un hash tapé.
- **Wave 4 (ergonomie mobile)** — layout portrait natif du
  critère-par-critère (`evPort()`, 1 critère plein écran + grille 3×2 de
  6 niveaux tapables, mode 3ᵉ à côté de `evWide()` et 3-col) ; `capture=environment`
  (repli : simple picker) ; `.card.an-actions` sticky-bottom <760px ; bandeau
  `.att-ess` sticky sous le header. *Root cause :* `overflow-x:hidden` sur
  `body` tuait `position:sticky` globalement → déplacé sur `html` ; header de
  hauteur variable selon la vue → `syncHdrH()` publie `--hdr-h`. Test
  `tests/test_ux_mobile_portrait.py` 16/16 ; `tests/test_p7_eval_exit.py` réécrit.
- **Wave 5 (concurrency 3 users)** — C1 SQLite `journal_mode=WAL` +
  `busy_timeout=5000` (test `tests/test_wal_concurrency.py` 4/4 : 0 lock,
  ~3.4× read) ; C2 `MAX_WORKERS` 1→3 (`BABELGRADE_MAX_WORKERS` env 1..4) ;
  C3 position de file « n°X » (Jobs + follow card + SSE `meta` + run chip),
  `db.job_queue_positions()`. Tests `test_v5_queue_position.py` 10/10 +
  `test_v5_queue_position_ui.py` live. *Pitfall :* Playwright `request.post`
  `form=` requis pour les endpoints Form (pas `data=`).

## 2026-11-28 — Accordéon évaluateur (remplace le stepper 4 chips du P1.1)

Les 4 étapes SONT le formulaire, une ouverte à la fois ; le plan global reste
visible (`.wz-steps` sticky sous le header). États : `.done` rempli (badge ✓),
`.cur` active, `.open` dépliée. La progression 1→4 était forcée (auto-advance —
supprimée ensuite, 2026-11-28 round 4 : seul les boutons next/back/chevrons
ferment une section). `wizFilled()` : 1 sujet · 2 élève ou cible · 3 travail ·
4 grille. i18n `wz.next`/`wz.of` + `wiz.s1–s4` ×4. Tests :
`tests/test_p1_wizard.py` 24/24 + `tests/test_ux_desktop_ergonomics.py` 25/25 (badge `.done`).
Branche `feat/evaluator-accordion` merge en main (commit `bd9b2bd`).

## 2026 (P0–P2) — Hygiène, robustesse, socle technique

- **P0 — hygiène & lint** : `ruff.toml` à la racine (`app/` strict,
  `tests/`/`scripts/` relaxés), zones mortes retirées, `ruff check .` 100 % vert.
- **P1 — robustesse** : remote GitHub privé (`origin` → `main`), smoke suite
  in-repo, cache orphelin retiré.
- **P2.7 — `app/stats.py`** : `db.stats_for_assignment`/`_for_student` extraits
  dans un module dédié (flux unidirectionnel `db ← stats ← routes`, pas de
  re-export de `db.py` = import circulaire). `db.py` −264 lignes.
- **P2.8 — E2E job asynchrone avec LLM mocké** : les 3 endpoints longs
  (`/api/analyze`, `/api/evaluate`, `/api/analyses/{id}/run-ai`) couverts
  end-to-end *sans* LLM réel via `tests/mock_llm_server.py` (mock OpenAI-
  compatible stdlib) + `tests/test_p2_mock_llm_e2e.py` (37 checks :
  enqueue→run→finalize, proof-matrix, attestation déterministe, last-AI-wins,
  ordre SSE).
- **P2.9 — docs dev** : `docs/architecture.md` (module map, direction d'import,
  cycle de vie des 3 endpoints, conventions, recipes), publié sur le site
  GitHub Pages (la vue Docs in-app avait été retirée en 2026-11).
- **P2.10 — OCR rewrite + annotation word-based** : OCR LLM-direct (boîtes par
  ligne 0..1000, plus de pipeline Tesseract) ; Annoter v5 sélection des ranges
  de mots dans la transcription avec auto-crop.
