# Corrections

Ce dossier contient les fichiers de corrections. Il est partagé par le dépôt Git (commit et push pour partager les
vôtres, `git pull` pour récupérer celles des autres). L'entraînement (bouton « Réentraîner le modèle » de l'interface,
ou `entrainer.bat`) lit tous les `*.csv` de ce dossier et fait peser ces corrections 5 fois plus que les étiquettes
automatiques.

**Faire des corrections** : `interface.bat`, onglet « Rapports et corrections ». Cochez la ou les bonnes matières
(ou **Hors sujet / non retenu**), puis **Enregistrer les corrections** : le fichier `corrections_<période>_<prénom>.csv`
est écrit directement ici. Si vous l'enregistrez de nouveau, il est remplacé : il n'y a jamais de doublon.
L'onglet « Format des corrections » détaille le format et vérifie les fichiers.

Format (pour info) : `pmid;titre;matiere_corrigee`, avec plusieurs matières séparées par `+` (`Oncologie+Hematologie / immunologie`,
les débuts suffisent : `onco+hemato`), ou `autre` pour un article hors de vos matières. Une colonne `note` facultative est ignorée.
Une colonne `date`, remplie par l'interface, date chaque correction : si un article est corrigé plusieurs fois, la
correction la plus récente l'emporte. Une correction sans date compte comme plus ancienne que toute correction datée
(la date des fichiers sur le disque n'est pas fiable : elle change à chaque `git pull`).
