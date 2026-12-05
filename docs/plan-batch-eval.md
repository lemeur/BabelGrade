# Plan — Mode « Évaluer par lot » (branch `batch-eval`)

Demande tibo (2026-12-05). Un enseignant envoie des productions **à l'avance**
(smartphone, sur le terrain), laisse BabelGrade faire tout le travail en
arrière-plan (OCR / transcription / analyse IA / appairage élève), et revient
plus tard finaliser. Ce document fige la spec + le design + la découpage en
lots avant de coder.

## 1. Problème & workflow cible

**Problème.** Le flux actuel (Évaluer ▸ Sur sujet / Directe) exige que
l'élève soit connu *avant* la soumission. Or un enseignant qui ramasse les
copies le jour J (ou qui enregistre les oraux) ne sait pas toujours *à qui*
appartient chaque production. Il voudrait tout de même lancer le pipeline (OCR,
transcription, analyse IA) dès que possible, et n'associer chaque production à
un élève qu'au retour, en s'appuyant sur ce que l'IA a pu déduire.

**Workflow cible (smartphone).**

1. Évaluer ▸ **Par lot**.
2. Choisir un **sujet** (assignment) + une **classe**. Les deux sont requis et
   *verrouillés pour la session de lot* — ce sont les clés de « bien ranger ».
3. « Nouveau travail » → 1+ photos (écrit) **ou** 1 audio (oral) → **Valider**.
   BabelGrade :
   - enregistre le travail comme une **évaluation sans élève**, rattachée à la
     classe (`student_id = NULL`, `classroom` mémorisé) ;
   - lance le pipeline complet en arrière-plan : OCR / transcription →
     **analyse IA (Proof Matrix)** → **tentative d'appairage à l'élève**.
4. L'enseignant passe au travail suivant (sujet + classe conservés, seul le
   média change). Il peut fermer l'app — tout se poursuit en jobs.
5. **Au retour** : Évaluations → filtre / pastille **« En attente
   d'appairage »** (pas d'élève + ce sujet + cette classe). Chaque ligne
   affiche la proposition IA (élève suggéré + confiance + indices) avec
   **Confirmer** / **Changer d'élève**. Une fois apparié, la correction suit le
   flux normal (Mode Évaluation, attestation, note /20).

> Renommage du menu radial : la sous-couronne Évaluer passe de
> `[Sur sujet, Directe, Historique]` à `[Sur sujet, **Par lot**, Historique]`.
> « Par lot » **remplace** « Directe ». (Valider le libellé final avec tibo.)

## 2. Décisions validées (clarify 2026-12-05)

| Point | Décision |
|---|---|
| Déduction élève | **Heuristique d'abord, appel IA seulement si ambigu.** On extrait le nom candidat (haut de la photo / début de transcription / nom du fichier audio) ; si 0 ou ≥2 correspondances dans la classe → petit appel IA dédié qui disambigue. |
| Ce qui part tout de suite | **Tout** : OCR / transcription + analyse IA (Proof Matrix) + appairage. L'enseignant revient finaliser / corriger uniquement. |
| Vue « en attente » | **Un filtre / pastille sur la liste Évaluations existante** (pas d'écran dédié, pas d'entrée de menu). |

## 3. Contraintes & invariants (à ne pas casser)

- `student_id` est déjà **nullable** (FK `ON DELETE SET NULL`) — une évaluation
  sans élève est donc déjà représentable ; on n'invente pas de pseudo-élève.
- **La preuve verbatim est le contrat cœur** de l'app (Proof Matrix) —
  l'appairage ne touche JAMAIS à la matrice / au niveau ; il écrit seulement
  `student_id` (+ le `student_match_json` d'audit).
- `ui_language` pilote la langue de sortie IA sur *chaque* chemin de
  génération d'IA → l'appairage (quand il appelle le LLM) doit la transmettre.
- Les 4 grilles LVA/LVB restent la référence de notation ; rien n'est
  auto-noté ici — l'appairage est une *recommandation* confirmable.
- i18n : chaque nouvelle clé de UI = **4×** (en/fr/es/de). Vérifier le key-diff.
- Migration **additive** (ADD COLUMN) → pas de snapshot requis, mais doit
  passer par le registre versionné (`MIGRATIONS`, `SCHEMA_VERSION`).
- Les captures publiques ne montrent JAMAIS de vraie copie d'élève (fixture
  synthétique uniquement).

## 4. Modèle de données (additif)

`submissions` gagne **2 colonnes** (migration v2, additive) :

- `classroom TEXT` — la classe de rattachement, même quand `student_id` est
  NULL. C'est ce qui permet de « bien ranger » et de filtrer par classe sans
  élève. (Dénormé par design : la classe d'origine est figée au moment du
  lot ; si un élève change de classe, c'est l'enseignant qui tranche.)
- `student_match_json TEXT` — l'audit de l'appairage :
  ```json
  {
    "status": "matched" | "suggested" | "unmatched" | "ambiguous",
    "method": "heuristic" | "llm" | "teacher",
    "confidence": 0.0-1.0,
    "candidate_name": "Camille Blanc",
    "suggested_student_id": 12,
    "alternatives": [{"name":"...","student_id":13,"score":0.4}, ...],
    "evidence": "nom lisible en haut de la page 1 / 2e ligne de transcription / nom du fichier audio",
    "matched_at": "2026-12-05T10:00:00+00:00",
    "matched_by": "ai" | "teacher"
  }
  ```

Aucune autre table n'est modifiée. `analyses` reste ce qu'il est.

## 5. Backend

### 5.1 Migration v2 (`app/db/migrations.py`)
- Ajouter `Migration(2, "batch-eval-classroom-and-match", _apply_v2)` (additive).
- `_apply_v2` : `ALTER TABLE submissions ADD COLUMN classroom TEXT` +
  `ADD COLUMN student_match_json TEXT` (idempotent : vérifier existence via
  `PRAGMA table_info` avant chaque ALTER).

### 5.2 CRUD (`app/db/submissions.py`)
- `create_submission(...)`: accepter `classroom` et `student_match` (json).
- `update_submission(...)`: idem.
- `get_submission(...)`: parser `student_match_json` → `d["student_match"]`.
- `list_submissions(...)`: filtre `unmatched` (bool) = `student_id IS NULL AND
  student_match_json NOT NULL` (ou simplement `student_id IS NULL`) ;
  JOIN students pour exposer la classe.

### 5.3 `app/matching.py` (nouveau)
- `heuristic_match(sub_id) -> dict` :
  1. **Écrit** : lire le 1ᵉʳ segment de texte OCR (les 1-2 premières lignes)
     et chercher un nom (prénom+nom) dans le répertoire de la classe.
  2. **Oral** : lire les ~6 premières secondes de transcription (ou la 1ʳᵉ
     phrase) — les élèves se présentent souvent.
  3. **Nom de fichier** : le nom *d'origine* de l'upload (avant le renommage
     uuid) si conservé.
  - Retour : 0 / 1 / ≥2 candidats + score.
- `llm_disambiguate(sub_id, candidates) -> dict` :
  - **Uniquement si 0 ou ≥2** candidats.
  - Petit appel LLM dédié (pas le prompt d'analyse) : reçoit la classe (noms),
    l'extrait (haut photo / début transcription), le nom fichier ; renvoie le
    candidat le plus probable + confiance + 2-3 alternatifs + un `evidence`.
  - Respecte `ui_language`. `thinking_budget` modeste (le but = identifier,
    pas analyser).
- `run_student_matching(sub_id) -> dict` : orchestre heuristique → (si ambigu)
  LLM ; écrit `student_match_json` et, si `status == "matched"` ET confiance
  élevée, **met `student_id`**. En cas d'erreur, l'appairage échoue *sans*
  faire échouer l'analyse (jamais de `raise` qui casse le job d'analyse).

### 5.4 Job « match » + enchaînement (`app/jobs.py`)
- Nouveau `job_kind = "match"` (runner `_run_match`) : exécute
  `run_student_matching(sub_id)`.
- **Enchaînement** : à la fin du job `analyze` (après `ensure_copy_ocr`), si la
  soumission n'a pas d'élève → enqueuer le job `match`. Idempotent (pas de job
  `match` déjà en cours/terminé). L'appairage a donc accès au texte OCR
  *final* et à la transcription.
- Le job `match` est léger (pas de LLM si l'heuristique tranche) → ne bloque
  pas la file.

### 5.5 Endpoints (`routes_analyses.py` / `routes_analyze.py`)
- `POST /api/analyze/batch` (ou param `mode=batch` sur `/api/analyze` — **à
  trancher**) : comme `/api/analyze` mais `student_id` FORCÉ à NULL, exige
  `classroom`, `assignment_id` requis. Réutilise `_stage_submission_payloads`.
- `PUT /api/submissions/{id}/match` : `{student_id?, classroom?}` —
  **confirm** (valide la suggestion) / **change** (autre élève). Écrase
  `student_id` + `student_match` (`matched_by: "teacher"`, `status:"matched"`).
- `GET /api/analyses?...&unmatched=1` : liste filtrée (pas d'élève).

## 6. Frontend

### 6.1 Menu radial (`static/ui-radial.js`)
- Sous-couronne Évaluer : remplacer `{id:'direct', …goEvaluateSub('direct')}`
  par `{id:'batch', ico:'📦', i18n:'home.evBatch', go:()=>goEvaluateBatch()}`.
- i18n `home.evBatch` ×4 (FR « Par lot », EN « Batch », ES « Por lot », DE
  « Stapelweise »). Retirer `home.evDirect` si plus utilisé (vérifier).

### 6.2 Flux lot (`app.js` / `ui-evaluator.js`)
- `goEvaluateBatch()` : ouvre l'évaluateur, verrouille la *session de lot* :
  - une bande « **Session de lot** » : sujet + classe affichés, **non
    modifiables** tant que la session est active (bouton « Terminer le lot »
    qui réactive l'édition classique).
  - l'étape **Élève** est *contournée* (pas d'obligation) : l'enseignant ne
    sélectionne aucun élève. Le travail est enregistré avec `classroom`.
  - après chaque « Valider », le formulaire de travail (photos / audio) est
    **remisé** (pas le sujet / la classe) → l'enseignant passe au suivant.
  - `wizFilled()[1]` (l'étape « Élève & niveau ») doit rester **verte sans
    élève** en mode lot (le niveau hérité du sujet suffit) — cohérent avec le
    fix 2026-12-05 (le vert ne doit PAS venir du niveau hérité *hors* mode
    lot ; en lot, l'absence d'élève est *attendue*).
- Le `POST` part vers `/api/analyze/batch` (ou `/api/analyze?mode=batch`).

### 6.3 Liste Évaluations (`static/ui-history.js`)
- Nouvelle pastille **« En attente d'appairage »** : `student_id == null` et
  `student_match` présent. Badge `👤?` + tooltip.
- Filtre dédié (toggle) : « Sans élève / en attente d'appairage » (joint aux
  filtres nom / classe / sujet existants, AND-combiné).
- Sur chaque ligne appariée-par-IA : afficher la **proposition** (élève
  suggéré + indice) + boutons **✓ Confirmer** / **↪ Changer** (modale de
  sélection parmi la classe). « Changer » → `PUT /match` avec le nouvel
  `student_id`.
- Mobile : même contrat sur les `.hcard`.

## 7. Découpage en lots (un commit vérifié par lot)

- **Lot A — DB** : migration v2 + CRUD `classroom` / `student_match` + filtres.
  Test in-process (create / update / get / list unmatched).
- **Lot B — Matching** : `app/matching.py` (heuristique + LLM) + job `match` +
  enchaînement post-analyse. Test in-process avec LLM mocké (heuristique seule
  + chemin ambigu → LLM).
- **Lot C — Endpoints** : `POST /api/analyze/batch` +
  `PUT /api/submissions/{id}/match` + `?unmatched=1`. Test in-process
  (mock LLM) + vérif scoping multi-user.
- **Lot D — UI lot** : radial « Par lot » + session de lot + `wizFilled` +
  remontée `/analyze/batch`. Test Playwright live (menu, session, upload
  répété, vert sans élève).
- **Lot E — UI attente** : pastilles + filtre + confirmer / changer. Test
  Playwright live.
- **Lot F — Qualité** : i18n 4×4, `make e2e`, changelog, userguide (nouvelle
  section « Évaluer par lot »), commit final + tag si tibo OK.

## 8. Risques & points d'attention

- **Faux positif d'appairage** → le nom est écrit sur la copie mais *différent
  de l'état civil* (surnom, orthographe approximative). L'heuristique doit
  être *conservatrice* (exiger un match quasi-exact de prénom+nom) et ne
  jamais *forcer* un élève : en cas de doute, `status="suggested"` et l'enseignant
  tranche. Confiance affichée, jamais de sur-automatisation.
- **Privacy** : l'appairage lit le nom sur la copie → c'est de la donnée
  élève. Elle reste dans `student_match_json` (owner-scopé, `/api/files`
  n'expose rien de plus). Pas de log détaillé.
- **Idempotence de l'enchaînement** : ne pas relancer un job `match` déjà fait
  ; ne pas re-écraser un appairage confirmé par l'enseignant par une
  re-analyse (garder `matched_by:"teacher"`).
- **i18n au retir** : si on supprime `home.evDirect`, vérifier qu'aucun autre
  site ne l'utilise (le key-diff 4×4 + `node --check` +
  `tests/test_p0_state_i18n_js.py`).

## 9. Ouvertures / à trancher avec tibo

- Libellé exact du radial (« Par lot » vs « Lot » vs « Batch ») — i18n 4×.
- `POST /api/analyze/batch` distinct vs param `mode=batch` (préférence API).
- Seuil de confiance auto-match (défaut : ne JAMAIS auto-assigner ; toujours
  laisser confirmer — tibo valide ?).
