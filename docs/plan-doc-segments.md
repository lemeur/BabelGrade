# Plan — Segments de rôle dans l'extraction du document source

Branch : `feat-doc-segments` (2026-12-24).

## Problème (signalé par tibo)

Pour un sujet dont le document source est une **photo unique** contenant à la
fois le document **et** la consigne (cas « McCartney » : feuille de
compréhension = article + questions/énoncé), le job `doc_extract` produit
**un seul bloc de texte par pièce**. Les rôles sont déclarés **sur la pièce
entière** ([document, instruction]) → le texte intégral est injecté dans le
bloc « document » **et** dans le bloc « instruction » du prompt d'évaluation,
en double. Le texte extrait n'indique nulle part quelle partie est allée où :
ni dans l'œil 👁 du job, ni dans la fiche sujet. Impossible de vérifier le
routing.

**Règle métier (tibo, impérative) : la consigne n'est PAS « les questions
posées ».** C'est **l'énoncé de la tâche** : ce qu'il faut faire + les
indications, contraintes et conseils de production donnés à l'élève (« Rédige
un texte de 150 mots sur… », « Sois attentif à la chronologie », « Utilise des
connecteurs logiques »…). Les questions numérotées d'une feuille de
compréhension font **aussi** partie de la consigne (elles précisent le travail
à réaliser). Toute formulation du prompt « instruction = printed questions »
est à proscrire.

## Scope (minimal, dans l'esprit tibo)

1. **Extraction par segment** : pour une pièce multi-rôles, le LLM découpe le
   texte en **segments étiquetés** (`document` / `instruction` / `eval_notes`),
   verbatim, dans l'ordre de lecture. Le texte complet reste disponible
   (concaténation des segments).
2. **Routage du prompt par rôle** : le bloc « document » ne reçoit que les
   segments `document`, le bloc « instruction » que les segments
   `instruction` (plus le texte tapé du lot, inchangé). Fin de la double
   injection du texte intégral.
3. **Visualisation** : dans l'œil 👁 du job `doc_extract` ET dans le détail du
   sujet (bloc « Document reading / Lecture du document »), le texte extrait
   s'affiche **segment par segment, teinté par rôle** (📚 document / ✏️
   consigne / 📋 repères) : on voit exactement ce qui part dans quel bloc du
   prompt.
4. **Réversibilité** : si la segmentation échoue (LLM non conforme, texte
   non-décomposable), la pièce retombe sur le comportement actuel (texte
   intégral, routé dans tous ses rôles) — jamais de perte de texte.

Hors scope : ajustement manuel segment par segment (futur, optionnel). Les
rôles d'une pièce restent déclarés au niveau de la pièce (lot), comme avant.

## Schéma du cache (form 2, extension additive)

```json
{
  "form": 2,
  "pieces": {
    "dph0": {
      "text": "…texte complet de la pièce (inchangé)…",
      "segments": [
        {"role": "instruction", "text": "…énoncé du travail, verbatim…"},
        {"role": "document",    "text": "…l'article, verbatim…"}
      ],
      "warning": ""
    }
  },
  "sources": ["dph0"], "photo_names": {"dph0": ["pg-….jpg"]},
  "material_fp": 12345, "warnings": [],
  "extracted_at": "…", "model": "…"
}
```

- `segments` **absent** (cachés anciens ou échec de segmentation) ≡ texte
  intégral routé dans tous les rôles déclarés de la pièce (comportement
  Phase-2 actuel). Un cache form-2 sans `segments` reste lisible tel quel.
- La **vérification** de la segmentation est au job, pas au LLM : si
  `segments` est présent mais que sa concaténation (normalisée) ne couvre pas
  le `text` de la pièce, le champ `segments` est **dégagé** (fallback
  intégral) + warning « segmentation not verifiable — the whole text is routed
  to every declared role ». Le `text` lui-même n'est jamais modifié.

## Prompt (`DOC_EXTRACT_SYSTEM_PROMPT`, assess.py)

Ajout au JSON schema de chaque pièce :

```json
"segments": [
  {"role": "document|instruction|eval_notes",
   "text": "string: the VERBATIM contiguous block of this piece's text that
           plays this role, in reading order"}
]
```

Règles (phrasées dans le prompt, FR métier / EN technique) :

- `text` reste la transcription **complète** de la pièce, inchangée.
- `segments` : découper le texte en blocs **contigus, verbatim, sans trou ni
  chevauchement** ; les segments concaténés (espaces normalisés) DOIVENT
  récomposer le `text`. Un segment absent si la pièce ne joue pas ce rôle.
- **Définition de « instruction » (impérative, tibo)** : l'énoncé de la tâche —
  ce que l'élève doit faire + les indications, contraintes et conseils de
  production (ex. « Rédige 150 mots… », « Accorde le texte au sujet »),
  **y compris** les questions numérorées posées sur la feuille. Ce n'est PAS
  l'article / le document de départ.
- **Définition de « document »** : le matériau de départ (article, texte lu,
  récit…) sur lequel porte la production.
- `eval_notes` : repères d'évaluation réservés au professeur (rare sur le
  document source).
- Si le texte ne se découpe PAS proprement (tout est mêlé), renvoyer
  `segments: []` — le texte restera entier dans `text` ; l'application le
  route alors dans tous les rôles déclarés.

## Backend

### jobs.py — `_run_doc_extract`
- Après lecture de la réponse LLM : pour chaque pièce, si `segments` non vide,
  **valider la partition** (normalise = strip + collapse espaces/retours à la
  ligne ; la concat des segments normalisés == `text` normalisé). Non valide →
  `segments` retiré + warning global. Valide → stocké (roles inconnus
  filtrés, segments vides retirés ; si plus aucun segment valide → retiré).
- Le rapport du job (report SSE / result) ajoute par pièce :
  `segments: {"document": n_chars, "instruction": n_chars, …}` — l'œil 👁
  lit ce rapport pour afficher les couleurs sans re-lire le cache.
- Le cache écrit : `out_pieces[pid]` gagne `"segments"` le cas échéant.

### pieces.py
- `piece_text(cache, piece_id)` : **inchangé** (retourne le `text` complet —
  le fallback, le class insight, et toute lecture « tout le texte »).
- Nouveau `piece_segments(cache, piece_id) -> list[{"role","text"}]` : les
  segments validés de la pièce ([] si absent).
- `role_blocks(...)`, branche form-2 (cache_form2) : pour une pièce, au lieu
  d'ajouter `piece_text` au bloc de chaque rôle déclaré, ajouter
  - si `piece_segments` non vide : le segment de chaque rôle **déclaré**
    (segment manquant pour un rôle déclaré = l'intégral `piece_text` +
    warning « piece X has no '<role>' segment — its full text is used »),
  - sinon (pas de segments) : `piece_text` dans chaque rôle déclaré
    (comportement actuel).
  Le reste (form-1, re_read, images) n'est pas touché.

### media.py
- `role_block_text` : inchangé (consomme `role_blocks`).
- `cached_doc_text` : inchangé (texte complet document — l'aperçu « tout »).

### UI (app.js + index.html + ui-i18n.js)
- Nouveau helper `docxSegmentsHtml(cache, piecesRoles)` : pour chaque pièce
  (ordre `cache.sources`), chaque segment du cache **teinté par rôle** :
  bande avec pastille du rôle (labels existants `asg.roleDoc`/
  `asg.roleInstr`/`asg.roleEval`) + `<pre>` du segment verbatim. Pièce sans
  segments → bloc unique neutre (comportement actuel).
- Points d'affichage (les deux, même helper) :
  1. **Fiche sujet** (`asgnDocxWire`, bloc « Document reading ») : remplace le
     `<pre>` du détail par les segments teintés (le texte intégral reste
     accessible via le même helper si pas de segments).
  2. **Œil 👁 du job** (`docxViewerHtml` / `openDocxJob`) : idem.
- i18n : 1 clé ×4 (`td.docxSegments` = « How the AI split the text » / FR
  « Comment l'IA a découpé le texte » / ES / DE). Les labels de rôles
  réutilisent `asg.role*` (existant, ×4).

## Tests

- **mock_llm_server.py** : `build_doc_extract_response` retourne, pour la
  1ʳᵉ pièce, `segments` = [{instruction: « MOCK TASK STATEMENT — … »},
  {document: « MOCK ARTICLE TEXT — … »}] et le `text` = la concaténation
  (cohérent, partition valide). Les autres pièces : `segments: []`.
- **test_doc_extract_cache.py** (in-process CI) :
  - section 11 **modifiée** : cache form-2 multi-rôles avec segments → le
    bloc document ne porte QUE le segment document, l'instruction QUE le
    segment instruction (pas de double injection) ; le texte tapé du lot
    reste préfixé ; eval_notes inchangé ; re_read garde image+texte.
  - nouvelle section 12 : runner `_run_doc_extract` (chat mocké) — cache
    écrit contient `segments` valides ; segments non-valides (trou) →
    dégagés + warning dans le cache + comportement intégral dans `role_blocks`
    (pièce multi-rôles : texte entier dans les 2 blocs).
- **Suite live** `tests/test_doc_segments_ui.py` (nouvelle, CANONICAL) :
  sujet photo (fixture synthétique) + `doc_extract` mocké via le serveur mock
  existant ; ouvrir la fiche sujet → segments teintés visibles (pastille
  consigne + pastille document, textes verbatim) ; ouvrir l'œil 👁 du job
  → segments teintés ; `make e2e` self-check passe (suite ajoutée à
  `CANONICAL` dans `scripts/run_e2e.py`).

## Changelog / docs
- Entrée `docs/changelog.md` (source de vérité vivante) + `docs/userguide.md`
  §9.1.1 (les segments dans la lecture du document : ce que voit l'enseignant
  et ce qui part dans le prompt).
- Chiffre du plan : le prompt de segmentation ne s'applique qu'aux pièces
  photo/pdf (les kind=text/audio n'ont pas de `doc_extract`).
