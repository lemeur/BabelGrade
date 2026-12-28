# Guide utilisateur — BabelGrade

> Corrigez plus rapidement les productions en langues étrangères
> de vos élèves et partagez-leur des conseils adaptés.
> 
> L'interface de BabelGrade et son assistant d'IA vous aident à évaluer
> les productions écrites et orales selon le [CECRL](https://eduscol.education.gouv.fr/6762/cadre-europeen-commun-de-reference-pour-les-langues-cecrl)
> et intègrent les grilles LVA/LVB /120, Bac, BTS Françaises (paramétrable).
> 
> L'interface est en **français, anglais, espagnol et allemand**
> (sélecteur en haut à droite, drapeau 🇫🇷).

Ce guide est organisé par **usage**, écran par écran en suivant le fil
d'une correction type : *évaluer* une production ou une classe, *lire et
affiner* un rapport, *préparer* une séance, *analyser* des résultats,
puis les *références* d'entretien.

---

## 1. L'accueil : ce que vous pouvez faire

BabelGrade tourne en local sur un serveur (ou votre machine locale si elle est suffisamment puissante). Vous vous connectez avec vos
identifiants, puis tout se passe dans l'application web (navigateur).

À l'ouverture, vous arrivez sur l'**accueil** : le menu radial vous permet d'accéder rapidement aux fonctions essentielles.

![Menu d'accueil — BabelGrade](assets/ug-home-radial-annot.png)

**Légende** — 1. *Évaluer* (lancer ou retrouver les anciennes évaluations) · 2. *Préparer*
(définir des sujets, importer des élèves, ...) · 3. Analyser (statistiques et insights sur les élèves, classes et devoirs)
4. Langue de l'interface (utilisée aussi pour les analyses d'IA)

Trois **actions principales** s'offrent à vous (au clic, ou avec les flèches du
clavier + Entrée) :

- **Évaluer** (✍️) : noter la production d'un élève, accéder aux évaluations réalisées.
- **Préparer** (📚) : préparer vos sujets, vos grilles et votre liste d'élèves.
- **Analyser** (📊) : obtenir des informations sur l'évolution d'un élève, sur les résultats du groupe classe sur un devoir.

Le **Mode avancé** (3) repasse à la navigation classique par onglets
(Sujets / Évaluations / Grilles / Élèves / Tâches). Tout ce que vous verrez
ensuite se fait aussi bien depuis le menu rond que depuis les onglets.

---

## 2. Évaluer une production (avec l'IA)

L'action **Évaluer** (✍️) commence par un petit choix :

![Sous-menu Évaluer — BabelGrade](assets/ug-home-radial-eval-annot.png)

**Légende** — 1. *Évaluer* (action sélectionnée) · 2. *Un travail*
(évaluer une production : le sujet le plus récent est pré-sélectionné, on peut
en choisir un autre ou en créer un dans l'Évaluateur) · 3. *Par lot*
(ranger une série de productions sans élève pour les appairer ensuite —
§ 3 « Évaluer une classe par lot »).

**« Un travail »** mène au formulaire **Évaluateur** (§ 4). Vous y déposez le
travail de l'élève, et le bouton principal — **✦ Analyser avec l'IA** — lance
l'analyse : l'IA propose un niveau par critère, avec des exemples cités dans la
copie, et vous corrigez ce que vous voulez. **C'est le cas d'usage usuel** :
vous avez un point de départ sérieux, il reste à le valider.

> **Une autre façon est possible : « ✍️ Évaluer d'abord ».** Vous notez
> vous-même chaque critère, et l'IA donne ensuite un avis (en option) pour
> confirmer votre note ou vous alerter. C'est utile pour trancher a posteriori
> une hésitation.

Dans tous les cas, **l'IA est un conseil, jamais une décision** : votre note
fait toujours foi, et relancer l'IA n'écrase jamais les niveaux que vous avez
saisis.

---

## 3. Évaluer une classe par lot

Quand vous avez une **série de productions** (une classe entière, un devoir
collectif, des copies qui arrivent sans qu'on sache toujours à qui elles
appartiennent), le mode **Évaluer ▸ Par lot** évite de choisir l'élève à
chaque fois : on range les productions dans une classe, l'IA les appaire en
arrière-plan, et on confirme qui a fait quoi quand c'est le moment.

**1 — Démarrer le lot.** Depuis l'accueil, **Évaluer ▸ Par lot** ouvre une
modale : on choisit **un sujet** et **une classe**. Ils restent **verrouillés**
pour toute la session (on ne change plus de sujet/classe pendant le lot) ; on
« Démarre le lot ».

![Démarrer un lot — choix du sujet et de la classe](assets/ug-batch-setup-annot.png)

**Légende** — 1. *Sujet* (verrouillé pour toute la session) · 2. *Classe*
(code de classe, complété depuis la liste des élèves) · 3. *Démarrer le lot*.

**2 — Ranger le travail.** L'Évaluateur (§ 4) affiche une **bande ambrée**
(session de lot) et le bouton passe de « ✦ Analyser avec l'IA » à **« Ajouter au
lot »**. On dépose le travail (photos, texte ou audio) comme à l'habitude —
**sans choisir d'élève** — et on clique : le bouton passe « Ajout au lot en
cours… » pendant le dépôt, puis le travail est rangé dans la classe et le
bouton se libère pour le travail suivant. L'analyse et la tentative
d'appairage se poursuivent **en arrière-plan** : le **chip en haut de page**
suit le dernier travail rangé (position dans la file « ⏳ n°X », horloge,
puis « Analyse IA terminée en N s » quand c'est prêt). Le chip porte une
petite icône **⇱** : en le cliquant on ouvre les **Tâches** avec la
**progression en direct** de ce travail (phases + sortie de l'IA), et le
bouton rouge/vert rappelle l'état. Le média est remis pour ranger le travail
suivant. La session survit au rechargement de la page.

![Session de lot — bande ambrée + « Ajouter au lot »](assets/ug-batch-band-annot.png)

**Légende** — 1. Bande de session de lot (sujet + classe verrouillés) ·
2. « Ajouter au lot » (le travail est rangé sans élève) · 3. L'élève sera
associé ensuite.

**3 — Appairer.** Chaque travail rangé sans élève reste visible dans
**Évaluations** avec une pastille **« En attente d'appairage »** 👤? et le
résultat de l'IA. **✓ Confirmer** l'accepte ; **↪ Changer** ouvre la modale de
la classe — une **liste déroulante filtrée** (tapez quelques lettres du nom,
la liste de la classe se resserre, et on choisit l'élève d'un clic) — pour
choisir l'élève. Le petit **▾** à droite de la boîte est le signe du
dropdown : en le tapant (ou en tapant la boîte, même vide) la liste de la
classe s'ouvre et se **fait défiler** si elle est plus longue que l'écran.
Le choix est enregistré **enseignant** (il prévaut sur la
proposition IA). Trois situations :

- **L'IA a proposé un élève de la classe** → « L'IA propose *Camille* (90 %) —
  nom lu sur la copie ». **✓ Confirmer** l'accepte d'un clic, ou **↪ Changer**
  ouvre la modale (le nom est pré-rempli, vous pouvez en choisir un autre) ;
- **L'IA a lu un nom absent de la classe** → « *Lucie* identifié(e), mais
  absent(e) de la classe ». La modale propose **« Ajouter cet élève à la
  classe »** (nom pré-rempli) : l'élève est créé dans la classe et le travail
  lui est associé ; la liste reste disponible si vous préférez choisir un
  autre élève ;
- **L'IA n'a pas identifié d'élève** → « Élève non identifié(e) ». La modale
  s'ouvre avec un champ vide : saisissez quelques lettres et choisissez dans
  la **liste de la classe** qui se resserre, puis confirmez.

![Pool en attente — confirmer / changer l'élève](assets/ug-batch-match-annot.png)

**Légende** — 1. Pastille « En attente d'appairage » ·
2. Proposition de l'IA (« L'IA propose … », ou « Élève non identifié ») ·
3. **✓ Confirmer** / **↪ Changer** ·
4. Filtre « Sans élève » (n'affiche que le pool en attente).

À retenir :

- **L'appairage est toujours une décision humaine.** L'IA ne lie jamais
  automatiquement sauf quand le nom complet est lisible de façon certaine ;
  sinon elle propose et c'est vous qui tranchez. Jamais de faux-appariement
  automatique.
- **Re-liez quand vous voulez** : on peut corriger l'élève après coup
  (↪ Changer), la soumission reste associée au même sujet et à la même classe.
- Les statistiques de classe (§ 8.2) et l'évolution d'un élève (§ 8.1) sont
  alimentées dès que le travail est appairé.

---

## 4. L'Évaluateur (le formulaire)

L'Évaluateur est un formulaire en **3 étapes**, du haut vers le bas. Chaque
étape s'ouvre en accordéon ; les étapes déjà remplies se marquent d'un ✓.

![Évaluateur — étapes 1 et 2](assets/ug-evaluator-top-annot.png)

**Légende** — 1. L'indicateur des étapes déjà remplies · 2. *Sujet* (choisissez
le sujet enregistré, ou créez-en un nouveau) · 3. *Grille d'évaluation*
(LVA/LVB, Bac, BTS…) — elle est **suggérée automatiquement** depuis le type
du sujet (compréhension/expression × écrit/oral) · 4. *Niveau cible*
(hérité du sujet) · 5. *Niveau spécifique et aménagements* (changer le niveau
pour cet élève, préciser les aménagements) · 6. *Élève*.

![Évaluateur — étape 3 + boutons](assets/ug-evaluator-work-annot.png)

**Légende** — 1. *Travail de l'élève* : photo(s) de la copie manuscrite, du PDF 
rendu par l'élève ou encore du texte collé · 2. **✦ Analyser avec l'IA** · 
3. **✍️ Évaluer d'abord**.

Ce qu'il faut retenir :

- **L'étape 1 « Sujet et grille »** : la grille est choisie **avec** le sujet,
  c'est ici qu'on fixe aussi le niveau ciblé. C'est **le choix le plus
  important** : il fixe la forme du rapport (attestation LVA/LVB, Bac, BTS…).
  Le type du sujet suggère la bonne grille ; vous pouvez la changer.
- **Photo(s) de la copie** : plusieurs pages possibles à ordonner dans l'ordre de lecture ; l'IA les lit
  directement, pas de saisie manuelle. Si une photo est dans le mauvais sens, cliquez dessus puis utilisez
  le bouton ↻ (rotation par pas de 90°) — et ✂ pour recadrer — pour la remettre dans le bon sens avant
  d'envoyer : c'est vous qui décidez de l'orientation (les photos de téléphone arrivent déjà alignées
  sur leur information d'orientation EXIF ; seules les photos dont les pixels sont réellement tournés
  demandent ce coup de ↻).
- **PDF du travail** : si le PDF contient du texte, il complète le texte saisi ;
  s'il est scanné, ses pages sont lues par l'IA.
- **Le contexte du sujet** (consigne, document source, consignes d'évaluation)
  est pré-rempli quand vous choisissez un sujet — il figure aussi dans le
  rapport, sous la carte « Contexte du sujet ».
- **L'élève** : créez-le sur place s'il n'existe pas encore. Changer d'élève
  vide automatiquement son travail (photos, texte, audio).
- Sur **mobile**, « Évaluer d'abord » passe en mode **un critère à l'écran**,
  avec les 6 niveaux en gros boutons explicités pour une saisie rapide.

---

## 5. Le rapport d'évaluation

Quand l'analyse est finie, le rapport s'ouvre dans **Évaluations**.

### 5.1 Après une analyse IA


![Rapport — attestation](assets/ug-report-ai-annot.png)

**Légende** — 1. Synthèse : niveau proposé, score /120, niveau cible ·
2. Un niveau **par critère de la grille officielle**, modifiable, avec les
points · 3. Note sur 20 (classe + voie LVA/LVB).


![Rapport — avis IA, feedback, transcription](assets/ug-report-ai-feedback-annot.png)

**Légende** — 1. Feedback pour l'élève : points forts + axes de progression ·
2. Bouton **↻ Relancer l'IA** (en aveugle, ou au courant de vos niveaux) ·
3. Transcription de la copie (reconnaissance automatique, copiable).

C'est **votre lecture** qui compte : modifiez chaque niveau si vous êtes en
désaccord, le score et la note se recalculent en direct.

**Points ajustables par critère.** Dans la synthèse attestation, chaque
critère affiche ses points officiels : cliquez sur les points pour les
ajuster (un champ de saisie se révèle). La validation est en **temps
réel** : les points saisis doivent rester ≥ au score du niveau choisi et
< au score du niveau suivant — en dehors de la plage, le champ passe en
orange foncé et un message inline l'indique par critère. Changer de
niveau réinitialise les points aux valeurs officielles.

**Note sur 20.** Le repli « Note sur 20 » du rapport (légende 3) se remplit
depuis le sujet si celui-ci a déclaré une **grille de note** (voie
LVA/LVB × Seconde/Première/Terminale, voir § 9.1) : le panneau propose une
**« Indication issue du tableau de conversion »** — la plage /20 officielle
de la bande contenant votre score /120 (ex. 15/120, première LVA → plage
**17–19/20**, bande B1) et une note indicative interpolée dans cette plage
(**17/20** dans l'exemple), le tout calculé à partir de votre score /120.
L'indication est une suggestion d'approche, pas une conversion
automatique : le bouton **Appliquer** est le seul chemin qui remplit le
champ (il n'est jamais pré-rempli tout seul), et le tableau officiel
reste affiché pour que vous fassiez le lien vous-même. Si vous saisissez
une note /20, la pastille comparée au niveau de l'app suit la plage /20
officielle de la bande (ex. 15/20 → A2 pour la grille première LVA).

### 5.2 Après une évaluation enseignant (Évaluer d'abord)


![Rapport enseignant + avis IA](assets/ug-report-teacher-ai-annot.png)

**Légende** — 1. Vos niveaux saisis (modifiables) · 2. *Revoir critère par
critère* (mode Évaluation, § 6) · 3. L'avis IA : où l'IA est d'accord (✓) ou
diverge (≠) · 4. Relancer l'avis IA.

### 5.3 Le rapport oral

Pour les grilles orales, le rapport ajoute la **transcription horodatée**
(corrigible via Annoter, § 7) et les **indicateurs de fluence** mesurés
(mots/minute, pauses, hésitations) :


![Rapport oral — fluence + transcription](assets/ug-report-oral-annot.png)

**Légende** — 1. Bannière *Analyse IA (optionnelle)* : vous avez évalué
d'abord, lancez l'IA quand vous voulez · 2. Fluence mesurée (mots/minute,
pauses, hésitations) · 3. Transcription horodatée (corrigible via Annoter).

Chaque évaluation reste modifiable ensuite : *validée par l'enseignant* est une
pastille, pas un verrou.

---

## 6. Mode Évaluation (critère par critère)

Depuis un rapport, le bouton **Revoir critère par critère** ouvre le mode
Évaluation : un critère à l'écran, les 6 niveaux à choisir.


![Mode Évaluation — un critère à l'écran](assets/ug-eval-criterion-annot.png)

**Légende** — 1. Le critère en cours + le score total /120 · 2. Les 6 niveaux
CEFR en cartes (descripteur + points) · 3. Le descripteur du niveau choisi ·
4. Les autres critères, en bas.

- **Clavier** : `←`/`→` pour changer de niveau · `1–4` pour changer de
  critère · `Échap` pour quitter (une barre vous protège si un niveau reste à
  saisir).
- Le score total se met à jour à chaque choix.
- **Mobile (portrait)** : un critère plein écran, les 6 niveaux en grille de
  gros boutons.


![Mode Évaluation sur mobile](assets/ug-eval-mobile-annot.png)

**Légende** — 1. Grille des niveaux (un critère à la fois) · 2. Descripteur du
niveau choisi.

---

## 7. Annoter (marquer la copie)

Depuis un rapport, l'icône **✏️ Annoter** ouvre la copie en deux panneaux : la
photo à gauche, vos repères à droite. Sélectionnez un passage, attachez-lui un
niveau estimé et une note — il restera relié à sa place exacte dans la photo.


![Annoter — deux panneaux](assets/ug-annotate-annot.png)

**Légende** — 1. Photo de la copie : les lignes détectées sont cliquables, la
sélection surligne le passage · 2. Panneau d'annotation : niveau estimé + note
+ icônes (👍 👎 ⭐…) · 3. **Enregistrer** le repère.

- Vos repères alimentent l'IA au prochain re-lancement — elle les cite.
- La transcription de la copie se lance **automatiquement** après l'analyse IA
  (carte « Transcription de la copie »).
- Pour l'oral : lecture audio synchronisée + transcription corrigible.

---

## 8. Analyser : résultats et évolution

### 8.1 L'évolution d'un élève (📈)


![Statistiques d'un élève](assets/ug-student-stats-annot.png)

**Légende** — 1. Évolution des niveaux dans le temps (écrit/oral ×
compréhension/expression) · 2. Détail par type d'évaluation.

### 8.2 Les résultats d'un sujet (📊)

Depuis la liste des sujets, le bouton **📊** (visible dès que le sujet a
au moins 3 productions) ouvre l'analyse de la classe :


![Statistiques d'un sujet](assets/ug-assignment-stats-annot.png)

**Légende** — 1. Distribution des niveaux **par classe** : un nuage par
critère, avec la moyenne (μ), la médiane et l'écart-type (σ).

En option, un **avis IA de classe** (relançable) résume le niveau de la classe,
son hétérogénéité et ce qui a fonctionné ou non.

---

## 9. Préparer : sujets, élèves, grilles

### 9.1 Les sujets

Un **sujet** regroupe, pour une séance de classe : la consigne, le document
source (texte, PDF, audio ou photos), les consignes d'évaluation et le niveau
cible.


![Liste des sujets](assets/ug-assignments-annot.png)

**Légende** — 1. *Nouveau sujet* · 2. Type d'exercice (compréhension/expression
× écrit/oral) · 3. Ressources jointes · 4. Actions : 📊 stats · 👁 détails ·
▶ utiliser dans l'Évaluateur · ✎ modifier · ✕ supprimer.

- **Le type d'exercice choisit la grille** : quand vous sélectionnez le sujet
  dans l'Évaluateur, le canal (écrit/oral) et la grille LVA/LVB correspondante
  sont proposés d'office.
- Un sujet se crée aussi **directement depuis l'Évaluateur** (bouton ＋
  *Nouveau sujet*) pour une réutilisation ultérieure ; à l'enregistrement, il
  est sélectionné automatiquement et vous restez dans le formulaire.
- Le **📊** ouvre les résultats du sujet (§ 8.2).
- **Grille de note /20** : l'éditeur peut porter la course (LVA/LVB) et la
  classe (Seconde/Première/Terminale) servant à la suggestion de note du
  rapport (§ 5.1). Facultatif — sans grille déclarée, le rapport garde sa
  sélection par soumission.

#### 9.1.1 Les documents du sujet : quoi de quoi, et vers quel bloc

Un sujet peut porter **plusieurs documents** (photos, PDF, audio, texte tapé).
Dans l'éditeur, une **zone unique** « Documents du sujet » les regroupe : on
ajoute des **documents** (+ *Ajouter un document*), et chaque carte de document
porte :

- **un seul format**, choisi par les 4 icônes (les icônes suffisent, pas de
  libellé) :
  - **📷 photo(s)** — le format multi-fichiers : une **zone de dépôt
    pointillée** (« Déposer des photos ») ; on la clique (ou on y glisse des
    fichiers) et les photos s'empilent en **vignettes ordonnées** (numérotées,
    réordonnables ‹ ›, retirables ×, tournables ↻ dans la lightbox) ;
  - **📄 PDF** et **🎧 audio** — un **seul fichier** : la zone de dépôt
    pointillée, puis la fiche du fichier (× pour le retirer ; un nouveau dépôt
    remplace) ;
  - **✍️ texte** — pas de fichier : un simple bloc de **texte tapé** qui
    rejoint le bloc tagué ci-dessous ;
- des **tags de rôle** — *Document*, *Consigne*, *Repères* (plusieurs
  possibles) : ils disent à BabelGrade **dans quel bloc du prompt**
  mettre le texte extrait par l'IA (le bloc « document source », le bloc
  « consigne de l'énoncé » ou les « repères d'évaluation ») ; un nouveau
  fichier déposé est rangé dans le rôle **principal** de la carte (le premier
  coché — *Document* par défaut) ;
- le toggle **Relire l'original** (formats photo/PDF/audio) : à chaque
  évaluation, l'**image brute** est ajoutée au prompt **en plus** du texte
  extrait — utile quand la qualité de la main ou la mise en page compte (la
  class-insight n'a pas de canal image : elle ne lit que le texte).

![Éditeur sujet — documents du sujet](assets/ug-assignment-lots-annot.png)

**Légende** — 1. *Documents du sujet* (une carte par document) · 2. La zone de
dépôt pointillée EST l'affordance d'ajout (cliquer / glisser-déposer — plus de
bouton d'ajout séparé) · 3. *Aucun rôle coché* → le document n'alimentera pas
le prompt · 4. *Relire l'original* : l'image brute est ajoutée au prompt en
plus du texte extrait.

Si un document a des fichiers mais **aucun rôle coché**, il est signalé (warning
ambre) et ne participe **pas** au prompt — c'est le comportement voulu (un
document déposé pour mémoire, sans rôle dans l'évaluation). Un document **sans
fichier** ne contient que du texte tapé. À l'ouverture d'un sujet, BabelGrade
peut **pré-cocher** les rôles que son extraction a suggérés pour les documents
non tagués (badge *classifié par l'IA*) : suggestion seule, vous pouvez tout
décocher et enregistrer.

**Le découpage par rôle (2026-12-24).** Quand une **même feuille** porte
plusieurs rôles — le cas classique : une feuille de compréhension qui
contient à la fois **l'article** (document) et **l'énoncé de la tâche**
(consigne : ce qu'il faut faire, les indications et conseils de
production, y compris les questions posées) — l'IA ne se contente plus
d'extraire un bloc de texte unique : elle **découpe le texte en segments
étiquetés par rôle**, et chaque segment est routé **seulement** vers son
bloc de prompt (le bloc « document source » ne reçoit plus l'énoncé, et
vice-versa). Pour vérifier ce découpage, regardez le **👁 du job
d'extraction** (vue Tâches) ou le bloc « Lecture du document » du détail
du sujet : le texte extrait s'affiche **par segment teinté** — 📚
*Document* (bleu) · ✏️ *Consigne* (ambre) · 📋 *Repères* (violet) — avec
l'indication « Comment l'IA a découpé le texte par rôle ». Si le texte
ne se découpe pas proprement, l'IA ne le force pas : le texte entier est
routé dans chaque bloc déclaré, et un avertissement le signale.

### 9.2 Les élèves


![Liste des élèves](assets/ug-students-annot.png)

**Légende** — 1. *Importer la classe* depuis une photo de la liste des élèves ·
2. Code de classe (suggéré : `AAAA/AA-COLE-CLASSE`, ex. `26/27-LMY-2G1`) ·
3. Actions par élève : 📋 historique · 📈 évolution · ✕ retirer.

- Le **📷 Importer la classe** ouvre une page dédiée (3 étapes : photos →
  lecture → vérification de la liste) — l'entrée existe aussi dans le menu
  radial *Préparer*. La liste lue est conservée si l'on quitte la page : on
  y revient sans relancer la lecture.

- L'élève se crée aussi **à la volée** dans l'Évaluateur.
- Le **code de classe** sert à purger une classe d'un clic (panneau *Purger*)
  et à ranger la liste.
- Chaque élève a son **historique** (📋) et son **évolution** (📈, § 8.1).

### 9.3 Les grilles

Les grilles sont **pré-configurées** (en lecture seule) :

- **Attestation LVA/LVB officielle** : compréhension (écrit & oral), expression
  écrite, expression orale — notée /120, avec conversion en /20 par classe et
  voie.
- **Bac** (écrit / oral) et **BTS** (écrit / oral), plus des grilles génériques
  CEFR.

C'est le choix de grille qui fixe le nombre de critères, la colonne IA et les
seuils de note /20.

---

## 10. Astuces & dépannage

**Astuces**

- **L'IA conseille, vous décidez** : votre note fait foi ; relancer l'IA ne
  modifie jamais les niveaux que vous avez saisis.
- **Une divergence n'est pas une erreur** : l'IA peut être plus généreuse sur
  la dimension communication — lisez sa justification avant de trancher.
- **Un audio long** : la transcription peut prendre le temps de s'écouler ;
  suivez la tâche dans *Tâches en cours* (§ 11) plutôt que d'attendre.
- **Mobile** : sous 760 px, le rapport passe en cartes empilées ; le mode
  critère-par-critère a son mode portrait dédié (§ 6).
- **Langue** : ce que produit l'IA suit la langue de l'interface.

**Dépannage**

| Symptôme | Piste |
|---|---|
| « Tâche en erreur » | Le message est dans *Tâches en cours* (§ 11) ; souvent l'IA indisponible ou un audio illisible. |
| Rapport « squelette » figé | L'évaluation n'a pas abouti — relancez-la. |
| Colonne IA vide | Vérifiez dans *Tâches en cours* que la tâche n'est ni annulée ni en erreur. |
| Lenteur globale | Baissez le nombre de tâches simultanées à 1. |
| Photos dans le mauvais sens | Re-ouvrez le travail (ou recrétez la soumission) et tournez la photo avec le bouton ↻ dans la lightbox ; c'est vous qui décidez de l'orientation. |

---

## 11. Tâches en cours (file de traitement)

Une analyse écrite prend **2 à 4 minutes**, une orale **~5 minutes**
(transcription comprise). L'interface ne se bloque jamais :

- Une pastille **« Analyse IA en cours »** apparaît en haut de l'écran, avec le
  temps écoulé — c'est votre indicateur que la tâche tourne.
- Vous pouvez continuer à travailler : naviguer, préparer un autre sujet, etc.
  L'analyse se poursuit en arrière-plan.
- Quand c'est prêt, la pastille change et le rapport s'ouvre dans
  **Évaluations** (§ 5).

Si vous lancez plusieurs analyses à la fois, ou si vous voulez voir ce qui
tourne en arrière-plan, l'onglet **Tâches** (visible dans le *Mode avancé*) est
le lieu de contrôle.


![Tâches — file de traitement](assets/ug-jobs-annot.png)

**Légende** — 1. Filtres (En attente / En cours / Toutes) · 2. Compteurs en
direct · 3. Phase et durée de chaque tâche · 4. *Suivre* une tâche en direct
(le texte du modèle défile).

À retenir :

- Les traitements (transcription Whisper, lecture des photos, analyse IA)
  tournent **en arrière-plan** : l'interface ne se bloque jamais.
- **1 à 4 tâches simultanées** : le nombre de traitements en parallèle.
- Si le serveur redémarre, les tâches interrompues sont **remises en file
  automatiquement** — rien ne se perd.
- Une tâche en erreur : le message s'affiche ici même ; c'est souvent l'IA qui
  est indisponible, ou un audio illisible.

*Documentation technique (architecture, file de tâches, migrations, README) :
dans la navigation du site, onglets « Architecture », « Async jobs »,
« Migrations », « README ».*

---

## 12. Mises à jour & intégrité de la base

Lorsque vous passez à une version plus récente de BabelGrade, l'application
**vérifie et adapte sa base de données au démarrage** — sans rien perdre de
votre travail. C'est automatique ; voici ce qu'il faut savoir.

**Ce que l'application fait au démarrage**

- Elle contrôle la version du schéma de la base et, si une mise à jour de
  structure est prévue (nouvelle colonne, nouvelle table), elle **prend
  d'abord une copie de sécurité de la base entière** (un *snapshot*) avant de
  s'en servir.
- Elle applique ensuite la migration. Si elle échoue, la base n'a pas été
  modifiée et l'application **refuse de démarrer** plutôt que de tourner sur
  une base à moitié mise à jour.

**Comment vérifier que tout va bien**

Dans le menu **⚙ Données** de l'en-tête, l'entrée **Intégrité de la base**
(« Database integrity ») ouvre un panneau :

- la version du schéma et les migrations appliquées ;
- la liste des copies de sécurité (snapshots) prises automatiquement ;
- le bouton **Vérifier** qui relit toute la base et affiche « Base saine »
  ou détaille les points à examiner ;
- le bouton **Restaurer** sur chaque copie de sécurité : si un jour la base
  se corrompait (coupure électrique pendant une écriture, disque défaillant),
  vous pouvez revenir à l'état exact d'une copie, en un clic confirmé. La base
  actuelle n'est jamais détruite : elle est gardée à côté comme dernier repli.

**Si le démarrage refuse**

L'application qui refuse de démarrer est le bon comportement : c'est le filet
de sécurité qui a détecté un problème plutôt que de le masquer. Vérifiez
d'abord que le volume de la base a assez d'espace libre (les copies de
sécurité y sont stockées), puis relancez. Si le message indique que la base
est *plus récente* que l'application, c'est qu'une base issue d'une version
plus récente a été remontée — installez d'abord la dernière version.

**Quelle base de données ? (SQLite par défaut, PostgreSQL en option)**

BabelGrade s'appuie sur **SQLite** par défaut : un seul fichier, aucune
installation supplémentaire, idéal pour une machine. Le panneau
**Intégrité de la base** affiche le backend actif en haut (SQLite ou
PostgreSQL + version). Pour une installation **mutualisée** (plusieurs
enseignants sur un même serveur), le backend peut être **PostgreSQL** —
le contrat utilisateur (vérification, copies de sécurité, restauration)
reste exactement le même. C'est l'administrateur de l'installation qui
choisit (variable `BABELGRADE_DB_URL` + profil `postgres` du compose) ;
vous n'avez rien à faire de votre côté.