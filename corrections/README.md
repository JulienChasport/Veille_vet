# Corrections

Ce dossier contient les fichiers de corrections. Il est partagé par le dépôt Git (commit et push pour partager les
vôtres, `git pull` pour récupérer celles des autres). L'entraînement (bouton « Réentraîner le modèle » de l'interface,
ou `2_entrainer.bat`) lit tous les `*.csv` de ce dossier et fait peser ces corrections 5 fois plus que les étiquettes
automatiques.

**Faire des corrections** : ouvrez le rapport HTML, cliquez sur **corriger** à côté d'un article mal classé, puis
cochez la ou les bonnes matières, ou **Hors sujet / non retenu**. Ensuite, cliquez sur **Enregistrer mes corrections**
et choisissez ce dossier. Le fichier s'appelle `corrections_<période>_<prénom>.csv`. Si vous l'enregistrez de nouveau,
il est remplacé : il n'y a jamais de doublon.

On peut aussi corriger depuis l'interface graphique (`5_interface.bat`, onglet « Rapports et corrections ») :
le fichier est alors écrit directement ici. L'onglet « Format des corrections » détaille le format et vérifie les fichiers.

Format (pour info) : `pmid;titre;matiere_corrigee`, avec plusieurs matières séparées par `+` (`Oncologie+Hematologie / immunologie`,
les débuts suffisent : `onco+hemato`), ou `autre` pour un article hors de vos matières. Une colonne `note` facultative est ignorée.
Si un article est corrigé dans plusieurs fichiers, c'est le fichier le plus récent qui l'emporte.
