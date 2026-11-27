# Veille vétérinaire — petits animaux

Deux scripts :
- `entrainer_modele.py` : entraîne le classifieur (à lancer une fois, puis de temps en temps)
- `veille_vet.py` : récupère les articles des 6 revues sur PubMed, écarte les grands animaux, classe le reste

Prérequis : Python 3.8+ et `pip install scikit-learn`.

## Comment ça marche

1. **Filtre espèce** (règles) : on garde chien/chat/NAC, on écarte cheval/bovin/etc. JFMS et JSAP sont gardées en entier.
2. **Classification** (machine learning, multi-étiquettes) : TF-IDF sur titre + résumé, puis **un modèle indépendant par matière**
   (« cet article relève-t-il de cette matière ? »). Chaque matière a donc sa propre probabilité, qui ne se partage pas avec les
   autres : un lymphome peut être à 85 % en oncologie **et** 70 % en hématologie. L'article est rangé dans la matière la plus
   probable si elle atteint le **seuil bas de 10 %** (inclusif). Toutes les autres matières à partir de **30 %**
   (`--seuil-secondaire`) sont aussi signalées, et l'article **apparaît dans chacune de ces sections** (marqué « déjà classé en : … »).
   Sous le seuil, l'article va dans « Hors catégories suivies » avec sa meilleure piste, pour ne rien perdre.
3. **Rapport** : HTML groupé par matière avec les % de confiance (et, avec `--csv`, un CSV complet). Les corrections se
   font dans l'interface.

## Interface graphique (le plus simple)

**`interface.bat`** est le seul fichier à ouvrir. Il suffit d'avoir Python installé : au premier lancement, il installe
scikit-learn s'il manque, puis l'interface propose d'entraîner le modèle s'il n'existe pas encore sur le poste. Le bouton
« Réentraîner le modèle » sert ensuite après de nouvelles corrections. `installer.bat` et `entrainer.bat` restent
utiles pour une planification ou en dépannage. La fenêtre a trois onglets :
- **Nouveau rapport** : date de début et date de fin (aujourd'hui par défaut), à taper ou à choisir dans un calendrier,
  raccourcis (30 derniers jours, 3 ou 6 derniers mois), seuils, puis « Lancer le rapport ». Le journal s'affiche en
  direct et le rapport s'ouvre à la fin. L'interface utilise toujours le modèle entraîné. On y trouve aussi
  « Réentraîner le modèle » et « Qualité du modèle » (voir plus bas).
- **Rapports et corrections** : liste des articles du rapport (filtre par matière, recherche), titre, résumé et
  liens PubMed/DOI. Cochez les bonnes matières (ou « Hors sujet ») pour corriger, puis « Enregistrer les corrections » :
  le fichier `corrections\corrections_<période>_<prénom>.csv` est écrit directement, et repris si vous rouvrez le rapport.
  Le filtre **« À vérifier en priorité »** montre d'abord les articles où le modèle hésite (une matière entre 35 et 65 %) :
  ce sont les corrections qui lui apprennent le plus. Les articles déjà corrigés dans un autre fichier (autre période qui
  chevauche, autre personne) sont signalés « déjà : … » en bleu, avec le fichier d'origine ; en cas de **désaccord** entre
  fichiers, le détail les montre tous. Cliquez sur un en-tête de colonne pour trier.
- **Format des corrections** : le format attendu des fichiers, et un vérificateur de fichiers (qui liste aussi les
  articles corrigés différemment selon les fichiers).

Les rapports créés avant l'interface s'ouvrent aussi, mais sans résumés ni pourcentages (relancez-les pour les avoir).

## Étape 1 — entraîner (une fois)

```bash
python entrainer_modele.py              # 6 ans d'historique
```
Pas d'étiquetage manuel au départ : PubMed fournit les étiquettes. Les articles anciens des 6 revues (chiens/chats, hors
6 derniers mois) portent des descripteurs MeSH (« Kidney Diseases », « Neoplasms »…) qui servent d'étiquettes automatiques.
Le modèle apprend ensuite à retrouver la matière à partir du seul titre + résumé, car les MeSH n'existent pas encore pour
les articles récents. Le script affiche en fin d'entraînement une évaluation sur des articles mis de côté, et crée `modele_matieres.joblib`.

## Étape 2 — lancer la veille

```bash
python veille_vet.py                    # 7 derniers jours
python veille_vet.py --days 14
python veille_vet.py --last-month       # pour le mensuel
python veille_vet.py --from 2026-10-01 --to 2026-10-31
python veille_vet.py --seuil 0.05       # encore plus permissif (défaut : 0.10)
python veille_vet.py --methode mots-cles   # secours sans modèle
python veille_vet.py --last-month --csv # ajoute le CSV détaillé (probabilités par matière)
```
Sorties dans `./rapports/` : `rapport_<début>_<fin>.html`, `.json` (données pour l'interface) et `.csv` avec `--csv`.

## Vérification manuelle et corrections

Les corrections se font dans l'interface (onglet « Rapports et corrections », voir plus haut). Le fichier
`corrections_<période>_<prénom>.csv` est remplacé à chaque nouvel enregistrement : il n'y a pas de doublon. Le format,
pour écrire ou modifier un fichier à la main, est détaillé dans l'onglet « Format des corrections ».

Pour réentraîner avec toutes les corrections : bouton « Réentraîner le modèle » de l'interface (ou `entrainer.bat`).
Il lit automatiquement `corrections\*.csv`. Les corrections
pèsent 5 fois plus que les articles étiquetés automatiquement : le modèle s'améliore mois après mois. Les notices
téléchargées sont gardées dans `cache_notices.json` : les réentraînements suivants sont beaucoup plus rapides.

**Qualité du modèle** : après chaque entraînement, une fenêtre montre
- l'effet de vos corrections : la part de vos corrections que le modèle retrouve sans les avoir vues, sans aucune
  correction puis avec les autres (validation croisée). Si « avec » dépasse « sans », les corrections servent ;
- par matière, la part d'articles retrouvés et classés en 1re position (articles mis de côté, étiquetés par PubMed),
  avec l'évolution depuis l'entraînement précédent.

L'historique est gardé localement dans `historique_entrainements.json`.

## Ajouter une matière (ex. cardiologie)

1. `veille_vet.py` : ajouter la matière et ses mots-clés dans `CATEGORIES`.
2. `entrainer_modele.py` : ajouter sa requête MeSH dans `MESH`, au même rang (ex. `'"Heart Diseases"[mh]'`).
3. Réentraîner le modèle. L'interface, les corrections et les tests suivent automatiquement la liste des matières.

## Tests

```bash
python -m unittest discover -s tests -v
```
Sans réseau ni modèle, en moins d'une seconde : interprétation et lecture des corrections, dates, priorité de
vérification, rapport HTML/JSON, historique. À lancer après toute modification du code.

## Partage du projet (Git)

Le dépôt contient le code, les lanceurs et le dossier `corrections\`. Ne sont **pas** versionnés : `rapports\`, le modèle
(`*.joblib`), le cache et les journaux (voir `.gitignore`). Chaque personne entraîne son modèle en local (`entrainer.bat`) ;
les corrections de tout le monde, elles, circulent par le dépôt.

```bash
git clone <adresse-du-depot> veille_vet
cd veille_vet
interface.bat            # installe ce qui manque, entraîne le modèle au 1er lancement, puis tout se fait dans l'interface
```
Partager ses corrections : commit et push du dossier `corrections\`. Récupérer celles des autres : `git pull`, puis
réentraîner. Sans Git, les corrections restent simplement sur le poste et servent à son propre modèle.

## Planification mensuelle

Sous Windows, le plus simple : Planificateur de tâches → tâche mensuelle → programme `lancer_veille.bat` avec l'argument
`silencieux` (pas d'ouverture du rapport, pas de pause). Les rapports s'accumulent dans `rapports\`, et le journal du dernier
lancement est dans `dernier_lancement.log`. Le PC qui planifie doit avoir Python + scikit-learn (`installer.bat`) et le
modèle (`entrainer.bat`, ou copier `modele_matieres.joblib`).

**Linux / macOS (cron)** — le 2 de chaque mois à 7h :
```
0 7 2 * * cd /chemin/vers/le/dossier && /usr/bin/python3 veille_vet.py --last-month >> veille.log 2>&1
```
**Windows** : Planificateur de tâches, programme `python`, arguments `veille_vet.py --last-month`, dossier de départ = celui du script.

## Email (optionnel)

Variables `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, puis `--email-to adresse@exemple.fr`
(Gmail : mot de passe d'application). Facultatif : `NCBI_API_KEY` (plus rapide), `NCBI_EMAIL`.

## Limites à connaître

- Les étiquettes MeSH d'entraînement sont larges (un article « Infections » peut parler d'une plaie infectée) : le modèle
  hérite de ce bruit, d'où l'intérêt du seuil bas et des corrections.
- PubMed plafonne une recherche à 10 000 résultats : si l'entraînement l'indique, réduisez `--annees`.
- Les articles sans résumé sont classés sur leur seul titre, donc avec une confiance plus faible.
- Date utilisée : date d'entrée dans PubMed (`--datetype edat`), plus fiable que la date de publication.
