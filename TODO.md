# TODO

Travail restant sur BabelGrade, par priorité. L'historique des livraisons
(P0–P2, audit UX/a11y 5 vagues, accordéon évaluateur) est dans
[docs/changelog.md](docs/changelog.md). Recette de vérification en bas.

## Open

### Priorité — valider sur de vraies productions, durcir l'ASR/OCR

1. **Tester sur de vraies productions élèves & durcir OCR / transcription.**
   Faire tourner le pipeline sur de vraies copies (manuscrit, imprimé, scans de
   basse qualité, papier quadrillé bleu, photos avec les fautes de l'élève) et
   durcir à la fois l'OCR LLM-direct et la transcription Whisper. **Contrainte
   clé :** les fautes de l'élève *lui-même* (orthographe, grammaire, mots
   manquants) sont du signal, pas du bruit — ni l'OCR ni la transcription ne
   doivent les « corriger ». La preuve verbatim que cite la Proof Matrix doit
   correspondre à ce que l'élève a vraiment écrit : une transcription fidèle
   (même brouillonne) vaut mieux qu'une propre (mais altérée). Suivre les
   régressions avec les probes word-box `scripts/check_word_box_accuracy.py` /
   `probe_word_boxes.py` et les fixtures `data/ocr_test/`.

### Features produit (pas encore démarrées)

0. **Migrations versionnées — terminé ✓** (lots 1-3 livrés 2026-12-05, **mergés vers `main` le 2026-12-05, merge `c4c2f5c`, validé par tibo — CI + Pages verts**) : lot 1 registre + `verify()` + fixtures · lot 2 snapshots `VACUUM INTO` + fail-safe `/api/health` + panneau admin « Base » + restore + tests · lot 3 docs (`docs/migrations.md` guide dev + nav site, checklist release destructive dans `docs/releasing.md`, section userguide §14 « Mises à jour & intégrité de la base »).

2. **Partager corrections & feedback aux élèves via lien sécurisé.** Une URL
   en lecture seule, limitée dans le temps, authentifiée par token, pour une
   analyse donnée, afin qu'un enseignant puisse envoyer son rapport (niveau,
   justifications, preuves verbatim, feedback brouillon) à un élève sans lui
   donner de login. Doit respecter le scoping par owner et ne pas fuiter le
   travail des autres élèves.
3. **Soumissions de travail en groupe.** Autoriser une soumission à appartenir
   à un *groupe* d'élèves (pas seulement un) ; noter l'artefact du groupe et
   décider de la façon dont l'attribution / les niveaux par membre sont affichés
   sur l'attestation.
4. **Plan d'amélioration avec ressources pédagogiques.** Pour chaque élève,
   générer un plan de progression personnalisé qui mappe les critères faibles
   vers des activités concrètes d'une bibliothèque de ressources gérée, pour
   que l'élève puisse travailler des compétences précises.
5. **Correction collaborative entre enseignants.** Diviser les copies d'un
   sujet entre plusieurs enseignants pour revue, et supporter l'évaluation
   croisée (un 2ᵉ enseignant note la même soumission ; réconcilier les deux
   Proof Matrices).

### Infrastructure (optionnel / long terme)

6. **Superviseur de processus.** `run.sh` tourne aujourd'hui comme tâche
   premier plan/second plan ; une unité `systemd` (ou `s6` sur cet hôte) avec
   `Restart=always` + un fichier de log stable supprimerait l'étape de restart
   manuel et le piège du « log uvicorn périmé ».
7. **CI pour les suites Playwright live.** Aujourd'hui la CI ne lance que les
   suites in-process hermétiques (voir `.github/workflows/ci.yml`). Un job CI
   Chromium headless qui boot le serveur contre le LLM mocké couvrirait l'E2E
   UI sans vraies credentials.

## Recette de vérification

Avant de clore un item :

- `ruff check .` reste 100 % vert (`ruff.toml`).
- `python3 -m py_compile app/*.py` (et les fichiers test/script touchés).
- Santé du serveur : `curl -s localhost:8090/api/health`.
- Suites hermétiques : `tests/test_multiuser_smoke.py`,
  `tests/test_media_ownership.py`, `tests/test_p2_mock_llm_e2e.py`,
  `tests/test_roster_import.py`, `tests/test_p0_state_i18n_js.py`,
  `python -m pytest tests/test_ocr_resnap.py -q`.
- Suites Playwright live (serveur up sur :8090, `tests/.credentials` présent) :
  **`make e2e`** — la commande canonique qui lance l'ordre complet des 45 suites
  live en une fois (self-check liste↔disque, logs par suite, résumé). Runbook +
  contrat d'exit + ajout de suite = `docs/testing.md`. (Avant P3.12 cet ordre
  vivait dans le skill et les sessions ; il est maintenant versionné.)
- Un commit par item, message explicite.
