# Nouveautés version 5 (décembre 2026) — demandes des analystes Risques

Fichiers modifiés : `bilan_grid/grid.js`, `bilan_grid/index.html`, `signes.py`, `bilan_view.py`, `app.py`. Nouveau : `crf_groupe.py`, `version.py` / `MANIFEST.json` (contrôle des fichiers déployés).

### 1. Vérification exercice par exercice (Actif, Passif, TCR)
- Liste déroulante **Exercice** dans la barre d'onglets : le tableau n'affiche que l'exercice choisi (le plus récent par défaut),
  pour le comparer à la liasse. Case **Afficher N-1** pour ajouter l'exercice précédent si besoin.
- Le bouton **📄 Liasse PDF** ouvre directement la liasse de l'exercice choisi ; les indicateurs du haut suivent l'exercice.
- Les calculs et contrôles inter-exercices restent faits sur tous les exercices (onglet Contrôles inchangé).

### 2. Valeurs négatives
- Lecture : `-1 234`, `−1 234` (signe typographique), `(1 234)` et `1 234-` donnent -1 234 (liasse et saisie dans la grille).
- Affichage : toujours avec le signe « - », jamais de parenthèses.
- Calcul : un négatif garde son signe et les formules ne changent pas (résultat, report à nouveau, variation des stocks…).
  Une perte « -X » imprimée au crédit reste -X au crédit (plus de déplacement vers le débit) et n'est plus signalée « mauvais côté ».
- Exceptions (postes toujours positifs) : le « - » d'écriture d'une charge ou d'un amortissement est retiré ; un négatif sur une
  dette, une provision, le capital ou un net d'actif est corrigé et signalé **« à confirmer »** dans le bandeau « Signes des montants ».
  Pour garder la valeur lue, l'analyste corrige la cellule (motif obligatoire) : une cellule corrigée n'est plus jamais retouchée.

### 3. CRF groupe (étape 5 « Excel V20 & CRF », bilan validé)
1. L'analyste télécharge le CRF du client depuis l'outil CRF du groupe (feuille « Calculation Sheet », 3 exercices, le plus récent à gauche).
2. Il le charge dans YaRisk : les 3 emplacements (N, N-1, N-2) sont lus avec leur exercice et leur état (vide / rempli).
3. Il choisit le ou les exercices à intégrer ; YaRisk vérifie qu'ils tombent dans le bon emplacement (ex. CRF avec 2024 en N-1 :
   2025 va en N, 2022 est refusé). Les données de l'exercice (dates, consolidation, norme, opinion d'audit) sont pré-remplies et modifiables.
4. Aperçu des montants (Million DZD, règle et niveau « confirmé » / « à valider Risques ») puis **Remplir le CRF** et téléchargement.

YaRisk écrit seulement les métadonnées d'exercice et les postes financiers de base, repérés par leur **tag** (`crf_groupe.TAG_RULES`,
règles recalées sur un CRF réel saisi par un analyste) ; jamais les données contrepartie, les totaux (formules du CRF),
les ratios, le questionnaire Leveraged ni les commentaires. Une cellule qui contient une formule n'est jamais écrasée.
Le fichier est marqué « recalcul à l'ouverture » : l'ouvrir dans Excel avant de le charger dans l'outil groupe.

**Remplacement d'un exercice déjà rempli** : réservé aux identifiants listés dans `habilitations.json` à la racine des données
(`{"crf_remplacement": ["identifiant1", "identifiant2"]}`), avec un motif obligatoire. POC sans authentification : l'identifiant est
déclaratif ; en production, il viendra du SSO. Journal : `dossiers/<NIF>/<dossier>/crf/journal.json` (exercices, utilisateur, motif,
cellules écrites, anciennes valeurs) et fichiers produits dans `crf/`.

**À compléter avec les exports réels** (vide et partiellement rempli) : vérifier les tags et la conservation des commentaires / protections,
puis ajuster `TAG_RULES` après validation des Risques (dividendes, provisions, intérêts versés, équilibrage de trésorerie).

# Ya-Risk — POC de bout en bout

PDF des liasses → extraction Qwen (moteur V29d) → Bilan Actif / Passif / TCR (corrections avec recalcul en direct) → validation → Excel ANALYSTE V20.

## Contenu

| Fichier | Rôle |
|---|---|
| `app.py`, `app.sh`, `requirements.txt` | Interface web Streamlit (parcours guidé en 5 étapes) |
| `bilan_view.py` | Schéma Actif/Passif/TCR, formules V20, consolidation multi-exercices, contrôles |
| `bilan_grid/` | Grille de type Excel (saisie, recalcul pendant la frappe, anomalies) |
| `bilan_grid/wb_engine.js` | Moteur de formules Excel dans le navigateur (feuilles Saisie et Etatsfin) |
| `bilan_grid/model_saisie.js` | Formules, styles et cellules de saisie du modèle ANALYSTE V20 (généré) |
| `saisie_model.py` | Saisies analyste Saisie / Etatsfin, écritures reportées dans l'Excel |
| `tools/build_saisie_model.py` | Régénère `model_saisie.js` et `crf_template.xlsx` si un modèle Excel change |
| `tools/crf_mapping.py` | Correspondance rubriques CRF ↔ liasse (Actif / Passif / TCR), modifiable |
| `bilan_grid/crf_template.xlsx` | Feuilles CRF préparées (ajoutées par le worker à l'Excel généré) |
| `notebook/cellule_19_worker_yarisk.py` | Cellule à coller à la fin du notebook V29d : le « worker » GPU |

## 1. Un répertoire partagé

L'appli et le notebook doivent voir **le même dossier**. Sur Domino : le Dataset `/domino/datasets/local/YaRisk/yarisk_app`
(fixé par `app.sh` et par la cellule 0 du notebook).

## 2. Notebook V29d (GPU) : le moteur

1. Ajouter en tout début de notebook une **cellule 0** :

```python
import os
os.environ["YARISK_APP_ROOT"]   = "/domino/datasets/local/YaRisk/yarisk_app"        # dossier partagé avec l'appli
os.environ["YARISK_INPUT_DIR"]  = "/domino/datasets/local/YaRisk/yarisk_app/_vide"  # vide : aucun traitement « batch »
os.environ["YARISK_OUTPUT_DIR"] = "/domino/datasets/local/YaRisk/yarisk_app/_v29d"  # sorties techniques V29d
os.makedirs(os.environ["YARISK_INPUT_DIR"], exist_ok=True)
```

2. Exécuter les cellules 1 à 17 (chargement de Qwen et des fonctions ; les boucles batch ne trouvent rien à traiter).
3. Coller puis exécuter `cellule_19_worker_yarisk.py` en dernière cellule. Elle tourne en continu et affiche
   « Worker Ya-Risk démarré ». Pour l'arrêter, utiliser le bouton **Interrupt**.

Le worker reprend **la logique de la cellule 11 sans modification** (classification, lecture ACTIF/PASSIF/TCR,
double lecture TCR, identité, contrôles). Il publie sa progression, puis génère l'Excel V20 avec `build_client_excel`
(cellule 16, recalcul LibreOffice) une fois le bilan validé.

## 3. Interface web

```bash
./app.sh        # YARISK_DATA_DIR=/domino/datasets/local/YaRisk/yarisk_app, port 8888
```

Parcours : **Dossier** (fiche client et 1 à 5 PDF) → **Extraction** (progression en direct, puis ouverture automatique
du bilan) → **Bilan** (grille, corrections avec motif) → **Validation** (commentaire obligatoire s'il reste une anomalie
HIGH) → **Excel V20** (généré automatiquement, à télécharger).

Dans la barre latérale, le voyant « Moteur Qwen » est vert quand la cellule worker tourne. Pour une démonstration
sans GPU, utiliser **Mode démonstration** à l'étape 1 et importer des JSON V29d.

### Contrôle visuel avec la liasse PDF

Dans le Bilan, le bouton **📄 Liasse PDF** affiche la page de la liasse à droite du tableau. Avec « Suivre la
sélection », la page suit la cellule choisie : bonne liasse, bonne page (TCR partie 1 ou 2) et colonne à lire (N ou N-1).
Les images sont produites par le worker lors de l'extraction (PyMuPDF du notebook), donc l'appli n'a rien à installer.
Les dossiers importés en JSON sans PDF n'ont pas d'aperçu.

### Règles de calcul de l'Actif (imposées partout)

- Immobilisations corporelles = terrains + bâtiments + autres immobilisations corporelles + immobilisations en concession
  + immobilisations en cours.
- Actif non courant = écart d'acquisition (goodwill) + immobilisations incorporelles + immobilisations corporelles
  + immobilisations financières.

Appliquées dans la grille web (`bilan_view.py`), dans les feuilles Saisie actif / Saisie du modèle (`model_saisie.js`),
dans l'Excel généré (le worker corrige une copie du modèle V20 avant remplissage, le fichier d'origine n'est pas modifié)
et dans les contrôles du notebook (cellule 12, et surcharge au démarrage du worker).

### Feuilles Saisie et Etatsfin

Les onglets **Saisie** et **Etatsfin** reproduisent les feuilles du modèle ANALYSTE V20 (KDZD, mêmes couleurs et formats).
Elles sont calculées dans le navigateur avec **les formules exactes du classeur** (`wb_engine.js`), à partir des onglets
Actif / Passif / TCR : une correction de liasse ou une saisie se répercute immédiatement dans Saisie puis dans Etatsfin
(bilan fonctionnel, compte de résultat, tableau de flux, ratios).

- Cellules **bleues** = saisies analyste (annexes, hors bilan, crédit-bail, cessions, échéancier de la dette…), enregistrées
  dans `saisie.json` par exercice. Commentaire facultatif.
- Préparation du modèle, identique à l'écran et dans l'Excel : les valeurs d'exemple du modèle (autre société) sont vidées ;
  chaque ligne reprend pour tous les exercices la formule de la colonne N, décalée vers l'exercice (le modèle d'origine ne
  reliait que la colonne N) ; 8 cellules cassées (#REF!, liens externes) sont réparées d'après leur ligne. Restent cassées,
  sans effet à l'écran : Saisie passif lignes 29-30 (lien externe) et la colonne grise N de Saisie.
- À la validation, l'appli écrit `validation/saisie_excel.json` ; le worker l'applique à l'Excel généré puis recalcule.
- Si le modèle Excel change : `python tools/build_saisie_model.py "MODELE.xlsx"` régénère `bilan_grid/model_saisie.js`.

### Feuilles CRF (BNP Paribas Credit Rating Framework)

L'onglet **CRF** reprend les 7 feuilles du classeur CRF (Bilan actifs, Bilan passifs, Compte de résultat, Flux de trésorerie,
Ratios & agrégats, Leveraged / BCE, Rolling CF), en **Million DZD**, colonnes N / N-1 / N-2, avec toutes leurs formules.
63 rubriques sont reprises automatiquement de la liasse (fond vert) ; la liste et le niveau de confiance sont dans le
sous-onglet « Correspondance liasse » et dans `tools/crf_mapping.py`. Une valeur saisie sur une rubrique reprise la remplace
(coin orange), Suppr revient à la liasse. Contrôles : total actif CRF = total passif, résultat net CRF = résultat au passif,
réconciliation du flux de trésorerie. Les feuilles CRF sont ajoutées à l'Excel généré.
Régénération : `python tools/build_saisie_model.py "MODELE_V20.xlsx" "CRF.xlsx"`.

### Indice de confiance des montants lus

Chaque montant imprimé sur la liasse reçoit un indice de 0 à 100 %, visible dans l'info-bulle de la cellule et dans la barre de formule :

| Situation | Indice |
|---|---|
| Confirmé par au moins un contrôle sans écart (total recalculé, Brut − Amort., liasse de l'année suivante, actif = passif, résultat TCR = passif) | 99 % (90 % si un autre contrôle le met en cause) |
| Aucun contrôle ne le couvre | probabilité de lecture donnée par Qwen (plafonnée à 98 %) ; 97 % si la relecture TCR est identique ; 60 % si les relectures divergent |
| Dans un total en écart, sans autre confirmation | 50 % |
| Son propre contrôle est en écart | 15 % (60 % si écart faible < 10 000 DZD) |
| Corrigé par l'analyste | 100 % |

Bandeau au-dessus des tableaux :
- **Confiance à l'extraction** : moyenne des indices sur les données telles que lues par le moteur (`extractions/`), avant toute correction. Ne bouge pas pendant la revue.
- **Fiabilité après revue** : même calcul sur l'état actuel (corrections enregistrées et en cours), avec les anomalies restantes. Affiche « ✓ prêt à valider » quand il ne reste ni anomalie ni montant à vérifier.

L'onglet Contrôles détaille les deux indices (confirmés, probables, à vérifier, anomalies, corrigés) et liste les montants à regarder en priorité (cliquables). Les cellules « à vérifier » (indice < 80 %) sont soulignées en orange.

La probabilité de lecture vient du worker (`confiance_lecture` dans chaque page du JSON) : vLLM renvoie la probabilité de chaque jeton (`logprobs=1`) et on retient, pour chaque montant, la plus faible de ses chiffres. Désactivable avec `YARISK_CONFIDENCE=0`. Sans elle (anciens JSON), l'indice repose sur les contrôles et une valeur par défaut de 90 % pour les montants non couverts.

### Comptes sociaux CNRC (Sidjilcom)

`tools/cnrc_import.py` convertit les tableaux copiés depuis Sidjilcom (onglets Actifs, Passifs, Comptes Résultats, colonnes séparées par des tabulations) en JSON V29d, importable dans YaRisk à l'étape Dossier (champ JSON) :

    python tools/cnrc_import.py cnrc.txt --annee 2024 --raison "SPA EXEMPLE" --rc 23B0191279 -o CNRC_23B0191279_2024.json

Correspondance détaillée : `CNRC_correspondance_YaRisk.xlsx`. Le CNRC agrège le chiffre d'affaires (70), les achats consommés (60), les services extérieurs (61/62) et les dotations (68) : ils sont placés sur une rubrique par défaut et listés dans `cnrc.a_valider`. Les lignes de titre à 0 ne sont pas reprises (sous-totaux recalculés). T10 / T11 / T12 servent de contrôles (`controles.cnrc`).
Usage soumis aux conditions d'utilisation de Sidjilcom et à l'avis Juridique / Conformité.

### Exercice connu par sa seule colonne N-1

L'Actif de l'exercice le plus ancien (colonne N-1 de la liasse la plus ancienne) ne donne que le Net. Dans le V20, la colonne Net est une formule (Brut − Amort.) : le Net est désormais écrit dans la colonne Brut (Amort. vide), à l'écran (Saisie, Etatsfin) comme dans l'Excel (worker). Auparavant, l'Actif de cet exercice restait vide et Saisie affichait « Actif ≠ Passif ».

## Modules ajoutés (barre latérale)

L'application a maintenant trois modules : **Analyse des liasses** (parcours existant), **Fiche client** et **Traitement en masse**.
Nouveaux fichiers : `modules_yr.py` (écrans), `fiche_client.py` (calculs), `masse.py` (lots). Dépendances : `altair`, `pandas`, `openpyxl` (voir `requirements.txt`).

### Fiche client (dossier ouvert)

**Démonstration : autorisations, utilisations quotidiennes, impayés, garanties et Centrale des risques sont SIMULÉS** (générés à partir du NIF et calibrés sur les états financiers du dossier ; bouton « Régénérer »). Stockés dans `fiche/donnees_simulees.json`. À remplacer par les extractions réelles (crédits, garanties, soldes, XML Banque d'Algérie).

Onglets :
- **Synthèse** : signaux (dépassements, impayés, hausse de l'endettement ailleurs, expertise ancienne, revue échue, résultat négatif, levier), dernier exercice, utilisation des lignes ;
- **Crédits & garanties** : lignes (autorisé, utilisé, disponible, taux, échéance, RWA), garanties (éligibilité CRM), impayés ;
- **Utilisations** : courbes quotidiennes sur 12 mois par ligne (facilité de caisse, avances, escompte, lettres de crédit, cautions, moyen terme, leasing) avec l'autorisation et les dépassements ;
- **Centrale des risques** : encours mensuels BNP Paribas El Djazaïr vs autres banques, part BNP, par type de crédit ;
- **États financiers** : agrégats et ratios par exercice issus des liasses (après corrections) ;
- **Questions / réponses** : questions des Risques générées à partir des données (priorité, justification), réponses du commercial, statut ; enregistré dans `fiche/questions.json`, export texte ;
- **Proposition** : lignes proposées (règles paramétrables : jours de CA, quotités stocks / clients, achats importés, capacité moyen terme par dettes financières / EBE et gearing), garanties proposées, RWA avant / après, avis de l'analyste (`fiche/proposition.json`), note Markdown ;
- **RWA** : approche standard européenne simplifiée (CRR / CRR3) — EAD = utilisé × CCF + non tiré × CCF d'engagement (40 %, 10 % si révocable ; 50 % cautions de marché, 20 % lettres de crédit import), atténuation par dépôt nanti, garantie bancaire et immobilier (≤ 55 % de la valeur), pondération défaut si impayé > 90 jours, option facteur PME. Hypothèses modifiables ; à valider avec les Risques groupe.

### Traitement en masse

Un **lot** = plusieurs PDF (lus par le worker, comme un dossier : `dossiers/_LOTS/<lot>/`) ou des JSON déjà extraits (V29d, CNRC). Bouton « lot de démonstration » : 100 liasses fictives dont quelques-unes volontairement déséquilibrées.
Tableau : fichier, raison sociale, NIF, exercice, nature, CA, EBE, résultat net, fonds propres, total bilan, dettes financières, autonomie, marge d'EBE, actif = passif, anomalies, statut ; export Excel (montants en DZD, lignes « À revoir » surlignées, onglet Informations). Aucun changement du worker n'est nécessaire.

## Données d'un dossier

```
dossiers/<NIF>/<horodatage>/
  dossier.json          fiche client, statut, validation
  pdf/                  liasses déposées
  statut.json           progression de l'extraction (écrit par le worker)
  extractions/          JSON V29d originaux (jamais modifiés)
  apercu/<liasse>/      images JPEG des pages Actif / Passif / TCR (vue « Liasse PDF »)
  travail/              JSON corrigés (mis à jour à chaque enregistrement)
  corrections.json      historique : cellule, liasse, avant, après, motif, date
  saisie.json           saisies analyste des feuilles Saisie / Etatsfin (KDZD, par exercice)
  validation/           JSON validés figés + bilan_valide.json + saisie_excel.json + Excel V20
  excel_job.json        génération Excel (écrit par le worker)
```

## Règles multi-exercices

- Pour chaque exercice et chaque état, la **colonne N de la liasse de l'année** est retenue. À défaut, c'est la
  **colonne N-1 de la liasse suivante** (règle `choose_candidates` du V29d). Au plus 5 exercices sont affichés.
- Lorsque les deux existent, la colonne N-1 de la liasse suivante sert de **contrôle inter-liasses** (écart ≥ 1 000 DZD signalé).
- Pour un exercice lu uniquement en N-1, l'Actif ne donne que le Net : les colonnes Brut et Amortissements sont
  hachurées et non modifiables.

## Limites du POC

Un seul utilisateur, sans authentification. Un dossier est traité à la fois. Le notebook doit rester ouvert pendant
la démonstration. Les ratios web sont calculés depuis la liasse seule (sans retraitements analyste du classeur V20).

## Habillage visuel

`ui_theme.py` regroupe la charte (forêt #0E2A21, vert BNP #00915A, menthe #4FD69C, fond #F4F7F5), la barre latérale sombre avec le logo, les bandeaux, les cartes d'indicateurs, les signaux, les jauges d'utilisation et le thème des graphiques. Le thème de base est dans `.streamlit/config.toml`. Les polices Sora / IBM Plex Sans viennent de Google Fonts ; si le réseau Domino les bloque, l'écran garde la même mise en page avec les polices système.

## Portefeuille des dossiers (page d'accueil)

Nouveau module par défaut (`portefeuille.py` + `modules_yr.page_portefeuille`). Un client = un identifiant national ; tous ses dossiers sont regroupés.
- Liste des clients : NIF, raison sociale, segment, secteur, exercices validés / en revue / à déposer, nombre de dossiers, dernière activité, état. Recherche et filtres (à valider, exercices manquants, lecture en cours). Un clic sur une ligne ouvre le client : tableau de ses exercices (statut, source « Liasse N » ou « Colonne N-1 » partielle, nature, validé par / le), puis boutons Bilan, Fiche client, Nouveau bilan (fiche client pré-remplie).
- Exercices attendus : les 3 derniers exercices clos (la liasse N est attendue à partir de mai N+1).
- Nouveau dossier : on saisit d'abord l'identifiant national ; si le client est connu, YaRisk affiche ses exercices disponibles et manquants et pré-remplit la fiche.
- Écran Bilan : avertissement si un exercice du dossier est déjà validé dans un autre dossier du même client.
- Les exercices sont affichés du plus récent au plus ancien (N, N-1, N-2…) dans Actif, Passif, TCR, Ratios et États financiers de la fiche client. Les feuilles Saisie, Etatsfin et CRF gardent l'ordre des modèles Excel.

## Harmonisation des signes (`signes.py`)

Les liasses n'impriment pas toutes les montants de la même façon : certaines mettent un « - » devant les charges au débit, d'autres non. YaRisk applique une seule convention, à la copie de travail de chaque liasse (et une fois pour les dossiers déjà ouverts) :
- **TCR, lignes à sens unique** (charges, produits, CA, production, consommations) : le « - » est une convention d'écriture → valeur absolue dans la colonne de leur sens (« -X » d'une charge = X au débit).
- **TCR, lignes à double sens** (variation des stocks, impôts différés, production stockée, VA, EBE, résultats) : un montant négatif est un vrai solde négatif → valeur absolue dans la colonne opposée (résultat « -X » = perte X au débit ; variation des stocks « -X » = X au crédit).
- **Actif** : amortissements et brut négatifs → valeur absolue (sauf écart d'acquisition). **Passif** : seul le capital non appelé est mis en valeur absolue ; résultat et report à nouveau gardent leur signe.
- Les montants positifs ne sont jamais modifiés ; si la colonne d'arrivée est déjà remplie, rien n'est déplacé et le cas est signalé « à vérifier ».
- Chaque changement est journalisé dans le JSON (`normalisation_signes`) et affiché en haut de l'écran Bilan (« Signes harmonisés automatiquement »). L'extraction d'origine (`extractions/`) n'est jamais modifiée. Le traitement en masse applique la même règle. L'Excel V20 est produit à partir des copies normalisées.

## Savoir quels fichiers sont à jour (`version.py`, `MANIFEST.json`)

Chaque livraison contient `MANIFEST.json` : l'empreinte de chaque fichier. Les dates des fichiers sur Domino ne sont pas fiables (c'est la date de copie), l'empreinte l'est.
- **Dans l'app** : en bas du menu de gauche, « Version … · ✓ fichiers à jour », ou « ⚠️ Version incomplète » avec la liste des fichiers à recopier.
- **Dans un terminal Domino** : `cd` dans le dossier yarisk puis `python version.py` → liste les fichiers PAS À JOUR / MANQUANTS.
- Le notebook `.ipynb` n'est pas contrôlé (il change dès qu'on l'exécute) ; la cellule `notebook/cellule_19_worker_yarisk.py` l'est.
- Toujours recopier `version.py` et `MANIFEST.json` avec les autres fichiers.
