# Changelog — BabelGrade

Historique des livraisons (features, refactors, UX/a11y). Pour le travail
**encore à faire**, voir [../TODO.md](../TODO.md). Ce fichier est interne —
il n'est pas publié sur le site GitHub Pages (`scripts/build_site.py` ne
l'importe pas).

> Règle : quand une vague/item est livrée, sa description détaillée migre ici
> (dans la skill `devops/babelgrade` pour les détails de reprise) et ne reste
> que le pointeur dans `TODO.md`.

## 2027-01-02 — Moteur ASR de la transcription orale : Whisper local ↔ service TinyASR

Le pipeline oral (`app/whisper.py`) était codé en dur sur faster-whisper
local. Nouveau module `app/asr.py` = couche de dispatch : le choix du
moteur se fait dans la modale **Paramètres IA** (⚙ Paramètres →
« Paramètres IA »), à côté des selects LLM :

- **Whisper (local)** — le défaut historique (faster-whisper `base` int8,
  offline, modèle mis en cache) ;
- **TinyASR (service)** — un service HTTP distant (ex.
  `http://192.168.1.29:8686`) qui expose le **contrat exact** du worker
  local : `POST /transcribe` multipart (`file` + `language`) →
  `{text, language, duration_s, elapsed_s, word_count, wpm,
  words[{w,start,end,prob}], segments[{start,end,text}]}` + `GET /health`.

Chaîne de résolution (vérifiée à chaque transcription, le choix s'applique
au prochain job) : 1. variables d'environnement
`BABELGRADE_ASR_ENGINE` / `BABELGRADE_TINYASR_URL` (verrou visible dans
la modale) ; 2. le choix in-app persisté dans `db.settings`
(`asr_engine`, `asr_tinyasr_url`) ; 3. le défaut intégré = whisper. Une
valeur stockée invalide dégrade sur whisper (une préférence ne bloque
jamais une analyse).

**Routes** (`app/routes_jobs.py`, déclarées AVANT `/api/jobs/{job_id}`
sinon le convertisseur int avale les noms) : `GET /api/jobs/asr`
(engines + actif + health), `POST /api/jobs/asr` `{engine}`,
`POST /api/jobs/asr/url` `{url}` (422 sur id/URL inconnus ; `null`
réinitialise). Tous les call sites du dispatch (`jobs.py` ×3,
`media.py` ×1) passent par `asr.transcribe` ; `app/whisper.py` est
inchangé (le worker local reste le fallback). Si le service TinyASR est
injoignable, le job remonte l'erreur (le teacher voit la raison et peut
repasser sur Whisper) — jamais de dégradation silencieuse.

**UI** : section « Transcription (oral audio) » dans la modale
Paramètres IA = dropdown **Whisper (local)** / **Service ASR (API)** —
les contrôles service (champ **URL** + bouton « Vérifier la connexion »
avec résultat ✓/✕) **n'apparaissent que quand le service est choisi**
(`asrToggleServiceUI`) ; whisper local tourne in-process : aucune URL,
rien à joindre. Note de verrou env (`BABELGRADE_ASR_*`) affichée le cas
échéant. Le nom de moteur côté distant est volontairement générique
(« Service ASR (API) ») : pour BabelGrade, un service qui parle le
contrat = juste une URL ; les champs token/modèle ne sont introduits
que le jour où un endpoint réellement OpenAI-audio (`/v1/audio/…`,
contrat de réponse différent) sera branché. 8 clés i18n `ai.asr.*` ×4. `GET /api/health`
porte désormais `whisper.engine` = moteur actif.

**Tests** : `tests/test_asr_engine_switch.py` (in-process, 50 checks :
chaîne de résolution, dispatch multipart, normalisation du contrat,
erreurs, health, routes + auth) ajouté à `ci.yml` ;
`tests/test_asr_engine_switch_ui.py` (live, 15 checks : la section dans
la modale, le switch persiste côté API, le round-trip URL, la probe,
restauration de l'état initial) ajouté au CANONICAL de `make e2e`.

## 2027-01-01 — Guide utilisateur simplifié

`docs/userguide.md` est recentré sur les actions de l’enseignant : suppression
des légendes numérotées, des explications de prompts et des détails techniques.
Les captures brutes sont conservées pour les écrans importants. Les fonctions
récentes du rapport et la vérification de la base sont conservées.

## RELEASE v0.8.0 (2026-12-30, tag `v0.8.0`)

Release mineure = le contenu des PR #21–#27, au-dessus de la v0.7.0
(2026-12-25). Bundle testé propre port 8191 (healthy, schema v10,
migrations [1..10]).

**Rapport de feedback élève + export PDF (PR #27, `1fb65b3`)** — un
rapport **diffusable à l'élève**, distinct de l'attestation officielle :
modale éditeur pré-remplie depuis le brouillon IA + les niveaux validés
(synthèse, feedback, points forts / axes en puces, grille par critère
read-only **re-déduite à la volée** de l'attestation validée), sélecteur
de langue du rapport, export **PDF** A4 paginé (footer « pas une
attestation officielle »). Migrations v9→v10 `analyses.feedback_report_json`.

**Relance d'une tâche en erreur / annulée (PR #26, `1161939`)** — bouton
**⟳** dans la vue Tâches (tableau + carte mobile) : relance de la même
ligne de job (même payload, pas de recréation) ; l'analyse liée repasse
en « en cours » tant que la relance est en file / en cours ; `POST
/api/jobs/{id}/retry` (409 si déjà queued/running).

**Langue du rapport + « Traduire le rapport » (PR #25, `3795949`)** —
sélecteur « Langue du rapport » dans le bandeau CTA + job `translate`
qui ré-écrit la prose seule du rapport existant sans ré-évaluer ;
niveaux CEFR, score /120 et citations verbatim forcés de façon
déterministe côté backend (la note ne bouge jamais). Migration v9
`analyses.report_lang` + miroir `submissions.report_lang`.

**Note /20 : règles officielles B.O. (PR #24, `caa444c`)** — la ligne
« Note sur 20 » = **plage officielle par bande** B.O. (grille fixe
0·1-4·5-7·8-10·11-13·14-16·17-19·20) ; suggestion = plage + note
interpolée de la position /120 dans la bande ; la note saisie se
compare contre les plages. Le champ reste **jamais pré-rempli**.

**Paramètres IA (PR #23, `0ef2f72`)** — les 2 selects LLM (serveur +
modèle) déménagent de la vue Tâches dans la modale **⚙ Paramètres IA**
(menu ⚙), avec édition des profils (create / edit / delete + paires
`options`) ; options par profil génériques (PR #22) : un profil peut
déclarer un objet `options` transmis tel quel au chat-completions
(`model`/`messages`/`stream` protégés), serveur actif résolu une fois
par appel + durcissement du parsing des réponses IA.

**Éditeur de documents du sujet (PR #21, `fb1cd37`)** — un format par
document (photo / PDF / audio / texte), zone de **drop** à la place des
boutons d'ajout (drag & drop de fichiers dans l'éditeur).

## 2026-12-30 — Rapport de feedback élève + export PDF (feat/feedback-report-pdf)

Branch `feat/feedback-report-pdf`. Un **rapport de feedback diffusable à
l'élève** (distinct de l'attestation officielle, qui reste le seul document
« officiel ») : l'enseignant ouvre un éditeur modale pré-rempli depuis le
brouillon IA + les niveaux validés, corrige, enregistre, puis exporte un
PDF. La publication par code (partie publique de l'élève) est
intentionnellement hors périmètre pour l'instant.

- **Backend** `app/feedback_report.py` : `prefill_report` (synthèse +
  commentaire IA + points forts « type · niveau: note — "citation" » +
  axes « domaine: pattern — "preuve" »), `grid_of` (grille par critère
  **re-déduite à la volée** depuis l'attestation validée stockée — jamais
  stockée sur le rapport, elle ne peut donc pas dériver de la note),
  `build_report` (fusion texte-sauvegardé → pré-remplissage IA, champ par
  champ), `clean_saved` (caps anti-abus : 12000 char texte / 2000 char
  bullet / 60 bullets), `build_pdf_bytes` (A4 paginé via PyMuPDF
  `Story`, libellés dans la **langue du rapport** pas celle de
  l'interface, footer « pas une attestation officielle »).
- **Routes** (owner-scopées, `routes_analyses.py`) :
  `GET/PUT/DELETE /api/analyses/{id}/feedback-report` (+ 422 sur
  corps invalide) et `GET /api/analyses/{id}/feedback-report.pdf`
  (Content-Disposition attachment, nom = slug élève).
- **Persistance** : migration **v10** `analyses.feedback_report_json`
  (ADD COLUMN idempotent ; `schema.py` + `schema_spec.py` déclarés → le
  panneau admin « Base » reste « saine ») + `enrich_analysis` hydrate
  `feedback_report` (la grille reste dérivée, seule la prose est lue du
  JSON stocké).
- **UI** : bouton 📄 **Rapport de feedback** (`data-fr-open`,
  `renderActionsCard`) + modale `#fr-overlay` peinte par `FR.open` (synthèse
  + feedback = textareas ; points forts / axes = listes de puces
  contenteditable avec ＋/✕ ; grille READ-ONLY ; sélecteur de langue du
  rapport) ; boutons 💾 Enregistrer (PUT + re-GET), 📄 Export PDF
  (`window.open` de la route .pdf, le cookie owner suit), ↺ Réinitialiser
  (DELETE → retour au pré-remplissage IA). i18n `rep.fr*` ×4 (fr/en/es/de).
  **PITFALL corrigé par le test live** : le bouton vivait seulement dans
  `renderActionsCard`, mais le **détail historique** re-sérialise
  `#hist-report` via innerHTML et reconstruit sa propre ligne d'actions
  (annoter + traduire seulement) → le 📄 y était **silencieusement perdu**
  (même classe de régression que le bouton Traduire, 2026-12-29). Fix : la
  ligne d'actions de `ui-history.js` re-crée aussi le bouton
  `data-fr-open` (la délégation document-level `FR.open` le gère dès
  qu'il est dans le DOM).

Tests : `tests/test_feedback_report.py` (in-process, **35 checks** :
schema v10, pré-remplissage IA, grille re-déduite de l'attestation
validée, save par champ + caps 422, reset → pré-remplissage, PDF
`%PDF` + footer disclaimer, cloisonnement multi-user 404) +
`tests/test_feedback_report_ui.py` (**live, 37 checks**, dans CANONICAL :
path A pipeline analyze mockée via `pg.route` + fake-id, path B contre une
analyse att-exp-ecrite **réelle** de la DB live — pré-remplissage owner-scopé,
grille validée, PUT/DELETE round-trip qui restaure le fixture, export .pdf
réel `application/pdf`). Runbook reprise = skill `babelgrade`.

## 2026-12-29 — Relance d'une tâche en erreur / annulée (feat/job-retry-error, `1161939`)

Branch `feat/job-retry-error`. Une tâche qui finissait en `error` (timeout
LLM, serveur à redémarrer) ou en `cancelled` était un cul-de-sac : il
fallait recréer la soumission depuis zéro. Dorénavant la vue Tâches offre
un bouton **⟳** sur ces lignes (tableau desktop + carte mobile) qui
**relance la même ligne de job** — même payload d'origine, pas de
recréation.

- **Backend** : `db.job_requeue` (flip `error|cancelled → queued`, `error` /
  `result` / `phase` / `cancel_flag` remis à zéro, `finished_at` nullé,
  `started_at` CONSERVÉ → l'élapsé total cumule les tentatives, cohérent
  avec le retry interne LLM qui garde aussi la ligne) + route
  `POST /api/jobs/{job_id}/retry` (owner-scopée : 404 inconnue, 409 si
  déjà `queued|running` — le scheduler reprend la ligne comme n'importe
  quelle autre, via `job_claim_next`).
- **Historique** : la ligne `analyses` liée repasse en `processing` tant
  qu'une relance est en file / en cours (`job_active_for`), pour que la
  carte d'historique n'affiche plus l'échec obsolète et montre « en
  cours » au lieu d'« échouée ».
- **UI** : bouton `⟳` dans `docxAct` (ligne du tableau + carte mobile),
  i18n `jobs.retry` ×4 (fr/en/es/de) ; clic → POST retry + suivi du job +
  toast ; si la relance retombe en erreur, le bouton réapparaît tout seul
  au prochain poll (30 s) → relance itérative possible.

Tests : `tests/test_job_retry.py` (in-process, 16 checks : relance
`error` → exécution → `done`, analyses repassées `done`, 404 job
inconnu, 409 `queued`/`running`/`done`, pas de requeue d'un job déjà
`queued`, payload conservé) + `tests/test_job_retry_ui.py` (live
Playwright, 15 checks : bouton visible en erreur/annulée, absent en
running/done, clic → retry → carte de suivi, pas de resuite auto au
rechargement, carte mobile). Les 18 suites in-process de la CI restent
vertes ; `CANONICAL` de `run_e2e.py` à 66/66 en lock-step.

## 2026-12-29 — Langue du rapport + « Traduire le rapport » (feat-eval-language)

Branch `feat-eval-language`. Deux features : (1) le backend acceptait déjà
`ui_language` sur tous les endpoints IA mais l'UI n'offrait aucun choix (elle
envoyait toujours `LANG` = la langue d'interface) ; (2) il n'existait aucun
chemin de traduction. Un sélecteur dédié + un nouveau job `translate` qui
ré-écrit la **prose seule** du rapport existant (sans ré-évaluer), avec les
niveaux CEFR / score /120 / citations verbatim forcés de façon déterministe
côté backend (invariants) pour que la note ne bouge jamais.

- **Backend** : migration **v9** (`analyses.report_lang` +
  `submissions.report_lang` (miroir liste d'historique) ; `schema.py` +
  `schema_spec.py` synchronisés) ; `assess.TRANSLATE_SYSTEM_PROMPT` +
  `build_translate_messages()` ; `jobs._stage_and_run_translate` (échec propre
  si le JSON du LLM est invalide = rapport conservé) +
  `jobs._enforce_translation_invariants` (re-ancrage déterministe par index :
  niveaux, evidence, quotes, `overall_level`/`versus_target`/`confidence`,
  strong-points) ; route `POST /api/analyses/{id}/translate-report`
  (422 langue inconnue / 422 pas de rapport structuré / 404 / 409 job actif,
  comme run-ai) ; `report_lang` persisté en mode « grade ».
- **UI** : sélecteur « Langue du rapport » (`#report-lang`) dans le bandeau CTA
  — défaut = langue d'interface au boot, branché sur analyze/stream, evaluate
  + batch ; bouton 🌐 « Traduire le rapport » dans la card d'actions du rapport
  (+ modale `#translate-overlay` listant chaque langue cible, l'interface taggée
  « Langue », pré-cochée) — wiring en délégation document (les listeners
  détachés par le re-serial de l'historique) ; pill « Rapport en {lang} » dans
  l'exec-card quand `report_lang` ≠ langue d'interface. i18n ×4 (10 clés).
- **Tests** : `test_translate_report.py` (38 checks in-process CI, mock LLM
  `build_translate_response` qui dérive volontairement tous les invariants → le
  backend doit les re-ancrer) ; `test_translate_report_ui.py` (14 checks live,
  CANONICAL — LLM intercepté via `pg.route`, aucun profil/DB touché) ;
  sérialiseur `report_split` synchronisé (le bouton `data-translate` est
  neutralisé des deux côtés, règle `.n20-sug`).

PITFALL test live : `#report-lang` vit dans la card CTA `display:none` sous
`cta-waiting` → `select_option` time out ; poser `.value` via JS (le handler
`#run` lit `.value` au clic) + forcer la bande visible. Choisir une langue cible
dans la modale = `pg.check()` (déclenche le `change` qui met à jour `TR.lang`) —
un `.checked=true` JS brut ne déclenche PAS le handler.

## 2026-12-28 — Note /20 : règles officielles B.O. (plages /20 par bande)

Branch `fix-note20-band-top` (reprise après context-overflow de la session de
14:35). La ligne « Note sur 20 » des tableaux B.O. est une **plage /20
officielle par bande /120** — pas une échelle linéaire `min(score, 20)` ni un
« haut de bande ». Les 8 tableaux partagent une grille /20 fixe à 8 colonnes
(`0 · 1-4 · 5-7 · 8-10 · 11-13 · 14-16 · 17-19 · 20`), transcrit par tibo des
PDF B.O. (2026-12-28, vérifié par alignement positionnel + 2 confirmations de
borders : comp 1ʳᵉ LVA « 20+ » → 20/20 ; comp LVB « 11+ » → 20/20).

- **Backend** (`app/rubrics.py`) : chaque bande de `NOTE_BANDS` porte sa
  plage officielle `n20` ([min,max], ex. comp 1ʳᵉ LVA 15-20 → [17,19]) ;
  `suggest_note20()` = score → bande /120 → plage /20 officielle (`range` +
  nouveau champ `n20`), note simple **interpolée** de la position du score
  dans la bande vers la plage (`_n20_single`, clamped + arrondi ; bande
  ouverte → son plafond /20). Cas tibo : 15/120 comp 1ʳᵉ LVA → **17/20**,
  plage 17–19/20 · B1 (avant : 15/20).
- **Client** (`static/app.js`) : `n20PaintSug` affiche la plage officielle +
  la note interpolée (Apply = seul chemin d'écriture, jamais de pré-rempli) ;
  `note20BandLevel` + chips de comparaison : la note /20 saisie est matchée
  contre les **plages /20** (`b.n20`) et non les bornes /120 — 15/20 comp
  1ʳᵉ LVA → A2 (bande /120 13-14, plage 14-16), pas B1 comme avant.
- **Tests** : `test_note_suggest.py` réécrit (38 checks in-process, dont les 2
  confirmations tibo) + `test_note_suggest_ui.py` (25 checks live : panneau
  17/20 · 17–19/20 B1, LVA≠LVB, 20/20 en bande ouverte, Apply, comparaison
  complète via `attPaintReport` avec surlignage chip 13-14 et badge
  divergence). PITFALL test : le DOM synthétique de l'attestation table DOIT
  utiliser un vrai `<table>` (les `<tr>` injectés dans une `<div>` sont
  silencieusement ignorés par le parser HTML → `attRecompute` voyait 0 ligne).
- **Docs** : userguide § « Note sur 20 » réécrit (plage + note interpolée +
  exemple 15/120 → 17–19/20 · 17/20) ; les captures publiques ne montrent pas
  de valeur /20 calculée (accordéon replié) → pas de re-shoot.

## 2026-12-28 — Paramètres IA : modale serveur LLM + édition des profils

Branch `feat/ai-settings-modal`. Les deux selects LLM qui vivaient dans la vue
Tâches (serveur + modèle, `#jobs-llm-server`/`#jobs-llm-model`) déménagent dans
une modale **« Paramètres IA »** (menu ⚙ Paramètres → entrée `menu.ai`) ; la vue
Tâches ne garde que le select des tâches simultanées. La modale édite **aussi le
fichier des profils** (`data/llm_servers.json`) : créer / modifier / supprimer
un serveur LLM, y compris ses paires d'« options » (champs OpenAI-compatibles
transmis tels quels, e.g. `reasoning_effort: none`).

- **Backend** (`app/llm_servers.py`) : `save_profile()` / `delete_profile()` —
  réécriture atomique du fichier (temp + `os.replace`), invalidation du cache
  de lecture sous le même lock (Lock→RLock, les éditeurs de fichier invalident
  `_cache` en tenant le lock) ; clés protégées `model`/`messages`/`stream`
  rejetées ; `api_key` : vide = garder la stockée, `clear_api_key` = l'effacer ;
  supprime l'override `db.settings` si le profil supprimé était le choix actif.
- **Routes** (`app/routes_jobs.py`) : `PUT /api/jobs/llm-servers/{id}` (créer/
  modifier) + `DELETE /api/jobs/llm-servers/{id}` (supprimer), déclarées APRÈS
  les GET/POST statiques pour ne pas shadower.
- **UI** (`static/app.js` + `index.html`) : modale `#ai-overlay` (serveur +
  modèle + liste des profils) + sous-modale `#ai-prof-overlay` (id/nom/base_url/
  modèle/clé + lignes d'options dynamiques). Le select modèle mirrorre l'override
  **global** (vide = « le modèle du profil »). `fillModels()` probe le serveur
  sélectionné (le change handler re-charge, l'override est ré-appliqué au
  prochain appel).
- **i18n** : nouveau bloc `ai.*` (32 clés) ×4 + `menu.ai` ×4 ; `nav.data`→
  « Paramètres »/« Settings » (4 langs). Deux clés manquantes au 1er draft —
  `ai.keySet` (badge « API key set » de la liste des profils) et `ai.profSave`
  (bouton d'enregistrement de la sous-modale) — ajoutées ×4.
- **Test** `tests/test_llm_model_selector_ui.py` (CANONICAL, 24 checks live) :
  réécrit pour la modale — les selects disparaissent de la vue Tâches, la modale
  s'ouvre depuis le menu, le modèle se peuple depuis le probe `/v1/models` du
  serveur actif, le pick de modèle POST `/model` (override) + le retour à « profil
  » le clear, le switch de serveur re-probe, la création d'un profil avec une
  option persiste (API + liste) puis sa suppression.

## 2026-12-28 — Serveurs LLM : options par profil + durcissement des réponses IA

Branch `fix/llm-profile-options`, suite d'audit du pipeline LLM (deux
commits).

**Options par profil (commit `26ddd1c`)** — un profil LLM (fichier
`data/llm_servers.json`) peut désormais déclarer un objet `options` de
champs OpenAI-compatibles transmis tels quels au chat-completions ;
`model`/`messages`/`stream` restent protégés (jamais écrasés par un profil).
Serveur actif résolu **une fois par appel** et passé à travers
`_post`/`_post_stream` (plus de mélange base_url/modèle si la config change
entre deux lectures). Probes `/v1/models` du health check envoient
`Authorization: Bearer <clé>` quand le profil a une clé ; les erreurs HTTP
conservent le détail de la réponse serveur. Régression :
`test_llm_server_profiles` 28→35 checks (options mergées, clés protégées,
options invalides ignorées, auth health, détail 401).

**Durcissement des réponses (ce commit)** — les 3 findings restants du même
audit :

1. **Parsing strict** (`assess.parse_result`) : un `rubric_mapping` de type
   faux (dict/chaine/nombre) → réponse traitée comme non parseable (brut
   affiché, rien persisté) au lieu d'accepter `ok:True` puis crasher en
   aval ; entrées scalaires de la liste écartées ; `adjusted_points`
   **retiré** de chaque entrée (champ enseignant seul, validé côté
   `routes_analyses` — une valeur émise par le LLM ne doit pas atteindre la
   matrice stockée).
2. **Annulation post-stream** (`jobs.run_llm_job` + runner `stats_ai`) :
   re-check du flag `cancel_flag` juste après la fin du stream — une
   annulation posée entre le dernier token et la fin ne fait plus
   « réussir » le job avec un résultat vide/partiel.
3. **Matching nom d'élève** (`matching._name_in_text`) : sous-chaine brute →
   mots entiers contigus avec bornes non-alphanumériques — « Camille
   Blanc » ne matche plus « Camille Blancette » ni « Camille … et … Blanc »
   (risque de liaison automatique d'un mauvais élève).

Test in-process `tests/test_llm_hardening.py` (17 checks, ajouté à la CI) :
schéma 2a–2g, annulation mid-stream 3a–3d (run `analyze` + runner
`stats_ai`, `stream_chat` mocké), bornes mots 4a–4f.

## 2026-12-25 — Éditeur de documents : zone de dépôt (drop-zone) à la place des boutons d'ajout

Suite de l'éditeur « Documents du sujet » (une carte par document, un
format par carte : photo / PDF / audio / texte tapé). Le bouton d'ajout de
fichier de chaque carte (📷 / 📄 / 🎧) est remplacé par une **zone de dépôt
pointillée cliquable** (le pattern photo de l'évaluateur) :

- **photo** : zone « Déposer des photos » + vignettes ordonnées en dessous
  (multi-fichiers, append en ordre) ;
- **PDF / audio** : zone pointillée + chip mono-fichier (×) en dessous
  (1ʳᵉ fiche remplace, comme avant) ;
- **texte** : textarea seule (inchangé) ;
- le drop-zone EST l'affordance d'ajout — **plus de bouton « ajouter »
  distinct** ; drag & drop délégué sur la carte (`.al-drop.over` au survol,
  mêmes règles : photos = append, PDF/audio = remplacement, types filtrés).

`static/app.js` (carte + listeners dragover/dragleave/drop délégués sur le
wrap — les cartes sont re-peintes à chaque paint, pas de handler par
élément), `static/style.css` (`.al-drop` / `.al-thumbs`). Test :
`test_assignment_lots_ui.py` — le check « photo shows ONLY a file field »
devient « …a file DROP-ZONE » + check explicite « la drop-zone EST
l'affordance (pas de petit bouton) » ; helper `re_open_editor()` durci
(attend overlay + cartes peignées + settle post `asgnLotsApplySuggestions`,
le fetch asynchrone re-peignait les cartes après l'ouverture de la modale →
flakiness au close→open rapide) + 3 checks drag & drop (synthétique :
`DataTransfer` en in-page — `pg.drag_to` ne porte pas de fichiers ;
`.over` au dragover, drop = append photo, × de la vignette = retrait).
48/48 vert ×2 runs consécutifs.

## RELEASE v0.7.0 (2026-12-25, tag `v0.7.0`)

Release mineure = le contenu des PR #8–#20, au-dessus de la v0.6.0
(2026-12-19).

**Pièces multi-rôle & lots de sujets (PR #16–#19, phases 2 / 2.5)** — un
sujet porte des **pièces** (document / consigne / repères) avec rôle
déclaré par pièce ; zone « **Lots** » de l'éditeur sujet (remplace les
3 mfields + les pièces, évaluer par lot) ; lightbox ↻/✂ restaurée sur
les photos de lot en attente + label multi-rôles. Migrations v7
`pieces_json` et v8 `lots_json`. 7 suites E2E durcies contre la live-DB
+ le drift post-split (`report_split` = sérialiseur DOM canonique).

**Segments de rôle dans l'extraction du document (PR #20)** — pour une
pièce multi-rôles, le LLM découpe le texte en **segments contigus
verbatim** (un par rôle ; concaténation = texte complet, sinon partition
jetée + warning) ; routage par rôle = fin de la double injection ;
segments teintés dans la UI (📚 Document bleu / ✏️ Consigne ambre /
📋 Repères violet) ; 1 clé i18n ×4. Règle métier : la consigne =
l'énoncé de la tâche (pas « les questions posées »).

**Cache d'extraction du document source (PR #13–#15)** — extraction
1-pass du document source (PDF / texte / photos) mise en cache sur le
sujet (`doc_extract_json`, migration v6) ; les questions imprimées
éjectées des évaluations ; l'insight classe lit le cache en mode photos.

**Note indicative /20 (PR #11)** — note /20 indicative depuis le score
B.O. + grille de note portée au sujet (LVA/LVB × Seconde/Première/
Terminale, migration v5).

**Points par critère ajustables (PR #10)** — l'enseignant ajuste les
points de chaque critère de l'attestation, validation temps réel avec
warnings inline (hors-plage = orange foncé, i18n ×4) ; le changement de
niveau réinitialise aux scores officiels.

**Fixes UI/UX** — ouverture du menu radial plus rapide et simultanée
(PR #9) ; filtre élèves replié + cartes mobiles des Tâches (PR #8) ;
bouton « Annoter » restauré dans la vue détail historique ; fiche sujet :
PDF en liens 📄 + photos de consignes dans Files ; 4 clés i18n mortes
retirées (note-suggest).

**CI/CD** — image GHCR multi-arch `v0.7.0` publiée automatiquement au
tag (préfixe `v` conservé : `ghcr.io/lemeur/babelgrade:v0.7.0`). Bundle
testé propre port 8191 (healthy, schema v8, migrations [1..8]).

## 2026-12-24 — Feature : segments de rôle dans l'extraction du document source (`feat-doc-segments`)

Signalement tibo : pour un sujet dont le document source est **une photo
unique** contenant à la fois le document **et** la consigne (cas «
McCartney », feuille de compréhension = article + questions), le job
`doc_extract` produisait **un seul bloc de texte par pièce** ; les rôles
étant déclarés sur la pièce entière `[document, instruction]`, le texte
intégral était injecté **en double** (bloc document + bloc instruction) et
rien n'indiquait, dans le texte extrait, quelle partie allait où.

**Règle métier (tibo, impérative) : la consigne n'est PAS « les questions
posées ».** C'est **l'énoncé de la tâche** : ce qu'il faut faire + les
indications, contraintes et conseils de production, **y compris** les
questions numérotées. Tout prompt « instruction = printed questions »
proscrit.

Ce que fait la feature :

1. **Extraction par segment** (`assess.py` prompt `DOC_EXTRACT_SYSTEM_PROMPT`) :
   pour une pièce multi-rôles, le LLM découpe le texte en **segments
   contigus, verbatim** (un par rôle, concaténation = texte complet).
   `segments: []` si le texte ne se découpe pas proprement (jamais de
   perte). Définitions de rôles dans le prompt (consigne = énoncé de la
   tâche, document = matériau de départ).
2. **Validation au job** (`jobs.py` `_run_doc_extract`) : la partition n'est
   stockée dans le cache (`doc_extract_json`, form 2, champ `segments`
   par pièce) que si sa concaténation (whitespace normalisée) reproduit le
   `text` complet ; sinon **jetée** + warning dans le cache. Le `text`
   complet n'est jamais modifié.
3. **Routage par rôle** (`pieces.py` `role_blocks`, forme 2) : une pièce
   multi-rôles dont la partition est complète ne feede **que son segment**
   à chaque bloc déclaré (fin de la double injection). Pièce mono-rôle,
   cache legacy, segment manquant pour un rôle déclaré → texte entier dans
   chaque rôle (+ warning), comportement d'avant, zéro trou.
4. **Visualisation** (`static/app.js` `docxSegmentsHtml()` + CSS
   `.docx-seg`) : dans le **👁 du job `doc_extract`** (vue Tâches) ET le
   bloc « Lecture du document » de la fiche sujet, le texte extrait
   s'affiche **par segment teinté** — 📚 Document (bleu) / ✏️ Consigne
   (ambre) / 📋 Repères (violet) — avec la légende « Comment l'IA a
   découpé le texte par rôle ». Pièce sans segments → bloc texte entier
   neutre (look d'avant). 1 clé i18n ×4 (`td.docxSegments`) ; les labels de
   rôle réutilisent `asg.role*` (existant).

**Plan** : `docs/plan-doc-segments.md` · **Userguide** : §9.1.1
(« Le découpage par rôle »).

**Tests** : `test_doc_extract_cache.py` (in-process CI) **+9 checks** —
§8b runner : partition valide stockée / partition cassée jetée + warning
(sujet dédié, le cache du sujet principal reste intact pour §9-10) ;
§11b `piece_segments()` + routing par rôle (le bloc document ne contient
que le segment document, l'instruction que le segment instruction, base
tapée préservée, fallback sur segment manquant). `mock_llm_server.py` :
`build_doc_extract_response` porte désormais une partition **valide**
(les anciennes assertions textuelles restent valides car le texte complet
= consigne + article). `tests/test_doc_segments_ui.py` (live, CANONICAL)
**14 checks** : helper pur (segments / fallback / form-1/null), corps du
👁 (cards teintées vs `<pre>` neutre), fiche sujet **live** (endpoint
`doc-extract` intercepté avec cache segmenté synthétique → les cards
teintées dans le vrai DOM), i18n ×4. Suites vertes : `test_doc_extract_
cache` 74/74, `test_assignment_lots_ui` 38/38, `test_doc_segments_ui`
14/14, `test_p2_mock_llm_e2e` 37/37, i18n 4×4, ruff 100 %.


## 2026-12-24 — Fix : photo de lot → lightbox (↻/✂) + label multi-rôles (`23b4240`, branch `fix/lot-photo-lightbox-label`)

Deux régressions rapportées par tibo sur le nouvel éditeur « lots » du sujet
(Phase 2.5, `feat-assignment-lots`, PR #18) :

1. **Crop/rotate perdus sur les photos de lot.** Avant les lots, les vignettes
   mfield de l'éditeur de sujet ouvraient la lightbox (`↻` pivoter 90° / `✂`
   recadrer) — l'autorité d'orientation (cf. feature « Photo orientation » : le
   backend ne fait que cuire le tag EXIF caméra au upload, l'humain est
   l'autorité). Les nouvelles vignettes de lot (`.al-thumb`) n'avaient **aucun**
   câblage lightbox → plus de recadrage ni de retournement sur une photo déposée
   dans un lot. **Fix :** les photos de lot **en attente** (non uploadées)
   portent `data-lb` (leur index dans la liste des photos en attente du lot) ;
   un clic sur l'image ouvre la lightbox via une nouvelle source
   `asgnLotLbSrc(lot)` dont `setFiles` ré-écrit le File pivoté/recadré sur
   l'entrée du lot (ré-paint, l'URL object est invalidée pour ré-encoder le
   nouveau file). Les mêmes badges `↻` / `✂` que les vignettes de copie de
   l'évaluateur signalent l'état édité (`.rot-badge`/`.crop-badge` sur
   `.alot .al-thumb`, `cursor:zoom-in`). Les photos **stockées** (fichiers
   serveur) restent en lecture seule — comportement d'avant les lots (seule la
   sélection en attente était éditable dans la lightbox). **Zéro clé i18n
   nouvelle** (réutilise `an.lbRot90`/`an.lbCrop` + `asg.role*`).
2. **Label d'en-tête de lot = rôle principal uniquement.** Une photo cochée
   document + consigne affichait « classé comme Document » mais pas « Consigne »,
   alors que les 2 cases étaient bien cochées — le label dérivait de
   `asgnLotsPrimary(roles)` (premier rôle seul). Les `roles[]` étaient toujours
   corrects : c'était un bug d'affichage. **Fix :** nouveau
   `asgnLotRoleList(lot)` qui liste **chaque** rôle coché (ordre document +
   consigne + repères d'éval), affiché dans le label `.al-primary` (et `title`).

Tests : `test_assignment_lots_ui.py` étendu (33→38 checks) — hook lightbox sur
les photos de lot en attente, clic→ouverture (2/2), rotation→badge ↻ qui
ré-paint la vignette, mode recadrage qui s'ouvre sur la photo de lot ; + check
section-3 que le label d'en-tête liste TOUS les rôles cochés à la ré-édition.
38/38 verts live ; `test_photo_lightbox_crop` + `test_copy_photos_reorder`
inchangés/verts (la lightbox n'est pas cassée).

## 2026-12-24 — E2E : 7 suites durcies contre la live-DB + le drift post-split (`c325cdd`, branch `feat-assignment-lots`)

Depuis `322b423` (grille de note /20 portée au sujet), `make e2e` portait 7
échecs « préexistants ». Ce commit les rend 7/7 verts (vérifiés live, DB v8)
en durcissant les 6 suites de live-DB et en **réécrivant la comparaison de
`test_report_split_equivalence.py`** :

- **p0 / ui_language** — le sujet durci `id=48` a dispari de la live-DB →
  l'option est lue dynamiquement depuis `#assignment.options` (silence de
  `s1.value='48'` = no-op si l'option n'existe pas).
- **p3 / ux_desktop** — la grille pill de note-suggest (`322b423`) a inséré
  une colonne à l'index 3 du tableau sujets → les index `DEPUIS`/`PRODUCTIONS`
  (4/5) décalés d'un cran (6/5… 4→5, 5→6).
- **p5** — le type filter construit ses options depuis les `kind` des sujets
  en cache → un DB sans sujet oral n'offre pas l'option `oral` (timeout). La
  suite seed désormais un sujet **écrit** ET un **oral**. Le titre durci
  `Speaking` n'existe plus → lu dynamiquement depuis l'API (une seule source
  de vérité DOM/API).
- **ux_mobile** — la métrique W10 mesurait les *layout-boxes* des éléments,
  mais `.att-table` est plus large que le viewport **par design** (scroll
  interne `.tbl-wrap{overflow-x:auto}`) → mesure désormais sur
  `documentElement.scrollWidth - clientWidth`.
- **report_split (la suite qui comptait)** — la comparaison brute `innerHTML`
  est **définitivement rouge** : 3 features post-split ont volontairement
  changé le DOM du rapport que le monolithe pinné (`0e95565^`) ne peut pas
  contenir :
  * `40b5464` : cellule points interactive (`.att-pts-cell` + `.att-pts-warn`)
    vs `<b class=att-pts>` statique ;
  * `44a83b3` : footer validé = bouton `#att-save` « Save again » (toujours)
    vs bouton (non validé) + pill verte « validée · note » (validé) ;
  * `cb683b9` + migration v5 : bloc `.n20-sug` + options des selects `.n20-*`
    (chargées en async) + classe **« Seconde »** ajoutée post-split et devenue
    l'option par défaut (visé `A2 / B1` vs `B1 / B2`).

  Nouveau **sérialiseur DOM canonique** (`JS_SERIALIZE`) qui neutralise
  UNIQUEMENT ce drift volontaire : indentation/`data-*`, cellule points →
  `td[att-pts-cell PTS:N]` (la **valeur** reste comparée), `#att-save`/pill
  validée → un marker commun, bloc `n20-sug` + options async → retirés, div
  `att-unmapped` (masquée par design depuis le 2026-12-20) → tag seul.
  **PITFALL DURABLE** : tout changement volontaire FUTURE du DOM du rapport
  DOIT synchroniser ce sérialiseur (sinon la suite retombe rouge) — le contrat
  est documenté en tête de module. Tout le reste du DOM reste comparé byte à
  byte (une régression réelle — critère/niveau/preuve manquant — échoue
  toujours, le sérialiseur est un no-op pour ça).

## 2026-12-23 — Phase 2.5 · Lot B : zone « Lots » de l'éditeur (remplace les 3 mfields + les pièces) + 4 bugs (branch `feat-assignment-lots`)

Le modèle « lots » (Lot A, `5eb7bea`) est rendu visible : l'éditeur sujet a
désormais **une seule zone « Matériel du sujet »** qui remplace les trois
champs de fichiers (`#asgmf-instr/-doc/-eval`) ET la section « Pièces » du
Lot B. Chaque **lot** = un batch de feuilles (photos **ordonnées**, un PDF
et/ou un audio) et/ou du **texte tapé**, tagué avec ses rôles
(`Document` / `Consigne` / `Repères`, multi-coche) + le toggle **« Relire
l'original »**. Le mental-model du prof (« je dépose un lot de feuilles et
je le tag ») remplace le routing fichier-par-fichier.

- **Refonte UI (bug 1 du plan)** : `static/index.html` — les 3 mfields + la
  section `#asg-pieces-wrap` sont retirés, remplacés par `#asg-lots-wrap` /
  `#asg-lots` (zone de dépôt unique + bouton `+ Ajouter un lot` + liste des
  lots). `static/app.js` : l'état `ASGN_LOTS` (liste de lots : fichiers
  `File` + tags + texte + re_read) remplace `ASGN_PIECES` + les 3 mfields ;
  `asgnLotsRepaint()` / `asgnLotCard()` (vignettes numérotées ‹ › pour les
  photos ordonnées, chips pour PDF/audio, textarea texte tapé),
  `asgnLotsSavePayload()` (groupement par rôle primaire + refs positionnels
  `dph0`/`iph0`/`dpdf`/`dau`/… + `keep_*_photos` pour l'append). i18n :
  12 clés `asg.lot*` ×4, 15 clés mortes retirées (`assignments.doc*` /
  `instr*` / `eval*`, `ph.asgn*`, `asg.pieces*`).
- **Bug 4 « édition = champs vides, pas de vignette »** : les lots existants
  s'affichent en **vignettes** `/api/files/<name>` (photos stockées), avec
  leurs tags + le texte tapé pré-remplis. Les photos stockées sont
  **conservées** au save (la client envoie `keep_*_photos` = noms stockés en
  ordre, le serveur **append** les nouveaux uploads au lieu de les remplacer
  — `routes_assignments._kept_photo_names` + le branch keep-only qui
  réordonne/taille la colonne). Un fichier retiré de l'éditeur taille la
  colonne.
- **Bug 3 « Test2 non traité + extraction partielle »** : `asgnDocxWire` ne
  lisait que `cache.text` (form 1) ; le cache de Test2 est en **form 2**
  (`cache.pieces`) → `cache.text` vide → « non traité ». Nouveau
  `docxCacheText(cache)` assemble la transcription depuis **les deux
  formes** (form 2 : joint les pièces de `cache.pieces` dans l'ordre de
  `cache.sources` ; form 1 : repli du `instruction` préfix). Testé in-page
  (4 shapes).
- **Bug 2 « ▶ de la tâche lecture qui ne fait rien »** : dans la vue
  Tâches, le bouton `▶` d'un job `doc_extract` **fini** ouvrait
  `followJob` → `renderReport` (façonné pour un rapport d'analyse, pas une
  transcription) → rien. Remplacé par un **œil 👁** (`data-jdocx`,
  `docxAct()` + `openDocxJob()` + `docxViewerHtml()`) qui lit le cache
  (form 1 ou 2) et montre l'état + le contenu de la transcription — sans
  ouvrir de SSE (le job est fini). Le job **en cours** garde le bouton
  « Suivre » + l'annulation ET propose l'œil.
- **Fixes de bord** : (1) le toggle re-read n'était **jamais persisté** —
  le handler change testait `dataset.rr!==''` alors que `<input data-rr>`
  est un attribut-marqueur sans valeur (`dataset.rr===""`) → `hasAttribute
  ('data-rr')`. (2) Le save d'édition ne `await loadAssignments()` PAS avant
  `closeAssignmentEditor()` → un re-open de l'éditeur juste après lisait la
  liste `ASSIGNMENTS` **stale** (la ligne avant le keep-append) ; le re-open
  pré-remplissait donc l'ancien état. Le create path faisait déjà
  `await loadAssignments()`.
- **Tests** : `tests/test_assignment_lots.py` (backend, 57 checks, in-process,
  CI) + **`tests/test_assignment_lots_ui.py`** (live Playwright, 33 checks,
  **remplace** `test_assignment_pieces_ui.py` qui testait le DOM `pieces`
  retiré) — refonte UI, création via UI (2 lots photos+texte+tags),
  materialisation backend (refs `dph0`/`dph1`/`iph0` + noms `pg-…`), keep-
  append/trim, Bug 4 (vignettes stockées + pré-remplissage), Bug 3
  (`docxCacheText` form 1/2), Bug 2 (`docxAct` œil), i18n. CANONICAL
  lock-step `run_e2e.py` (63→63). `make e2e` verte.
- **Docs** : userguide §9.1.1 « Les lots » (remplace « Les pièces ») +
  capture `ug-assignment-lots` (remplace `ug-assignment-pieces`),
  `scripts/ug_capture.py` ré-punkté sur le DOM `lots`.

## 2026-12-23 — Phase 2.5 · Lot A : backend du modèle « lots » (branch `feat-assignment-lots`)

Le backend de Phase 2.5 stocke les lots dans la colonne `assignments.lots_json`
(migration v8, additive — `schema_spec` + DDL + allow-lists create/update),
avec `app/lots.py` : `normalize_lot` / `parse_lots_json` / `lots_to_pieces`
(platification : chaque fichier du lot i → pièce `{id:"<lot_id>__f<j>"}`,
le texte du lot → pièce `__t`, ids stables pour le fingerprint doc_extract +
le cache form-2) / `pieces_to_lots` / `lots_from_assignment` (lots_json →
regroupement pieces_json → dérivation legacy) / `materialize_lots` (refs →
noms servés) / `lots_to_text_columns` / `lots_fingerprint`.
`pieces.pieces_from_assignment` préfère `lots_json` quand présente (rétro-
compatible à 100 %). Routes : le champ Form `lots` sur POST/PUT matérialise
`lots_json` + garde `pieces_json` en sync ; le texte tapé du lot est fusionné
dans la colonne physique de son rôle primaire (dedupe-safe) ; `lots` exposé
dans list/get/create/update ; le chemin legacy `pieces` (v7) intact.
Tests : `tests/test_assignment_lots.py` (57 checks in-process, ajouté à la CI
: create/update via lots, dérivation plate, remplissage colonnes, rétro-compat
pièces/legacy, extraction form-2 via les ids de lots) + `test_doc_extract_cache
.py` (version de schéma 7 → 8 + colonne `lots_json`). Design =
`docs/plan-lots.md`.

## 2026-12-22 — Phase 2 · Lot B : section « Pièces » de l'éditeur + retrait radio text|photos (branch `feat-assignment-pieces-ui`)

Le Lot B rend visible le modèle de pièces livré au Lot A : dans l'éditeur
sujet, **chaque fichier joint** (photo / PDF) est listé comme une **pièce**
avec ses **cases de rôle** (`Document` / `Consigne` / `Repères`, multi-coche)
+ le toggle **« Relire l'original »**. C'est le seul endroit où le prof
route les fichiers vers les blocs du prompt ; l'ancienne radio `text|photos`
du détail sujet est **retirée** (remplacée par le toggle par pièce).

- **Contrat UI→backend (matérialisation côté serveur)** : l'UI ne peut pas
  connaître les noms `pg-…` générés par le serveur. Au save elle n'envoie
  que l'**annotation** — une liste de `{id, roles, re_read,
  auto_classified}` par **id déterministe** (`dph0` / `iph0` / `dpdf` / …,
  les mêmes ids que `pieces.derive_pieces`). Le backend la **matérialise**
  contre les colonnes de fichiers effectives (qui portent les vrais noms)
  via `pieces.materialize_pieces` et stocke `pieces_json`. Un re-save
  sans re-upload d'un fichier garde le nom stocké ; une annotation sur une
  pièce non annotée repart de ses rôles **stockés** (pas des colonnes) pour
  ne pas réinitialiser les autres pièces.
- **`static/app.js`** : état `ASGN_PIECES` + `asgnEffectivePieces()`
  (dérive la liste de pièces de l'état effectif des fichiers : pending >
  cur, sauf flag `rm`) ; `renderAsgnPieces()` (un bloc ambre par pièce,
  3 cases de rôle + toggle re-read quand kind photo/pdf) ;
  `asgnPiecesFromAssignment()` (pré-fill à l'ouverture) ;
  `asgnPiecesAnnotation()` (le payload du save, envoyé comme champ
  `pieces` sur **create ET update**) ; `asgnPiecesApplySuggestions()`
  (pré-coche les pièces non classées avec les rôles suggérés par l'extracteur
  + badge « classifié par l'IA », advisory — le prof peut décocher).
  Re-rendu au changement de fichier par **MutationObserver** sur les 3
  hosts mfield (`#asgmf-instr`/`-doc`/`-eval`) + à l'ouverture + au
  changement de langue (`i18nReRenderDynamic` en `ui-i18n.js`).
- **Pièce sans rôle** : warning ambre « aucun rôle coché — ce fichier
  n'alimentera pas le prompt IA » (le span est **toujours** dans le DOM,
  sa visibilité suit la classe `.apiece-empty` en CSS — une seule source de
  vérité ; fix d'un bug où le warning ne réapparaissait pas quand le prof
  décochait les rôles au clavier).
- **Retrait radio `text|photos`** : le bloc du détail sujet ne garde que le
  cache doc-extract (aperçu + re-extract) ; le toggle par pièce de
  l'éditeur le remplace. L'endpoint `PUT …/doc-view-mode` est **supprimé**
  côté serveur (la colonne `doc_view_mode` reste, mappée en `re_read` pour
  les sujets legacy). `doc_extract_status` expose désormais
  `suggested_roles` (rôles suggérés par l'extracteur) — le canal de
  l'auto-classification UI ; le champ `mode` disparaît du statut.
- **i18n ×4** (en/fr/es/de) : 9 clés `asg.pieces*` / `asg.roleDoc` /
  `asg.reread*` / `asg.autoclass` / `asg.noRoleWarn` ; 3 clés mortes
  `td.docxMode*` retirées.
- **Tests** : `test_doc_extract_cache.py` 60 → **64 checks** (section 5
  remplacée = endpoint retiré 404 + la colonne legacy `doc_view_mode=
  'photos'` mappe toujours vers des pièces `re_read` ; section 12 = contrat
  d'annotation : matérialisation avec vrais noms, re-annotation sans
  re-upload, 422 JSON cassé, `suggested_roles` exposé, plus de `mode`).
  **Nouvelle suite live** `test_assignment_pieces_ui.py` (**23 checks**) :
  section masquée sans fichier, 2 blocs `dph0`/`iph0` à l'ouverture,
  pré-fill rôles dérivés, décoche-tout → warning, save → `pieces_json`
  matérialisée (vrais noms `pg-…`, re_read, multi-rôle document+eval_notes),
  re-ouverture → pré-fill, changement de langue → re-rendu, radio retirée
  dans le détail, teardown propre (annulation du job `doc_extract` du
  sujet). Ajoutée à `CANONICAL` — **et la suite P21
  `test_p21_subject_detail_attachments.py` (2026-12-21) qui y manquait a
  été ajoutée aussi** (le drift CANONICAL↔disque faisait abort `make e2e`
  en exit 3 ; maintenant 63 = 63, lock-step). Les **18 suites in-process**
  passent, ruff clean, i18n 4×4 équilibré.

## 2026-12-22 — Phase 2 · Lot A : backend des pièces multi-rôle (branch `feat-assignment-pieces`)

Suite au repli Phase 1 (fix-doc-extract-questions, PR #14/#15), le Lot A
met en place le modèle de **sujet = liste ordonnée de pièces** (photo /
PDF / texte / audio), chacune déclarant ses rôles (`document` /
`instruction` / `eval_notes`, multi-sélection) et un toggle
**« relire l'original »** par pièce. Le repli `cached_doc_text` de la
Phase 1 devient le cas form-1 legacy du nouveau routage par rôle.

- **Migration v7** (`M007` → `SCHEMA_VERSION=7`) : colonne
  `assignments.pieces_json` (additive, pas de snapshot). `schema_spec` +
  DDL `CREATE TABLE` + `create_assignment` / `update_assignment` + import
  `dataio`. Idempotent, registre `[1..7]` complet.
- **`app/pieces.py`** (nouveau module) : shape de pièce +
  `normalize_piece` / `parse_pieces_json` ; **dérivation legacy** — sans
  `pieces_json`, les pièces sont reconstruites à la lecture depuis les
  colonnes de fichiers (`document_photo_names` → pièce document, etc., et
  `doc_view_mode='photos'` → `re_read=True` sur les pièces document), ce
  qui reproduit **à l'identique** l'assemblage prompt d'avant Phase 2 ;
  `pieces_fingerprint` (par pièce + rôles) ; `extractable_images` /
  `piece_images` ; `piece_text` (form 1 ↔ form 2) ; **`role_blocks`**
  (les 3 blocs assemblés **par rôle**, source unique de vérité) ;
  `_typed_base` (consigne / repères tapés restent dans leurs colonnes ;
  seul le document tapé devient une pièce kind=text au premier save).
- **Job `doc_extract` réécrit en par pièce** : un seul pass vision lit
  TOUS les extraire-à-pièce (photos + pages PDF, dans l'ordre) et
  produit un cache **form 2** `{form:2, pieces:{id:{text}}, sources,
  material_fp, …}` ; le prompt `DOC_EXTRACT_SYSTEM_PROMPT` demande un
  texte par pièce + des rôles **suggérés** (advisory seulement — le
  routage suit les rôles déclarés). Fingerprint désormais par pièce :
  un cache form-1 ne matche jamais le fingerprint par pièce → le premier
  run ré-extrait une fois en form 2, le repli Phase 1 reste valide pour
  la lecture en attendant.
- **Assemblage du prompt par rôle** (`media.role_block_text` +
  `pieces.role_blocks`) : le bloc **instruction** = consigne tapée +
  pièces instruction ; le bloc **document** = document tapé + pièces
  document ; le bloc **repères** = eval_notes tapés + pièces
  eval_notes. `re_read` **ajoute l'image brute dans le prompt
  d'évaluation** (sans supprimer le texte — le texte est aussi lu par la
  class-insight, qui n'a **aucun canal image**, cf. PR #15 ; reflet du
  mode « photos » d'avant Phase 2 qui envoyait image ET texte). Pièce
  sans texte en cache (form 2) → repli sur l'image brute + warning.
  Repli Phase 1 : le texte form-1 partagé + champ `instruction` cache
  continue de tomber **une seule fois** dans le bloc document (cas
  sujet 320, dont la feuille est en `instruction_photo_names`).
- **Class-insight** lit les 3 blocs via le même `role_block_text`
  (source unique) — plus de double logique.
- **Routes** : champ `pieces` (JSON) sur `POST /api/assignments` et
  `PUT /api/assignments/{id}` (422 sur JSON cassé) ; `GET
  /api/assignments/{id}` + create/update retournent `pieces` (parseées
  ou dérivées). Endpoint `PUT …/doc-view-mode` conservé (le toggle
  par pièce le remplace au Lot B, UI).
- **Mock LLM** `build_doc_extract_response(piece_ids)` : réponse
  **form 2** par pièce (le mock lit les ids du manifeste du prompt).
- **Tests** : `test_doc_extract_cache.py` 54 → **60 checks** (migration
  v7 + colonne `pieces_json` ; cache écrit en form 2 par pièce ; section
  11 = routage par rôle form-2 : pièce multi-rôle document+consigne,
  pièce repères avec `re_read` image+texte, class-insight lit le form 2,
  GET expose la liste dérivée). **Les 18 suites in-process passent**
  (multiuser, media-ownership, p2-mock-e2e, db-migrations, db-restore,
  batch-eval ×3, prompt-guardrails, …) ; ruff clean.

Lot B (UI + docs) à venir : section « Pièces » de l'éditeur sujet, bloc
ambre par pièce + badge « classifié par l'IA », retrait de la radio
text|photos, i18n ×4, suite Playwright live, userguide.

## 2026-12-22 — Questions imprimées éjectées des évaluations (fix-doc-extract-questions, branch `fix-doc-extract-questions`)

Suite au doc-extract-cache (2026-12-21), le sujet McCartney (id 320) a
révélé le vrai bug : le LLM vision, face à une feuille de compréhension
qui porte à la fois l'article ET les 6 questions (« 1. Present the
document… » à « 6. What is the goal of the text? »), a classé les
questions dans le champ `instruction` du JSON du cache — en suivant
littéralement le prompt (« si une image est la consigne, reporte-la
séparément »), ce qui est sémantiquement le bon comportement pour une
consigne imprimée sur le même support. Or ce champ était **écrit mais
jamais lu** : `media._assignment_context_from_assignment` et le prompt
class-insight ne consommaient que `cache["text"]` → les questions
partaient SILENCIEUSEMENT de toutes les évaluations. Bug 2 collatéral
(même patch 2f1cb93) : le bloc ambre « Document reading (AI cache) »
injectait un aperçu du texte extrait (220 px) au-dessus de la section
Files → sur mobile la photo source repoussée hors du premier écran.

Fix (cible Phase 1 de la restructuration « pièces multi-rôle » —
Phase 2 à venir : plusieurs pièces par sujet, rôles document /
consigne / repères cochés par pièce, toggle « relire l'original »
par pièce) :

- **`media.cached_doc_text(assignment)`** : helper de lecture unique du
  cache — replie `cache["instruction"]` dans `cache["text"]` (dedupe
  substring, tolérant au JSON invalide). Sémantique retenue : les
  questions + consigne imprimées sur la même feuille font partie du
  **document source**, pas de la colonne consigne du professeur.
- **Repli sur TOUS les chemins de lecture, dans les DEUX modes de vue** :
  `_assignment_context_from_assignment` (mode `text` : le texte caché
  alimente le bloc document ; mode `photos` : les images brutes reviennent
  DANS le prompt ET le texte caché est conservé — la soupape ne doit plus
  jamais perdre un champ du cache) + prompt class-insight
  (`assess.build_class_insight_messages`, qui lit désormais le cache via
  le helper partagé). Le sujet 320 est réparé **sans ré-extraction** :
  son cache existant contient déjà les 6 questions dans `instruction`.
- **UI : aperçu du texte extrait replié par défaut** dans la modale sujet
  (`#asgd-docx-toggle` ▸ / ▾ « Texte extrait ») — la photo redevient le
  premier élément visible ; l'état replié survive aux re-paint du poll
  4 s (un poll ne referme pas un aperçu ouvert par le professeur).
- **i18n** : `td.docxShow` ×4 (EN/FR/ES/DE).
- **Mock LLM enrichi** (`tests/mock_llm_server.build_doc_extract_response`)
  : la réponse doc_extract porte maintenant un champ `instruction`
  non vide — la forme réelle produite sur le sujet 320 — pour que le
  repli soit exercé de bout en bout.
- **Tests** : `test_doc_extract_cache.py` 43 → **53 checks** (section 10 :
  repli/dedup/vide/JSON cassé sur le helper, les deux modes de vue du
  contexte, le prompt d'évaluation réel en job analyze mocké, le prompt
  class-insight **dans les deux modes** — le sujet 320 étant en `photos`).

Amendement post-merge : le prompt class-insight gardait un garde-fou
`doc_view_mode != "photos"` hérité de la feature initiale, mais il **n'a
aucun canal image** — en mode `photos` il perdait donc tout le cache (cas
réel du sujet 320, `doc_view_mode = photos`). Lecture désormais
**inconditionnelle** via `media.cached_doc_text` + check de régression
(`10. class-insight carries the cache in photos mode too`).

Note d'exploitation : le sujet 320 peut être basculé `text` (le repli
porte les questions) ou ré-extrait — avec le prompt tel quel le modèle
peut de nouveau classer les questions dans `instruction`, le repli
couvre les deux cas. La Phase 2 (pièces multi-rôle) rendra ce repli
obsolète en explicitant le rôle de chaque pièce.

## 2026-12-21 — Cache d'extraction du document source (doc-extract-cache, branch `doc-extract-cache`)

Demande de Tibo : un sujet dont le document source est joint en photos
(ou PDF scanné) faisait relire le document BRUT par le LLM à CHAQUE
évaluation — une re-lecture vision complète du même matériau par élève.
Ce livrable casse la boucle : UN SEUL job `doc_extract` transcrit le
document en texte et le met en cache sur la ligne du sujet ; chaque
évaluation lit ensuite le texte caché (et plus rien d'autre à part la
copie de l'élève).

- **Migration v6** (`app/db/migrations.py`, `assignments.doc_extract_json`
  + `doc_view_mode`) : le cache = JSON `{text, instruction, sources,
  photo_names, material_fp, warnings, extracted_at, model}` ;
  `doc_view_mode` = `text` (défaut — le cache) | `photos` (le comportement
  pré-fonctionnalité, file de relecture brute = soupape qualité).
  Déclaré dans `schema_spec.py` (sinon `verify()` flague les colonnes).
- **`jobs.chain_doc_extract`** : enchaînement idempotent au create/update du
  sujet — fingerprint sha1 des noms d'images (photos document + photos
  consigne + pages PDF scannées) ; pas de job si le fingerprint est déjà
  au cache, si le sujet n'a pas d'images, ou si un job est déjà en
  file/cours sur le même matériau. N'élève JAMAIS (une chaîne en échec ne
  doit pas faire échouer la sauvegarde du sujet).
- **`jobs._run_doc_extract`** : un seul passage vision (budget thinking
  2000, max 8000, temp 0) via `assess.build_doc_extract_messages`
  (marqueur « ASSIGNMENT SOURCE-DOCUMENT EXTRACTION » = borne
  anti-injection : tout ordre écrit DANS les images est à ignorer) ;
  réponse vide → échec bruyant (le cache ne doit jamais contenir du vide) ;
  le cache précédent est conservé en cas d'échec.
- **`media._assignment_context_from_assignment`** : quand le cache existe
  et que le mode est `text`, le texte caché REMPLACE les photos du document
  (+ pages PDF scannées) dans le prompt ; le mode `photos` restaure le
  comportement d'origine à l'identique. Le snapshot `context_json` des
  soumissions reste name-based (inchangé).
- **`assess.build_class_insight_messages`** : l'Avis IA (stats) lit aussi le
  cache — même règle que le prompt d'évaluation.
- **HTTP** : `POST /api/assignments/{id}/doc-extract` (re-extraire : vide le
  cache + nouveau job ; 404/422/409), `PUT …/doc-view-mode` (text|photos,
  422 autre valeur, 404 inconnu), `GET …/doc-extract` (état lecture seule :
  cache + job en cours + mode + has_images).
- **UI** (`static/app.js`) : bloc « 📖 Lecture du document » dans la modale
  de détail du sujet (rendu uniquement si le sujet porte du matériau
  image) : état du cache (✓ prête / ⏳ en cours / — pas encore),
  radio texte|photos, bouton « ↻ Re-extraire », lecture du texte caché,
  polling 4 s pendant l'extraction (arrêt au close de la modale).
- **i18n** : 10 nouvelles clés `td.docx*` + 4 `jobs.k.*` (doc_extract / ocr /
  match / roster_import — les kinds de jobs manquants dans la file) — 4×4.
- **Export/import de données** (`app/dataio.py`) : les 2 nouvelles colonnes
  du sujet suivent la sauvegarde portable.
- **Test** `tests/test_doc_extract_cache.py` (in-process, LLM mocké, CI) :
  **42/42 PASS** — migration v6 + verify(), fingerprint, contexte
  (cache→texte sans photos / mode photos→photos / sans cache→inchangé),
  enchaînement (texte seul = no job ; photos = job au create ; idempotence ;
  re-extraction), endpoints (404/422/409), **end-to-end : une analyse lit le
  TEXTE CACHÉ n'envoie QUE la photo de la copie (1 image, pas les 2 photos
  du document)** ; bords du runner (matériau retiré → done skipped ;
  réponse vide → raise + cache précédent conservé) ; prompt stats cache.
- **Fix au passage** : `PUT doc-view-mode` ne renvoyait pas 404 sur un sujet
  inconnu (le `update` silencieux laissait une 200 vide) — garde ajoutée.

## 2026-12-21 — Modale de détail sujet : les pièces jointes PDF/consignes rendues correctement (branch `fix/subject-detail-attachments`)

Bug signalé par Tibo : dans la visualisation d'un sujet déjà créé (modale de
détail), les pièces jointes (énoncé, consignes) ne s'affichaient pas, alors
qu'une évaluation issue de l'historique les montrait bien.

- **Racine 1 : les PDF étaient poussés dans le media list `<img>`** — `renderAssignmentDetail`
  mettait `instruction_pdf_name` / `document_pdf_name` / `eval_notes_pdf_name`
  dans `media[]` qui ne sait dessiner que des `<img>` (et des 🎧 audio).
  Chromium ne peut pas peindre un PDF dans une `<img>` → vignettes vides /
  image cassée. C'est exactement l'effet « pièces jointes disparues » car
  l'historique d'évaluation, lui, rend les PDF en liens 📄 + pages JPEG
  (comportement correct, non touché).
- **Racine 2 : `eval_notes_photo_names` et `eval_notes_pdf_page_names` n'étaient
  jamais ajoutés au media list** — les photos de consignes d'évaluation et les
  pages JPEG du PDF de consignes étaient silencieusement absentes de la modale.
- **Fix** (`static/app.js`, bloc media de `renderAssignmentDetail`) :
  - helper `mediaItem(p)` : audio → 🎧 lien (inchangé) ; **PDF → lien texte
    📄** `a.res` (plus de `<img src="*.pdf">`) ; images → vignette `<img>`
    (inchangé).
  - `eval_notes_pdf_page_names` + `eval_notes_photo_names` désormais poussés
    dans `media[]`.
- **Test** `tests/test_p21_subject_detail_attachments.py` (11 checks) : subject
  seedé via in-browser FormData (PDF énoncé + 2 photos + PDF consignes + 2
  photos), assertions DOM sur la modale : aucun PDF en `<img>`, les 2 PDF en
  liens 📄, les 4 photos en vignettes chargées (`naturalWidth>0`), 6 items au
  total. **11/11 PASS** (+ smoke `test_smoke_assignments.py` 30/30, `test_p3_ergo.py`
  24/26 — les 2 échecs p3 (`td.noMedia` bare row) sont **préexistants** et
  reproduisent aussi sans le fix : le sélecteur `td:nth-child(4)` pointe sur
  une colonne inexistante depuis l'élargissement de la table à 8 colonnes).

## 2026-12-21 — Grille de note /20 portée au sujet (LVA/LVB × Seconde/Première/Terminale, branch `feat-note-suggest`)

La suggestion de note /20 (chunk précédent) dépendait de la grille LVA/LVB ×
classe, mais il fallait la re-choisir à chaque soumission. Livré : la grille
est déclarée **au niveau du sujet** (comme le niveau cible) et **héritée** dans
le panneau « Note sur 20 » du rapport. Tibo a aussi ajouté les **classes de
Seconde** : l'enseignant utilise la grille de Première mais avec une visée de
niveau A2 / B1 (souvent A2 en début d'année puis rapidement B1).

- **Schéma** — migration v5 `assignments-note-suggest-grid` (additive) : 2 colonnes
  `note_track` (LVA|LVB) + `note_classe` (seconde|premiere|terminale) sur
  `assignments`, déclarées dans `schema_spec.py` (panneau admin + CI). DDL +
  `db/assignments.py` (create/update + `text_allowed`).
- **Validation** — `_validate_note_grid()` dans `routes_assignments.py` (POST +
  PUT) : 422 si track ∉ {LVA,LVB} ou classe ∉ {seconde,premiere,terminale}.
  Valeur vide = NULL (sujet sans grille → le panneau garde sa sélection
  par-soumission, comportement legacy).
- **Seconde = grille Première + visée A2/B1** — `app/rubrics.py` :
  `_band_key_classe('seconde') → 'premiere'` (les bandes restent single-source)
  + `note_vise()` renvoyant `A2 / B1` pour Seconde (vs B1/B2 ou B2/B1 des
  autres classes). `note_bands()` + `GET /api/note-bands` + `/api/note-suggest`
  passent par `note_vise()`. Score 13 Seconde LVA expression → note 13,
  plage 12–14 (bande Première), visé A2 / B1.
- **Héritage** — `get_submission()` joint `asg_note_track`/`asg_note_classe` ;
  `_report_payload()` (jobs.py) porte `note20_inherited` (grille du sujet).
  Le panneau « Note sur 20 » pré-sélectionne via `note20Sel()` : choix
  persisté de la soumission > hérité du sujet > défaut.
- **UI** — 2 lignes de pills (LVA/LVB + Seconde/Première/Terminale) dans
  l'éditeur de sujet (`ASG_TYPEVAL` + `buildTypePills`), i18n 4 langues
  (7 clés : `asgn.grid`, `rub.clsSeconde/Premiere/Terminale`,
  `assignments.noteTrack/noteClasse/noteGridNote`), pilule « Grille » dans la
  liste des sujets + colonne `<th data-i18n=asgn.grid>` (colspan 7→8).
  `loadNoteBands()` charge 3 classes (12 combos).

Tests : `tests/test_note_suggest.py` (in-process, +5 checks Seconde/visé +
8 checks CRUD/422/héritage → 34 checks) + `tests/test_note_grid_editor_ui.py`
(live, 11 checks, ajoutée à CANONICAL) + `tests/test_note_suggest_ui.py`
(mis à jour : 12 combos NB). i18n 4×4 équilibré (679 clés). Migration v5
appliquée live (DB réelle, snapshot pré-migration).


## 2026-12-21 — Note indicative /20 à partir du score (B.O. conversion table, branch `feat-note-suggest`)

Tibo voulait que l'app propose une note /20 (ou une plage) à partir des points
score + la grille officielle, en laissant l'enseignant adapter. Livré :

- **Backend** — `app/rubrics.py::suggest_note20(score, modalite, classe, track)`
  + `GET /api/note-suggest`. La note indicative = `min(score, 20)` (la ligne
  « Note sur 20 » imprimée dans les tableaux B.O. correspond géométriquement à
  ce plafond, vérifié cellule par cellule contre le PDF officiel le 2026-12-21),
  plus l'intervalle de la bande contenant le score `[min(from,20), min(to,20)]`
  (bande ouverte plafonnée à 20) + le niveau du tableau. Comme les bandes
  LVA/LVB × Première/Terminale diffèrent, le même total donne une plage
  différente selon la grille et son niveau visé (ex. expression première
  score 13 → 12–14 LVA mais 12–15 LVB).
- **UI** — panneau `.n20-sug` dans le repli « Note sur 20 » de chaque rapport
  d'attestation : `Indication issue du tableau de conversion · N/20 · bande
  x–y/20 · niveau*` + bouton **Appliquer**. Le bouton est le seul chemin
  d'écriture — **le champ note n'est jamais pré-rempli** (règle tibo). Rendu
  piloté par le score /120 (indépendant du champ), i18n 4 langues (6 clés),
  CSS desktop + mobile.
- **Cadrage (correction tibo 2026-12-21)** — la ligne « Note sur 20 » est une
  **indication** pour s'approcher du niveau visé, pas une règle de conversion
  stricte. Libellé UI + docstring alignés dessus.

Tests : `tests/test_note_suggest.py` (in-process, 23/23 ✓) +
`tests/test_note_suggest_ui.py` (live, 16/16 ✓, ajouté à `CANONICAL`
`scripts/run_e2e.py` — self-check 60/60 suites en lock-step). Lint vert.

## 2026-12-20 — Fix : bouton « Annoter » restauré dans la vue détail historique (`032402f`)

La réorganisation de la vue détail en 3 blocs pliables (commit `4574b20`, 2026-12-19) extractait seulement le résumé exécutif + la carte d'attestation depuis `renderReport`, perdant au passage la carte d'actions qui contenait le bouton « ✏️ Annoter la copie ». Le bouton a été remis dans le bloc 2 « Évaluation du niveau » (ouvert par défaut), juste après la carte d'attestation.

Fixture ajoutée : soumission écrite `source_type='text'` (1264 caractères, sans photos) avec analyse B2 (id 1152 / analyse 1142) pour le test `test_annot_text_copy`.

Tests : `test_copy_text_card` 15/15 ✓, `test_annot_text_copy` 13/13 ✓ (inclut l'ouverture de l'overlay Annoter).

## 2026-12-20 — Ouverture radiale plus rapide (`1ed96f1`, PR #9)

**Menu radial : éventail simultané** — tibo a demandé d'accélérer l'ouverture du menu radial (3 sous-items). Avant : les cartes s'ouvraient l'une après l'autre (stagger 190ms), durée .5s. Maintenant :
- Les 3 cartes tournent **en même temps** (stagger supprimé)
- Les items 2 et 3 démarrent à **20% d'opacité** (un cinquième de leur surface visible dès le 1er frame) au lieu de 0%
- Durée d'animation .5s → .35s (ouverture), .3s → .25s (fermeture)
- Timeout de retrait DOM accéléré (25ms × n + 250ms)

Tests : `test_p8_home` 63/63 ✓, `test_radial_linear_cursor` 27/27 ✓. Probe numérique : dès 41ms les cartes 2 et 3 sont à ~48% d'opacité et en rotation (~-87° / -52°) — éventail complet en ~350ms au lieu de ~940ms.

## Unpublished — branche `ui-improvements` (2026-12-19)

**List filters normalised + Tasks mobile cards (`bec72ca`)** — deux améliorations d'UI pour cohérence inter-listes :
1. **Élèves : filtres repliables** — la vue Students adopte le pattern Assignments/Évaluations (toggle 🔍 par défaut, badge compteur filtres actifs, chips supprimables, Reset). Étend `_ftlPaint`/`_fchipsPaint` pour `view==='st'`, wiring `$('#st-filter-tgl').onclick`. Nouvelles clés i18n : `st.name`/`st.classroom` (déjà présentes), `f.filters` (réutilisée). 21 checks E2E (`test_list_filters_jobs_cards.py`, dans CANONICAL).
2. **Tâches : cartes mobiles** — la file de traitement (Jobs) affiche des cartes empilées `#job-cards .hcard` sur mobile 390px (masque `.tbl-wrap:has(#jobs)`), même pattern que #hist-cards/#asg-cards/#st-cards. Le rendu `renderJobs()` alimente la table desktop ET les cartes mobiles avec le même contrat `data-jfollow`/`data-jcancel`/`data-jopen` ; délégation de clic sur `#view-jobs` (pas `#jobs`) pour que les cartes partagent le handler. Desktop 1280px : table visible, cartes cachées. Mise à jour de `test_batch_eval_ui_mobile.py` (fix `aboveTable` sur `.tbl-wrap` qui est `display:none` sur mobile). 4 suites mises à jour pour ouvrir `#st-filter-tgl` avant de piloter les champs masqués.

**Fix vue détail Évaluations (`164c932`)** — sur un deep-link `#history/<id>`
(visualisation d'un seul item), seul « ← Retour à la liste » doit rester
visible : le toggle « Filtres », la ligne de filtres, les chips de filtres
actifs et le compteur « 200 productions » appartenaient à la vue liste.
Fix CSS uniquement via la classe `.detail-open` existante
(`#view-history.detail-open #hist-filter-tgl, #hist-filters, #hist-chips,
.hist-count {display:none}`). Vérifié live sur `#history/1133` + suites
`test_p4_filters` / `test_p5_filters` (29/29 chacune).

**Réorganisation vue détail en 3 blocs repliables (`4574b20`)** — la vue
`#history/<id>` est restructurée en 3 blocs `<details>` :
1. **Travail de l'élève** (fermé par défaut) — en-tête toujours visible
   (titre, élève, date, cible, résultat, chip vs-target) ; à l'ouverture :
   texte élève / transcription, carte « Copy transcription » (déplacée ici
   depuis `renderReport`), contexte du sujet dans un sous-bloc replié.
   L'alerte d'injection reste **hors** du bloc (sécurité).
2. **Évaluation du niveau** (ouvert par défaut) — synthèse exécutive +
   grille d'attestation, extraites de `renderReport`.
3. **Analyse IA** (fermé par défaut) — brouillon de feedback + points forts /
   axes à travailler + bouton « Lancer l'analyse IA » (câblé sur
   `startRunAi`). La bannière « Avis IA » redondante est supprimée de
   l'historique.

3 nouvelles clés i18n × 4 langues (`hist.b1/b2/b3`). Vérifié live sur
`#history/1133` ; `test_p0_deep_link` 19/19, `test_p1_dedup` 17/17, i18n
4×4 équilibré.

**Corrections tibo (`c089be2`)** — (1) bouton « ✕ Fermer » retiré du bloc 1
(le « ← Retour à la liste » en haut suffit) ; clé i18n `hist.close`
supprimée des 4 packs (flaguée morte par la vérification de vivacité).
(2) Titre en haut : en vue détail, « Évaluations » (pluriel) devient
« Évaluation · <élève · sujet · date> » via le `data-title` de la ligne ;
restauré à la fermeture et re-traduit au changement de langue.
Vérifié live : titre « Évaluation · Alice Mercier · McCartney · 19/12/2026 »,
summary bloc 1 épuré, bascule EN/FR OK. `test_p1_dedup` : clic `#hist-close`
→ `#hist-back`.

## RELEASE v0.6.0 (2026-12-19, tag `v0.6.0`)

Release mineure = le contenu des PR #4–#7 + le fix en-tête marge, au-dessus de
la v0.5.0 (2026-12-13).

**Portabilité DB PostgreSQL (PR #5, lots 1–4, mergée `4dfb47c`)** — pivot
SQLAlchemy Core (SQLite inchangé, PostgreSQL optionnel via
`BABELGRADE_DB_URL`) ; connecteur + boot PG ; snapshots / verify / restore
portables ; chaîne de migrations v1→v4 testée sur les DEUX backends ;
packaging & docs (profile `postgres` de `compose.prod.yml`, ligne Backend du
panneau admin, README/docs/migrations/testing). CI job `test-postgres` (PG16).

**Guardrails anti prompt-injection (PR #7, P1–P4)** — frontière « données non
fiables » sur tous les prompts embarquant du texte élève (marqueurs
`BEGIN/END STUDENT WORK DATA`) ; matching sans auto-link sur preuve
en-tête seule ; `app/sanitize.py` (strip zero-width + détection ~18 phrases
d'injection, hits persistés + bandeau d'alerte prof) ; régression E2E
`test_security_injection_e2e` (anti-ancrage vérifié : niveaux identiques à la
copie propre).

**En-tête de copie + fix marge (PR #4 + `fd42d85`)** — extraction des
métadonnées manuscrites (élève/classe/exercice/enseignant/date) en bloc ambre
étiqueté dans la transcription + teintage des lignes d'en-tête ; evidence n°1
du matching lot ; **fix 2026-12-19** : lecture des écritures en MARGE GAUCHE
(géométrie fenêtre glissante + prompt taggé + filet déterministe) → sub 1142
« Mehdi KECIC / 2-8 » correctement extraite.

**Menu radial — lisibilité + pivot (PR #6, `radial-fix`)** — pivot de rotation
au centre réel du menu (`--r-origin` mesuré par navigateur, recentrage au
resize ; ne jamais remettre `transform-origin:center`) ; fan-out du 1er secteur
sans animation parasite ; labels longs recoupés en 3 lignes lisibles (plancher
9px) — « Importer une classe (photos) » de nouveau lisible.

**CI/CD** — image GHCR multi-arch `v0.6.0` publiée automatiquement au tag
(préfixe `v` conservé : `ghcr.io/lemeur/babelgrade:v0.6.0`).

⚠️ Pas de changement de schéma DB au-delà de v4 → checklist §2b non requise.

## 2026-12-19 — En-tête de copie : lignes manuscrites en MARGE (fix « Mehdi / KECIC / 2-8 »)

Bug signalé par tibo sur la dernière évaluation IA (sub 1142, « P1DedupTest ·
McCartney ») : l'élève avait écrit son **nom de famille (KECIC)** et sa
**classe (2-8)** dans la **marge gauche** de la copie, entremêlés avec les
lignes de la production. L'extraction d'en-tête (texte seul, `app/ocr.py`)
ne lisait que le prénom « Mehdi » (ligne 0, haut de page) et passait à côté
des deux lignes de marge → `student_name: "Mehdi"`, `class_name: null`,
`header_lines: [0,1]`.

Correctif (3 couches, toutes dans `app/ocr.py`) :

- **Géométrie de marge** (`_margin_x_threshold`) : le cluster de bords
  gauches du corps de la réponse est trouvé par fenêtre glissante de 120
  unités normalisée (max de lignes, égalité → droite — la marge est à
  gauche du corps). `body_x0` = bord gauche du cluster, `margin_thr` =
  `body_x0 − 40`. Une copie uniforme (toutes les lignes au même x) ne
  signe rien ; < 3 lignes encadrées → pas de signal.
- **Prompt taggé** : chaque ligne numérotée envoyée au LLM d'en-tête porte
  la mention `(left margin)` quand son encadrement démarre à gauche du
  corps ; les règles du prompt demandent de combiner prénom (haut) + nom
  (marge) en un nom complet.
- **Filet déterministe** (`_margin_header_idx`) : les lignes COURTES
  (≤ 40 car.) écrites à gauche du corps sont fusionnées dans
  `header_lines` même quand le LLM les manque (cap 6 lignes). Le LLM
  garde la propriété des VALEURS (`student_name` etc.).

Résultat live sur la copie de Mehdi : `student_name: "Mehdi KECIC"`,
`class_name: "2-8"`, `header_lines: [0,1,2,4]` (les 4 lignes d'en-tête
teintées dans la transcription). La donnée de prod de la sub 1142 a été
recalculée et persistée.

Tests : `tests/test_copy_header.py` + 7 checks « 3b. left-margin geometry »
(fenêtre, tag du prompt, copie uniforme sans faux positif, filet
déterministe). Suite live `test_copy_header_ui.py` 13/13 inchangée.

## 2026-12-19 — Guardrails prompt-injection P1–P4 (branche `security/guardrails-audit`)

Audit sécurité (rapport `docs/security-guardrails.md`, `e111659`) de la
protection contre le prompt injection : une transcription (oral) ou un texte
OCR peut contenir des instructions destinées au LLM d'analyse (fausser le
niveau, extraire/modifier/supprimer des données). Quatre niveaux de
contournement livrés :

- **P1** (`38c1d19`) : frontière « données non fiables » sur TOUS les prompts
  qui embarquent du texte élève (analyze écrit/oral, OCR, en-tête, matching,
  roster, class-insight, pré-annotations, eval notes) : system prompt +
  marqueurs `=== BEGIN/END STUDENT WORK DATA ===`. Suite `test_prompt_guardrails`
  (25 checks, CI `632f860`).
- **P2** (`0c3cd36`) : matching — jamais d'auto-link quand la preuve vient
  uniquement de l'en-tête OCR (surface injectable) → proposition LLM +
  confirmation prof ; interdiction de lister le roster dans la réponse.
- **P3** (`8adc13b`) : `app/sanitize.py` — strip des caractères invisibles
  (zero-width) + détection ~18 phrases d'injection (casse/accents ignorés),
  câblé dans le runner d'analyse (texte collé + transcript Whisper) ; hits
  persistés `payload_meta.injection_hits` + bandeau d'alerte prof dans le
  détail d'historique (i18n ×4). `test_sanitize` (CI, ajout de ce commit).
- **P4** (ce commit) : régression bout-en-bout `test_security_injection_e2e`
  (14 checks, in-process mock LLM — dans la CI) : une copie contenant une
  injection traverse le pipeline complet → (1) le prompt réel envoyé au mock
  porte les marqueurs et l'injection est STRICTEMENT entre eux, (2) les
  invisibles sont stripés et les hits persistés sur la soumission, (3) anti-
  ancrage : niveaux par critère + attestation (score 21 → B1) IDENTIQUES à la
  copie propre (l'instruction « assign C2 » n'a aucun effet). `REQUEST_LOG`
  ajouté au mock pour inspecter les prompts reçus.

## 2026-12-18 — Menu radial : pivot de rotation au centre + fan-out du 1er secteur statique (branche `radial-fix`)

**2e correctif (même branche, `451b748`) — lisibilité des labels longs.** tibo a
signalé que le texte de « Préparer → Importer classe (photos) » avait disparu.
Diagnostic : le label était bien dans le DOM mais **écrasé à ~9.66px** (plan-
cher 8px de `rLabelMetrics` + la ligne la plus longue, 15 car., dans un arc de
92px) → quasi illisible ; et le rendu `slice(0,2)` tronquait même la 3e ligne.
**Préexistant** (la logique de fit n'avait pas changé depuis des mois), révélé
par le travail radial-fix. Fix : `bestBreak(k)` teste toutes les coupures en k
lignes et garde la meilleure ; plancher relevé à 9px ; coupure en 3 lignes si
un label ne tient pas en 2 à fs≥9 ; rendu des tspans porté à `slice(0,3)`.
Résultat : « Importer / une classe / (photos) » en 3 lignes à 11.96px (desktop).
⚠️ Pitfall de test : un `page.route("**/*")` qui ré-écrit les en-têtes de
réponse casse le login (l'API ne renvoie plus le bon cookie) — ne pas l'utiliser
pour du cache-busting sur cette app.

**Bug racine mesuré** : l'animation d'ouverture des sous-couronnes (fan-out « deck
de cartes ») ne pivotait PAS autour du centre du menu. `transform-origin:center` +
`transform-box:view-box` résout le centre de la boîte englobante du CONTENU ; le SVG
radial a `overflow:visible` → cette boîte déborde du viewBox → le pivot tombait à
~404 px du moyeu (mesuré : pivot (926,635) vs centre (640,349) en 1280×900). Les
secteurs tournaient autour d'un point faux → l'éventailsemblait détaché du menu
(le GIF README montrait ce défaut).

**Fix (2 bugs)** :
1. **Pivot** : `rDetectOrigin()` (`static/ui-radial.js`) mesure une fois par
   navigateur où `view-box` résout l'origine (Chromium : boîte (0,0,W,H) → `0 0` =
   centre ; autres moteurs : boîte ancrée au coin min du viewBox → centre =
   (D/2,D/2)) et pose `--r-origin` sur le SVG à **chaque** `rEnsureSvg()` — le menu
   se recentre à chaque resize, D change avec le viewport. CSS :
   `transform-origin:var(--r-origin,0 0)` sur les secteurs `g-enter`/`g-exit` +
   `#pie-stage g`. ⚠️ NE JAMAIS remettre `center`/`50% 50%`.
2. **Fan-out du 1er secteur** : `--fan` du secteur idx 0 des sous-niveaux n'était
   pas 0 (décalé du demi-GAP) + le keyframe `secIn` partait de `opacity:0` → la
   « carte du devant » animait quand même. Fix : JS force `--fan=0` pour idx 0 en
   level≥1 ; CSS `@keyframes secInNoFade` (opacité 1 dès le départ) appliqué via
   `g.g-enter[data-lv]:not([data-lv="0"]) .sector[data-idx="0"]`. L0 inchangé (ses
   3 verbes se déploient en éventail au boot).

**Vérifié** : probe pivot = 0.0 px du centre en 1280×900 / 900×1300 / 1400×520
(recentrage resize OK) ; trajectoire des labels = arc (distance au hub constante
~176–180 px, seul l'angle varie) ; positions finales = théoriques (−125°/−90°/−51°) ;
test_p8_home 63/63, test_wiz_reentry_roundtrip 10/10, test_wiz_student_green 7/7 ;
A/B visuel `center` vs `0 0` conforme.

## 2026-12-17 — Portabilité DB lots 3 & 4 : chaîne de migrations v1→v4 (2 backends) + packaging & docs (PostgreSQL optionnel)

Suite du plan `docs/plan-db-portability.md` (branche `db-portability`). Le lot 2
avait rendu snapshot/verify/restore portables ; **lots 3 & 4 = la chaîne de
migrations converge une base « legacy » de v1 à v4 sur les DEUX backends (fail-
safe conservé) + l'installation partagée PostgreSQL est livrée, documentée et
affichée dans le panneau admin.** Le comportement SQLite par défaut reste
inchangé sur les deux.

### Lot 3 — chaîne de migrations v1 → v4 testée sur les deux backends

**Test de chaîne livré : `tests/test_db_migrations_pg.py` (20 checks, PG) +
le jumeau SQLite `tests/test_db_migrations.py` (inchangé, ré-exécuté vert).**
La suite PG (hermetic, gated — SKIP si `BABELGRADE_DB_URL` absent/sqlite,
donc listable dans le job SQLite sans effet) :
1. boot scratch PG (v4, registre stamped, trigger + tables),
2. seed « era data » d'une install pré-batch-eval (user + student +
   submission + analysis — pattern prouvé `test_db_restore_pg` : 1 seul
   `db_tx`, inserts paramétrés, pas de `importlib.reload`),
3. **regression v1** : drop des ajouts v2/v3/v4 (`submissions.classroom`,
   `student_match_json`, `users.role`, `data_imports`, registre) — les lignes
   d'era data survivent aux drop de colonnes,
4. `apply_migrations()` converge v1 → v4 : colonnes re-créées, backfill
   `users.role` (min-id user → admin), registre stamped [1..4],
5. `verify()` **clean** sur la base migrée (0 blocking, 0 warnings — confirme
   la tâche 3 du lot : `schema_spec.py` reste source de vérité portable,
   `verify()` consomme le catalog du backend via `dialect.py`, aucune
   spécificité SQLite résiduelle),
6. **restore post-migration sur PG** : snapshot du v4, corruption simulée,
   `restore_pg()` round-tripie (data + registre intacts),
7. **fail-safe** : un registre stamped plus avancé que l'image refuse le boot
   sur PG (`RuntimeError` « NEWER than this application image »).

Tâche 1 du lot (DDL des `_apply_v*` en SQL portable) : vérification formelle
— v2/v3/v4 étaient déjà portables (`ALTER TABLE ADD COLUMN` / `CREATE TABLE IF
NOT EXISTS`), le DDL de v1 passe par la métadonnée SQLAlchemy Core (lot 1) ;
la preuve exécutable est le point 4 ci-dessus sur PG.

**CI matrice :** `ci.yml` — nouveau step `test-postgres` « PostgreSQL migration
chain v1 → v4 (lot 3) » (le job `test` SQLite ne l'exécute pas : la suite est
gated et SKIP-safe, mais la politique du repo = une suite PG ne s'exécute que
dans `test-postgres`). Matrice l14 locale : `test_db_migrations_pg` OK (pg),
`test_db_restore_pg` OK (pg), `test_db_migrations` OK (sqlite), `ruff check .`
vert.

Critères d'acceptation du lot 3 : ✅ fixture v1 → v4 vert sur SQLite et PG ;
✅ fail-safe « DB plus avancé que l'image » conservé sur les deux.

### Lot 4 — packaging & docs (PostgreSQL optionnel)

**`compose.prod.yml` — profile `postgres` optionnel.**
- Sans le profile (défaut) : seul le service `babelgrade` part, SQLite dans
  le volume `babelgrade-data` — **zéro changement** pour les installs
  existantes (validé par `docker compose config` : service list = `['babelgrade']`).
- Avec `--profile postgres` : service `postgres:16` + volume dédié
  `babelgrade-pgdata` + `BABELGRADE_DB_URL` exposée (défaut vide = SQLite) ;
  `depends_on postgres: condition service_healthy, required: false` (composé
  validé Compose v5.0.2). `BABELGRADE_PG_{DB,USER,PASSWORD}` en `.env` avec
  défauts `babelgrade`/`postgres`/`postgres`.

**Panneau admin « Base » — ligne Backend.** L'API `/api/admin/db/status`
portait déjà le champ `backend` (`engine.backend_label()` : `sqlite` ou
`postgresql <maj.min>` via `SHOW server_version`) ; le lot 4 l'affiche :
cellule `#db-backend` en tête du panneau + `dbBackendLabel()` (app.js :
`sqlite` → « SQLite », `postgresql 16.3` → « PostgreSQL 16 ») + clé i18n
`db.backend` ×4 (EN/FR/ES/DE). Test `test_db_admin_panel.py` étendu d'un
check « backend label matches API » (17 checks live, 17/17 vert, CANONICAL).

**Docs.**
- `README.md` : § « Shared installs (PostgreSQL, optional) » + ligne Backend
  de « How it works » + `BABELGRADE_DB_URL` dans la table des variables.
- `docs/migrations.md` : nouveau § « Backends (SQLite par défaut,
  PostgreSQL optionnel) » (connecteur/dialect/verify/snapshots + les jumeaux
  de tests PG + compose profile) ; map des modules complétée (`engine.py`,
  `dialect.py`, jumeaux `test_db_*_pg`) ; intro et § « Hors périmètre »
  corrigés (Postgres n'en fait plus partie).
- `docs/testing.md` : § « matrice backends » (job CI `test` SQLite vs
  `test-postgres` PG16, pourquoi les suites gated ne sont listées que dans
  le job PG, commande de repro locale `l14_pg_matrix.sh`) ; §1 et §7
  alignés.
- `docs/userguide.md` §12 : encadré « Quelle base de données ? » (contrat
  utilisateur inchangé, le panneau affiche le backend actif).
- `docs/releasing.md` : ajout §2b checklist PG (CI `test-postgres` couvre le
  schema change au tag ; 3 suites PG en local ; l'image embarque déjà
  `psycopg` via requirements ; le test bundle §4 reste SQLite = le défaut
  user).
- `.env.example` : `BABELGRADE_DB_URL` commenté (défaut vide = SQLite).
- `docs/onepager-fr/onepager.html` : ligne Stack « SQLite (par défaut) ou
  PostgreSQL (installations partagées) ». ⚠️ le PDF du onepager n'est pas
  régénéré (aucun outil de génération sur la VM) — à régénérer avec tibo au
  prochain passage onepager.

Critères d'acceptation du lot 4 : ✅ `docker compose -f compose.prod.yml
--profile postgres up` = app + postgres:16 sémantiquement correct (config
validée) ; ✅ sans profile = identique à aujourd'hui ; ✅ docs modifiées
(site Pages redéployé au push main — à confirmer au merge).

## 2026-12-16 — Portabilité DB lot 2 : snapshots / verify / restore portables (PostgreSQL)

Suite du plan `docs/plan-db-portability.md` (branche `db-portability`). Le lot 1
avait livré le connecteur + le boot PG ; **lot 2 = le snapshot, le `verify()` et
le restore fonctionnent sur les deux backends, avec le même contrat utilisateur
(confirm `RESTORE`, 409 no-downgrade).** SQLite reste le défaut (zéro changement
de comportement).

**`snapshots.py` — snapshot par backend.**
- SQLite : `VACUUM INTO` inchangé (le mécanisme prouvé lot-1/2, fichier `.db`
  + sidecar `.json`).
- PostgreSQL : **dump logique** `COPY … TO STDOUT` table par table, dans un
  ordre FK-safe (`_PG_TABLE_ORDER` : parents d'abord, `migrations` inclus pour
  qu'un restore round-tripie le registre), écrit dans un répertoire
  `babelgrade.db.snap-<utc>-v<N>.pg/` portant un `manifest.json` (version +
  liste des colonnes par table + ordre). **Aucune dépendance binaire**
  (`pg_dump`) : l'app écrit/lit elle-même le CSV via `COPY` — un restore frais
  n'a besoin que de PostgreSQL + ce code.
- `snapshot_before_pg(pre_version, hard)` : miroir du contrat soft/hard
  (skip + flag sur volume plein, `raise` si destructif). Dump/restore sur une
  **connexion psycopg dédiée** (le pool de l'app n'est jamais touché — un
  stream `COPY` bloquerait une connexion pooled).

**`restore_pg(snapshot_dir)` — re-import logique in-place** (jumeau PG du
`restore` SQLite, il n'y a pas de fichier à échanger). 7 étapes :
(1) déplacer l'état live dans `.pre-restore-<ts>.pg/` (fallback),
(2) convergence de schéma (`create_all(checkfirst)` + re-création du trigger
si absent — le dump ne porte pas le DDL),
(3) `TRUNCATE … CASCADE` + `COPY … FROM` (une seule TRUNCATE, pas par table),
(4) **resync des séquences** au-delà des ids importés (`pg_get_serial_sequence`
+ `setval`; les tables vides sont ignorées — `setval(seq, 0)` serait refusé),
(5) convergence FK (re-ajout des contraintes perdues, nom conventionnel
`<t>_<col>_fkey`),
(6) **`_engine.reset_engine()`** (le pool pointait encore sur l'état pré-restore —
les connexions pooled auraient continué de servir l'ancien état dans leurs
transactions MVCC ouvertes),
(7) re-migration avant-course depuis le registre du snapshot + `verify()`.
Le restore PG **ne doit pas** tourner dans un `db_tx()` (le pool est détruit en
dessous).

**`verify.py` — les 6 checks sur les deux backends.** Lecteurs de schéma live
backend-aware (colonnes/PKs/FKs/tables : `PRAGMA table_info`/`foreign_key_list`
SQLite vs `information_schema` PG, mappés sur le même shape) + comparaison au
spec partagée. `check_integrity` PG = graphe FK via `pg_constraint`
(lignes orphelines = violation, même classe bloquante que le
`foreign_key_check` SQLite). **Le check du trigger passe d'une comparaison de
DDL brut (fragile, `pg_get_triggerdef` varie selon la version PG : qualification
`public.`, parenthèses, casse) à une comparaison du NOM DE FONCTION exécuté** —
le trigger manque toujours, ou ne rappelle plus la fonction du spec, = bloquant ;
un simple dérive de rendu n'est plus un warning permanent.
`db_status(None)` expose maintenant l'inventaire de snapshots PG.

**`migrations.py` / `routes_db.py` / `dialect.py` / `db_status.py`.** Le
snapshot pré-migration PG appelle `snapshot_before_pg` (plus de skip) ; le
`/restore` est backend-aware (409 no-downgrade + 404/422 identiques) ;
`restore_available: true` sur les deux. `DB_PATH` (package) suit désormais la
décision de backend de l'engine (None sur PG) — c'est le point que
`routes_health`/`routes_db` keyent pour choisir le chemin file-based ; sans
cela le `db` du `/api/health` rendait `unavailable` sur PG.

**Parité `analyses` (alignement MetaData ↔ spec ↔ SQLite).** Le MetaData PG
déclarait 2 FK sur `analyses` (`submission_id`→`submissions`,
`rubric_id`→`rubrics`) que ni le `schema_spec` ni la table SQLite (historiquement
reconstruite sans `REFERENCES`) ne portaient → `verify` les signalait « unspec'd »
sur PG. **Retiré du MetaData** : la cohérence de `analyses` est gérée au niveau
application sur les deux backends (parité), pas par des FK DB. C'est un
changement de DDL seul (affecte les installs PG neuves + la convergence du
restore), **zéro impact SQLite** (son `init_db` reste du DDL manuel).

**`_now_utc(usec=True)` — résolution microseconde pour les artefacts PG.**
Deux snapshots/restore pris dans la même seconde écrasaient le même dossier
(nom `snap-<ts>-v<N>.pg` identique) ; le hook de migration post-restore et le
restore lui-même passent sur les microsecondes. SQLite (résolution seconde
prouvée) inchangé.

**Fix du point mort de la session précédente** : le `reset_engine()` de l'étape
post-restore avait été avalé par un patch ; restauré + numérotation des étapes
cohérente (1→7).

**Tests.** `tests/test_db_restore_pg.py` (22 checks, hermetic + gated : SKIP
exit 0 sans `BABELGRADE_DB_URL`, listable dans la boucle CI SQLite ; scratch DB
uuid + `BABELGRADE_SNAPSHOT_DIR` dédié) : boot v4 → seed → snapshot `.pg/` →
corruption (DROP table + orphelin + FK retirée) → `verify` bloquant →
`restore_pg` (fallback conservé, données restaurées, séquences resynced,
`verify` ok, NEWER refusé 409, db intacts) → `db_status` inventaire → hook
snapshot pré-migration. Ajouté au job CI `test-postgres` + à la matrice
`scripts/l14_pg_matrix.sh`.

**Critères d'acceptation (vert)** : `verify()` sur un DB PG **neuf =
`ok=True, blocking=[], warnings=[]`** (le panneau « Base » affiche désormais
« saine » sur les deux backends) ; `test_db_restore_pg` 22/22 ; matrice PG
13/13 ; régression SQLite inchangée (`test_db_migrations`/`test_db_restore`/
`test_db_admin_panel` verts) ; `ruff check .` + `compileall` verts.

## 2026-12-15 — Portabilité DB lot 1 (C1) : connecteur SQLAlchemy Core + boot PostgreSQL

Suite du plan `docs/plan-db-portability.md` (branche `db-portability`) ; C0
(`61bbbbe`) avait livré le pivot SQLAlchemy Core. **C1 = le connecteur D2
fonctionnel sur les deux backends, SQLite par défaut inchangé.**

**`app/db/engine.py` (nouveau, ~580 L)** — couche d'intermédiation :
`DB_URL` (env `BABELGRADE_DB_URL`, défaut `sqlite:///<repo>/data/babelgrade.db`),
engine SQLAlchemy Core lazy + `pool_pre_ping` + re-poinçable (`set_postgres_url`
= équivalent PG du re-point `db.DB_PATH` des tests, `reset_engine`),
bootstrap SQLite (WAL/`foreign_keys`/`busy_timeout` via event `connect`),
`ensure_database()` (création de la base PG via connection maintenance
psycopg autocommit), `db_conn()`/`db_tx()` (handles D2 par requête),
`named()` (traduction `?` → `:pN`, literals + commentaires respectés, mapping
de dict passé tel quel), `Row` (vue `sqlite3.Row`-compatible :
`dict(row)`/`row["col"]`/`row[0]`/`keys()`/`_mapping`), et le **bridge
`PGConn`** (façade `sqlite3.Connection`-compatible sur l'engine : le SQL
brut de l'app tourne sur PG sans conversion des call sites, transaction
ctrl BEGIN/COMMIT/ROLLBACK routées en ops engine, `PRAGMA` no-op,
`lastval()` pour `lastrowid`).

**`app/db/schema.py` (nouveau, D3)** — MetaData Core source du DDL PG :
12 tables au shape v4 + `migrations`, types portables (JSON = `TEXT`,
dates = `TEXT` ISO), PK = `Column(Integer, Identity())` → PG
`GENERATED BY DEFAULT AS IDENTITY` (BY DEFAULT = insert id explicite du
data-import légales).

**Boot PG (`_init_db_postgres` dans `__init__.py`)** — `ensure_database` →
`create_all` MetaData → trigger `trg_analyses_raw_default` (twin PG
idempotent) → runner de migrations **inchangé et portable**
(`BEGIN` simple sur PG, snapshot pré-migration = flag skip lot 2,
`apply_migrations` identique) → backfill owner PG (`ADD COLUMN IF NOT
EXISTS`) → `_migrate_multiuser`.

**Portabilité du plan d'admin** — `db_status` (branche `db_path is None` =
PG, inventaire snapshots vide + `restore_available:false`), `routes_db`
(`backend` dans le status, `/restore` → 501 sur PG tant que lot 2),
`verify()` (branche PG = registry + liveness + coherence portables ; les 4
checks profonds catalog/WAL = lot 2).

**Tests** — `tests/test_db_portability_pg.py` (15 checks, hermetic : SKIP
exit 0 sans `BABELGRADE_DB_URL` donc listable dans la boucle CI SQLite ;
re-point scratch DB uuid ; boot fresh, 13 tables, identity 4 tables
`pg_attribute.attidentity`, registre v1–v4, trigger, `lastval`,
write/read, `db_status(None)`, `verify()`). Job CI **`test-postgres`**
(`postgres:16` service, py 3.11/3.13) : lint + compile + la suite.
**Régression SQLite** : `ruff` vert, 14 suites in-process vertes, boot
scratch `:8091` + `/api/health` ok (migrations [1,2,3,4], 13 tables).

**Pitfalls durcis (reproduits sur la VM) :**
(1) `lastrowid` PG = `lastval()` **uniquement si la table cible a une
identity** (`pg_attribute.attidentity`) — `lastval()` sur une session sans
nextval **abandonne la transaction** PG et empoisonne la connexion ;
(2) `str(URL)` masque le mot de passe en `***` (auth `FATAL` sur la base
maintenance) ; (3) `CREATE DATABASE` ne peut pas courir dans une
transaction (SQLAlchemy autobegin) → maintenance en psycopg autocommit ;
(4) **Core `Integer` PK ne rend PAS l'auto-increment** (contrat ORM) — sans
`Identity()` le schema PG perdait ses séquences et le runner avalait les
INSERTs échoués du registre (v1 disparu, v2–v4 appliqués) ;
(5) résultats `text()` DML n'ont pas `returns_rows` → `fetchall()` lève
`ResourceClosedError` ; (6) `fetchall()` sur `Row` avec colonne nommée
`keys` → `list(mapping)` = clés, pas valeurs (`dict(r).values()`).

Reste du lot 1 : C2 (conversion des call sites vers `db_conn()` +
paramètres nommés natifs, retrait du bridge) + matrice CI complète
(suites in-process sur PG, L1.4) ; lots 2–3 = snapshots/verify/restore
profonds PG + chaîne migrations testée ; lot 4 = packaging/docs.

## 2026-12-13 — Fix E2E (2ᵉ vague) : 2 suites live durcies contre les flakes de charge

Deuxième passe `make e2e` complète (58 suites, 858 s) : 56/58, avec 2 échecs
différents des précédents (les fixes de la 1ʳᵉ vague passaient ✓) :

1. **`test_i18n_split_equivalence.py` (lang=fr seulement)** — le DOM
   byte-équivalent OLD vs NEW `applyI18n` différait au niveau du **badge
   asynchrone du probe LLM** (`.badge-llm`) : le badge se peint APRÈS la
   fenêtre de stabilisation du test (30 × 150 ms) — « LLM… » dans une
   capture, le nom du modèle (ex. `halogen-qwen4-35b-a3b`) dans l'autre —
   selon le timing du probe. État d'environnement, PAS de l'output i18n.
   Fix : `stabilize()` normalise les badges `badge-llm`/`badge-stt` en
   `PROBE` avant la snapshot des deux branches.
2. **`test_v5_queue_position_ui.py` (job A reached done)** — l'analyse LLM
   réelle du job A (texte court, 60–130 s nominal) n'avait pas fini au cap
   de **240 s** du test alors que la CI charge le LLM avec les 57 autres
   suites en parallèle (job `running` à 240 s = lent, pas bloqué : les
   jobs 607–612 de la session le confirment). Fix : cap relevé à **420 s**
   (le reste de la suite — pills de file, follow card, cancel — ne change
   pas de contrat).

Résultat : les deux suites repassent isolées (6/6 et 10/10) ; passe
complète relancée. Aucun changement applicatif — tests seulement.

## 2026-12-13 — Fix E2E : 2 suites live réalignées après le lot « en-tête de copie »

La passe `make e2e` complète (58 suites) du lot en-tête de copie a révélé 2
échecs non liés au feature mais à l'évolution de la live DB et du rendu :

1. **`test_eval_mode_diff.py` (P0)** — la cible `find_target()` prenait la
   **première** analyse « Attestation */done/level* de la liste, mais une
   analyse de la grille **compréhension** (rubric `att-comp`, 3 critères,
   sans « Correction de la langue écrite ») est devenue première →
   `crit_idx=-1` et le P0 tombait (le reste de la suite passait quand même).
   Fix : la cible **préfère désormais une grille « expression »**
   (écrite ou orale, qui contient le critère Accuracy/Correction), avec
   fallback sur n'importe quelle grille d'attestation si aucune.
2. **`test_copy_text_card.py` (2 checks)** — le test comptait le texte via
   `.copytext-box`, mais le mode **OCR** de la carte transcription ne rend
   plus ce conteneur (mode `text` = `.copytext-box` ; mode `ocr` =
   `ctTextHtml` → lignes `.ct-line` quand l'en-tête est détecté, sinon
   texte brut échappé direct dans le `div` de corps). Fix : le test mesure
   désormais le contenu du **corps de la carte** (`details > div`),
   indifférent au conteneur interne.

Résultat : 56/58 → **58/58** (re-vérifié après fix, `ruff` vert,
`py_compile` vert). Aucun changement applicatif — tests seulement.

## 2026-12-13 — En-tête de copie : extraction des métadonnées visuelles

Une copie écrite commence souvent par un en-tête écrit par l'élève (son nom,
la classe, le type d'exercice, parfois l'enseignant / la date / le titre).
Avant, la transcription OCR empilait tous ces mots au même titre que la
production. Désormais le pipeline les **extrait et les met en évidence** :

**Pipeline (`app/ocr.py`)** — après la transcription LLM vision (inchangée),
un **pass texte seul** `extract_copy_header()` relit les lignes transcrites
et renvoie `{student_name, class_name, exercise_type, teacher_name, date,
title, header_lines}` (indices globaux des lignes d'en-tête, porte 120
caractères — jamais de ligne de réponse). `exercise_type` est normalisé sur
les 4 codes canoniques par `normalize_exercise_type()`
(`comprehension_ecrite/orale`, `expression_ecrite/orale`). Persistance =
`ocr_json.header`. **Best-effort** : échec du LLM → `header: null`, la
transcription et le job OCR passent quand même (vérifié : 1 appel texte,
`max_tokens=400`, `thinking_budget=400`, lignes capping 60).
Contrôle réel (2026-12-13) : sur la vraie copie manuscrite sub 1007, le LLM
lit `student_name="Sherine Ghazal"`, `class_name="Seconde 8"`,
`header_lines=[0,1,2]` — l'énoncé reste intact dans le corps.

**Rapport (UI)** — `jobs._copy_text_basis()` porte `copy_text.header` +
`copy_text.header_lines` (indices globaux sur le texte écrasé, même ordre
que `ocr_text`). La carte « Transcription de la copie » rend un **bloc
en-tête** (fond ambre, lignes étiquetées Élève / Classe / Exercice /
Enseignant(e) / Date / Sujet + mention « à vérifier — l'IA s'en sert pour
identifier l'élève ») au-dessus du texte, et **teinte les lignes
d'en-tête** dans la transcription brute (`.ct-hdr` + tag « en-tête »).
Passe historique (`histCopyTextOf`) et re-rendu du poll OCR
(`copyTextPoll`) partagent `ctOcrPayload()`. 13 clés i18n × 4 langues
(`rep.header*`, `rep.ex.{ec,oc,ee,oe}`).

**Traitement par lot (`app/matching.py`)** — l'en-tête devient l'évidence
**la plus forte** de l'appariement élève-travail : `_evidence()` collecte
`header` (nom/classe/exercice) ; la heuristique auto-candidature un nom de
roster présent dans le nom de l'en-tête (score 1.0, via « en-tête de la
copie ») — direction conservative seule (`_name_in_text(roster, header)`),
un nom mal lu retombe sur le pass LLM ; le prompt match expose l'en-tête
comme évidence. Jamais d'auto-link au-delà de la règle existante.

**Tests** — `tests/test_copy_header.py` (in-process, 26 checks, ajouté à la
CI) + `tests/test_copy_header_ui.py` (live Playwright, 13 checks, rendu du
bloc + teintage). Branches : `feat/copy-header`.

---

## 2026-12-13 — Photo orientation : retrait du deskew auto (l'humain décide)

Le « deskew » déterministe (`app.pose`, estimation d'orientation des pixels
après l'EXIF) est **retiré** du pipeline d'upload
(`media._normalize_orientation` = **EXIF-only** depuis ce commit). C'était la
cause du bug rapporté 2026-12-13 : photos uploadées dans le bon sens qui
revenaient couchées dans l'historique / le détail / l'Annoter.

**Cause racine (prouvée sur la vraie copie sub 1071) :** le téléphone sauve
les pixels *couchés* + tag EXIF 6/8. Le navigateur et la lightbox appliquent
le tag → aperçu droit. L'upload faisait 2 étapes auto : (1) `exif_transpose`
(correct) puis (2) le deskew qui **oscillait** sur les copies réelles : donné
une page déjà droite il renvoyait « rotate ±90°, conf 0.33–0.50 » (au-dessus
des deux seuils de la porte deux-niveaux) et recouchait la photo. Le trait de
marge ROUGE vertical + la grille (feuillets lignés) trompaient l'estimateur —
signal confirmé par vision directe (le deskew alignait les lignes du texte sur
la marge). L'IA (qwen38) lit le texte même couché → « bien traitée par l'IA »
ne signifiait pas « dans le bon sens ». **Oscillation : l'estimateur ne
converge PAS — la bonne orientation re-estimée renvoie encore ±90° avec
confiance.**

**Contrat nouveau :** l'orientation est décidée par l'humain. La lightbox
d'upload (déjà présente, 2026-11-25) porte ↻ (90°) + ✂ (crop) — c'est
l'autorité. Le serveur **ne fait plus** qu'appliquer le tag EXIF (déterministe
= exactement ce que le téléphone/navigateur affichent, aucun algorithme) ; une
photo sans tag (pixels réellement tournés) est stockée **telle quelle** et se
tourne via ↻ avant l'envoi. ⚠️ Conséquence : il n'existe **pas** de ↻ hors
lightbox (historique/détail/Annoter affichent la photo stockée en lecture
seule) — une soumission envoyée dans le mauvais sens se recrée. Les ~10 copies
stockées couchées (subs 921, 922, 983, 1008, 1012, 1019, 1020, 1021, 1071) ne
sont PAS réparées (décision tibo : recréer après patch).

**Factes techniques :** OCR/LLM lisent les pixels bruts en base64
(`ocr.py` : `p.read_bytes()`, EXIF ignoré) → sans bake EXIF au dépôt, les
photos de téléphone non tournées seraient lues de travers par l'IA : c'est
pourquoi l'EXIF-only reste. Test canvas Chromium : `drawImage` applique
bien le tag EXIF (img 600×400 + tag 6 → canvas 400×600, marqueur red sur le
bord droit) → le ↻ lightbox compose correctement avec les pixels EXIF.
`app/pose.py` reste en place (test de l'estimateur), plus aucun call site
d'app. Tests : `test_photo_orientation` 19/19 + `test_pose_deskew` 15/15
(section 3 réécrite : pixels tournés sans tag → byte-identical ; pixels +
tag 3 → baked) ; E2E live : EXIF-6 → portrait stocké, no-tag →
byte-identical, page droite + marge rouge + sans tag → byte-identical.

## RELEASE v0.5.0 (2026-12-13, tag `v0.5.0` sur `e1d74ad` CI-vert)

Release GitHub publiée (asset `babelgrade-bundle.tar.gz` testé propre port
8191 : healthy, `schema_version 4`, migrations [1,2,3,4] complètes, snapshot
pré-migration au boot). Contenu = la chaîne CI/CD Docker GHCR multi-arch
(2026-12-13), le panneau Comptes + export/import de données (migration v3/v4,
2026-12-12), l'audit cloisonnement multi-user (2 fixes) et le fix write-lock
WAL (2026-12-12).

**PITFALL tags image GHCR (découvert à la release v0.5.0) : le tag versionné
garde sa lettre `v`** — `docker/metadata-action` (`type=ref,event=tag,prefix=`)
produit `ghcr.io/lemeur/babelgrade:v0.5.0`, PAS `:0.5.0` (le manifest
`:0.5.0` ne existe pas → 404 au pull). Vérifié au registry : `tags/list` =
`[latest, sha-*, v0.5.0]`. Les exemples README / `compose.prod.yml` /
`docs/releasing.md` portaient `:0.4.0` (sans `v`) → corrigés dans le même
cycle (`docs/releasing.md` §5b documente la règle + le contrôle
`docker manifest inspect` / `tags/list`).

## 2026-12-13 — Chaîne CI/CD Docker vers GHCR + installation utilisateur multi-arch

Livraison de la mission « automatiser build + publication Docker vers GHCR »
(4 commits `fc4b83a` → `81aaf80` sur `main`) :

- **`.github/workflows/docker-publish.yml`** (nouveau) : push tag `v*` →
  `ghcr.io/lemeur/babelgrade:<version>` (sans `latest`) ; push `main` →
  `:latest` + `sha-<short>` ; `workflow_dispatch`. `permissions`
  `contents: read` / `packages: write`, `GITHUB_TOKEN` seul secret.
  Buildx + **QEMU multi-arch `linux/amd64,linux/arm64`** (choix 2026-12-13 :
  la VM de dev gx10-3b31 est ARM64 → image native testable localement ;
  l'amd64-only initial provoquait `exec format error` en crash-loop ici).
  Cache GHA `type=gha,mode=max`, metadata-action (tags + labels OCI).
- **`compose.prod.yml`** (nouveau) : install utilisateur SANS build local —
  `image: ghcr.io/lemeur/babelgrade:latest`, volume nommé `babelgrade-data`
  (`/app/data` = SQLite + uploads + cache Whisper), `restart: unless-stopped`,
  port `${BABELGRADE_PORT:-8090}`, `env_file: .env` optionnel, endpoints LLM +
  compte first-boot en valeurs par défaut non sensibles.
- **README** : section *Quick start → Option A Docker* = les 3 étapes
  utilisateur (récupérer compose.prod.yml + .env.example → `cp` et ajuster
  au minimum `BABELGRADE_LLM_BASE` → `docker compose -f compose.prod.yml up -d`).
- **Dockerfile** : retrait `COPY docs` (non servi au runtime depuis
  2026-11, docs = GitHub Pages) ; `.dockerignore` élargi ; `run.sh` avec
  `chown /app/data` défensif si démarrage root (bind mounts).
- **`docs/releasing.md`** : section **5b** GHCR — le package existe et est
  **Public** (vérifié 2026-12-13 : manifest GHCR lisible anonymement HTTP 200)
  → `docker pull` sans credentials ; le seul éventuel action manuelle =
  créer le tag versionné si on veut épingler (le tag `v0.4.0` a été poussé
  avant l'existence du workflow → aucune image `0.4.0` publiée, uniquement
  `:latest` + `sha-*`). `make_bundle.sh` inclut `compose.prod.yml`.
- **Fixes pré-existants découverts en chemin** : import `Path` inutilisé
  (`test_data_export_import_ui`, depuis le lot export/import) et assertions
  registry `== [1, 2]` obsolètes dans `test_batch_eval_db` (migrations v3/v4
  postérieures) → dynamisées sur `SCHEMA_VERSION` (même convention que
  `test_db_restore.py`).
- **Validations réelles** : build local amd64+arm64 natif OK, conteneur
  healthy (DB v4, index 200, `/api/health` ok) ; `docker pull
  ghcr.io/lemeur/babelgrade:latest` sur la VM ARM64 = image arm64 tirée,
  conteneur **healthy** (le bug `exec format error` est résolu par le
  multi-arch) ; manifest index multi-arch public confirmé.
- ⚠️ **Flaky CI connu** : le run CI de `81aaf80` (commit ne touchant que le
  workflow YAML + releasing.md) est tombé en « In-process suites » alors que
  les 13 suites passent 13/13 en local sur le même commit — flaky de charge
  (famille `test_p8_home` documentée dans le skill) ; re-run = solution.

## 2026-12-13 — Test de régression du throttle de session (write-lock WAL)

Le fix de write-lock de 2026-12-12 (throttle du sliding-expiry à 1×/h dans
`user_by_session_token` + `wal_checkpoint(TRUNCATE)` au boot) n'avait PAS de
test de régression : un refactoring qui ré-introduirait un write par requête
ne ferait tomber aucun test. `tests/test_session_sweep_throttle.py`
(hérmétique, DB throwaway, ajouté à la liste in-process CI) verrouille le
comportement : (1) appel à froid = sweep + armeture du timer ; (2) 5 appels
« chauds » dans l'intervalle = **zéro écriture** (created_at intact) ;
(3) une session expirée est refusée ET purgée par le check cutoff **read-only**
alors que le throttle est actif ; (4) token inconnu = pure lecture, pas de
sweep ; (5) intervalle écoulé → sweep re-armé. 9/9 checks.

## 2026-12-12 — Étape 3 du lot comptes : export / import de données par compte

La 3ᵉ étape demandée (après l'audit + le panneau Comptes) : un enseignant
**n'importe quel rôle** (pas seulement admin) peut **exporter / importer ses
propres données** vers un autre poste ou compte, sans impacter les autres.

**Migration v4** (`app/db/migrations.py` + `schema_spec.py`) : table
`data_imports (owner_id, export_id PK, imported_at, counts_json)` — registre
d'imports par compte pour l'idempotence. ⚠️ Le PK **composite**
`(owner_id, export_id)` DOIT être déclaré dans `PRIMARY_KEYS` de
`schema_spec.py`, sinon `verify()` flague « data_imports PK mismatch » →
`test_db_migrations`/`test_db_restore` rouges (même famille de pitfall que
« migration qui ajoute une colonne sans l'ajouter au spec »).

**Backend** — `app/dataio.py` :
- `export_data(owner, upload_dir)` → zip en mémoire : `manifest.json`
  (`export_id` uuid4, format `babelgrade-export`, version, counts) +
  `data/{students,assignments,submissions,analyses,annotations,rubrics,
  passage_links}.json` + `media/<nom>` (chaque média référencé par les
  soumissions/assignments du compte, copié **par nom d'origine**).
- `import_data(owner, blob, upload_dir)` : re-map des ids INTEGER au-dessus du
  `MAX(id)` courant (clés sur les **vrais** ids originaux, pas `range(n)`),
  re-ownership à tous les owner_id → compte importateur, conservation des refs
  **presets** (ex. `att-exp-ecrite`), re-key `custom-…` en collision,
  médias copiés par nom d'origine (**skip-if-exists, jamais de clobber** —
  un import ne peut pas écraser les fichiers d'un autre compte), tout dans UNE
  transaction (rollback au moindre échec) + enregistrement dans `data_imports`.
  Re-import du même backup pour le même compte → `LookupError` (→ 409).

**Routes** — `app/routes_data.py` (tout compte auth, non admin-gated) :
`GET /api/data/export` (zip download) + `POST /api/data/import` (multipart,
champ `file`). Wiring dans `main.py`.

**UI** — item « Mes données (export / import) » dans le menu ⚙ Données
(`data-act="data"`), modale `#data-overlay` à 2 panneaux (Télécharger ma
sauvegarde / Restaurer une sauvegarde) + input file zip + handlers `app.js`
+ 12 clés i18n ×4 (`data.*`, `test_p0_state_i18n_js` 4×4 + 0 dead).

**Tests** — `tests/test_data_export_import.py` (in-process, ~30 checks) :
export structuré + scoping strict, import remap/re-owner/médias, conservation
preset rubric, idempotence 409, self-import au-dessus des ids existants,
422 sur zips invalides ; `tests/test_data_export_import_ui.py` (live) : item
menu → modale → boutons.

**Vérif** : `ruff` clean, `test_p0_state_i18n_js` 0 dead / 4×4,
`test_db_migrations` + `test_db_restore` + `test_db_admin_panel` verts (PK
composite), export live sur la vraie base (157 élèves / 458 submissions →
184 Mo, 250 membres), import live refusé proprement (422 + 0 ligne
`data_imports`), `make e2e` 50/50.

## 2026-12-12 — Audit de cloisonnement multi-user : 2 fixes + suite d'isolation (comptes + export/import livrés)

Audit demandé par tibo avant le lot « comptes utilisateurs » : vérifier que
copies/rendus sont bien cloisonnés par utilisateur. Audit statique de
l'intégralité des endpoints (`_scoped()`/`_owner()`) + vérification
en conditions réelles → **2 vrais trous trouvés et fixés** :

1. **`DELETE /api/submissions/{id}` sans gate owner** (`routes_analyses.py`) :
   la delete db était un no-op silencieux sur une soumission étrangère mais
   répondait **200** — alors que `DELETE /api/analyses/{id}` fait bien 404.
   Fix : `get_submission()` d'abord, 404 « no existence oracle » sur le même
   pattern que le DELETE analyses (tibo/marie : DELETE étranger → 404, la
   soumission + son analyse + son média survivent).
2. **`POST /api/admin/reset-database` = SQL invalide** (`routes_admin.py`) :
   le filtre owner était interpolé ` AND owner_id=?` alors que les deux
   premières deletes ont `analysis_id IN (SELECT id FROM analyses...)` /
   `submission_id IN (SELECT id FROM submissions...)` qui n'ont pas de
   `WHERE` avant → `sqlite3.OperationalError: near "AND"` (500) — et le
   subquery sans filtre aurait supprimé les passage_links/annotations de
   **tous** les utilisateurs. Fix : `own = " WHERE owner_id=?"` (le `WHERE`
   est le mot-clé attendu, pas `AND`).

**Nouvelle suite `tests/test_user_isolation.py`** (in-process TestClient, DB
temp, ~48 checks) : complète les couvertures existantes
(`test_multiuser_smoke` students/assignments/rubrics + `test_media_ownership`
fichiers/analyses) sur le reste de la surface API — annotations,
passage-links, matching batch-eval (`PUT /match`), pool attente
(`?unmatched=1`), OCR (démarre + lecture), jobs (GET/cancel/SSE/liste),
étudiant (PUT/DELETE/stats/CSV), import roster (commit du job d'un autre),
grille custom, `reset-database` (le RESET de marie ne doit PAS effacer tibo),
fichiers médias. Résultat : le cloisonnement est **sain partout** hors ces
2 trous.

⚠️ Point d'attention relevé (non fixé, à trancher avec le lot comptes) :
`reset-database` avec `wipe_files:true` supprime **tout** `data/uploads/`
(même les médias des autres enseignants) — le scoping par utilisateur
n'existe pas au niveau fichiers. Les exports/import de données (3e étape)
devront donc inclure les médias proprement scoping par owner.

Suites vertes après fixes : `test_multiuser_smoke` (39/39),
`test_media_ownership` (35/35), `test_user_isolation` (48/48),
`ruff check` clean.


## 2026-12-12 — Panneau Comptes : gestion des comptes admin (création / rôles / reset / suppression wipe-orphan)

Surface admin complète dans le menu ⚙ Données (item « Comptes », masqué pour
le rôle `user`), suite à l'audit de cloisonnement ci-dessus.

**Backend** — `users.role` (migration v3, backfill : le 1er compte = admin) ;
`app/routes_users.py` (toutes les routes admin-gated `require_admin()` → 403
non-admin, 401 anonyme) :
- `GET /api/users` (liste + `me`) ; `POST /api/users` (création, rôle user/admin)
- `POST /api/users/{id}/password` (reset admin, sans mot de passe courant)
- `POST /api/users/{id}/role` (promotion/démotion ; refus 409 auto-démotion,
  garde « dernier admin »)
- `DELETE /api/users/{id}?data=wipe|orphan` — **wipe** : compte + toutes ses
  lignes (students/assignments/submissions/analyses/annotations/jobs/rubrics
  custom) + ses fichiers médias (cartés **avant** suppression via
  `media_owner_map`) ; **orphan** : lignes conservées avec `owner_id=NULL`
  (invisibles pour tous, non ré-attachées automatiquement à un re-login du
  même login). Sessions du compte purgées (FK). Auto-suppression refusée (409),
  dernier admin protecté.
- Premier compte d'un déploiement frais auto-promu admin
  (`create_user` détecte `count_users()==0`).

**UI** (`static/app.js` + 3 modales dans `index.html`) — `#users-overlay`
(liste : login + pastille rôle + (vous) + dernier admin + date, boutons
✎ rôle / 🔑 reset / ✕ delete **absents sur la ligne de soi** — on ne peut ni
se dégrader ni se supprimer), `#user-new-overlay` (login/mot de passe/rôle),
`#user-del-overlay` (choice radio wipe/orphan + avertissements). Toasts i18n
(créé / 409 doublon / rôle changé / reset / supprimé / erreurs). `syncUsersMenu()`
masque l'item menu à chaque `authBoot` si le rôle courant n'est pas admin
(démotion → l'item disparaît sans rechargement).

**i18n** — 30 clés `menu.users` / `users.*` / `ph.*` ×4 langues (EN/FR/ES/DE),
équilibre 4×4 vérifié par `test_p0_state_i18n_js.py`.

**Tests** — `tests/test_users_accounts.py` (in-process TestClient, DB temp,
**36 checks** : auto-promo, 403/401, 409/422/404, wipe médias + données intactes
des autres, login 401 post-wipe, reset mot de passe, garde dernier admin,
orphan invisible au re-login, sessions non orphelines) ;
`tests/test_users_accounts_ui.py` (Playwright live, **22 checks**, ajoutée à
`CANONICAL` : item FR « Comptes », ligne tibo + (vous) sans actions, création
+ toast + 409, toggle rôle pollé API, non-admin item masqué + 403 GET/POST,
suppression wipe des 2 comptes tests + teardown au count initial).


## 2026-12-12 — Fix auth : write-lock WAL « database is locked » (hot path session + checkpoint boot)

Bug préexistant révélé sous la charge du test live Comptes (2 contextes
Playwright + requêtes parallèles) : `user_by_session_token` (auth.py)
exécutait **DELETE purge + UPDATE sliding-expiry + commit à chaque requête
authentifiée** → le write lock SQLite se contestait dans le threadpool de
FastAPI → 500 sur `create_session` (login) et sur les écritures du panneau
Comptes (`POST /role`, `DELETE /users`). Le `-wal` demeurait pinné au seuil
d'auto-checkpoint (4,13 Mo = 1000 pages) après un shutdown non propre.

Deux fixes (comportement conservé, écriture rare) :
1. **Throttle sliding-expiry** (`app/auth.py`) : le `DELETE`/`UPDATE`/`commit`
   ne s'exécute plus qu'**une fois par heure par process**
   (`_SESSION_SWEEP_INTERVAL_S=3600`) ; le check du cutoff 30 jours reste un
   **read à chaque requête** → l'expiration reste appliquée immédiatement, le
   refresh ne fait que prolonger l'horloge d'une session vivante.
2. **`wal_checkpoint(TRUNCATE)` au boot** (`app/main.py` lifespan, après
   `bootstrap_admin`/`_migrate_multiuser`, avant `start_workers`) : vide le
   WAL sur l'app fraîchement démarrée et libère l'état « poisoned » avant la
   première requête (try/except — un échec de checkpoint ne bloque jamais le
   boot).

Vérif empirique : 210/210 requêtes (login + GET, séquentiel + parallèle @20
workers) = 0 erreur ; 140/140 écritures parallèles (login ×80 @16) = 0 erreur ;
5/5 écritures `POST /role` sous une tempête de 16 lecteurs = 0 erreur.


## 2026-12-12 — Userguide : restructuration par use case + captures réparées (`53af90b`)

Audit demandé par tibo (structure « colle-t-elle aux use cases ? » + légendes
d'annotation incohérentes avec les marqueurs). Deux volets livrés :

**Structure** — `docs/userguide.md` réorganisé par **usage** (15 → 12 sections) :
« Évaluer une classe par lot » remontée en §3 (le flux complet Évaluer▸lot vit
désormais côte à côte avec §2), stats regroupées en §8 « Analyser »,
sujets/élèves/grilles en §9 « Préparer », « Tâches en cours » fusionne l'ancien
§4 « Pendant l'analyse » + §14. Références internes `§N` re-numérotées.

**Captures + pipeline `scripts/ug_capture.py`** — cause racine des badges
manquants/décalés : les 4 analyses de référence (660/672/552/482) avaient
dérivé **hors de la fenêtre des 200 dernières soumissions** → le deep-link
`#history/<aid>` retombait sur la LISTE → tous les rects cibles = `None` →
badges sautés silencieusement au re-shoot. Correctifs :
- 4 fixtures dédiées « UG-FIXTURE » **dans la fenêtre 200** (analyses 1016–1019,
  subs 1026–1029 ; copies des originales avec `rubric_id`/`ai_matrix_json`
  recopiés — sans rubric_id l'attestation n'est pas calculée) ;
- `shoot(scroll='target')` : le `scrollTo(0, scroll)` de shoot annulait le
  `scrollIntoView` appelant → badges clampés en bas-gauche du viewport ;
- offset 120 px sous la nav sticky pour report-ai-feedback (badge 1 = carte
  feedback, pas la bannière IA qui avait défilé hors cadre) ;
- tous les accordéons forcés ouverts pour evaluator-top (badges 4/5/6
  flottaient dans le vide — cibles dans l'accordéon 2 replié) ;
- bug Playwright `api.post(json=…)` → `data=json.dumps()` + Content-Type ;
- légende batch-match complétée (4ᵉ badge orphelin documenté) ;
- **vérification numérique 19/19** : détection pixel magenta (PIL, tolérance 8,
  clustering 16 px) ↔ nombre d'entrées de légende parsées du markdown ;
  confirmation visuelle sur evaluator-top et report-ai-feedback.

⚠️ PITFALL DURABLE : ne jamais hardcoder un `#history/<aid>` sans vérifier que
la soumission est dans les 200 dernières (`SELECT COUNT(*) FROM submissions WHERE
id > <sub_id>` < 200) — sinon le deep-link ouvre la liste et la capture est
silencieusement vide. Les fixtures UG-FIXTURE (1016–1019) sont stables ; un
reset DB les recrée via `ug_capture.py` (seed_annotate_demo idempotent).

## RELEASE v0.4.0 (2026-12-12, tag `v0.4.0`)

Merge `batch-eval` → `main` (merge `9b922de`, 27 commits) + 2 fixes de tests
CI découverts au merge (`0f392fe` test_db_restore v2, `31b9fdb` test_llm_retry
sys.path relatif) → **CI verte**, release GitHub + bundle Docker `babelgrade:0.4.0`
(testé propre port 8191 : healthy, `schema_version 2`, migrations [1,2] complètes,
snapshot pré-migration au boot). Contenu = le cycle batch-eval complet
(lots A–F ci-dessous, 2026-12-06 → 2026-12-11) + les livraisons interspersées
(serveurs LLM nommés, évaluateur 3 étapes, lightbox crop mobile, logs/retry LLM).

## 2026-12-11 — Accordéon : tout se replie au lancement d'un run (`70ace1e`, branch `batch-eval`)

Demande tibo (2026-12-11) : après avoir cliqué sur « Analyser avec l'IA »,
l'étape 3 de l'accordéon restait ouverte au-dessus du stream live — il
voulait que l'analyse (ce qui s'écrit en direct) prenne l'écran.

Fix : override de session `_wizForceClosed`, posé au début du run (`#run`
ET `#run-eval`, après leurs gardes) et consulté par `wizSync()` — tant
qu'il est vrai, TOUTES les étapes sont fermées. Override de session uniquement
: la préférence persistée `babelgrade-wiz-step` n'est jamais écrasée (un
rechargement restaure la dernière étape de l'enseignant). Levé à l'état
terminal du run (`finishRunClock`, point central des deux flux) et par un
clic explicite sur une étape (on peut donc éditer une étape en cours de
run). Le flux batch (`batchRun`) reste inchangé — l'enseignant enchaîne
les remises là.

Test `tests/test_wiz_collapse_on_run.py` (9 checks live, 390×844,
CANONICAL) : tout se replie au run start, se rouvre au terminal, préférence
= 3 préservée, tap explicite lève le repli. Régressions : suites
accordéon 9/9 + 10/10, wizard 26/26 + 7/7.

## 2026-12-11 — UX mobile : vue run en direct (CTA band + run-chip) (`ce03a9a`, branch `batch-eval`)

Demande tibo (téléphone) : juste après avoir lancé l'analyse, le tap sur le
chip « Analyse IA en cours » revenait en haut du formulaire, et en faisant
défiler le live, les boutons « Analyser avec l'IA / Évaluer d'abord »
flottaient au-dessus du texte qui s'écrit (le bandeau CTA mobile est
`position:sticky;bottom`). L'enseignant veut surtout lire ce qui est ajouté
en direct = l'analyse IA.

Fixes : (1) `style.css` — pendant que la carte live `#work` est à l'écran,
le bandeau CTA mobile passe en `position:static` (in flow, au-dessus du
stream) via `:has(+ #work:not(.hide))` — suivi d'état sans JS, `#work` étant
le sibling `.hide`/`.no-hide` du bandeau à chaque début/fin de run ;
(2) `#work{scroll-margin-top:104px}` pour que le header sticky ne recouvre
pas son header « Working… » ; (3) `app.js` — le clic run-chip (flux
single-work) scroll désormais sur le STREAM live `#work` (sur le rapport
seulement si le run est déjà terminé), au lieu d'atterrir en haut du
formulaire.

Test `tests/test_live_follow_mobile.py` (11 checks live, 390×844 tactile,
CANONICAL) : bandeau sticky au repos / static pendant run live / sticky à
nouveau après ; chip → scroll vers le bas du document sur le stream.
Regressions : `test_batch_eval_ui_mobile` 19/19.

## 2026-12-11 — Fix 400 photos trop grandes sur halogen-qwen4 (`85d28b8`, branch `batch-eval`)

PITFALL : le serveur `halogen-qwen4` (192.168.1.29:8731) refuse en HTTP 400
toute image dont le nombre de pixels BRUT dépasse 14 745 600
(`"image is WxH; the limit before resizing is 14745600 pixels"`),
avant son propre redimensionnage côté serveur. Les photos réelles d'élèves
(3588×4658 = 16,7 Mpx) le déclenchent → jobs analyze 500/503/504 en
`HTTP Error 400: Bad Request` le 11/12 dès que le serveur actif = halogen-qwen4
(le SGLang qwen38 local acceptait les mêmes images).

Fix (`app/llm_client.py`) : `_fit_images_in_messages()` pré-ajuste chaque
image data-URL inline du body chat (chemins NON-streaming ET streaming) :
côté max plafonné à 3000 px (pire cas 9 Mpx, sous la limite), JPEG q85 —
suffisant pour OCR/rubric sur copie manuscrite et payloads LAN plus légers.
Images petites, URLs non-data et messages non-liste passés tels quels ;
échec de décodage = warning log + envoi de l'originale. Vérifié live :
analyse 998 (photo 3588×4658) relancée via run-ai → job 505 done en 154 s.

## 2026-12-11 (suite) — Fixes mobile du lot : chip → Tâches tactile + vrai dropdown élève (branch `batch-eval`)

Demande tibo (2026-12-11, sur téléphone) : sur la feature du matin,
(1) le chip « Analyse IA en cours / terminée » → Tâches **ne fonctionnait pas
sur mobile/tactile** ; (2) dans la modale élève, un tap **en dehors** de la
boîte refermait le dropdown (filtre vide → liste masquée) et **rien n'indiquait
que la boîte était un dropdown** — impossible de faire défiler les élèves avec
la boîte vide.

**Bug 1 — la carte de suivi live était sous le fold.** Le tap naviguait bien
(`#jobs` + carte ouverte dans le DOM), mais la carte `#job-follow` était
placée **après** le tableau de file (jusqu'à 100 lignes) : sur 390 px elle
sortait du viewport et le `scrollIntoView` one-shot (un rAF) courait avec le
rendu **asynchrone** du tableau (`loadJobs()` fetch) → l'enseignant retombe
en haut de la file, sans carte visible. **Fix** : `#job-follow` est désormais
le **premier** enfant de `#view-jobs` (carte masquée par défaut, donc une
entrée par l'onglet Tâches est inchangée ; arrivée via le chip ou le ▶ d'une
ligne, elle est immédiatement en tête, au-dessus du tableau, sans dépendre
d'un scroll). Vérifié E2E 390×844 tactile : `cardTop` en viewport + au-dessus
de `.tbl-wrap`.

**Bug 2 — la boîte élève était une boîte texte déguisée en dropdown.** La
liste ne se rouvrait que sur **frappe** (l'event `input`) : après un tap
extérieur (fermeture), l'input au focus ne la relançait pas, et aucun signe
visuel (chevron) ne disait que c'était un dropdown. **Fix** :
- `#match-stu-toggle` (`▾`, `.match-chev`) ajouté sur la boîte = l'affordance
  du dropdown ; tap = toggle (ferme si ouverte, sinon focus la boîte qui la
  rouvre) ; `aria-label` i18n `hist.matchToggle` ×4.
- listener `focus` sur `#match-stu-input` : un tap/clic sur la boîte (même
  vide) re-rend + **rouvre** la liste filtrée sur le texte courant → la liste
  reste parcourable/scrollable (max-height 220 px, scroll interne) quel que
  soit l'état du filtre.
- `#match-stu-input` : `padding-right` 34 px (le chevron vit dans le padding).

### Fichiers
- `static/index.html` : `#job-follow` déplacé en tête de `#view-jobs`
  (commentaire de cause) + `#match-stu-toggle` (commentaire de cause).
- `static/style.css` : `.match-chev` (+ `:active`) + padding du input.
- `static/ui-history.js` : `focus` → réouverture de la liste + toggle
  `#match-stu-toggle` (stopPropagation, ne déclenche pas le « tap extérieur »
  qui masquerait la liste).
- `static/ui-i18n.js` : `hist.matchToggle` ×4 (aria-label du chevron).
- `tests/test_batch_eval_ui.py` +1 check (la carte est la 1ʳᵉ carte de la
  vue Tâches) — 27/27.
- `tests/test_batch_eval_ui_mobile.py` +9 checks (390×844 tactile) : carte en
  tête du DOM ; **tap tactile** du chip → `#jobs` + carte visible **en
  viewport** et au-dessus du tableau ; chevron présent ; liste ouverte à
  l'ouverture de la modale ; tap chevron → fermeture ; **tap boîte vide →
  réouverture** de la liste scrollable — 19/19.
- `tests/test_batch_eval_ui_match.py` 39/39 + `test_v5_queue_position_ui` 10/10
  inchangés (le ▶ ligne → `scrollIntoView` reste valide, la carte est juste
  plus haut dans le DOM).

## 2026-12-11 — Lot : feedback immédiat + chip → Tâches + élève en liste déroulante (branch `batch-eval`)

Demande tibo (2026-12-11) : trois retours du mode « Par lot » :

1. **« Ajouter au lot » sans feedback immédiat** — il fallait attendre le POST
   (qui stage les médias en synchrone) pour savoir que c'était rangé ;
2. **le chip header « Analyse IA en cours » / « terminée » ne menait nulle
   part** (le clic renvoyait à la vue Analyse, où il n'y a rien de vivant en
   mode lot) ;
3. **l'auto-complétion de la modale élète était une boîte texte** (datalist),
   pas une liste déroulante filtrée/sélectionnable.

### Backend — `app/routes_analyze.py`
`_job_handle` porte désormais `queue_pos` (position 1-based si le job est en
file, sinon None) — le handle de POST est le seul point d'entrée du flux lot
(le lot n'ouvre pas le SSE dont l'événement `meta` est le seul autre porteur
de la position), donc le chip peut afficher « ⏳ n°X, en file » **immédiatement**.

### Frontend — feedback immédiat + chip → Tâches (`static/`)
- `static/app.js` :
  - CTA in-flight : au tap, `BATCH_FILING` → le bouton passe « Ajout au lot
    en cours… » (`an.batchFiling`) et se désactive pendant le POST (garde
    anti double-clic) ; au retour du handle il se libère pour le travail
    suivant (le toast 📦 « Travail ajouté au lot » confirme le rangement,
    comme avant — la suite mobile l'attendait).
  - **un poller par travail rangé** (`_batchPolls` Map jid→interval) : le
    chip de l'enseignant suit toujours le travail le plus récent
    (`_batchCurrentJid`) ; `batchJobDone` (toast « Analyse IA terminée en N s
    » + chip verte persistante + `loadHistory()`) et `batchJobFailed` (chip
    rouge auto-masquée, comme `finishRunClock(false)`).
  - `RUNOBJ.jobId` : quand le chip suit un **job** (flux lot), il porte la
    classe `.hint` + l'icône « ⇱ » et son titre passe à `an.runChipHint`
    (« Ouvrir la file de traitement (Tâches) — progression en direct ») ; le
    clic ouvre alors la vue **Tâches** + la **carte de suivi live** du job
    (`navGo('jobs')` + `followJob(jobId)` + scroll). Hors lot (flux
    un-travail, qui suit le SSE), le comportement d'origine est conservé :
    retour à la vue Analyse. `startRunClock` remet `jobId=null` ;
    `finishRunClock(false)` l'efface.
- `static/index.html` : span `.run-chip-ico` dans le chip (l'icône ⇱ n'existe
  que pour les jobs ; vide → largeur 0 en flux un-travail).
- `static/style.css` : `.run-chip-ico` (+ `.run-badge.hint .run-chip-ico`).
- `static/ui-i18n.js` : `an.runChipHint` ×4 + `an.batchFiling` ×4 (FR sans
  apostrophe typographique pour rester valide dans la chaîne JS simple-quoted
  — guillemets « » utilisés).

### Frontend — modale élève : datalist → liste déroulante filtrée (`static/`)
- `static/index.html` : `#match-stu-list` devient `<ul class="match-list"
  role="listbox">` dans `.match-picker` (plus de `<datalist>`).
- `static/ui-history.js` : `_matchPickRoster(all)` cache le roster (règle de
  repli « classe vide → roster complet » conservée), `_matchPickFilter()`
  re-rend la liste à chaque frappe (préfixe-insensible, accents normalisés
  NFKD comme `_matchByName`) et met en surbrillance la 1ʳᵉ ligne ;
  `_matchPickCommit(li)` (clic ligne OU Entrée) enregistre le nom dans
  l'input puis `_matchSyncSel()` — le gate de ✓ Confirmer est inchangé (la
  valeur de l'input est la sélection). Échap masque la liste sans fermer la
  modale (le 2ᵉ Échap la ferme) ; clic hors `.match-picker` masque la liste.
  `_matchSyncSel` utilise le cache `_match.roster` au lieu de re-filtrer
  STUDENTS par classe.
- `static/style.css` : `.match-picker` / `.match-list` (liste absolue sous
  l'input, max-height 220 px, surbrillance hover/`.hi` = `--acc-soft`).

### Tests
- `tests/test_batch_eval_ui.py` (+5 checks live) : chip visible immédiate
  après le filing, classe `.hint`, icône ⇱, label d'état FR ; clic →
  `#jobs` + carte de suivi ouverte. 26/26 live.
- `tests/test_batch_eval_ui_match.py` (refonte §4, +5 checks) : liste `<ul>`
  visible et peuplée du roster, frappe libre → 0 ligne + Confirm désactivé,
  frappe partielle « Alpha » → liste resserrée au bon élève, clic ligne →
  nom dans l'input + Confirm actif → re-bind. 39/39 live.
- `tests/test_batch_eval_ui_mobile.py` : inchangé, 10/10 (le toast 📦 est
  gardé — il le vérifiait).
- `tests/test_batch_eval_endpoints.py` (+1 check in-process) : le handle
  porte `queue_pos` (None ou int ≥ 1). 37/37.

## 2026-12-10 — Appairage lot : les 3 états IA dans l'interface (branch `batch-eval`)

Demande tibo (2026-12-10) : l'interface d'appairage copie/élève du lot devait
distinguer **trois** résultats de l'IA, pas juste « proposé » / « non trouvé » :

1. **IA a identifié un élève présent dans la classe** → « L'IA propose {n}
   ({conf}%) » avec ✓ Confirmer **et** la possibilité de choisir un autre élève
   (la modale pré-remplit le nom, l'enseignant peut taper un autre nom) ;
2. **IA a lu un nom ABSENT de la classe** → « {n} identifié(e), mais absent(e)
   de la classe » + un bouton **« Ajouter cet élève à la classe »** (nom
   pré-rempli) ; la liste des élèves reste disponible pour choisir un autre ;
3. **IA n'a pas identifié d'élève** → « Élève non identifié(e) » + saisie avec
   **auto-complétion** (input + datalist sur le roster de la classe) pour
   trouver facilement un élève.

### Backend — `app/matching.py` (lot B)
Le prompt LLM de disambiguation autorise désormais le LLM à renvoyer un nom
**lu sur le travail qui n'est pas dans le roster** (avant : verbatim du roster
ou null, donc le nom inconnu était perdu). `llm_disambiguate` détecte ce cas
(nom lisible, pas dans le roster, confiance ≥ 0.6) et renvoie le **nouveau
statut `unknown`** : `suggested_student_id` = None (pas d'ID à lier) mais
`suggested_name` = le nom lu. `run_student_match` persiste l'audit
`{"status":"unknown","candidate_name":<nom lu>,"method":"llm"}` sans lier
d'élève (jamais d'auto-link sur un inconnu). Confiance < 0.6 → reste
`unmatched` (le nom flou n'est pas remonté). Tests `tests/test_batch_eval_matching.py`
+2 checks (cas 8/8b) : nom inconnu → `unknown` + nom persisté non lié ; nom
inconnu faible confiance → `unmatched` sans nom.

### Frontend — modale d'appairage → input auto-complétée (`static/`)
- `static/index.html` : la modale `#match-overlay` abandonne la liste de radios
  `#match-modal-list` au profit d'un **input + datalist**
  (`#match-stu-input` + `#match-stu-list`, le datalist est peuplé par
  `_matchLoad` à partir du roster de la classe). Ajout de `#match-ai-banner`
  (le résultat IA : proposé / inconnu / non identifié) et de
  `#match-add-row` (le bouton « Ajouter cet élève » + note, visible seulement
  dans l'état `unknown`).
- `static/ui-history.js` :
  - `matchBlock(r)` — trois lignes dans la pool : `.match-suggest` (proposé),
    `.match-unknown` (inconnu, montre le nom lu), `.match-unknown.muted`
    (non identifié). Le bouton ✓ Confirmer n'apparaît que dans l'état proposé ;
    les deux autres montrent ↪ Changer (qui ouvre la modale, pré-remplie selon
    l'état).
  - `_matchLoad` pré-remplit l'input : le nom lu (état `unknown`) ou le nom de
    l'élève suggéré (état `suggested`) ; `_matchPaintBanner` peint le bandeau
    + révèle `#match-add-row` pour `unknown` ; `_matchByName` compare le texte
    saisi au roster (insensible casse + accents, comme le matcheur backend) ;
    `_matchSyncSel` active ✓ Confirmer **uniquement** quand la saisie résout à
    un élève connu de la classe (le texte libre reste désactivé → l'état
    `unknown` passe par « Ajouter cet élève »).
  - `matchAddIdentified()` — bouton « Ajouter cet élève à la classe » : crée
    l'élève (`POST /api/students` avec le nom lu + la classe du lot) puis lie le
    travail à ce nouvel élève (`PUT /match`, `matched_by:"teacher"`), dans une
    seule action enseignant.
- `static/style.css` : `.match-unknown` (ambre, cohérent avec la pastille lot),
  `.match-ai-banner`, `.match-add-row`, `#match-stu-input`.
- i18n : 7 nouvelles clés × 4 langues (en/fr/es/de) : `hist.matchUnknown`,
  `hist.matchUnidentified`, `hist.matchChangeNote`, `hist.matchAddIdentified`,
  `hist.matchAddNote`, `hist.matchNotInClass`, `ph.matchStudent` (le
  placeholder de l'input).

### Tests
`tests/test_batch_eval_ui_match.py` (live Playwright, CANONICAL) : fixture
portée à **3** travaux sans élève (un par état IA) + 34 checks, dont : les 3
lignes de pool ; la modale (input+datalist) vide pour l'état non identifié,
Confirm désactivé sur texte libre + hint « Absent(e) de la liste », puis
re-liaison par saisie d'un nom connu ; l'état inconnu (bandeau + input
pré-rempli + bouton ajouter → création élève dans la classe + liaison + audit
teacher/matched). `tests/test_batch_eval_matching.py` (in-process, CI) : +2
checks (cas 8/8b). Les 34 checks UI passent ; `test_batch_eval_endpoints`
(36), `test_batch_eval_ui` (20), `test_batch_eval_ui_mobile` (10),
`test_batch_eval_db` (lot A), `test_p0_state_i18n_js` (i18n 4×4 + node --check),
`test_p1_wizard`, `test_students_*` : verts.

## 2026-12-10 — Reprise après context-overflow : verdissement e2e + fix Annoter word-chips

La session du 2026-12-09 (wizard 4→3) est morte **après** avoir commité le front
(`26f31b0`) mais **avant** de re-lancer `make e2e` (qui avait tourné à 23:12 sur
le code pré-commit → 7 échecs, dont 5 déjà corrigés par `26f31b0`). Cette reprise
a re-qualifié chaque échec et verdis les 3 restants + corrigé un bug réel Annoter.

### Bug Annoter : les chips word-selection suivaient un RANGE logique, pas les mots
`tests/test_word_selection.py` échouait (`0->8` chips pour 3 lignes couvertes).
Cause : quand l'ordre logique des lignes OCR ≠ l'ordre de lecture par box-y
(copies manuscrites dont le LLM a numéroté les lignes autrement que dans le sens
de lecture), la dérivation serveur `start_line..end_line =
[lineOf[first_word] .. lineOf[last_word]]` donne un **intervalle logique
contigu** qui sur-couvre les lignes intermédiaires et **manque** les lignes
réellement touchées (le mot de la dernière ligne ne se trouve pas dans
l'intervalle). Le test était calibré sur une copie 1-page propre où logique ==
lecture ; le picker dynamique retient désormais une copie 2-pages non monotone.

Fix `static/ui-annoter.js` (front uniquement, servie à chaud, pas de restart) :
- `anWordCoveredSet(span)` — l'ensemble EXACT des lignes stockées couvertes par
  un span word, via `ANNOT._wlineOf` (le miroir byte-identique de
  `_page_words()` côté serveur). Renvoie `null` si le span n'est pas word-based
  (copies texte / legacy) → les appelants retombent sur l'ancien range.
- `annCoversLine(ann, lineI)` — helper partagé : word-based → membership dans
  le set ; sinon range contigu.
- Le rendu chips (`annsL`), le highlight `.an-hl` (`annLines`) et le crop photo
  / highlight des boîtes (`.ph-box` + `anCropPhoto`) utilisent désormais
  l'ensemble exact. `anCropPhoto` a basculé de `(lo,hi)` à `(covered:Set)`
  (variable `boxes` locale pour éviter l'ombre du param).
- Le serveur (routes_annotate) est **inchangé** : il garde
  `start_line/end_line` (compat + le quote verbatim), seul le client corrige le
  rendu. Invariant 1 de la ref `annoter-v5-word-selection` (byte-identical
  tokenization) intact.

### Tests e2e rendus auto-suffisants / déterministes
- **3 `*_split_equivalence`** prenaient le monolithe pré-découpage P2.8 dans
  un snapshot `/tmp/old_*.js` **perdu à chaque reboot** → rouge garanti sur
  `make e2e`. Nouveau `tests/_pre_split.py` : `git_blob(commit, path)` tire le
  monolithe du commit pinné pré-découpage (`0e95565^:static/app.js`,
  `88666ff^:static/ui-i18n.js`, `4066dfb^:static/ui-evaluator.js`) — immuable,
  reproductible, zéro /tmp. `_pre_split.py` porte un underscore → non détecté
  comme suite live par le self-check de `run_e2e.py` (reste 53/53). Vérifié
  SANS le /tmp : 10/10, 6/6, 9/9.
- **`test_llm_model_selector_ui`** était flaky : le `<select>` modèle est
  statique (visible à l'entrée de la vue) mais son peuplement attend le POST
  `/probe` du serveur LLM **actif** (la box distante, latence parfois >1 s).
  Le test lisait `state0` juste après « visible » → select vide. Corrigé par
  `wait_for_function` sur `options.length>=1` à l'init + sur la valeur du modèle
  après chaque switch de serveur (deterministic, `arg=` keyword-only).
- **`scripts/ug_capture.py`** : (1) `annotate()` saigne désormais les badges
  dont la box est `None` (élément hors viewport au re-shoot) au lieu de crasher
  sur le `unpack NoneType` (ce qui faisait tomber TOUTES les captures
  postérieures) ; (2) le shot `evaluator-work` ouvre l'étape 3 (avant : seule
  l'étape 1 était ouverte, `#mfield-copy` en `display:none` → badges flottants)
  **et** pré-remplit élève + 1 ligne de texte synthétique pour que le bandeau
  CTA (`.cta-waiting`) se révèle (données synthétiques — RULE OF CONTENT).

### Captures userguide régénérées
`docs/userguide.md` §3 (3 étapes, légende 6 badges top dont « Grille », légende
work 3 badges sans grille) + `scripts/ug_capture.py` bloques évaluateur
métrisés. Seules les 4 images évaluateur (`ug-evaluator-{top,work}[-annot].png`)
ont un contenu légitimement changé ; les autres ont été restaurées au commit
(`git checkout --`) car le re-shoot global n'en modifie le contenu que par le
bruit pixel de re-capture.

PITFALL restant (hors ce lot) : le re-shoot `report-ai`/`report-ai-feedback`/
`report-oral` de `ug_capture.py` perd ses badges quand le scroll cible (800/1300/
700) ne tombe pas sur le bon élément — les `.att-ess`/`.att-table` renvoient
`None` et le guard les saigne. Pré-existe le crash du 2026-12-10 07:11 ; à
durcir en `scrollIntoView({block:'center'})` + `wait` par badge plutôt que
`scroll=<px>`.

## 2026-12-09 — Évaluateur : 4 → 3 étapes (« Sujet et grille »)

Tibo a simplifié le parcours de configuration de l'évaluateur en **3 étapes**
au lieu de 4, en redistribuant les éléments de l'ancienne étape 4 « Grille » :

- **Étape 1 « Sujet et grille »** : la **sélection de la grille** (rubric)
  s'y est déplacée. Logique : c'est là qu'on donne le niveau ciblé aussi, et
  la grille + le type d'exercice du sujet se choisissent ensemble. La grille
  est toujours auto-suggérée depuis le type du sujet
  (`syncRubricSuggestion`), désormais aussi quand le canal bascule écrit↔oral
  (fix : `loadRubrics().then(syncAssignmentForm)` — avant, la suggestion ne
  se re-pointait que si le canal restait le même).
- **Ancienne étape 4 supprimée**. Son champ « Consignes d'évaluation » (texte
  + PDF) était **mort** : quand un sujet est sélectionné, le backend
  (`_resolve_assignment_materials`) résout toujours les consignes depuis la
  ligne du sujet, et un sujet est **obligatoire** (depuis la suppression du
  mode ad-hoc, 2026-11-30). Le champ inline ne pouvait donc jamais être lu.
  Les consignes du sujet (texte + PDF) sont désormais affichées dans la carte
  **« Contexte du sujet »** du rapport (plus de carte séparée « Consignes
  utilisées »).
- **Étape 3 « Travail de l'élève » = dernière** : le bouton « Étape suivante »
  est retiré, seul le bandeau CTA (Analyser / Évaluer d'abord) suit le plan.

### Backend
Aucun changement : les params `eval_notes`/`eval_notes_pdf` restent dans les
signatures API (compat préservée) ; l'UI ne les envoie plus. Le sujet étant
obligatoire, le backend en résout les consignes.

### Front (`static/index.html` + `app.js` + `ui-i18n.js`)
- `WIZ_PANELS` 4→3 ; clamps `wizStep`/`wizOpen` à 3 (le `4` restant en
  localStorage est absorbé par le clamp).
- `wizFilled()` : la grille est fusionnée dans l'indice 0 →
  `sujet ET grille`. L'indice 3 (grille) disparaît.
- Suppression de `currentEvalPdf`, du `renderMField('eval')`, des
  `fd.append('eval_notes…')` (run + run-eval) et de `showEvalNotesCard`.
- Les 3 gardes qui flashaient `#settings-panel` → `#what-panel`.
- i18n : 9 clés mortes retirées ×4 (`wiz.s4`, `wiz.evalNotes`,
  `an.evalNotes`, `an.evalNotesHelp`, `an.evalPdf`, `ph.evalNotes`,
  `rep.evalUsedFor`, `rep.evalPdf`, `an.4`) + `wiz.s1` réécrites ×4
  (« Sujet et grille » / "Subject & grid" / …). Équilibre 4×4 vérifié.

### Tests
Mises à jour : `test_p1_wizard.py` (3 étapes, grille dans l'étape 1,
`#settings-panel`→`#what-panel`), `test_p0_required_fields.py`
(garde → `#what-panel`, 3 étapes), `test_ux_desktop_ergonomics.py`
(badge `.done` étape 1 = sujet+grille), `test_evaluator_accordion_mobile.py`
(prev buttons 2-3, étape 1 = sujet+grille).

## 2026-12-09 — Serveurs LLM nommés pour les workers

Tibo pouvait n'en avoir qu'un : le endpoint LLM était figé par
`BABELGRADE_LLM_BASE`/`MODEL`/`API_KEY` (SGLang local). Nouveau : on définit
des **profils de serveurs LLM** commutables, et les workers (jobs async)
utilisent celui choisi. Les valeurs locales (SGLang qwen3.8-27B local +
Halogen qwen4-35B distant) vivent dans `data/llm_servers.json`, **gitignoré**
(le repo ne shippe que `data/llm_servers.json.example`, template à
placeholders).

### Résolution (`app/llm_servers.py`, nouveau)
Chaîne, résolue **à chaque appel LLM** (donc commutable à la volée, sans
restart) :
1. `BABELGRADE_LLM_*` env — **authoritative** ; les suites hermétiques qui
   pinent le mock ne sont pas affectées par le fichier local ;
2. le défaut en-app (`db.settings` key `llm_server`, set via la vue Jobs) ;
3. le `default` du fichier ;
4. le 1ᵉʳ profil ;
5. les défauts built-in `llm_client`.

Fichier relancé à chaque résolution (cache clé mtime, l'edite par le teacher
entre deux jobs est repris sans restart). Fichier absent/corrompu → dégrade
proprement aux built-in. Les `api_key` ne rentrent jamais dans les réponses
API/UI (uniquement le booléen `has_api_key`).

### Branchement (`app/llm_client.py`)
`chat` / `stream_chat` / `health` résolvent le serveur actif à l'appel
(`_active_server()`). Env d'abord, sinon `llm_servers.resolve()` (import
lazy, pas de cycle). Les logs app.log `model=`/`base=` et le corps `model`
suivent le serveur actif.

**Bug évité (le live test l'a révélé) :** `base.rstrip("/v1")` — `rstrip`
traite un *ensemble de caractères*, donc une base URL dont le port se
termine par un des caractères de l'ensemble (ex. un port 873**1**) perdait ce
caractère final avant `/v1` (port tronqué, « Connection refused »). Le SGLang
(`…:8078/v1`) passait par chance. Remplacé par `removesuffix("/v1")`
(2 call sites).

### API (`app/routes_jobs.py`)
- `GET /api/jobs/llm-servers` — liste des profils + lequel est actif +
  `env_overridden`. Déclaré **avant** `/api/jobs/{job_id}` (sinon le
  convertisseur int avale la route).
- `POST /api/jobs/llm-servers` `{"default":"<id>"|null}` — set/clear le
  défaut en-app (persisté). 422 si id inconnu / non-string / pas de profils.
- `POST /api/jobs/llm-servers/{id}/probe` — sonde `/v1/models` d'un profil
  (reachability check sans enqueuer un vrai job).
- `/api/health` rapporte désormais le `profile` actif + `profile_source`.

### UI (vue Jobs, `static/index.html` + `app.js` + i18n 4-lang)
Un `<select id="jobs-llm-server">` à côté de « Tâches simultanées ». Peuplé
par `loadJobsLLM()` (appelé depuis `loadJobs`) ; le change poste sur
`/api/jobs/llm-servers`. Désactivé + titre informatif si un override env est
actif. Clés `jobs.llm`, `jobs.llm.builtin`, `jobs.llm.env` ×4 (EN/FR/ES/DE).

### Git (` .gitignore`)
`data/` → `data/*` (on ignore le **contenu**, pas le dossier, sinon
git n'autorise aucune ré-inclusion) + `!data/.gitkeep` +
`!data/llm_servers.json.example`. Vérifié `git check-ignore` : le vrai
`.json` est ignoré, le template + `.gitkeep` sont trackés.

### Test `tests/test_llm_server_profiles.py` (nouveau, hermetic, 18 checks)
Pointe `llm_servers.PROFILE_FILE` vers un fichier throwaway (NE JAMAIS
toucher le `data/llm_servers.json` local) + DB temp + mock LLM in-process.
Couvre : GET (liste, `is_active`, pas de fuite `api_key`), POST switch/restore/
null, 422 inconnu+non-string, probes ok/ko, `/api/health` suit le profil actif,
fichier corrompu → built-in, env gagne. ALL PASS ×3 (le 1ᵉʳ run d'origine
était un flaky du thread du mock, pas de la feature).

### Sélecteur de modèle (vue Jobs) — même lot, livré le 2026-12-09
Un 2ᵉ `<select id="jobs-llm-model">` à côté du sélecteur de serveur, peuplé
par la probe `/v1/models` du serveur **actif**. Le choix est un override de
modèle **global** persisté en `db.settings` (key `llm_model`) — s'applique au
profil actif quel qu'il soit (il survit au changement de serveur). Chaîne de
résolution du modèle : env `BABELGRADE_LLM_MODEL` > override en-app >
modèle du profil. Backend : `llm_servers.model_override()` / `set_model()`,
`POST /api/jobs/llm-servers/model` (clear par `null`) + `POST
/api/jobs/llm-servers/probe` (sonde le serveur actif — le fallback builtin
n'a pas d'id, la variante `{profile_id}` ne le couvrait pas). UI :
`loadJobsLLM()` remplit le 2ᵉ sélecteur et le listener `change` poste
`/api/jobs/llm-servers/model` puis recharg. Clés i18n `jobs.model`,
`jobs.model.builtin`, `jobs.model.env`, `jobs.model.profile` ×4. Tests :
`tests/test_llm_server_profiles.py` +10 checks (28/28, override set/clear/
persist/gain-env/422) + `tests/test_llm_model_selector_ui.py` (nouveau live,
12 checks, UI pure sans job LLM, dans CANONICAL).

### Maintenance collatérale
`tests/test_p2_mock_llm_e2e.py` : l'assertion préexistante `max_workers == 3`
était obsolète (le défaut est 2 depuis le commit `3282cbe`, 2026-12-07,
« workers 2 »). Corrigée 3→2 — sans rapport avec cette feature.


## 2026-12-08 — Crop de la lightbox au tactile (iPhone)

Retour terrain de tibo (08/12, app testée sur un iPhone) : le cadre de crop (✂)
dans la lightbox photo ne bougeait **jamais** au doigt — ni déplacement, ni
redimensionnement. Le desktop (souris) était toujours bon.

Diagnostic : le wiring crop était 100 % souris — `mousedown` sur le cadre/les
9 poignées + `document mousemove/mouseup`. Sur un iPhone aucun `mousedown` ne
se déclenche, et les poignées faisaient 14×14px (sous les ~44px requis pour un
doigt). Le crop de la lightbox date du 2026-11-30, donc le bug est bien
antérieur à la branche `batch-eval` — c'est un fix mobile indépendant.

### Fix `static/app.js`
- `pointerdown` / `pointermove` / `pointerup` + `pointercancel` (Pointer Events
  unifient souris + doigt) sur le cadre (`#lb-crop-frame`) et les 9 poignées
  (`.lb-ch`).
- `setPointerCapture(e.pointerId)` au départ du geste → les moves hors du
  cadre restent capturés par l'élément qui a déclenché (fin de drag/resize).
- `lbCropDragEnd` / `lbCropResizeEnd` libèrent la capture (`releasePointerCapture`)
  et nettoient `LBdrag`/`LBresize` sur `pointerup` **et** `pointercancel`.

### Fix `static/style.css`
- `touch-action:none` sur `#lb-crop-frame` et `.lb-ch` → le scroll de la page
  ne « vole » plus le geste pendant un drag/resize.
- `@media (pointer:coarse)` : chaque poignée 14px reçoit une hit-zone
  transparente 44×44px en `::after` (visuel inchangé, doigt peut la saisir).

### Test mobile `tests/test_photo_lightbox_crop_mobile.py` (nouveau, 29 checks)
Contexte 390×844, `is_mobile=True`, `has_touch=True`, fixture PIL 800×1000 à
encre connue. Vérifie : le contexte coarse + `touch-action:none` + la hit-zone
44px ; le hit-test symétrique de la poignée `e` (±15px dans la zone, +30px
hors zone) ; **un drag au doigt** (CDP `touchStart/Move/End` sur le centre du
cadre) qui déplace la sélection de Δ=40px/`iw` (robuste à toute largeur
rendue) et clampe à `x0=0` ; **un resize au doigt** sur la poignée `e` (élargit
`x1` ~+0.07, `x0` fixe) et sur la poignée `s` (étire `y1` ~+0.04, `x` fixe) ;
absence de handlers résiduels après chaque geste ; cohérence
`#lb-crop-frame` rect ↔ `LBC` post-gestes. **Aucun endpoint LLM / analyse** —
purement UI, sûr à lancer à tout moment. Ajouté à `CANONICAL` dans
`scripts/run_e2e.py`.

### Vérification
- Desktop `tests/test_photo_lightbox_crop.py` : **24/24**.
- Mobile `tests/test_photo_lightbox_crop_mobile.py` : **29/29**.

## 2026-12-07 — Logs LLM riches + timeout 900 s + workers 2 + retry LLM (A + c1 + c2 + c3)

Retour terrain de tibo (06/12, app testée sur le lot « Évaluer par lot ») :
(1) ajout de 2 évaluations au lot → les 2 tâches en `error` « timed out » ;
(2) photos stockées dans le mauvais sens ; (3) question : le niveau de logs
est-il suffisant pour debug ces situations, et peut-on comprendre depuis
l'interface des jobs ?

Diagnostic (non modifié) : le modèle qwen38-27b était lent ce soir-là
(appel vision trivial = 43 s) ; 3 jobs simultanés (`max_workers=3`) + 600 s
de timeout `urllib` → les 2 analyze (jobs 393/394) et l'OCR 395 ont tous
cassé à 600 s. Les photos sont stockées tordues (McCartney 180°, 3 pages
du lot à 90°) mais `media._normalize_orientation` fonctionne (vérifié live
: re-upload du même fichier → stocké pivoté). Les 4 fichiers sur disque
sont « stales » (écrits par un serveur qui ne les a pas pivotés).

### A — Logs LLM riches (observable)
- `app/logging_setup.py` (nouveau) : `RotatingFileHandler` sur
  `data/app.log` (5 Mo × 5), pattern UTC `%Y-%m-%dT%H:%M:%SZ %levelname
  %name | msg`, idempotent, appelé dès `create_app()` dans `main.py`.
  Le log access de uvicorn reste sur stdout — `app.log` porte la vie des
  jobs et des appels LLM, réconstructible par grep.
- `app/llm_client.py` : logger `elt.llm` ; chaque attempt `chat()` logue
  durée + nb d'attempt ; chaque `stream_chat()` logue à la fin (chunks,
  chars, finish_reason) ET sur erreur (durée + chunks/chars reçus avant
  la panne + modèle + base_url + timeout). `context` = « job N <kind> »
  (param optionnel) ou le contextvar `jobs._current_ctx`.
- `app/jobs.py` : contextvar `_current_ctx` posé dans `run_job` (propagé
  par `asyncio.to_thread` au worker) — `elt.jobs` logue chaque failure et
  chaque retry.
- **Rich error message** : `llm_client.stream_chat` re-raise maintenant
  `RuntimeError("LLM stream timed out after Ns …")` au lieu du urllib
  brut `timed out` → `jobs.error` porte le message riche → l'UI Jobs le
  montre aussi.

### c1 — Timeout LLM 600 s → 900 s
`app/llm_client.py::_TIMEOUT = 900` (env `BABELGRADE_LLM_TIMEOUT`
override). Les 2 analyze du lot 06/12 sont tombées à 600.2 s ;
`max_tokens=10000` + `thinking_budget=4000` sous charge peut légitimement
prendre plus. `roster_import` garde son timeout dédié 1200 s.

### c2 — Workers par défaut 3 → 2
`app/jobs.py::DEFAULT_MAX_WORKERS = 2` + one-shot `INSERT OR REPLACE INTO
settings (max_workers) VALUES ('2')` sur la base live. 3 jobs LLM lourds
simultanés sur un GPU unique SGLang partagent le prefill ; 2 gardent un
wall-clock quasi-identique (SGLang batched ~1.6×) en donnant chaque job
plus de budget. Override : `BABELGRADE_MAX_WORKERS` (1–4) ou panneau
Jobs dans l'UI.

### c3 — Retry LLM transitoire (anti-timeout)
- Migration `jobs.retry_count INTEGER NOT NULL DEFAULT 0` (additive
  `ALTER TABLE` dans `init_db` + déclaré dans `schema_spec.TABLES` —
  le panneau admin « Base » + `verify()` restent verts).
- `run_job` : sur `RuntimeError` transitoire LLM (détection par
  `_is_transient_llm_error` : « timed out », « 5xx », « connection
  reset », …) et non-cancellé → 2 retries avec backoff 30 s / 60 s,
  `retry_count` bumpé, phase SSE `retry #N in Xs` poushé au client.
  Staging idempotent (re-whisper + re-LLM) ; pas de re-création de
  rows. Erreur déterministe (ValueError, parse failure, 4xx) n'est
  PAS retryée (rejouerait le même échec).
- UI Jobs (`static/app.js::renderJobs`) : colonne Error élargie
  (max-width 280 px, 140 chars) + badge `⟳N` quand `retry_count>0` ;
  `title` = message complet + « (retry N/2) ». `GET /api/jobs/{id}`
  expose `retry_count`.
- `tests/test_llm_retry.py` (in-process CI, 3 scénarios) :
  retry-then-succeed (3 appels, retry_count=2), persistent failure
  (3 attempts max, status=error, message riche conservé), deterministic
  non retried (1 appel, retry_count=0). Mock via
  `mock.patch.dict(jobs._RUNNERS, {"analyze": fake})`.

### Non-fait (scopé, à discuter)
- Réparation des 4 photos tordues (McCartney 180°, sub 910 p1/p2, sub 911)
  : tibo préfère refaire son test E2E lui-même — pas de re-pivot, pas de
  re-OCR.
- `docs/app.log` : pas d'ajout au userguide (technique, pas utilisateur).

## 2026-12-06 — Fix mobile du CTA « Ajouter au lot » + renommage du CTA lot (branche `batch-eval`)

Retour terrain de tibo (app testée sur le téléphone, serveur local) : le bouton
du mode lot portait le nom « Valider le travail » alors qu'il *ajoute* un
travail au lot, et après la 1ʳᵉ rangée l'interface mobile ne permettait plus
de cliquer sur le CTA. Deux bugs empilés, tous deux mobiles uniquement :

- **Toast voleur de taps** (`static/style.css`) : sur mobile (`≤760px`), le
  toast est une bande pleine largeur
  (`left:14px;right:14px;bottom:calc(84px + safe-area)`, `z-index:50`) qui se
  plaque exactement sur le bandeau CTA sticky
  (`.card.an-actions`, `bottom:56px`, `z-index:40`). Le toast masqué
  (`opacity:0`) conservait `pointer-events:auto` → il avalait les taps sur le
  CTA **à la fois pendant son affichage (3,5 s) et après le fondu**
  (le box reste dans l'arbre de hit-test). Le lot D n'avait jamais vu ça :
  la suite `test_batch_eval_ui` tourne en 1280px desktop où le toast est une
  petite boîte en bas à droite, sans recouvrement. Fix =
  `.toast{pointer-events:none}` (le toast n'est jamais interactif — message
  texte uniquement, aucun bouton/liens).
- **Bandeau CTA masqué en pleine session de lot** (`static/app.js`,
  `wizSync()`) : après chaque rangée, `batchRemise()` vide les médias →
  l'étape 3 « Travail de l'élève » passe non remplie → la règle
  `.cta-waiting` masquait le bandeau sticky, seule copie atteignable du
  bouton sur mobile. Nouveau : **en session de lot, le bandeau ne se masque
  jamais** (`cta-waiting` uniquement hors lot) ; la garde « travail vide »
  (`an.missingWorkWritten` / `an.missingAudio`) reste authoritative au clic.
- **Renommage du CTA lot D** : « Valider le travail » → « **Ajouter au lot** »
  (`an.batchRun` dans les 4 langues : fr « Ajouter au lot », en « Add to the
  batch », es « Añadir al lote », de « Zum Stapel hinzufügen ») — le verbe
  décrit l'action réelle (ranger dans le pool sans élève, appairage après),
  pas une validation. Synchronisé : `tests/test_batch_eval_ui.py`
  (assertions `runLabel`), `docs/userguide.md` §12 (légende de la capture
  `ug-batch-band`), `scripts/ug_capture.py` (labels d'annotation) — les
  captures userguide devront être régénérées au prochain `make e2e` /
  release (les PNG actuels portent encore l'ancien libellé).
- **Nouvelle suite `tests/test_batch_eval_ui_mobile.py`** (10 checks, contexte
  390×844 tactile) : CTA tactile avant tout toast (hit-test au centre du
  bouton = `#run`) · libellé « Ajouter au lot » · toast affiché ne capture
  plus de pointer events · **2ᵉ rangée réussie pendant que le toast est
  encore up** (le symptôme exact de tibo) · toast fondu ne recouvre plus le
  CTA · **bandeau toujours visible après la remise** · teardown complet
  (analyses/jobs/submissions de la classe `26/27-LOT-MOB`). Ajoutée au
  `CANONICAL` de `scripts/run_e2e.py` (self-check de l'engine).
- **Vérifié** : `test_batch_eval_ui_mobile.py` 10/10 ·
  `test_batch_eval_ui.py` 20/20 (nouveau libellé) ·
  `test_p0_state_i18n_js.py` (i18n 4×4 + `node --check` ×10).
- **Reste avant merge** : re-run des suites wizard (`cta-waiting` est leur
  terrain : `test_p1_wizard`, `test_evaluator_accordion_mobile`,
  `test_evaluator_accordion_no_autoclose`, `test_evaluator_report_open`,
  `test_p0_required_fields`, `test_wiz_student_green`) + `make e2e` canonique
  complet pour le feu vert.

## 2026-12-06 — Lot F : fin du cycle batch-eval (tests durcis, userguide §12, captures)

- `tests/test_p8_home.py` — **Durcissement du flaky « Par lot »** : le clic sur le
  leaf idx 1 du fan-out radial était précédé d'un `wait_for_timeout(400)` fixe,
  insuffisant sous charge (le leaf n'était pas toujours dans le viewport au
  moment du clic → 49/50 au run canonique de 18 h). Remplacé par l'attente du
  settle du leaf idx 1 dans le fan-out, et `#batch-setup-cancel` rendu
  conditionnel (clic seulement si la modale setup est bien ouverte). 63/63 au
  run isolé (2/2).
- `tests/test_word_selection.py` — **Pick dynamique de l'analyse écrite** (même
  famille de drift que `f53f8a9` / `4bfc870`) : l'id `592` codé en dur était
  tombé en rang 214 de `sub.id desc`, hors de la fenêtre UI de 200 lignes →
  `open_annoter` en timeout 20 s. Comme pour le picker oral, le test cherche
  désormais une analyse **écrite** valide parmi les 500 plus récentes
  (`/api/analyses?limit=500`), atteste rubrics + 3 lignes ou 40 mots minimum
  dans la page du transcript, et ouvre `/#history/{analysis_id}`.
- `docs/userguide.md` — **Nouvelle section §12 « Évaluer par lot »** (3 sous-
  parties : démarrer / ranger / appairer) + légendes §2 mises à jour (sous-
  couronne Évaluer : *Un travail / Par lot / Historique* depuis le lot D).
  Renumérotation §13 « Astuces », §14 « Tâches en cours », §15 « Mises à jour »
  + refs croisées.
- `scripts/ug_capture.py` + 6 nouvelles images `docs/assets/ug-batch-*.png` —
  captures **synthétiques** de la modale « Démarrer un lot », de la bande
  ambrée de session et du pool attente (classe `26/27-LOTF` + 2 élèves de test,
  teardown complet). Labels de la sous-couronne Évaluer alignés sur le lot D ;
  pré-sélect d'un vrai sujet dans la modale pour une capture non vide.
- **Résultat canonique** : `make e2e` **50/50 suites** (749 s) — ALL GREEN.
  Le cycle batch-eval (lots A→F) est bouclé, prêt pour merge vers `main`.

## 2026-12-06 — Durcissement des tests live contre le drift de la base (branche `batch-eval`, `4bfc870`)

Deux fragilités **préexistantes** (ni l'une ni l'autre n'est régressée par le
batch-eval) révélées par la croissance continue de la base live entre les runs
`make e2e` :

- **`tests/test_p0_deep_link.py` — cible deep-link codée en dur (drift de
  fenêtre 200)** : le test visait l'analyse `553` en dur. L'UI ne rend que les
  **200** dernières submissions (par `sub.id` desc) ; l'analyse 553 dérivant hors
  de cette fenêtre au fil des runs, sa ligne disparaissait du DOM, le détail ne
  s'ouvrait plus et la suite tombait 5/5. Fix : la cible est maintenant choisie
  dynamiquement sur `/api/analyses?limit=200`, filtrée sur les grilles
  LVA/LVB avec `status=done` (le détail rend bien une `.att-card`) ; le scénario
  id-inconnu (`99999`) est inchangé.
- **`tests/test_db_admin_panel.py` — race condition sous charge** : en cours de
  `make e2e`, le fetch async `dbLoadStatus()` peut être encore en vol au moment
  où les assertions lisent le panneau « Base » → cellules schéma/migrations/
  snapshots affichent le placeholder `…` → échecs factices 3/50. Fix : un
  `wait_for_function` sur `#db-schema-ver` (attend un vrai numéro, pas le `…`)
  avant les assertions.

**Vérifié :** `tests/test_db_admin_panel.py` 2/2 en run répété,
`tests/test_p0_deep_link.py` 19/19 ; les deux fichiers ne sont pas touchés par
le diff du lot E (fixes de fragilité, non de régression batch-eval).

## 2026-12-06 — Fixes post-e2e canonique (branche `batch-eval`, `f53f8a9`)

Deux régressions révélées par le premier `make e2e` complet du lot E (48/50),
toutes deux **préexistantes au lot E** (celui-ci n'a pas touché le radial, le
spec de schéma ni le test word-selection) :

- **`schema_spec.py` — colonnes du lot A manquantes (réel)** : la migration v2
  (`5830730`, lot A) a ajouté `submissions.classroom` + `submissions.student_match_json`
  mais ne les a jamais déclarées dans `TABLES["submissions"]` de `app/db/schema_spec.py`.
  `verify()` les signalait donc comme « unspec'd columns » (warning), et le panneau
  admin « Base » affichait le warning au lieu du « Base saine » (la UI n'affiche le
  message ok que si `ok && !blocking && !warnings`). Résultat : `test_db_admin_panel`
  échouait en live. Fix : ajout des 2 colonnes (TEXT nullable) au spec.
- **`tests/test_word_selection.py` — drift de fenêtre 200 (préexistant)** : le picker
  oral lisait `/api/analyses?limit=500` et prenait le premier oral avec transcript.
  L'UI ne rend que les **200** dernières submissions (par `sub.id` desc) ; un oral
  classé au-delà de la position 200 n'a pas sa ligne dans le DOM, donc le deep-link
  `#history/{aid}` ne peut pas ouvrir le détail et `[data-annot-open]` n'apparaît
  jamais. La DB grossissant à chaque run, le match dérive hors de la fenêtre avec le
  temps (le 06/12, l'oral 552 était à la position 212). Fix : classer les submissions
  par `id` desc et exclure tout oral de rang ≥ 200 ; si aucun oral in-window n'existe,
  la partie orale est skip proprement (la partie écrite couvre toujours la feature).
- **`test_p8_home.py` « Par lot » (flaky sous charge, non régression)** : passe 3/3 en
  run isolé et le diff `f64cfea→4154b9c` confirme que le lot E n'a pas touché
  `ui-radial.js` ni le test. Échec ponctuel du clic sur le label du radial sous la
  charge des 50 suites consécutives ; à surveiller, pas bloquant.

## 2026-12-06 — Mode « Évaluer par lot » lot E : pool en attente + confirmer/changer (branche `batch-eval`)

Suite des lots A–D (`5830730`/`bc700fd`/`f6c6e39`/`f64cfea`) du plan
`docs/plan-batch-eval.md`. Ce lot livre l'interface du **pool en attente
d'appairage** côté enseignant : les productions rangées par lot mais pas encore
liées à un élève restent visibles dans l'historique, avec la proposition de
l'IA (le cas échéant) et les actions **✓ Confirmer** / **↪ Changer**.

**Livrés :**
- **Pastille « En attente d'appairage »** (`ui-history.js` : `matchBlock(r)` —
  rendue dans la cellule Niveau desktop ET en haut de carte mobile) : badge
  ambrée `👤?` sur chaque travail **sans élève** (`r.unmatched`), ligne de
  proposition `🤖 L'IA propose {n} ({c}) — {ev}` quand l'audit est `suggested`,
  et le duo de boutons `✓ Confirmer` (audit suggéré) / `↪ Changer` (sinon).
  Les actions sont row-level avec `stopPropagation` — un clic n'ouvre jamais le
  détail.
- **Filtre « Sans élève »** (`#hist-unmatched` checkbox + `?unmatched=1` backend
  déjà livré au lot C) : AND-combiné avec les filtres existants, chip
  active-filter dédiée (tag nu, sans préfixe), compte 🔍 + Reset.
- **Modale « Choisir l'élève »** (`#match-overlay`) : liste de la classe
  (radio, proposition IA pré-surlignée 🤖), **recharge du roster à l'ouverture**
  (`await loadStudents()`) — le cache boot-time peut précéder des élèves
  créés ensuite (import de classe), et le filtre par classe doit tourner sur le
  roster **actuel**. Confirm appelle `PUT /api/submissions/{id}/match`
  (`matched_by:"teacher"`) puis rechargement de la liste.
- **i18n** : 13 nouvelles clés ×4 (`hist.matchAwait`/`matchSuggest`/
  `matchConfirm`/`matchChange`/`matchNone`/`matchNoneHelp`/`matchModalTitle`/
  `matchModalHelp`/`matchStudents`/`matchEmpty`/`matchBindOk`/`matchBindErr`
  + `matchChange`) ; `hist.matchNoClass` retirée (jamais référencée) ;
  `hist.matchBindErr` branchée sur le catch de `matchApply` (toast dédié).
  4×4 équilibré, 0 clé morte.

**Test :** `tests/test_batch_eval_ui_match.py` — suite live Playwright 20
checks (badges ligne+carte, filtre + chip + Reset, ✓ Confirm → bind enseignant
+ audit `matched`, ↪ Change → modale roster classe + re-bind, teardown). Ajoutée
à `CANONICAL` de `scripts/run_e2e.py` (lock-step P3.12).

## 2026-12-06 — Mode « Évaluer par lot » lot D : UI lot (branche `batch-eval`)

Suite des lots A (DB, `5830730`), B (matching, `bc700fd`) et C (endpoints,
`f6c6e39`) du plan `docs/plan-batch-eval.md`. Ce lot livre l'interface de la
session de lot côté enseignant : le workflow « on range les productions à l'avance,
BabelGrade fait le pipeline en arrière-plan ».

**Livrés :**
- **Radial `Évaluer ▸ Par lot`** (`ui-radial.js`) : la sous-couronne Évaluer est
  désormais `[Un travail, Par lot, Historique]` — `Un travail` remplace l'ancienne
  entrée `Sur sujet` (même comportement : l'évaluateur classique, le sujet le plus
  récent pré-sélectionné ; un nouveau sujet se crée depuis l'intérieur de la page
  via la modale « Nouveau sujet »), et `Par lot` ouvre la session de lot. Les clés
  i18n `home.evOnSubject`/`home.evDirect` sont remplacées par
  `home.evOne`/`home.evBatch` (×4).
- **Session de lot** (`app.js` : `BATCH` + `goEvaluateBatch`/`openBatchSetup`/
  `batchRender`/`batchClear`/`batchRun`/`batchRemise` + modale `#batch-setup-overlay`
  dans `index.html`) : on choisit **une fois** le sujet + la classe, qui restent
  **verrouillés** pour toute la session (bande ambrée `#batch-band` épinglée sur le
  plan sticky de l'accordéon + sélecteur de sujet désactivé). Chaque production est
  rangée **sans élève** (le CTA devient « Valider le travail », `POST /api/analyze/batch`,
  `#run-eval` masqué) puis le média est **remisé** (texte/photo/audio effacés) pour
  passer au suivant ; le sujet + la classe restent. La session survit au rechargement
  (`sessionStorage` `babelgrade-batch` + re-hydratation dans `loadAssignments`).
- **`wizFilled()[1]` vert sans élève en mode lot** (`app.js`) : l'étape « Élève &
  niveau » est considérée remplie sans élève quand une session de lot est active
  (cohérent avec le fix 2026-12-05 — le niveau hérité ne compte toujours *pas* hors
  mode lot ; ici l'absence d'élève est *attendue*). L'avancement de l'étape 2 avance
  sans élève en mode lot.
- **i18n `an.batch*` ×4** (bande, modale de setup, note étape 2, toasts, CTA,
  erreurs sujet/classe) ; équilibrage 4×4 vérifié (589 clés, 0 mismatch).

**Vérifié :** `tests/test_batch_eval_ui.py` (NOUVEAU, Playwright live, 20 checks :
radial, modale, bande + verrou, CTA, vert-sans-élève, `POST /api/analyze/batch`
sans `student_id` + `classroom`+`assignment_id`, remisi, toast, ligne DB
`student NULL`+classe+sujet, persistance au reload, « Terminer le lot », teardown
cancel+delete) ; `test_p8_home` 63/63 + `test_radial_linear_cursor` 27/27 +
`test_wiz_reentry_roundtrip` 10/10 + `test_wiz_student_green` 7/7 re-passés ;
lots A/B/C (in-process) re-passés ; i18n 4×4 0 mismatch ; `ruff check` vert ;
`node --check` OK ; `make e2e` self-check à jour (le lot D ajouté à `CANONICAL`).

**Reste du plan :** lot E (UI attente — pastilles + filtre + confirmer/changer),
lot F (qualité : userguide « Évaluer par lot », tag si tibo OK).

## 2026-12-06 — Mode « Évaluer par lot » lot C : endpoints batch + match (branche `batch-eval`)

Suite des lots A (DB, `5830730`) et B (matching, `bc700fd`) du plan
`docs/plan-batch-eval.md`. Ce lot expose les deux endpoints HTTP du workflow
batch : la soumission **sans élève, rangée dans une classe** et la
confirmation / correction de l'appairage par l'enseignant.

**Livrés :**
- `POST /api/analyze/batch` (`routes_analyze.py`) — même pipeline que
  `/api/analyze` mais `student_id` toujours nul : le travail est rangé avec
  `classroom` (clé de classement « bien ranger ») + le sujet verrouillé ;
  422 si classe ou sujet manquant/inconnu. L'analyse en file déclenche,
  en fin de job, le job `match` chaîné (lot B) — OCR / transcription +
  analyse IA + tentative d'appairage, l'enseignant n'a qu'à revenir
  confirmer.
- `PUT /api/submissions/{id}/match` (`routes_analyses.py`) — lier /
  re-lier / délier un élève à une soumission ; l'audit écrit `matched_by
  = "teacher"` (confidence 1.0) et conserve l'avis IA précédent
  (`previous_ai_method` / `previous_ai_confidence`). `student_id: null`
  renvoie la soumission dans le pool « en attente d'appairage ».
  Owner-scopé : une soumission étrangère → 404, élève inconnu → 422.
- `GET /api/analyses?unmatched=1` (déjà présent, lot A) — le pool des
  soumissions sans élève, utilisé par la vue attente (lot E).
- **Test in-process `tests/test_batch_eval_endpoints.py` (36 checks)** —
  LLM mocké + Whisper réel-ou-stubbé (même garde que `test_media_ownership`) :
  validations 422, écrit + oral (chained match job → audit `suggested` par
  l'IA, **jamais auto-lié**), bind/re-bind/unbind, 422/404, scoping
  multi-user (l'utilisateur #2 ne voit ni ne soumet pas dans la classe de
  #1). Ajouté à la boucle CI in-process (`.github/workflows/ci.yml`),
  avec les suites des lots A et B (`test_batch_eval_db`,
  `test_batch_eval_matching`) qui n'y figuraient pas encore.
- `tests/mock_llm_server.py` — réponse déterministe de l'appariement
  (marker prompt « CLASS ROSTER: ») : propose le premier élève du roster à
  0.9 → l'audit reste `suggested` (jamais auto-link, par design).

**Vérifié :** `tests/test_batch_eval_endpoints.py` 36/36 ; lots A/B
re-passés ; `ruff check` vert ; byte-compile OK.

**Reste du plan :** lot D (UI lot — radial « Par lot » + session de lot +
`wizFilled`) — **livré le 2026-12-06, voir l'entrée ci-dessus** ; lot E (UI
attente — pastilles + confirmer/changer), lot F (qualité : i18n 4×4, `make e2e`,
userguide, tag).

## 2026-12-06 — Mode « Évaluer par lot » lot B : matching élève (heuristique + LLM) + job `match` (branche `batch-eval`)

Suite du lot A (DB, `5830730`) du plan `docs/plan-batch-eval.md`. Ce lot livre le
**moteur d'appairage** d'une production sans élève à un élève de la classe :
d'abord l'heuristique conservatrice, le LLM seulement en cas d'ambiguïté, et
**jamais** de faux-appariement automatique.

**Livrés :**
- **`app/matching.py`** — heuristique conservatrice : le nom complet
  (prénom+nom) de l'élève doit apparaître verbatim dans le texte OCR, au début
  de la transcription ou dans le nom du fichier audio, insensible aux accents.
  Le LLM est sollicité **uniquement** si l'heuristique trouve 0 ou ≥ 2 candidats
  (petit appel dédié, JSON strict, `ui_language`). Garde-fous : l'auto-lien
  n'a lieu QUE sur une heuristique exacte et unique ; toute suggestion LLM
  reste `status="suggested"` (à confirmer par l'enseignant) ; un échec LLM
  laisse un audit `method="error"` sans casser le job d'analyse.
  `run_student_match` est idempotent (soumission déjà liée → no-op) et ne
  réécrase jamais un appariement confirmé par l'enseignant
  (`matched_by:"teacher"`).
- **Job `match`** (`_run_match` dans `app/jobs.py`) + **enchaînement idempotent**
  en fin de runner `analyze` : un work sans élève et avec une classe fournie
  déclenche le matching en arrière-plan. Gates : pas d'élève déjà lié, classe
  présente, pas d'audit existant, pas de job `match` déjà en cours.
- **Staging** : `submissions.classroom` + `original_audio_name` sont portés dans
  le payload et persistés sur la soumission (le nom du fichier d'origine sert de
  source au matching).
- **Test in-process `tests/test_batch_eval_matching.py` (15 checks)** — LLM mocké
  (réponse sur marker prompt « CLASS ROSTER: ») : heuristique exacte unique →
  auto-lien ; ambigu → LLM → `suggested` ; zéro → LLM ; échec LLM → audit error
  sans casser l'analyse ; idempotence ; `matched_by:"teacher"` intouché.

**Vérifié :** `tests/test_batch_eval_matching.py` 15/15 ;
`tests/test_db_migrations.py` re-passé (assertions du registre passées en
version-agnostiques sur `SCHEMA_VERSION`) ; lot A re-passé ; `ruff check` vert ;
byte-compile OK.

**Reste du plan :** lot C (endpoints `POST /api/analyze/batch` +
`PUT /api/submissions/{id}/match` + `?unmatched=1`) — **livré le 2026-12-06, voir
ci-dessous** ; lots D/E (UI), lot F (qualité).

## 2026-12-06 — Mode « Évaluer par lot » lot A : `submissions.classroom` + `student_match_json` (migration v2) (branche `batch-eval`)

Premier lot du plan `docs/plan-batch-eval.md` (mode « Évaluer par lot ») : le
**socle de données**. Une production peut désormais être rangée **sans élève**
dans une classe, avec une proposition d'appairage persistée (audit
`student_match_json`).

**Livrés :**
- **Migration v2 additive + idempotente** (`SCHEMA_VERSION` = 2) :
  `submissions.classroom` (clé de classement, nullable) et
  `submissions.student_match_json` (l'audit de l'appariement : candidat,
  méthode, confiance, statut, horodatage). DDL fresh-DB aligné.
- **CRUD** (`app/db/submissions.py`) : `create`/`update`/`get`/`list` acceptent
  `classroom` + `student_match` ; `list_submissions` expose `student_match`
  parsé + le flag `unmatched`, et la classe effective
  (`COALESCE(sub.classroom, classe de l'élève)`), avec filtres `unmatched` et
  préfixe de classe.
- **`apply_student_match`** : confirme / change l'appariement
  (`student_id` + audit `matched_by`), délie avec `None` (retour au pool).
- **`GET /api/analyses?unmatched=1`** : le pool des soumissions sans élève
  (base de la vue attente livrée au lot E).
- **Test in-process `tests/test_batch_eval_db.py` (21 checks)** sur la fixture
  v0.2.0 : migration idempotente, CRUD, classe effective, filtres, bind/unbind.

**Vérifié :** `tests/test_batch_eval_db.py` 21/21 ; `ruff check` vert ;
byte-compile OK.

**Post-scriptum (réel, fixé le 2026-12-06 en `f53f8a9`) :** le lot A a oublié
de déclarer les deux nouvelles colonnes dans `TABLES["submissions"]` de
`app/db/schema_spec.py` — `verify()` les signalait comme « unspec'd columns »
(warning), ce qui cassait le panneau admin « Base » et `test_db_admin_panel`.
Voir l'entrée « Fixes post-e2e » ci-dessus.

**Reste du plan :** lot B (matching), lot C (endpoints), lots D/E (UI),
lot F (qualité).

## 2026-12-05 — Migrations versionnées, lot 3 : docs + durcissement release (branche `migrations`)

Dernier lot du plan `docs/plan-migrations.md` : le lot 3 livre la
documentation et les garde-fous autour des lots 1–2, de sorte que le
dispositif soit exploitable par un humain (docs) et qu'une release qui
change le schéma passe par une checklist explicite (durcissement).

**Livrés :**
- `docs/migrations.md` (NOUVEAU) — guide développeur « ajouter une
  migration M00n » : map des modules (`migrations.py` / `schema_spec.py` /
  `verify.py` / `snapshots.py` / `db_status.py` / `routes_db.py` /
  `make_fixture_db.py`), le flux au boot, les règles (spec dans le même
  commit, destructive → snapshot obligatoire), et la checklist de test.
  Publiée sur le site GitHub Pages (nouvel onglet « Migrations » de la
  nav dev).
- `docs/releasing.md` — nouvelle section « 2b. If the release changes the
  DB schema » : regénérer les era fixtures, convergence `test_db_migrations`
  (idempotence au 2ᵉ boot), snapshot+restore `test_db_restore`, garde-fou
  destructif **sur copie** de la base réelle (jamais sur la base live),
  smoke du panneau admin.
- `docs/userguide.md` — nouvelle section §14 « Mises à jour & intégrité de
  la base » : ce que l'app fait au démarrage (snapshot + migration,
  refus de boot en cas d'échec), le panneau ⚙ Données → « Intégrité de
  la base », et quoi faire si le démarrage refuse.
- `scripts/build_site.py` — migration.md ajouté à `DEV_DOCS` + lien nav
  « Migrations » + flag `on_mig`. **Pitfall corrigé au passage :** le
  surlignage de nav ne fonctionnait que pour `readme` (slug == flag par
  hasard) — `arch` recevait `"arch"` au lieu de `"architecture"` et
  `async` au lieu de `"async-jobs"`, donc Architecture/Async jobs
  restaient gris ; les flags égalisent maintenant le slug de `DEV_DOCS`.
- `TODO.md` — item 0 « Migrations versionnées — terminé ✓ » (lots 1–3 ;
  reste le merge vers `main` quand tibo valide).

**Vérifié :** build site OK (12 entrées, `site/migrations.html` généré),
`/api/health` rapporte `db.schema_version=1, migrations.complete=true` sur
le serveur live.

## 2026-12-05 — Migrations versionnées, lot 2 : snapshots + fail-safe + `/api/health` + panneau admin « Base » (branche `migrations`)

Suite du lot 1 (même branche). Ce lot installe le filet de sécurité complet
autour des migrations : un snapshot `VACUUM INTO` cohérent avant chaque
migration réellement exécutée, un fail-safe sur le boot, un état de la base
dans `/api/health`, et un panneau admin pour vérifier/restaurer.

**Nouveaux modules** (`app/db/`) :
- `snapshots.py` — `snapshot_before(db, pre_version, hard=False) -> path|None`
  (contrôle d'espace D2 : `VACUUM INTO` depuis une connexion en lecture
  seule, hors transaction, mode `delete` donc pas de `-wal`/`-shm` à
  copier ; split soft/hard : les migrations additives peuvent s'exécuter
  sans snapshot si le disque est court — flag `LAST_SNAPSHOT` exposé au
  `health` ; une migration **destructive** exige le snapshot, sinon le boot
  est refusé). Nommage `babelgrade.db.snap-<utc>-v<N>.db` (N = version
  **pré**-migration, contenu réel du fichier) + sidecar `.json`.
  `prune()` : rétention K = `BABELGRADE_SNAPSHOT_KEEP` (défaut 5, les
  fichiers `.pre-restore-*` comptent dans K) + budget global
  `BABELGRADE_SNAPSHOT_MAX_MB` (défaut 1024 Mo). `list_snapshots()`
  (taille + version lue en `ro` dans chaque fichier), `restore()`
  (integrity_check en `ro` → refus D4.2 si le snapshot est PLUS RÉCENT
  que l'image → le DB dépossédé est gardé `<db>.pre-restore-<ts>` puis
  `os.replace(snapshot, db)` → re-migration forward via le runner +
  verify, tout dans le rapport renvoyé).
- `db_status.py` — l'état compact et bon marché du D3 : `registry_state`
  (check 1 uniquement, ~ms) + inventaire des snapshots. Le `verify()`
  complet reste on-demand (le tick `/api/health` ne joue PAS la suite
  6-checks toutes les 4 s).

**Hook dans le runner** (`migrations.py`) : avant chaque M réellement
exécutée, snapshot de la base **via le chemin de la connexion elle-même**
(`PRAGMA database_list` — le runner ne sait pas de quel fichier il parle,
les tests le repointent). Flag `Migration.destructive` (défaut `False` ;
le baseline v1 est un pure stamp → additive) ; `apply_migrations` capture
`sqlite3.Error` autour du snapshot (échec transitoire sur une migration
soft → on procède, flag levé ; sur une destructive → re-raised, rien n'a
été modifié).

**`/api/health`** (`routes_health.py`) : nouveau champ `db` (D3) =
`db_status(DB_PATH)` + `ok`. Une base cassée ne doit PAS masquer l'état
LLM/Whisper : tout exception → `db = {ok: False, error: "unavailable"}`,
le `ok` global reste `true`.

**Panneau admin « Base »** (`app/routes_db.py` + UI) :
- `GET /api/admin/db/status` — schema version, registre, liste des
  snapshots (+ le flag skip du dernier).
- `GET /api/admin/db/verify` — rapport complet 6-checks (bloquant /
  warnings), lecture seule.
- `POST /api/admin/db/restore` — `{"name": "<db>.snap-…-vN.db", "confirm":
  "RESTORE"}` (confirmation littérale obligatoire, le même pattern que
  `/api/admin/reset-database`). Le nom doit commencer par `<dbname>.snap-`
  ou `<dbname>.pre-restore-` (on ne restaure JAMAIS un fichier étranger),
  et le fichier doit exister. 409 si le snapshot est plus récent que
  l'image (D4.2), 500 avec message sinon. Le DB dépossédé reste sur disque
  comme repli (compte dans la rétention K).
- UI : entrée « Database integrity / Intégrité de la base / … » dans le
  menu ⚙ Data (après Purge, avant le `hr` de la zone danger) + panneau
  modal (`#db-overlay`) : schéma v + migrations appliquées/attendues +
  dernier snapshot + bouton **Vérifier** (rapport lisible) + liste des
  snapshots avec taille/version/horodatage + bouton **Restaurer** par
  snapshot (confirmation `confirm()` avec le texte du D4.2). i18n 4×4
  (17 clés `db.*` nouvelles ; 4 clés mortes retirées en post-audit :
  `db.applied`/`db.verifyBlocking`/`db.verifyWarnings`/`db.verifyNever`).

**Robustesse du connecteur** (`db/__init__.py::_conn`) : après un
`os.replace` (restore), les connexions en cache pointent vers le VIEUX
inode. Comparaison d'inode à chaque `_conn()` : si le fichier a changé
depuis l'ouverture → on referme et on rouvre. Pas de reconnexion explicite
à orchestrer, le re-pointage est automatique (noté dans la docstring du
route handler de restore).

**Fix latent découvert par le test de restore** : `check_coherence`
(`verify.py`) faisait `SELECT COUNT(*) FROM <tbl>` sur les tables owned
**sans vérifier qu'elles existent** → un `DROP TABLE students` (le cas
exact d'une base corrompue qu'on veut vérifier) levait une `OperationalError`
→ 500 au lieu d'un rapport de vérification correct. Corrigé : la liste
des tables live est d'abord lue depuis `sqlite_master`, et la check
cohérence ne touche que les tables présentes (une table manquante est
déjà flaggée bloquante par `check_schema`).

**Tests** :
- `tests/test_db_restore.py` (in-process, CI) — 24 checks : boot sur la
  fixture v0.2.0 (registre stampé à v1 + snapshot pré-migration + données
  intactes), `/api/admin/db/status` + `/verify` sains, corromption
  (`DROP TABLE students` + orphelin FK-off), verify rapporte bloquant,
  restore via API → données == snapshot, `.pre-restore-*` gardé, registre
  v1, verify ok ; **session pré-migration correctement invalidée**
  (401 avec l'ancien cookie, re-login requis), snapshot v99 > image →
  409 et DB intacte. ⚠️ PITFALL D'ORDRE DE BOOT (le test en a fait les
  frais 3 fois) : le fixture doit être copé **AVANT** `import app.main` —
  `main.py` exécute `init_db()` à l'import sur le `dbfile`, qui crée le
  schéma + un `-wal`/`-shm` ; un `shutil.copy` fait APRÈS laisse le WAL
  stales qui se rejoue sur la fixture au connect suivant et la crible.
  En corollaire, la fixture v0.2.0 a déjà un user → `/api/auth/register`
  403 (« le premier compte existe »), le test doit authentifier l'utilisateur
  pré-existant.
- `tests/test_db_admin_panel.py` (live Playwright, ajouté à `CANONICAL`
  de `scripts/run_e2e.py` → le self-check de découverte du runner est
  satisfait) — 16 checks : le menu Data n'est visible QUE hors Home
  (`body.home-active #menu-data-wrap{display:none}` — la suite navigue
  vers Assignments d'abord), le panneau s'ouvre avec les bons compteurs
  (== l'API `/api/admin/db/status`), le bouton Vérifier renvoie le rapport
  « Base saine » sur la base réelle de la VM, Esc ferme, et le
  titre/libellé du menu rendent correctement en FR/EN/ES/DE (switch
  live `[data-lang]`, la convention du repo).
- Chiffres vert lot 2 : `ruff check .` ✓, i18n 4×4 0 mismatch ✓,
  `node --check` (10 scripts front) ✓, in-process CI ✓ (multiuser_smoke,
  media_ownership, mock_llm_e2e, roster_import, ui_language_prompt,
  p0_state_i18n_js, db_migrations, db_restore, wal_concurrency,
  v5_queue_position), Playwright live `test_db_admin_panel` 16/16 ✓.

État de la branche : `migrations` (plan § « Règle de branche ») ; le
merge vers `main` attend la fin du lot 3 (docs/durcissement/CI).
**Note de reprise** : le lot 2 a été livré en 2 temps — cette session a
pris le relais d'une session qui s'était coupée au milieu de
l'implémentation ; l'implémentation existante (modules + UI + routes)
était dans le working tree non commité, et seule la suite de test restait
rouge (3 checks, cause : le pitfall d'ordre de boot ci-dessus, et le
mauvais modèle d'auth après restore).

## 2026-12-05 — Migrations versionnées, lot 1 : registre + verify() + fixtures (branche `migrations`)

Option A validée par tibo (pas d'ORM/Alembic maintenant ; détail + plan
complet : `docs/plan-migrations.md`). Le lot 1 donne la traçabilité des
migrations de schéma, le test de non-régression sur de vieilles bases, et un
premier filet de sécurité (verify).

**Nouveaux modules** (`app/db/`) :
- `migrations.py` — table `migrations(version, name, applied_at)`,
  `SCHEMA_VERSION = 1` (baseline = l'état actuel du schéma), runner
  forward-only : chaque M applique son travail + insère sa ligne de registre
  dans la **même transaction** (BEGIN IMMEDIATE → COMMIT, ROLLBACK sur
  échec → l'app refuse de booter sur une base à moitié migrée). Garde-fou
  D4.2 : registre PLUS RÉCENT que l'image → `RuntimeError` au boot.
- `schema_spec.py` — spec déclarative du schéma v1 (tables/colonnes/types,
  PK, FK, trigger DDL), générée depuis la base vivante (`PRAGMA
  table_info`/`foreign_key_list`) puis revue. Source de vérité de `verify()`;
  une migration M00n qui change le schéma doit mettre la spec à jour dans le
  même commit.
- `verify.py` — les 6 contrôles du plan D3 (lecture seule, sans effet de
  bord) : registry (consécutif sans trous, bloquant), schéma vs spec
  (colonne manquante/type erroné/FK absente = bloquant ; colonne/table
  inattendue = warning), index nommés (warning), trigger
  `trg_analyses_raw_default` DDL inchangé (bloquant),
  `integrity_check` + `foreign_key_check` + `journal_mode=wal` (bloquant
  sauf wal), cohérence métier (owner_id NULL / orphelins = warning).
  Rapport `{ok, blocking[], warnings[], details}`.
- `__init__.py` (connecteur) — `init_db()` appelle `ensure_registry()` +
  `apply_migrations()` **après** les one-shots historiques (ils sont des
  *prédicats de détection* : bascules no-ops sur une base à jour, appliqués
  sur une base ancienne, puis le registre stamp v1). Re-exports
  `SCHEMA_VERSION`/`registry_state`/`verify`.

**Bugs latents des one-shots historiques corrigés** (la fixture v0.1.0 a
révélé que les rebuilds positionnels n'étaient convergents QUE pour l'état
du DB au moment où ils avaient été écrits — exactement le scénario d'une
base distante plus ancienne) :
- `submissions` FK rebuild (`REFERENCES tasks(`) : `INSERT SELECT`
  positionnel (largeur figée) → **copie par intersection de colonnes
  nommées** (le pattern du chemin broken-state tasks/assignments).
- `analyses` relax NOT NULL : (a) **rebuild par rename-then-drop** qui
  laissait les FK d'autres tables pointer vers `analyses_old` (orphan FKs +
  trigger orphelin) → **rebuild new-table** (CREATE analyses_new → INSERT →
  DROP analyses → RENAME), re-création explicite du trigger + dedup de
  `sqlite_sequence` (continuité AUTOINCREMENT) ; (b) INSERT positionnel
  idem → intersection nommée ; (c) **déplacé AVANT la boucle de backfills**
  pour convergence en 1 boot.

**Tests** (`tests/test_db_migrations.py`, in-process CI, 23 checks) :
fixtures SYNTHÉTIQUES versionnées (`scripts/make_fixture_db.py`) :
`tests/fixtures/db-v010-era.db` (schéma d'époque pré-renommage `tasks`,
colonnes intermédiaires, données d'époque → chaîne one-shot complète :
rename, FK rebuild, NOT NULL relax, ALTER backfills, backfill owner + kind,
stamp v1, données intactes, idempotence au 2ᵉ boot) et
`tests/fixtures/db-v020-era.db` (schéma courants, sans registre → stamp
propre = le cas réel de toute install existante). + DB vierge, + bases
endommagées à la main (colonne DROPpée, orphelin, vraie violation FK) que
`verify()` détecte, + base « futur » (registre v99) que le boot refuse.
**Garde-fou prod** (non versionné, à re-jouer après chaque lot) : copie
online-backup de `data/babelgrade.db` vivante → `init_db` + `verify` →
compteurs d'objets identiques avant/après, verify ok, WAL intact.
Résultat lot 1 : PASS (296 submissions / 270 analyses préservées).

État de la branche : `migrations` (plan § « Règle de branche ») ; merge vers
`main` à la validation de l'ensemble des lots.

## 2026-12-05 — Chevrons de l'accordéon évaluateur : agrandis + couleur ouverte/fermée

Rapport tibo : sur la page de nouvelle évaluation, les boutons chevrons qui
ouvrent/replient les 4 étapes (agapes 1 à 4) ne sont pas très visibles et la
différence ouvert/fermé ne se voit pas facilement.

**Fix** (`static/style.css`, `.wz-chev`) : le glyphe nu 14px grisé (rotation 180°
à peine perceptible) devient un **disque de 30px** — fermé = fond blanc + liseré
`--line` + flèche vers le bas grise (`--muted`) ; **ouvert = disque SOLIDE
`--acc` (bleu) + flèche blanche vers le haut** (rotation 180° conservée).
Le basculement de couleur est l'indice visuel ouvert/fermé demandé. Le disque est
`flex:0 0 auto` pour ne jamais être écrasé sur les lignes mobiles étroites.
**Round 2 (tibo)** : le glyphe de police `▾` paraissait trop fin/petit dans le
disque → remplacé par une **flèche inline SVG 17px** (stroke `currentColor`,
`stroke-width` 2.75, extrémités rondes) centrée dans le disque ; la couleur suit
via `currentColor` (gris fermé → blanc ouvert). Commit `990b3d9`.
Vérifié live : 1280px (ouverture de l'étape 3) + 390px mobile (pas de squash,
pas de chevauchement) ; `test_evaluator_accordion_no_autoclose` 9/9 +
`test_wiz_reentry_roundtrip` 10/10. Commit `abf8c51`.

## 2026-12-05 — Fix accordéon évaluateur (suite) : l'étape 2 « Élève & niveau » ne s'illumine plus via le niveau hérité du sujet

2e rapport tibo (mobile) : au **refresh** de la vue nouvelle évaluation, l'étape 2
restait verte (✓) alors qu'**aucun élève n'était sélectionné**.

**Cause** : le vert `.done` de l'étape 2 venait de `wizFilled()[1]` =
`student !== '' || effectiveTarget() !== ''`. Choisir un **sujet qui porte un
niveau cible hérité** (ex. « P3 bare subject · A2 ») remplissait
`effectiveTarget()` **sans aucun élève** → l'étape 2 passait en vert. Le
« refresh » est le déclencheur visible car mobile Safari/Chrome **restaureront la
sélection du sujet** au rechargement (persistance de formulaire), ce qui
ré-applique le niveau hérité et révèle le badge. (Le vert était déjà présent dès
que le sujet était sélectionné, même sans refresh.)

**Fix** (`wizFilled()`, `static/app.js`) : l'étape 2 compte désormais comme
remplie avec (a) un **élève sélectionné**, OU (b) un **niveau cible
explicitement choisi** par l'enseignant — le carrousel « niveau cible » en mode
sans sujet, ou le **niveau spécifique/override** quand un sujet est sélectionné.
Le niveau **hérité** du sujet ne déclenche plus ni le badge `.done` ni le gate de
la bande CTA. Le niveau hérité reste affiché dans la pastille « Niveau cible A2
(hérité du sujet) » — seul son pouvoir de marquer l'étape verte a été retiré.

**Tests** : `tests/test_wiz_student_green.py` (mobile 390×844, 7 checks — sujet à
niveau hérité sans élève ⇒ **pas** de vert ; + élève ⇒ vert ; override explicite
sans élève ⇒ vert ; cible explicite sans sujet ⇒ vert ; rien ⇒ pas de vert ;
bande CTA toujours visible quand les 4 étapes sont remplies par le chemin
élève ; 0 erreurs JS). Ajoutée à `CANONICAL` (`scripts/run_e2e.py`, 47 suites).

## 2026-12-05 — Fix accordéon évaluateur : les étapes ne s'ouvraient plus après un aller-retour du menu radial

Bug signalé par tibo (mobile) : dans la vue **nouvelle évaluation**, sélectionner
un sujet (étape 1) puis un élève (étape 2), partir sur un autre onglet via le
menu radial (ex. *Analyser > Grilles*), puis revenir via *Évaluer > Sur sujet*
→ **plus aucune section d'accordéon ne s'ouvrait** — alors même que le `localStorage`
(`babelgrade-wiz-step`) portait bien l'étape ouverte, la page paraissait « bloquée ».

**Cause racine** (`static/app.js`, `wizInit()` + `static/ui-nav.js:140`) :
`_evaluatorEnter()` (appelé à **chaque** ré-entrée de l'évaluateur, donc à
chaque retour via le menu radial) relançait `wizInit()`, qui **rajoutait** à
chaque fois un nouveau handler `click` délégué + 2 listeners `input`/`change`
+ un `MutationObserver` sur `#view-analyze`. Les handlers anonymes ne sont
jamais dédupliqués par `addEventListener` : après un seul aller-retour, **deux**
handlers identiques se déclenchaient par tap → le toggle chevron tournait
`ouvrir→fermer` et chaque clic finissait sur l'état fermé. (Vérifié live :
le handler se déclenchait 2× par tap après un round-trip, 3× après deux.)

**Fix** : les handlers sont délégués sur `#view-analyze` et survivent à tout
swap de vue / re-render du mode-field, donc ils ne sont attachés **qu'une seule
fois** (flag module-level `_WIZ_WIRED`). Les ré-entrées se contentent de
re-lancer `wizSync()` pour peindre les états `.done`/`.cur`/`.open`. La
persistance `babelgrade-wiz-step` (localStorage) n'a pas changé — seul le
contrôle de l'ouverture des sections était en cause.

**Tests** : `tests/test_wiz_reentry_roundtrip.py` (nouvelle suite live, mobile
390×844, 10 checks — enregistre le handler via un wrapper `wizOpen` pour
prouver qu'il ne se déclenche **qu'une fois** par tap après 2 round-trips, que
le chevron ré-ouvre/ferme toujours, et que les badges `.done`/CTA se repeignent).
Ajoutée à la liste `CANONICAL` de `scripts/run_e2e.py` (46 suites, self-check ✓).
Suites existantes vertes : `test_evaluator_accordion_mobile.py`,
`test_evaluator_accordion_no_autoclose.py`, `test_p1_wizard.py`,
`test_radial_linear_cursor.py`, `test_p8_home.py`.

## 2026-12-04 — P3.12 : la régression E2E live en une commande (`make e2e`)

P3.11 a rendu le P0.1 i18n « éternel » (le check vivante). Ce P3.12 est le même
principe appliqué à la **régression UI** : avant, l'ordre canonique des suites
Playwright live vivait seulement dans le skill `devops/babelgrade` et dans les
sessions — à chaque reprise il fallait re-dériver « quelles suites, dans quel
ordre, quel venv, quel serveur ». Désormais il est **versionné dans le repo** et
se lance en une commande.

**Moteur** `scripts/run_e2e.py` (+ wrapper `scripts/run_playwright.sh`, + cible
`Makefile` **`make e2e`** / `make e2e-list` / `make e2e-ONLY='…'`) :
- liste **canonique des 45 suites live**, groupées (smoke → P0 → P1 → P2 → P3 →
  P4/P5 → P6 → P7 → P8 → radial/eval → équivalence → copies/OCR → élèves →
  ui_language/ux → v5 queue) ;
- **préconditions** fail-fast (exit 4) : venv Playwright importable, serveur
  up sur `BABELGRADE_E2E_BASE` (défaut `127.0.0.1:8090`), credentials
  (`tests/.credentials` ou env) ;
- **self-check anti-rouille** (exit 3) : la liste canonique doit coïncider
  EXACTEMENT avec les suites live détectées sur disque (`tests/test_*.py` qui
  importent `sync_playwright`/`chromium`). Une suite live ajoutée mais pas
  listée → le run **s'aborte** au lieu de tourner une liste périmée en silence.
  C'est ce garde-fou qui rend « une seule commande » honnête. (Au 1ᵉʳ run il a
  déjà payé son électricité : `test_roster_import.py` est in-process/CI et a été
  retiré de la liste ; `test_eval_cards_i18n.py` est live et avait manqué →
  ajouté.)
- run par suite (exit 0 = PASS), sortie streamée + tee `logs/e2e/<suite>.log`,
  résumé final, exit 1 si au moins une suite échoue.

**Contrat d'exit unifié (pré-requis du runner)** : le moteur se fie à l'exit
code, donc chaque suite live doit `sys.exit(1)` quand `FAIL` n'est vide. 9
suites ne le faisaient pas (elles affichaient « FAILED » mais sortaient 0) :
`test_a11y_foundations`, `test_p0_bottom_nav`, `test_p0_carousel_affordance`,
`test_p0_deep_link`, `test_p0_fr_labels`, `test_p0_nav_indicator`,
`test_p0_required_fields`, `test_p1_dedup`, `test_p1_devdocs` → toutes corrigées
(+ `import sys`). Les 45 suites ont désormais un fail-exit dur ; toute **nouvelle**
suite live doit finir par `sys.exit(1 if FAIL else 0)`.

**Rouille révélatée par le 1ᵉʳ run complet (40/45)** — le runner a mis au jour
5 échecs que les runs manuels avaient manqués :
- 3 (`test_copy_photos_reorder`, `test_copy_pdf_work`, `test_photo_lightbox_crop`)
  = `ModuleNotFoundError: No module named 'PIL'` → le venv Playwright n'avait pas
  Pillow (bien dans `requirements.txt`). Environnement, pas code → résolu en
  installant Pillow dans le venv.
- `test_p3_ergo.py` : assertions périmées par le rework toolbar 2026-11-30
  (Purge/Export/Import sortis de la toolbar → menu ⚙ Données ; toolbar =
  `s-add-tgl` + `s-import-photos`) et par l'icône+texte des `res-badge`
  (`✏️ Consigne`). Corr : les 3 checks desktop en substring (plus
  `"Consigne" in [list]` exact), le bloc P3.2 mobile re-pointé sur les 2 boutons
  actuels + `#menu-data [data-act=purge]`, le bloc P3.1 mobile re-pointé sur le
  card deck `#asg-cards .hcard` (le tableau Sujets est masqué sur 390px).
- `test_p6_ststats.py` : le `wait_for_selector("#students tbody tr…")` timé-out
  sur 390px car le **tableau Élèves est masqué** et remplacé par les cards
  `#st-cards .hcard` (ajout 2026-11-30) — les `<tr>` existent mais ne sont pas
  *visibles*. Le 📈 mobile est désormais piloté depuis les cards.

Run final : **45/45 vertes**, self-check `45 == 45` sans drift. `docs/testing.md`
= runbook interne (préconditions, ordre, contrat d'exit, ajout de suite, flake
connu du radial). `TODO.md` § « Recette de vérification » pointe vers `make e2e`.

## 2026-12-04 — P3.11 : le P0.1 éternel — check « clé i18n vivante » + purge de 14 clés mortes

Le check 4×4 (`tests/test_p0_state_i18n_js.py`, P0.1) prouve que chaque clé
i18n est définie **4×** (EN/FR/ES/DE), mais pas qu'elle est **encore utilisée**.
Une clé orpheline laissée par la suppression d'un élément UI restait « équilibrée »
indéfiniment — le check « vivante » manquait. C'est le vrai « état de l'art » anti
rouille de la couche i18n.

`test_p0_state_i18n_js.py` scanne désormais **tout** le frontend (les 10 scripts
`static/*.js` + `index.html`, le slice `I18N{` du module pack retiré pour que les
4 définitions elles-mêmes ne comptent pas) et **échoue** sur toute clé référencée
**nulle part ailleurs**. Les clés atteintes uniquement par **construction au
runtime** sont exemptées (repérées, pas mortes) :
- `lang.<code>` — via `t('lang.'+l)` (menu de langue),
- `st.code<X>` — via `t('st.code'+c)` (code de type d'évaluation),
- `st.<suffix>` — via `t('st.'+data-stttl/stlbl)` (suffixes lus dans les attributs
  HTML `data-stttl`/`data-stlbl`).

Lancement a révélé **14 clés vraiment mortes** (restes du moteur de mode-field qui
a remplacé les anciens statuts inline) : `st.export`, `st.import`,
`st.audioPriority`, `st.filesN`, `st.noPhoto`, `st.noAudio`, `st.noDocAudio`,
`st.noDocPdf`, `st.noInstrPdf`, `st.noEvalPdf`, `st.noLabelPhotos`,
`st.removePhoto`, `st.removePage`, `st.removePdf`, `st.removeDocAudio`. Purge des
4 packs : **570 → 556 clés distinctes**, toujours 4×4, 0 morte, `node --check`
propre sur les 10 scripts. Le P0.1 est désormais éternel : toute future clé
orpheline échouera la CI au commit, pas 6 mois plus tard dans un audit.

## 2026-12-04 — P2.8 (Génération 2) audit front : tâche 10, découper `applyI18n` en applicateur générique + cas particuliers (monstre 3/3)

**Tâche 10 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
dernier des 3 « monstres » : `applyI18n` (109 L dans `ui-i18n.js`), le passe
qui re-traduit toute l'UI au changement de langue. Découpé en **l'applicateur
générique + les cas particuliers nommés** + un composeur. DOM produit
**identique à l'octet près** (vérifié par `tests/test_i18n_split_equivalence.py`
: l'ancien `applyI18n` (pré-découpage, capturé sur disque) est branché en place
du global et comparé au nouveau, page par page, sur le DOM complet
(`document.documentElement.lang` + `body.innerHTML`) en **fr / en / de** —
**6/6 checks PASS**, zéro JS err. Contrairement aux monstres 1 & 2 (rendu →
chaîne), `applyI18n` modifie le DOM, donc la comparaison porte sur le DOM, pas
sur une string de retour).

Contrairement à `renderReport`/`evRender` (chaque carte était autonome),
`applyI18n` est un **monolithe séquentiel** : d'abord l'attr `lang` + les 5
passes génériques `[data-i18n-*]`, puis une longue liste de cas particuliers
qui re-pointent in-place ou re-rendent les zones dynamiques. Le découpage
suit exactement cette structure, en **préservant l'ordre d'exécution strict**
(chaque groupe est contigu et autonome — aucune variable locale ne traverse
une frontière). Les 4 appels dans le composeur reproduisent l'ordre original
mot pour mot.

- **`static/ui-i18n.js`** : 4 nouvelles fonctions + le composeur (entre
  `renderLangMenu` et `refreshUploadStatuses`) :
  - `i18nGeneric()` — **l'applicateur générique** : l'attr `lang` du document
    + les 5 passes d'attributs (`[data-i18n]` texte / `-suffix` astérique
    requis / `-ph` placeholder / `-aria` aria-label / `-title` title) **+ la
    ligne héritée** (cible dynamique, non-`[data-i18n]`, re-pointée in-place à
    sa position originale, entre la passe texte et la passe suffixe).
  - `i18nSelectsAndChrome()` — les labels d'options dynamiques qui ne peuvent
    pas être statiques (6 `<select>` vides + mode written/oral de la grille +
    drapeau de langue + titre du toggle).
  - `i18nListRepoint()` — le re-pointage **in-place** des labels cuits au fetch
    (les listes ne sont PAS re-rendues au changement de langue) : boutons ✕
    historique, colonnes kind + grille (table desktop + hcard mobile), tooltips
    des icônes étudiants/stats.
  - `i18nReRenderDynamic()` — le re-rendu des vues dynamiques **ouvertes** :
    menus de langue, chip d'analyse en cours + chips de filtres, les vues
    listes/détails ouvertes, le rapport + l'overlay éval ouverts, statuts de
    chargement, labels mode-field, couronnes radiales home, boîtes de fichiers
    de l'éditeur de tâche, et le chrome de l'overlay éval.
  - `applyI18n()` — **composeur** : `i18nGeneric(); i18nSelectsAndChrome();
    i18nListRepoint(); i18nReRenderDynamic();` (table des matières — 4 lignes).
- **Aucun changement de comportement** : l'ordre d'exécution de chaque
  statement est strictement conservé (les groupes sont contigus) ; le DOM final
  est byte-identique sur les 3 langues.

**Méthode** : découpage **line-by-line verbatim** (les lignes sont recopiées
mot pour mot, seul le code est ré-emboîté) + **preuve de byte-équivalence
old-vs-new** sur le DOM (`tests/test_i18n_split_equivalence.py`, harness local :
l'ancien `applyI18n` est branché en place du global via `setLang()` et le DOM
complet comparé page par page sur fr/en/de). Il ne fait pas partie du filet CI,
qui reste : `node --check` + i18n 4×4 + les suites hermétiques + Playwright
live.

**Bilan de la tâche 10** (les 3 monstres, 3 commits) :
| monstre | avant | après | preuve |
|---|---|---|---|
| 1 `renderReport` | 243 L, 1 fonc | 9 renderers + composeur | 10/10 fixtures byte-identiques |
| 2 `evRender` | 197 L, 1 fonc | 5 renderers + composeur | 9/9 scénarios×3 modes byte-identiques |
| 3 `applyI18n` | 109 L, 1 fonc | 4 groupes + composeur (4 L) | 6/6 langues byte-identiques (DOM) |

## 2026-12-04 — P2.8 (Génération 2) audit front : tâche 10, découper `evRender` en centre + cartes latérales (monstre 2/3)

**Tâche 10 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
monstre 2 : `evRender` (197 L dans `ui-evaluator.js`), le rendu de l'overlay du
Mode Évaluation. Découpé en **un renderer par zone de rendu** + un composeur
fin. HTML produit **identique à l'octet près** (vérifié par
`tests/test_eval_split_equivalence.py` : l'ancien `evRender` (pré-découpage,
capturé sur disque) est injecté comme `__oldEvRender` et comparé au nouveau,
scénario par scénario, sur `#ev-cols` + en-tête + chips + panneau IA —
**9/9 checks PASS** : wide/centre B1, wide/centre B2, wide/centre vide (fallback
IA), cols 3-col, portrait grille 3×2, wide/tous-niveaux-vides, zéro JS err).

L'ancienne closure interne `mk(Lv,pos)` rendait à la fois la carte centre et
les cartes latérales en branchant sur `pos` à l'intérieur. Le découpage la
remplace par 2 fonctions publiques qui **conservent `pos` comme vrai
paramètre** et **partagent verbatim** les blocs qui branchent dessus
(badgeSet « set », gapChip « vs L », deltaChip) — seul le calcul de `desc`
diffère (centre = descripteur complet ; latérale = diff adds/lacks ou synth).
La concaténation `aiBadge+badgeSet+gapChip+deltaChip` et chaque byte produit
sont donc inchangés.

- **`static/ui-evaluator.js`** : 5 nouvelles fonctions (entre `evSyncAiBtn`
  et `evRender`) :
  - `evCenterCard(Lv,pos,name,crit,gaps,L,centerDesc)` — la carte du niveau saisi
    (descripteur complet traduit, badge IA ✓, badge « set », points). `pos` est
    toujours « center ».
  - `evSideCard(Lv,pos,name,crit,gaps,L,centerDesc)` — la carte latérale
    (left/right du niveau saisi L) : diff « + ce niveau ajoute / − on se
    contente de » vs le centre (ou le descripteur synthétisé si la grille n'a
    pas de descripteur pour ce niveau), badge IA, gap chip « vs L », live
    total-delta. `pos` = « left »|« right ».
  - `evEmptyCol(pos)` — la colonne vide (niveaux inconnus / absents de la
    grille, ex. la 4ᵉ ligne LVA/LVB sans descripteur C2 sur certains critères).
  - `evPortrait(name,crit,L,centerDesc)` — le rendu natif portrait V4.1 (grille
    3×2 des 6 niveaux = le picker, panneau compact du niveau saisi + carte
    gain/perte). `pos` reste « left »/« right » du niveau saisi pour garder la
    sémantique up/down des gap-chips (et les tests qui s'appuient sur
    `data-pos`).
  - `evPaintAiPanel(name)` — le contenu du bottom-sheet IA (titre, justification,
    preuves horodatées), conservé ouvert entre les re-rendus.
  - `evRender()` — **composeur** : garde l'en-tête (nom du critère, hint
    swipe/clavier, total /120), appelle `evPortrait` ou
    `evCenterCard`/`evSideCard` selon le mode (port / wide / cols), puis
    chips critères + `_evWasMode` + `evSyncAiBtn` + `evPaintAiPanel`.
- **Aucun changement de comportement** : HTML byte-identique sur les 3 modes
  d'affichage (≥900px wide, <900px cols 3-col, portrait mobile) ; la
  sémantique `data-pos` (left/center/right) et les delegated click handlers de
  boot (`evPick`) sont préservés.

**Méthode** : découpage **line-by-line verbatim** (les template literals sont
recopiés mot pour mot du fichier, seul le code est ré-emboîté) + **preuve de
byte-équivalence** old-vs-new (`tests/test_eval_split_equivalence.py`,
harness local : l'ancien `evRender` est injecté dans la page live et comparé
scénario par scénario avec un stub `matchMedia` déterministe par mode). Il ne
fait pas partie du filet CI, qui reste : `node --check` + i18n 4×4 + les
suites hermétiques + Playwright live (`test_p7_eval_exit.py`,
`test_eval_mode_{diff,header,i18n}.py`).

## 2026-12-04 — P2.8 (Génération 2) audit front : tâche 10, découper `renderReport` en renderers par carte (monstre 1/3)

**Tâche 10 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
découper les **3 « monstres »** (les 3 plus gros blocs de rendu du front).
Cette entrée = **monstre 1 : `renderReport`** (243 L, le plus gros gain).

`renderReport` était un monolithe qui rendait *tout* le rapport : le fallback
« non structuré » + chaque carte (exec / attestation / fluency / transcript /
points forts+axes / Proof Matrix / feedback / actions) + le wiring DOM post
rendu. Désormais **un renderer nommé par carte** + un composeur fin qui garde
le wiring. Le HTML produit est **identique à l'octet près** (vérifié par
`tests/test_report_split_equivalence.py`, old-vs-new innerHTML diff sur 7
fixtures : att-full / att validée / att sans IA / fluency+transcript / matrix
sans attestation / non-structuré / minimal — 10/10 checks PASS, zéro JS err).

- **`static/app.js`** : 9 nouvelles fonctions (la section REPORT RENDERERS
  de tête, juste avant `renderReport`) :
  - `repQuote(e)` — l'ancien `fmtQuote` interne (citations preuve, préfixe
    `[mm:ss]` surligné). Partagé par la matrix + la carte attestation + les
    axes d'amélioration.
  - `renderReportUnstructured(d,P,R)` — le `!d.parsed||!P` (texte brut +
    warnings + carte OCR de la copie + bouton Annoter).
  - `renderExecCard(d,P)` — le bandeau résumé (level pill / vs target /
    confidence / timing + résumé + warnings). Masqué s'il n'a rien à dire.
  - `renderAttCard(d,P)` — la carte attestation LVA/LVB (le plus gros bloc :
    `attRecompute`, colonne IA, détail justification/citation par critère
    inline, tableau /20 repliable).
  - `renderFluencyCard(d)` — les boîtes WPM/pauses/hésitations (oral).
  - `renderTranscriptCard(d)` — le transcript horodaté repliable (oral).
  - `renderStrengthsAreasRow(P)` — la rangée points forts / axes
    d'amélioration (cachée si les deux vides).
  - `renderMatrixCard(P)` — le tableau Proof Matrix (affiché **seulement**
    sans attestation ; le `!att` reste côté composeur, la carte renvoie son
    template inconditionnel).
  - `renderFeedbackCard(fb)` + `renderActionsCard(d)` — le feedback enseignant
    + la carte actions (Annoter / copier / imprimer / télécharger).
  - `renderReport(d, targetSel)` — **composeur** : garde le préambule
    (P/R/d.id, `report-open`, `HIST_D`/`LIVE_D`), appelle
    `renderReportUnstructured` si non-structuré, sinon assemble les 8 cartes
    via `R.innerHTML` et exécute le wiring post-rendu inchangé
    (`window.__last`, `copyTextPoll`, `#copy-fb`, `attPaintReport`,
    `paintAiBanner`, `paintAiCell`, `printSheet`).
- **Aucun changement de comportement** : le HTML est byte-identique ; la
  logique de conditionnement (cartes masquées) est conservée *soit* dans le
  renderer (`return cond?`…`:`''`) *soit* côté composeur (`${!att?…:…}`),
  exactement comme avant.

**Méthode** : découpage **line-by-line verbatim** (les template literals sont
recopiés mot pour mot du fichier, seul le code est ré-emboîté) + **preuve de
byte-équivalence** : le `renderReport` de l'HEAD (`git show`) est injecté dans
la page live comme `oldRenderReport` et comparé, fixture par fixture, au
nouveau composeur sur `#rrcmp` + `#print-root` (le print sheet est re-peint
par `attPaintReport`/`printSheet` — les deux racines sont comparées).
`tests/test_report_split_equivalence.py` est un harness **local** (nécessite
`git show HEAD:static/app.js > /tmp/old_app.js` + serveur up) — il ne fait pas
partie du filet CI, qui reste : `node --check` + i18n 4×4 + les suites
hermétiques + Playwright live.

Ordre de chargement inchangé : `renderReport` vit toujours dans `app.js`
(les 9 renderers sont des fonctions top-level du même fichier).

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 7, extraire `ui-annoter.js` de `app.js` (fin de la tâche 9)

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
**dernière slice** de l'extraction des vrais modules du front vanilla.

- **`static/ui-annoter.js`** (1181 L) : Annoter (2026-10-08) — overlay de
  pré-annotation enseignant. Écrit = vignettes photo + lignes OCR
  intercalées (clic / glisser-déposer une plage → sticker + niveau estimé +
  note). Oral = lecteur audio synchronisé + transcript éditable. Le wiring
  de listeners est en délégation document-level enregistrée une fois, donc
  survit à la re-sérialisation innerHTML du flux Historique (même pattern
  que la carte attestation / l'overlay eval). État local : `ANNOT`,
  `ANNOT_STICKERS`, `AE`, `_anPageImgs`. Chargé **entre** `ui-evaluator.js`
  et `app.js`.
- **Le boot IIFE reste dans `app.js`** (non extrait). Il appelle
  `applyI18n()` / `wireAuth()` / `authBoot()` / `anInitPanel()` et doit
  charger **en dernier** — tous les modules étant définis. C'est la raison
  pour laquelle `app.js` existe encore après 7 slices : il porte l'état
  partagé top-level (`KIND`, `RUBRICS`, `ASSIGNMENTS`, `TDB`, `HIST_SEL`,
  `asgnEditId`, `current*`), les sections non ciblées par la tâche 9
  (auth, loaders, students, sujets, stats, jobs, print, toast, report,
  run-analysis, lightbox, wizard, mode-field, data menu, health, rubrics
  list/editor), et le boot IIFE.
- **`static/app.js`** (5325 → **4144 L**) : perd le block Annoter. La JS MAP
  de tête marque la section « ANNOTER (→ static/ui-annoter.js, gen 2) · BOOT
  (reste dans app.js) ».
- **Aucun changement de comportement** : brique servie identique à l'octet
  près.

Ordre de chargement final (tâche 9 complète) :
`grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` → `ui-radial.js` →
`ui-nav.js` → `ui-roster.js` → `ui-history.js` → `ui-evaluator.js` →
`ui-annoter.js` → `app.js`.

**Bilan de la tâche 9** (7 slices, 7 commits) : le scope global passe de
**287 fonctions dans `app.js`** à **~30 par fichier** (les 7 modules `ui-*.js`
+ le core restant). Chaque module est lisible d'un coup d'œil. Le pattern
est le même que `grid-i18n.js` : pas de build, juste des `<script>` chargés
dans l'ordre dans `index.html`. Les 9 scripts frontend (`ui-utils`,
`ui-i18n`, `ui-radial`, `ui-nav`, `ui-roster`, `ui-history`, `ui-evaluator`,
`ui-annoter`, + `app.js`) sont tous couverts par le i18n test auto-
détection (`test_p0_state_i18n_js`).

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×10) + 14/15 Playwright
live vertes ; le seul FAIL est le flake P8 documenté (« Nouveau sujet »,
~1-3×/6 runs, pré-existant depuis la baseline, non lié à cette slice — P8
passe 62/62 au re-run). Bonus annoter : `test_word_selection` 12/12.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 6, extraire `ui-evaluator.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
suite de l'extraction des vrais modules du front vanilla.

- **`static/ui-evaluator.js`** (542 L) : Mode Évaluation (criterion-by-
  criterion level picker, 2026-10-02) — overlay `#eval`, level cards par
  critère, nav touch/clavier, gap display, AI opinion banner, report print
  context. Extraction **byte-exacte** des lignes 3836–4377 de l'`app.js`
  post-slice-5 (bannière « Mode Évaluation » → fin du listener
  `orientationchange`). État local : `EVAL`, `_evWasMode`, `evTx`. Chargé
  **entre** `ui-history.js` et `app.js`.
- **`static/app.js`** (5867 → 5325 L) : perd le block evaluator. La JS MAP
  de tête marque la section « MODE ÉVALUATION (#eval → static/ui-evaluator.js,
  gen 2) ».
- **Aucun changement de comportement** : brique servie identique à l'octet
  près.

Ordre de chargement : `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` →
`ui-radial.js` → `ui-nav.js` → `ui-roster.js` → `ui-history.js` →
`ui-evaluator.js` → `app.js`.

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×9) + 15 Playwright live
tout vert, P8 62/62 clean dans le même run : p8_home 62/62,
a11y_foundations + a11y_structure, ux_desktop_ergonomics 25/25,
ux_mobile_portrait 17/17, eval_mode_header 18/18, smoke_assignments 30/30,
p4/p5_filters 29/29, p7_eval_exit 18/18, p0_required_fields 16/16,
p1_wizard 24/24, p1_dedup 17/17, p1_tooltips 25/25, p1_devdocs 21/21.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 5, extraire `ui-history.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
suite de l'extraction des vrais modules du front vanilla.

- **`static/ui-history.js`** (316 L) : vue Historique des évaluations — liste
  + filtres + détail (ouvert/fermé en lock-step avec le top de la pile de nav,
  réconciliation back/forward via `navReconcileHistoryDetail`). Extraction
  **byte-exacte** des lignes 3631–3946 de l'`app.js` post-slice-4. État
  partagé (déclaré dans `app.js`, lu ici à runtime) : `HIST_SEL`,
  `_histDebounce`, `_histPending*` — aucune lecture au chargement. Chargé
  **entre** `ui-roster.js` et `app.js`.
- **`static/app.js`** (6183 → 5867 L) : perd le block history. La JS MAP de
  tête marque la section « HISTORIQUE (→ static/ui-history.js, gen 2) ».
- **Aucun changement de comportement** : brique servie identique à l'octet
  près.

Ordre de chargement : `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` →
`ui-radial.js` → `ui-nav.js` → `ui-roster.js` → `ui-history.js` → `app.js`.

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×8) + 14/15 Playwright
live vertes ; le seul FAIL est le flake P8 documenté (« Nouveau sujet »,
~1-3×/6 runs, pré-existant depuis la baseline, non lié à cette slice — P8
passe 62/62 au re-run) : a11y_foundations + a11y_structure,
ux_desktop_ergonomics 25/25, ux_mobile_portrait 17/17, eval_mode_header
18/18, smoke_assignments 30/30, p4/p5_filters 29/29, p7_eval_exit 18/18,
p0_required_fields 16/16, p1_wizard 24/24, p1_dedup 17/17, p1_tooltips
25/25, p1_devdocs 21/21.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 4, extraire `ui-roster.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
suite de l'extraction des vrais modules du front vanilla.

- **`static/ui-roster.js`** (192 L) : import classe par photo (2026-11-08)
  — drag/drop de la photo du roster → OCR LLM → draft classe + élèves →
  review → commit. Extraction **byte-exacte** des lignes 996–1187 de
  l'`app.js` post-slice-3 (bannière « Roster photo import » → fin du
  handler `#roster-commit`). État local : `ROSTER`, `_rosterBackPending`.
  Chargé **entre** `ui-nav.js` et `app.js`.
- **`static/app.js`** (6375 → 6183 L) : perd le block roster. La JS MAP de
  tête marque la section « RÔLE (import photos → static/ui-roster.js, gen 2) ».
- **Aucun changement de comportement** : brique servie identique à l'octet
  près.

Ordre de chargement : `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` →
`ui-radial.js` → `ui-nav.js` → `ui-roster.js` → `app.js`. Le code load-time
(ne concerne que `#s-import-photos`, `#roster-back`, `#roster-drop`,
`#roster-file`, `#roster-go`, `#roster-cancel`, `#roster-tbody`,
`#roster-commit`) est du DOM avec callbacks différés.

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×7) + 15 Playwright live
tout vert, P8 62/62 clean dans le même run : p8_home 62/62,
a11y_foundations + a11y_structure, ux_desktop_ergonomics 25/25,
ux_mobile_portrait 17/17, eval_mode_header 18/18, smoke_assignments 30/30,
p4/p5_filters 29/29, p7_eval_exit 18/18, p0_required_fields 16/16,
p1_wizard 24/24, p1_dedup 17/17, p1_tooltips 25/25, p1_devdocs 21/21.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 3, extraire `ui-nav.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
suite de l'extraction des vrais modules du front vanilla. Chaque module = une
slice = un commit = la régression Playwright complète relancée.

- **`static/ui-nav.js`** (308 L) : navigation back-button-aware (2026-10-12)
  — `navGo`/`navApplyView`/`_navUserTo`/`NAV_HISTORY` + détail reconciler,
  plus le confirm dialog (delete/purge, cascade) et son wiring. Extraction
  **byte-exacte** des lignes 558–865 de l'`app.js` post-slice-2 (bannière
  « nav (back-button aware) » → fin du listener `keydown` du confirm dialog,
  qui tient sur 2 lignes). État local : `NAV_HISTORY`, `_navFromPop`,
  `_navReconcilePending` — déclarés ici, lus plus tard par `app.js` au boot
  (portée globale partagée, `app.js` chargé en dernier). Chargé **entre**
  `ui-radial.js` et `app.js`.
- **`static/app.js`** (6683 → 6375 L) : perd le block nav. La JS MAP de tête
  marque la section « NAV (back-button aware → static/ui-nav.js, gen 2) ».
- **Aucun changement de comportement** : la brique servie reste identique à
  l'octet près. Service sans modification.

Ordre de chargement final : `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` →
`ui-radial.js` → `ui-nav.js` → `app.js`. Le code load-time du module nav
(`popstate`/`hashchange`, clic `#nav`, IIFE `initNavSheet`, listeners confirm)
ne touche que le DOM avec des callbacks différés — il ne lit jamais l'état
partagé top-level d'`app.js` au chargement. Vérifié : `node --check` OK sur
les 5 modules + le i18n test auto-détection couvre désormais **6** scripts
frontend sans re-édition.

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×6) + 15 Playwright live
tout vert (P8 62/62 — le check « Nouveau sujet » est un flake documenté
~1-3×/6 runs, pré-existant, non lié à cette slice) : p8_home 62/62,
a11y_foundations + a11y_structure, ux_desktop_ergonomics 25/25,
ux_mobile_portrait 17/17, eval_mode_header 18/18, smoke_assignments 30/30,
p4/p5_filters 29/29, p7_eval_exit 18/18, p0_required_fields 16/16,
p1_wizard 24/24, p1_dedup 17/17, p1_tooltips 25/25, p1_devdocs 21/21.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 2, extraire `ui-radial.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
suite de l'extraction des vrais modules du front vanilla. Chaque module = une
slice = un commit = la régression Playwright complète relancée.

- **`static/ui-radial.js`** (411 L) : le moteur du menu radial home (v3,
  2026-10-27) — concentric SVG crowns, OPEN BY DEFAULT sur `#home`,
  curseur linéaire (wheel/flèches), Enter exécute, Esc ferme. Extraction
  **byte-exacte** des lignes 261–671 de l'`app.js` post-slice-1 (bannière
  « home radial menu » → fin du `$('#home-reopen').addEventListener`). État
  local auto-contenu : `RADIAL_MENU`, `RNS`/`RDEG`/`RMAXL`/`RGAP`, `RST`,
  `rResizeT`. Chargé **entre** `ui-i18n.js` et `app.js`.
- **`static/app.js`** (7094 → 6683 L) : perd le block radial. La JS MAP de
  tête marque la section « MENU RADIAL (moteur home → static/ui-radial.js,
  gen 2) ».
- **Aucun changement de comportement** : la brique servie reste identique à
  l'octet près. Service sans modification.

Ordre de chargement final : `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` →
`ui-radial.js` → `app.js`. Le module radial n'appelle **jamais** l'état
partagé top-level d'`app.js` au chargement (ses fonctions `navGo()`/
`openMenu()`/`rRender()` sont des appels runtime, hoistés par le global
scope partagé) ; `applyI18n()` (ui-i18n.js) appelle `radialRefreshI18n()`
dans un callback différé, pas au chargement. Vérifié : `node --check` OK sur
les 4 modules + le i18n test auto-détection couvre désormais **5** scripts
frontend sans re-édition.

Filet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×5) + 15 Playwright live
tout vert (P8 62/62 — le check « Nouveau sujet » est un flake documenté
~1-3×/6 runs, pré-existant, non lié à cette slice) : p8_home 62/62,
a11y_foundations + a11y_structure, ux_desktop_ergonomics 25/25,
ux_mobile_portrait 17/17, eval_mode_header 18/18, smoke_assignments 30/30,
p4/p5_filters 29/29, p7_eval_exit 18/18, p0_required_fields 16/16,
p1_wizard 24/24, p1_dedup 17/17, p1_tooltips 25/25, p1_devdocs 21/21.

## 2026-12-04 — P2.8 (Génération 2) audit front : slice 1, extraire `ui-i18n.js` + `ui-utils.js` de `app.js`

**Tâche 9 (génération 2)** du plan front de l'audit réflexif 2026-12-02 —
extraction des **vrais modules** du front vanilla (pas de build, juste des
`<script>` chargés dans l'ordre, le pattern existant de `grid-i18n.js`).
Chaque module = une slice = un commit = la régression Playwright complète
relancée. Cette entrée = **slice 1** (`ui-i18n.js` + `ui-utils.js`).

Objectif global : le scope global passe de **287 fonctions** à ~30 par
fichier, chaque fichier lisible d'un seul coup d'œil. Les 7 modules cibles :
`ui-nav.js`, `ui-radial.js`, `ui-evaluator.js`, `ui-history.js`,
`ui-annoter.js`, `ui-roster.js`, `ui-i18n.js`. **Cette slice livre
`ui-i18n.js`** (le premier), plus `ui-utils.js` qui s'impose en prérequis.

- **`static/ui-utils.js`** (helpers DOM partagés `$`/`$$`/`esc`, ~7 L) —
  **chargé EN PREMIER** (après `grid-i18n.js`, avant tout le reste).
  **Pourquoi un module séparé et pas dans `app.js` ?** le pitfall découvert à
  cette slice : un module chargé **avant** `app.js` peut lire les `const`
  d'un module **plus tard chargé** (portée globale partagée des scripts
  vanilla, prouvé en Chromium), MAIS **pas l'inverse** : `ui-i18n.js`
  exécute `$('#menu-lang')` **au chargement** (wiring du menu langue), or
  `$` vivait dans `app.js` (chargé après) → `ReferenceError: $ is not
  defined` → 12/15 suites Playwright rouges au premier run. La solution =
  remonter les 3 helpers DOM dans `ui-utils.js` chargé 1ᵉʳ. Byte-exact :
  les 3 lignes sont extraites d'`app.js` telles quelles (dédup), `node
  --check` OK sur les 3.
- **`static/ui-i18n.js`** (497 L) : les packs i18n 4 langues (EN/FR/ES/DE,
  570 clés ×4 = 2280) + `t()`/`applyI18n()`/`setLang()` + le pont
  grid-i18n (`gName`/`gGrid`/`gDesc`/`gLevelDesc`/`gGap`/`critKey`) + le
  wiring du menu langue (`#lang-tgl`/`#menu-lang`). Extraction **byte-exacte**
  des lignes 181–677 de l'`app.js` pré-slice (bannière I18N → fin du
  `menuLang.addEventListener`). Le `let LANG` (localStorage) et l'if de
  fallback restent dans le module (ils font partie du block i18n).
- **`static/app.js`** (7593 → 7094 L) : perd les helpers DOM (dédup →
  `ui-utils.js`) et le block i18n (→ `ui-i18n.js`). Le JS MAP de tête est
  mis à jour (i18n + `$/$$/esc` signalés comme vivants dans `ui-*.js`).
  **L'ordre de chargement final dans `index.html` :**
  `grid-i18n.js` → `ui-utils.js` → `ui-i18n.js` → `app.js` (`app.js` reste
  chargé en DERNIER, il porte l'état partagé top-level `KIND`/`RUBRICS`/
  `ASSIGNMENTS`/`TDB`/`HIST_SEL`/`asgnEditId`/`current*` et le boot IIFE
  qui appelle `applyI18n()`/`t()` à chaud).
- **Aucun changement de comportement** : la brique servie reste identique à
  l'octet près (extraction entre lignes, helpers extraits tels quels).
  Service sans modification (`StaticFiles` + middleware no-cache `/static/`).

**Tests mis à jour** (le contrat de test i18n 4×4 est inchangé — seulement le
fichier source a migré d'`app.js` → `ui-i18n.js`) :
- `test_p0_state_i18n_js.py` **réécrit auto-détection** : scanne `static/*.js`,
  trouve le module qui définit `I18N=` (via `\bI18N=` pour ne pas matcher
  `BG_GRID_I18N={` de `grid-i18n.js`), vérifie le 4×4, et `node --check`
  **tous** les scripts frontend. Futur-proof : les 6 modules restants à venir
  seront couverts **sans** re-éditer ce test.
- `test_p0_required_fields` / `test_p1_wizard` / `test_p1_tooltips` /
  `test_ux_desktop_ergonomics` / `test_p1_dedup` : le lecteur statique de
  packs i18n repointé `app.js` → `ui-i18n.js` (le count 4× se fait dans le
  module qui **définit** les packs ; les **rèfs** `t('tip.x')` — dans
  `test_p1_tooltips` — restent lues dans `app.js` qui les **consomme**).

Filet complet : `test_p0_state_i18n_js` (i18n 570/2280 + node ×4), et les 15
Playwright live sur le serveur tournant :
`p8_home` 62/62 · `a11y_foundations` + `a11y_structure` (2 suites a11y) ·
`ux_desktop_ergonomics` 25/25 · `ux_mobile_portrait` 17/17 ·
`eval_mode_header` 18/18 · `smoke_assignments` 30/30 · `p4/p5_filters` 29/29 ·
`p7_eval_exit` 18/18 · `p0_required_fields` 16/16 · `p1_wizard` 24/24 ·
`p1_dedup` 17/17 · `p1_tooltips` 25/25 · `p1_devdocs` 21/21.

**Pitfall documenté pour les 6 slices restantes** : chaque module extrait
doit soit (a) ne **jamais** lire l'état partagé top-level d'`app.js` **au
chargement** (seulement à runtime, dans des callbacks différés) **ou** (b)
déplacer l'état partagé concerné dans un module chargé **avant** lui.
Tous les modules cibles respectent (a) par construction — leur code
load-time est du `addEventListener`/`.onclick` avec callback différé — donc
`app.js` reste chargé en dernier et porte tout l'état partagé. Vérifier à
chaque slice : `node --check` du nouveau module + `test_p0_state_i18n_js`
(auto-couvre le 4×4 + node) + la régression Playwright complète.

## 2026-12-03 — P2.8 (gen 2) audit front : extraire `style.css` + `app.js` de `index.html`

**Tâche 9** (génération 2) du plan front de l'audit réflexif 2026-12-02 —
l'UI reste vanilla (pas de build tool, pas de framework), mais le fichier de
10 129 lignes est scindé en 3 :

- **`static/index.html`** (10 129 → 954 L) : le seul **markup** (views,
  header/nav, `<head>`). Plus AUCUN bloc `<style>` ni `<script>` inline —
  remplacés par `<link rel="stylesheet" href="/static/style.css">` et
  `<script src="/static/app.js"></script>` (après `grid-i18n.js`).
- **`static/style.css`** (1 583 L) : tout le CSS, extraction **byte-exacte**
  de ce qui était entre `<style>`/`</style>`, avec les bannières de section
  de la gen 1 + la CSS MAP.
- **`static/app.js`** (7 593 L) : tout le JS, extraction byte-exacte de ce
  qui était entre `<script>`/`</script>` (i18n 4×570 clés, moteur radial,
  évaluateur, Annoter, SSE…), avec la JS MAP.

Aucun changement de comportement — le contenu est identique à l'octet près
(extraction entre balises, `node --check` OK sur les 2 scripts, i18n 4×4
équilibré 0 mismatch). Service sans modification : `StaticFiles(directory=STATIC_DIR)`
+ middleware no-cache sur `/static/` couvraient déjà `style.css`/`app.js`
(les 3 URLs servies 200, vérifiées par HTTP).

**Tests mis à jour** : 7 lecteurs statiques de `static/index.html` redirigés
vers `static/app.js` (les packs i18n y vivent désormais) —
`test_p0_state_i18n_js.py` (récrite : i18n slice dans `app.js` + `node --check`
des 2 scripts frontend au lieu des blocs inline), `test_p0_required_fields`,
`test_p1_wizard`, `test_p1_tooltips`, `test_p1_devdocs`,
`test_ux_desktop_ergonomics`, `test_p1_dedup`. Bonus : `test_p1_dedup`
vérifiait que `ai.noOpHint` était défini 4× alors que la clé avait été
retirée comme morte le 2026-11-28 (`af6b6f8`) — assertion corrigée
(`rep.levelLbl`=4, `ai.noOpHint`=0) : **le test était rouge avant cette
extraction** (vérifié contre `HEAD`).

Docs : `docs/architecture.md` (table de modules + mermaid + pas-à-pas docs),
`README.md`, `CONTRIBUTING.md` décrivent maintenant la structure à 3 fichiers.

Filet complet vert : `test_p0_state_i18n_js` (i18n 570/2280 + node ×2),
hermétiques (multiuser, media-ownership, mock-LLM E2E 37/37, roster 28/28,
ui-language-prompt), `test_ocr_resnap` 11/11, et les 12 Playwright live
(p0_required_fields 16/16, p1_wizard OK, p1_dedup 17/17, p1_tooltips OK,
p1_devdocs 21/21, ux_desktop_ergonomics 25/25, eval_mode_header 18/18,
smoke_assignments 30/30, p4/p5 filters 29/29, p7_eval_exit 18/18,
ux_mobile_portrait 17/17) sur le serveur tournant.

## 2026-12-03 — P2.8 (gen 1) audit front : organiser `static/index.html` en place

**Tâche 8** du plan front de l'audit réflexif 2026-12-02 (« Le front : 1 fichier
mais organisé ») — génération 1, *sans réordonnancement* (l'ordre CSS est
sémantique : la cascade dépend de cet ordre, cf. les commentaires de
spécificité en ligne) :

- **CSS** : table des matières (20 sections) en tête de `<style>` + bannière
  `═══ CSS · <section> ═══` à chaque début de bloc (HEADER/NAV · AUTH · DIALOGUES ·
  MODAL · LAYOUT · EVALUATEUR accordéon · FORMULAIRES/TABLES · RÔLE · BANNIÈRE IA ·
  TÂCHES · TOAST · SELECTEURS DE NIVEAU · LIGHTBOX · HISTORIQUE · SUJETS · GRILLES ·
  EVALUATEUR plein écran · ANNOTER · IMPRESSION · MENU RADIAL).
- **JS** : carte des sections en tête de `<script>` ; la bannière i18n mal placée
  (avant le bloc AUTH) est repositionnée devant `const I18N={`.
- **Code mort retiré** (vérifié un par un, 0 référence vivante) :
  - commentaire-tombe `.ev-btns` (L1100 : « the old bottom-bar buttons were
    removed 2026-11-27 ») — la règle CSS correspondante avait déjà été retirée,
    seul le commentaire restait ; `test_eval_mode_header` pique `.ev-btns` = 0 ;
  - `ctxAltSync()` / `evalNotesSync()` : 2 no-op « legacy disclosure removed »
    sans le plus petit caller ;
  - `_navHashSeq` : variable « kept for clarity » (0 lecture, 10 écritures
    `=++`), retirée avec ses 10 increments.

Net : +54 lignes (bannières/cartes) − 21 (code mort) sur `index.html`
(10 075 → 10 129 L). Comportement inchangé — filet complet vert :
`test_p0_state_i18n_js` (i18n 570/2280 équilibré, `node --check` OK), 4 suites
hermétiques (multiuser / media-ownership / mock-LLM E2E 37/37 / roster 28/28),
`test_ocr_resnap` 11/11, et les 5 Playwright live (eval-mode-header 18/18,
smoke-assignments 30/30, p4/p5 filters 29/29, p7-eval-exit 18/18) sur le serveur
tournant (`StaticFiles` relit le fichier à chaque demande — le bundle servi
contient bien la carte, vérifié par HTTP). Génération 2 (extraction en
`.css`/`.js` séparés) reste à décider.

## 2026-12-03 — P1 audit qualité code : scinder `_job_events` + `_stage_submission_payloads` (`app/routes_analyze.py`)

Refactorisation du **point 7 (P1.7)** de l'audit qualité code livré le
2026-12-02 : les deux helpers partagés des endpoints long-running dépassaient
~135 lignes et mêlaient plusieurs responsabilités. Découpage sans changer les
contrats publics (les 4 endpoints analyze/evaluate/run-ai/reanalyze appellent
toujours les mêmes noms, routes_jobs importe toujours `_job_events`) :

- **`_stage_submission_payloads` (136 l)** → orchestrateur fin +
  `_stage_oral_media` / `_stage_written_media` (validation & persistance du
  media par mode, même shape de retour `(image_data_urls, image_paths,
  copy_pdf_name, audio_name)` sur les deux branches).
- **`_job_events` (137 l)** → entrée SSE mince + `_sse_event` /
  `_meta_payload` / `_JobEventCtx` (état partagé du stream : job_row,
  stream, status, queue_pos) + `_watch_for_claim` (prélude + attente du
  claim) + `_pump_sse` (pompe des tokens live) + `_rebuild_from_db`
  (rejeu du terminal quand le stream in-mémoire est GC'd > 15 min).

Le comportement est inchangé — la race pré-claim (UI qui ouvre le stream
avant que `run_job` n'ait claimé le job) et le replay du terminal
(stream GC'd) sont tous les deux préservés. Nouveau test hermétique
`tests/test_sse_rebuild.py` (9/9) verrouille le régime
**terminal + pas de stream** (rebuild) via un `TestClient` sur un job
fabriqué à l'état `done` + `jobs.drop_stream(job_id)` ; le régime
live-stream reste couvert par `test_p2_mock_llm_e2e` (37/37). Ruff clean ;
pyright : 17 erreurs pré-existantes inchangées (toutes sur le narrowing
`db.job_get -> dict | None`).

## 2026-12-03 — P1 audit qualité code : squelette commun des runners LLM (`app/jobs.py`)

Refactorisation du **point 6 (P1.6)** de l'audit qualité code livré le
2026-12-02 (plan priorisé P0/P1/P2) : les 5 runners LLM dupliquaient le même
squelette (phase analyzing + cancel-checkpoint, token stream, parsing,
warnings, persistance, `ensure_copy_ocr`, finalize SSE). Extraction :

- **`run_llm_job(job_id, js, spec)` + dataclass `LLMJobSpec`** — le contrat
  commun d'un job LLM : la persistance varie par `mode` (`"grade"` =
  analyze/reanalyze, `"ai"` = run_ai, LAST AI OPINION WINS), le reste est
  partagé. Le contrat SSE (ordre des warnings, `ensure_copy_ocr` dans le
  finalize) est intact.
- **`_stage_submission()`** — staging partagé analyze/evaluate (mêmes
  règles de media : copy+OCR ou transcript, skeleton matrix, phase staging) ;
  **`_messages_from_materials()` / `_transcript_blob()`** — build_messages
  partagé run_ai/reanalyze + shape du `transcript_json` persisté.
- Les runners `_stage_and_run_*` passent de **~450 L à ~170 L** (analyze 41,
  evaluate 23, runai 44, reanalyze 62) ; chaque runner ne garde que sa
  spécificité (contexte du prompt, payload du job, persistance post-LLM).

Filet : `test_p2_mock_llm_e2e.py` 37/37 (contrat SSE piqué par les events),
`test_v5_queue_position.py` 10/10, `test_smoke_assignments.py` 30/30 live sur
serveur redémarré. Docs : `docs/async-jobs.md` (table des parties).

## 2026-12-03 — P1.5 audit qualité code : découpage `app/db.py` par entité (commit `fdd76e4`)

`app/db.py` (1816 L) → paquet `app/db/` par entité (`rubrics.py`, `students.py`,
`assignments.py`, `submissions.py` + ownership media, `analyses.py`,
`annotations.py`, `jobs.py` + settings) ; `db/__init__.py` garde le connecteur
et ré-exporte chaque nom d'entité (aucun call site changé). Le découpage a
aussi corrigé des bugs latents (profondeur d'import relatif, default de
`DB_PATH`, `_remove_orphaned_files` pointant `__file__`).
Filet : ruff + compileall propres, 6 suites in-process CI vertes
(multiuser / media_ownership / mock_llm_e2e / roster_import /
ui_language_prompt / p0_state_i18n_js), scoping live OK (63 élèves / 5 rubriques
sur la vraie DB). Docs : `docs/architecture.md` + `docs/db-schema.md`.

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
