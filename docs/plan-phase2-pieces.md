# Plan Phase 2 — Pièces multi-rôle par sujet

Branche : `feat-assignment-pieces` (depuis `main`). Date : 2026-12-22.

## Objectif

Laisser un enseignant composer un sujet à partir de **pièces** (photo, PDF,
texte, audio) et déclarer sur **chacune** ce qu'elle contient (document,
consigne, repères d'évaluation), avec un toggle optionnel **« Relire
l'original »** par pièce. L'extraction IA lit chaque pièce une fois et place
son texte dans le bon bloc du prompt ; les rôles sont ceux déclarés par
l'enseignant (pas ceux devinés par l'IA).

C'est la suite de la Phase 1 (`fix-doc-extract-questions`, PR #14/#15) : le
repli `instruction → text` du cache devient obsolète quand chaque bucket du
cache porte un rôle explicite lu par son bloc de prompt.

## Décisions verrouillées (validées par tibo, 2026-12-22)

1. **« Relire l'original » = par pièce** (propriété de la pièce, pas de
   l'évaluation).
2. **Pièce sans case cochée** → auto-classification IA dans les 3 buckets +
   **warning** visible (le routage effectif reste celui déclaré / suggéré,
   jamais un champ mort).
3. **Migration v7** autorisée.
4. **2 lots** : A = backend (+ tests), B = UI + docs (+ e2e + PR/merge).

## Points tranchés (confirmés par tibo, 2026-12-22)

- **Stockage = colonne `assignments.pieces_json`** (JSON), pas de table
  `assignment_pieces`. Hérite du scoping owner, export/import et cascade de
  suppression. Le mapping legacy est **zéro-risque** : si `pieces_json` est
  NULL, les pièces sont **dérivées à la lecture** des colonnes actuelles ;
  le premier enregistrement enseignant écrit `pieces_json`. Migration
  purement additive (ADD COLUMN) → pas de snapshot requis.
- **Relire l'original ON → l'image brute SEULE** dans le prompt (le texte
  cache de cette pièce est exclu, pas de doublon).
- **Les champs tapés `instruction` + `eval_notes` restent tels quels** dans
  le formulaire (consigne / repères « principaux ») ; les pièces sont la
  liste de pièces jointes autour ; le texte document tapé devient une pièce
  de `kind=texte`.
- **Le flux ad-hoc (card-1, sans sujet) ne change pas** : pas de cache,
  images brutes à chaque fois = comportement « relire l'original » déjà
  présent.

## Modèle de données

### Colonne `pieces_json` (migration v7)

Une liste ordonnée de pièces. Chaque pièce :

```json
{
  "id": "p1",                       // identifiant stable (uuid court)
  "kind": "photo",                  // photo | pdf | text | audio
  "roles": ["document"],            // subset de {document, instruction,
                                     //            eval_notes}
  "re_read": false,                 // true = relire l'original à chaque éval
  "name": "mc1.jpg",                // nom de fichier (photo/pdf/audio)
  "text": "",                       // contenu tapé (kind=texte)
  "auto_classified": false          // true = rôles devinés par l'IA (warning)
}
```

Règles :
- `roles` vide → la pièce n'entre dans aucun bloc du prompt (elle existe mais
  est inerte) ; l'UI propose l'auto-classification.
- `re_read` n'a de sens que pour `kind ∈ {photo, pdf}` (audio = toujours
  transcrit ; texte = toujours lu).
- L'ordre de la liste = l'ordre de lecture dans le prompt.

### Dérivation legacy (si `pieces_json` est NULL)

À la lecture, si `pieces_json` est absent, on reconstruit la liste de pièces
depuis les colonnes historiques, **sans écrire** :

- `document_photo_names`  → pièces `kind=photo, roles=[document]`
- `document_pdf_name` / `document_pdf_page_names` → pièce(s) `kind=pdf,
  roles=[document]`
- `document_audio_name`   → pièce `kind=audio, roles=[document]`
- `document_text` (non vide) → pièce `kind=text, roles=[document]`
- `instruction_photo_names` → pièces `kind=photo, roles=[instruction]`
- `instruction_pdf_name`    → pièce `kind=pdf, roles=[instruction]`
- `eval_notes_pdf_name` / `eval_notes_pdf_page_names` → pièce(s)
  `kind=pdf, roles=[eval_notes]`
- `eval_notes_photo_names`  → pièces `kind=photo, roles=[eval_notes]`

`re_read` hérite de `doc_view_mode` : si `doc_view_mode == "photos"`,
`re_read=true` sur les pièces de rôle `document`.

Ce mapping est déterministe et sans perte : il reproduit exactement
l'assemblage du prompt actuel. Le **premier PUT d'enseignant** (ajout /
retrait / édition de rôle / toggle) matérialise `pieces_json`.

### Fingerprint du matériau

`doc_material_fingerprint` est recalculé sur l'ensemble des pièces
(photo/pdf + leurs noms + ordre + rôles). Si le fingerprint du cache ne
correspond plus, le job `doc_extract` relance l'extraction (idempotent).

## Extraction (job `doc_extract` révisé)

Un **seul pass vision** sur toutes les pièces `photo` / `pdf` (pages) du
sujet. Réponse JSON par pièce :

```json
{
  "pieces": {
    "p1": {"text": "...", "roles": ["document"], "warning": null}
  },
  "warnings": ["..."]
}
```

- **Routage = rôles déclarés** (données enseignant). La suggestion de rôles
  par l'IA n'est qu'un **pré-remplissage UI** pour les pièces non cochées :
  le champ `auto_classified` est posé et le warning « classifié par l'IA »
  est affiché. Cocher / décocher un rôle en UI ne relance jamais l'extraction
  (le texte extrait par pièce est indépendant du rôle).
- **Pièce avec `re_read=true`** : le texte extrait est **exclu** du bloc du
  prompt de cette pièce (l'image brute est envoyée à la place). Le texte reste
  en cache (exploitable par la class-insight, qui n'a pas de canal image).
- **Cache legacy** (forme `{text, instruction, ...}`) : toujours lisible via
  le repli Phase 1 (`media.cached_doc_text`). Un sujet legacy non ré-extrait
  continue de fonctionner ; dès que l'enseignant enregistre ses pièces, le
  fingerprint diverge et la ré-extraction se déclenche.

Cache résultant (nouvelle forme) :

```json
{
  "form": 2,
  "pieces": {"p1": {"text": "..."}, ...},
  "sources": ["p1", "p2"],
  "photo_names": {"p1": ["mc1.jpg"]},
  "material_fp": "...",
  "warnings": [...],
  "extracted_at": "iso",
  "model": "..."
}
```

Le champ `form` (1 = legacy, 2 = pièces) permet aux lecteurs de choisir le
chemin. Les lecteurs tolèrent les deux.

## Assemblage du prompt (media.py + assess.py)

Les trois blocs se remplissent **par rôle** :

- **INSTRUCTION** = champ tapé `instruction` + textes des pièces
  `roles ∋ instruction` (et leurs images si `re_read`).
- **DOCUMENT** = texte des pièces `kind=text roles ∋ document` + textes
  cache des pièces photo/pdf `roles ∋ document` (sauf `re_read` → image).
- **EVALUATION INSTRUCTIONS (repères)** = champ tapé `eval_notes` + textes
  des pièces `roles ∋ eval_notes` (et leurs images si `re_read`).

Règles :
- `re_read=true` → l'image brute va dans TASK MATERIALS et le texte cache de
  cette pièce est **exclu** de ce bloc.
- Pas de cache pour une pièce → repli sur l'original + warning « pas de texte
  extrait pour cette pièce ».
- **Class-insight** : lit tout le texte cache (pas de canal image) quel que
  soit `re_read`.
- `doc_view_mode` devient **obsolète** : le toggle par pièce le remplace.
  La colonne est conservée (lecture seule), la radio `text|photos` et son
  endpoint sont retirés au lot B.

## Lots

### Lot A — backend

1. **Migration v7** : `assignments.pieces_json` (ADD COLUMN) + `schema_spec`.
2. **`app/pieces.py`** : shape de pièce, `get_pieces(assignment)` avec
   dérivation legacy, `fingerprint(pieces)`, `resolve(pieces, cache)` →
   blocs par rôle.
3. **Job `doc_extract` révisé** : 1 pass vision, sortie par pièce, rôles
   suggérés, compat cache legacy.
4. **Assemblage `media.py` + class-insight `assess.py`** : remplissage par
   rôle + gestion `re_read`.
5. **Routes create/update** : accepte les pièces + mapping legacy ;
   `dataio` export/import de `pieces_json`.
6. **Mock LLM** enrichi (sortie par pièce) + **tests** : suite `doc_extract`
   étendue, suite assemblage par rôle, suite dérivation legacy, test migration
   v7.

### Lot B — UI + docs

1. **Section Pièces** dans l'éditeur sujet : rangées (📷📄✏️🎧) + ajout,
   cases rôles, toggle re-read, réordonnancement, ✕.
2. **Bloc ambre par pièce** + badge « classifié par l'IA » si
   `auto_classified`.
3. **Retrait** radio `text|photos` + endpoint `doc-view-mode`.
4. **Mapping** « Enregistrer en sujet » ad-hoc → pièces.
5. **i18n ×4** (nouvelles clés) + suite Playwright live (+ CANONICAL).
6. **userguide** (nouvelle section « Composer un sujet à partir de pièces ») +
   **changelog** + `make e2e`.
7. **PR + merge** + serveur redémarré + vérif live du sujet 320.

## Vérifications

- Boucle in-process (18 suites) + ruff verts avant chaque PR.
- `test_doc_extract_cache.py` : checks de ré-extraction par pièce, routage par
  rôle, `re_read`, dérivation legacy, compat cache form 1/2.
- UI live desktop (1440) + mobile (390) : photo visible, rôles cochables,
  re-read, badge auto-classifié.
- Sujet 320 (McCartney) : après ré-extraction, les 6 questions tombent dans
  `text` du rôle document (ou instruction, selon rôles déclarés) et
  réapparaissent dans le prompt d'évaluation + class-insight.
