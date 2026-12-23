# BabelGrade — modèle « lots » + 4 bugs (plan)

Contexte : la livraison Lot B (pièces multi-rôles) a été bien accueillie mais Tibo
signale 4 bugs et une refonte : **un seul champ de dépôt de fichiers** (plus trois),
organisé en **lots** que l'utilisateur **tague** (document / consigne / repères),
avec un bouton « ajouter un lot » et une liste des lots déposés avec leurs tags.
Au sein d'un lot, les photos sont ordonnées. Un lot peut aussi être du **texte
tapé** (fichiers OU texte).

## Les 4 bugs → fix
1. **3 champs fichiers → 1 zone « lots »** : refonte UI (Lot B ci-dessous).
   Racine : `asgmf-instr` / `asgmf-doc` / `asgmf-eval` sont 3 mfields avec mode
   photo/pdf ; la section « Pièces » est une annotation à part. → tout est
   remplacé par UNE zone « Lots » (dépôt + tags + add + liste).
2. **▶ de la tâche « lecture de document » qui ne fait rien** : dans la vue
   Tâches, le bouton `▶` d'un job `doc_extract` fini ouvre `followJob` →
   `renderReport` (façonné pour un rapport d'analyse, pas une transcription).
   → remplacer par un **œil** qui lit le cache (form 2) et montre l'état +
   le contenu de la transcription.
3. **Test2 « non traité » + « extraction partielle »** : `asgnDocxWire`
   (app.js ~2249) ne lit que `cache.text` (form 1) ; le cache de Test2 est en
   **form 2** (`cache.pieces`) → `cache.text` vide → « non traité ». Le
   « extraction partielle » est le même artefact d'affichage (le cache est
   complet). → lire `cache.pieces` si `cache.text` est absent.
4. **Édition = champs vides, pas de vignette** : l'éditeur doit afficher les
   **vignettes** des fichiers déjà déposés (comme la visualisation). → la zone
   Lots rend les vignettes des lots existants.

## Modèle de données « lots »
Un sujet = une liste ordonnée de **lots**. Un lot :
```
{
  "id": "l3",                       # id stable côté client
  "roles": ["document"],            # tags (document|instruction|eval_notes)
  "re_read": false,                 # relire l'original (photos/pdf du lot)
  "auto_classified": false,         # badge « classé par l'IA »
  "text": "",                       # texte tapé du lot (facultatif)
  "files": [
     {"kind":"photo","name":"pg-x.jpg"},
     {"kind":"photo","name":"pg-y.jpg"},   # photos ORDONNÉES dans le lot
     {"kind":"pdf","name":"a.pdf","pages":["a_p1.png","a_p2.png"]},
     {"kind":"audio","name":"a.mp3"}
  ]
}
```
Stockage : **nouvelle colonne `lots_json` (migration v8)** — source de
vérité de l'éditeur. Les colonnes physiques par rôle
(`document_photo_names`, `instruction_*`, `document_text`, …) restent
**remplies à partir des lots** à chaque save (miroir pour la rétro-compat) :
le contexte d'évaluation, le nettoyage d'orphelins (`_remove_orphaned_files`)
et l'export dataio lisent ces colonnes → **zéro changement à aval**.

### Dérivation plate (pièces) pour l'aval
Tout le reste du pipeline (prompt `role_blocks`, extraction
`extractable_images`, cache `piece_text`, media, assess) consomme une
**liste plate de pièces** (1 pièce = 1 fichier). `lots_to_pieces(lots)`
platifie : chaque fichier du lot i → pièce `{id:"<lot_id>__f<j>",
kind,name,roles:lot.roles,re_read:lot.re_read}` ; le `text` du lot → pièce
`{id:"<lot_id>__t", kind:"text", text, roles}`. Les ids sont stables (le
fingerprint doc_extract + le cache form-2 s'appuient dessus).

`pieces_from_assignment(a)` : si `lots_json` présente → `lots_to_pieces` ;
sinon si `pieces_json` (v7) → morceaux existants ; sinon dérivation legacy
des colonnes. Rétro-compatible à 100 %.

### Assignation rôle → colonne physique (rôle primaire)
Rôle primaire d'un lot = le premier de [document, instruction, eval_notes]
présent dans `roles` ; défaut `document` (lot non tagué = matériel source).
À chaque save, on reconstruit les colonnes physiques depuis les lots :
photos du lot → `<role>_photo_names`, pdf → `<role>_pdf_name`(+pages),
audio → `document_audio_name`, texte → `<role>_text/instruction/eval_notes`.
Ainsi le contexte d'évaluation + orphelins + export restent exacts.

### Migration (non destructive, au boot / première lecture)
`lots_from_assignment(a)` :
- `lots_json` présente → la parse.
- sinon `pieces_json` présente → **regroupe les pièces par rôle primaire**
  (toutes les pièces [document] → 1 lot document ; [instruction] → 1 lot ;
  [eval_notes] → 1 lot ; pièce multi-rôles → son propre lot) → lots.
- sinon colonnes legacy → dérivation pièces → regroupement → lots.
Aucune réécriture de donnée : les lots sont dérivés à la lecture ; le premier
save de l'enseignant matérialise `lots_json`.

## Lot A — backend (green-gated in-process, mergeable seul)
- Migration v8 : colonne `lots_json TEXT`.
- `app/lots.py` (ou extension pieces.py) : `normalize_lot`, `parse_lots_json`,
  `lots_from_assignment`, `lots_to_pieces`, `lots_primary_role`,
  `materialize_lots` (annotation client + fichiers uploadés → lots_json),
  `lots_to_columns` (lots → colonnes physiques pour le miroir rétro-compat).
- `pieces_from_assignment` préfère `lots` (via `lots_to_pieces`) quand
  `lots_json` est set.
- Routes create/update : accepter `lots` (JSON) + parties multipart
  `lotfile_{i}_{j}` ; matérialiser `lots_json` + remplir les colonnes
  physiques ; GARDER le champ `pieces` (v7) pour que l'ancien UI reste
  fonctionnel tant que le Lot B n'est pas livré.
- `doc_extract` + `chain_doc_extract` + cache : inchangés (consomment la
  liste plate de pièces).
- Tests in-process : suite `test_assignment_lots.py` (create/update via
  lots, dérivation plate, remplissage colonnes, rétro-compat pièces/legacy,
  extraction form-2 via les ids de lots). Boucle 18 + ruff + pytest verts.

## Lot B — UI + 4 bugs (green-gated make e2e + userguide)
- HTML : remplacer `#asgmf-instr/-doc/-eval` + section « Pièces » par UNE
  section **Lots** (`#asg-lots-wrap` / `#asg-lots`) : zone de dépôt unique +
  bouton « Ajouter un lot » + liste des lots (vignettes + cases rôles +
  toggle relire + texte tapé + ×).
- JS : état `ASGN_LOTS` (liste de lots : fichiers File + tags + texte +
  re_read) ; rendu des vignettes (photos) + pdf/audio ; add/remove lot ;
  ordre des photos dans un lot ; pré-remplissage depuis `lots`/`pieces`/
  colonnes ; save (envoie `lots` + `lotfile_{i}_{j}`) ; suggestions IA par
  lot.
- **Bug 3** : `asgnDocxWire` lit `cache.pieces` (form 2) si `cache.text`
  absent (assembler le texte par pièce, dans l'ordre des sources).
- **Bug 2** : vue Tâches — le job `doc_extract` fini : bouton **œil** (pas
  ▶) qui ouvre un panneau avec l'état + le contenu de la transcription
  (lecture du cache form 2, pas `renderReport`).
- **Bug 4** : l'éditeur affiche les vignettes des lots existants.
- i18n ×4 (clés `asg.lot*`), CSS (`.alot`, vignettes), docs/changelog,
  capture userguide.
- Tests live Playwright (refonte de `test_assignment_pieces_ui.py` → lots) +
  CANONICAL lock-step + `make e2e` verte.

## Livrer
1. Lot A : boucle 18 in-process + ruff + pytest → PR → CI → merge.
2. Lot B : `make e2e` + userguide → PR → CI → merge.
3. Restart serveur :8090, vérif live Test2 (form-2 « traité », transcription
   complète) + McCartney + un nouveau sujet créé via lots.

## Risques / garde-fous
- Le miroir colonnes-from-lots doit être **exactly** idempotent : un save
  n'a pas droit de faire « bouger » les noms de fichiers déjà stockés
  (on réutilise les noms servés, on ne re-uploade pas).
- Fingerprint doc_extract stable si le matériel ne change pas (ids de lots
  stables + mêmes noms) → pas de ré-extraction à chaque save cosmétique.
- Multi-rôle : le fichier va dans la colonne du rôle primaire ; le routage
  prompt suit `roles` (pièce plate) — identique au comportement Phase 2.
- Ne jamais faire de vraie capture d'élève en docs publiques.
