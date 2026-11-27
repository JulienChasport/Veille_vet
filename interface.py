#!/usr/bin/env python3
"""
interface.py - Interface graphique de la veille veterinaire.

Trois onglets :
  1. Nouveau rapport        : choisir la periode (fin = aujourd'hui par defaut) et lancer veille_vet.py
  2. Rapports et corrections : afficher un rapport, corriger les matieres article par article,
                               enregistrer corrections/corrections_<periode>_<prenom>.csv
  3. Format des corrections  : le format attendu des fichiers + verification d'un fichier

Lancement : interface.bat (ou python interface.py). Aucune dependance en plus de Python (tkinter est fourni).
"""
import calendar
import csv
import datetime as dt
import json
import os
import queue
import re
import subprocess
import sys
import threading
import webbrowser
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import veille_vet as vv            # noqa: E402  (matieres, seuils par defaut)
import entrainer_modele as em      # noqa: E402  (interpretation des corrections, identique a l'entrainement)

RAPPORTS = ICI / "rapports"
CORRECTIONS = ICI / "corrections"
PREFS = ICI / "interface_prefs.json"
MATIERES = list(vv.CATEGORIES)
AUTRE = vv.CLASS_OTHER
ENTETE = ["pmid", "titre", "matiere_corrigee", "note", "date"]
PRIORITE = "À vérifier en priorité"

# --------------------------------------------------------------------------- #
# OUTILS
# --------------------------------------------------------------------------- #


def lire_date(s):
    """Accepte AAAA-MM-JJ ou JJ/MM/AAAA."""
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Date invalide : « {s} » (attendu AAAA-MM-JJ ou JJ/MM/AAAA)")


def moins_mois(d, n):
    """Meme jour n mois plus tot (ramene au dernier jour du mois si besoin : 31/05 - 3 mois = 28/02)."""
    a, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    return d.replace(year=a, month=m + 1, day=min(d.day, calendar.monthrange(a, m + 1)[1]))


class Bulle:
    """Info-bulle affichee au survol d'un widget."""

    def __init__(self, widget, texte):
        self.widget, self.texte, self.fen = widget, texte, None
        widget.bind("<Enter>", self.montrer, add="+")
        widget.bind("<Leave>", self.cacher, add="+")
        widget.bind("<ButtonPress>", self.cacher, add="+")

    def montrer(self, _e=None):
        if self.fen:
            return
        self.fen = tk.Toplevel(self.widget)
        self.fen.wm_overrideredirect(True)
        self.fen.geometry(f"+{self.widget.winfo_rootx()}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 2}")
        tk.Label(self.fen, text=self.texte, background="#ffffe0", relief="solid", borderwidth=1,
                 font=("Segoe UI", 9), padx=4, pady=1).pack()

    def cacher(self, _e=None):
        if self.fen:
            self.fen.destroy()
            self.fen = None


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


class Calendrier(tk.Toplevel):
    """Petit calendrier pour choisir une date ; ecrit AAAA-MM-JJ dans `var`. Jours futurs non selectionnables."""

    def __init__(self, parent, var, ancre):
        super().__init__(parent)
        self.var, self.aujourdhui = var, dt.date.today()
        try:
            self.choisie = lire_date(var.get())
        except ValueError:
            self.choisie = self.aujourdhui
        self.annee, self.mois = self.choisie.year, self.choisie.month
        self.title("Choisir une date")
        self.resizable(False, False)
        self.transient(parent)
        haut = ttk.Frame(self, padding=(6, 6, 6, 0))
        haut.pack(fill="x")
        for texte, delta in (("«", -12), ("‹", -1)):
            ttk.Button(haut, text=texte, width=3, command=lambda d=delta: self.decaler(d)).pack(side="left")
        for texte, delta in (("»", 12), ("›", 1)):
            ttk.Button(haut, text=texte, width=3, command=lambda d=delta: self.decaler(d)).pack(side="right")
        self.entete = ttk.Label(haut, anchor="center", font=("Segoe UI", 10, "bold"))
        self.entete.pack(side="left", fill="x", expand=True)
        self.grille = ttk.Frame(self, padding=6)
        self.grille.pack()
        ttk.Button(self, text="Aujourd'hui", command=lambda: self.choisir(self.aujourdhui)).pack(pady=(0, 6))
        self.bind("<Escape>", lambda e: self.destroy())
        self.dessiner()
        self.geometry(f"+{ancre.winfo_rootx()}+{ancre.winfo_rooty() + ancre.winfo_height()}")
        self.grab_set()
        self.focus_set()

    def decaler(self, n):
        a, m = divmod(self.annee * 12 + self.mois - 1 + n, 12)
        self.annee, self.mois = a, m + 1
        self.dessiner()

    def dessiner(self):
        self.entete.configure(text=f"{MOIS[self.mois - 1]} {self.annee}")
        for w in self.grille.winfo_children():
            w.destroy()
        for i, j in enumerate(("lu", "ma", "me", "je", "ve", "sa", "di")):
            ttk.Label(self.grille, text=j, foreground="#777").grid(row=0, column=i, padx=1)
        for r, semaine in enumerate(calendar.Calendar(0).monthdatescalendar(self.annee, self.mois), start=1):
            for c, jour in enumerate(semaine):
                b = tk.Button(self.grille, text=str(jour.day), width=3, relief="flat", cursor="hand2",
                              command=lambda d=jour: self.choisir(d))
                if jour.month != self.mois:
                    b.configure(fg="#aaa")
                if jour == self.choisie:
                    b.configure(bg="#0b5cad", fg="white", activebackground="#0b5cad", activeforeground="white")
                elif jour == self.aujourdhui:
                    b.configure(font=("Segoe UI", 9, "bold"), fg="#0b5cad")
                if jour > self.aujourdhui:
                    b.configure(state="disabled", cursor="")
                b.grid(row=r, column=c, padx=1, pady=1)

    def choisir(self, d):
        self.var.set(str(d))
        self.destroy()


def lire_historique():
    try:
        return json.loads(em.HISTORIQUE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def evolution(actuel, precedent):
    """Ecart en points de pourcentage, affiche seulement s'il y a un precedent."""
    if actuel is None or precedent is None:
        return ""
    d = round((actuel - precedent) * 100)
    return "=" if d == 0 else f"{d:+d} pts"


class FenetreQualite(tk.Toplevel):
    """Resultats du dernier entrainement, compares au precedent."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Qualité du modèle")
        self.transient(parent)
        self.geometry("680x560")
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        hist = lire_historique()
        if not hist:
            ttk.Label(f, text="Aucune évaluation enregistrée pour l'instant.\n\nElle est calculée à chaque entraînement : "
                              "cliquez sur « Réentraîner le modèle ».", justify="left").pack(anchor="w")
            ttk.Button(f, text="Fermer", command=self.destroy).pack(side="bottom", anchor="e")
            return
        e, prec = hist[-1], (hist[-2] if len(hist) > 1 else {})
        try:
            quand = dt.datetime.fromisoformat(e["date"]).strftime("%d/%m/%Y à %H:%M")
        except (KeyError, ValueError):
            quand = "?"
        ttk.Label(f, text=f"Entraînement du {quand}", style="Titre.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"{e['n_mesh']} articles étiquetés automatiquement (MeSH) + {e['n_corrections']} corrections. "
                          + ("Comparaison avec l'entraînement précédent." if prec else "Premier entraînement évalué."),
                  style="Aide.TLabel", wraplength=640, justify="left").pack(anchor="w", pady=(2, 10))

        # 1. vos corrections
        c, cp = e.get("corrections"), prec.get("corrections") or {}
        cadre = ttk.LabelFrame(f, text=" Vos corrections : le modèle les retrouve-t-il ? ", padding=8)
        cadre.pack(fill="x")
        if c:
            ttk.Label(cadre, text=f"Sans aucune correction : {c['sans']:.0%}      Avec vos corrections : {c['avec']:.0%}"
                                  + (f"   ({evolution(c['avec'], cp.get('avec'))})" if cp else ""),
                      font=("Segoe UI", 11, "bold")).pack(anchor="w")
            ttk.Label(cadre, style="Aide.TLabel", wraplength=630, justify="left", text=(
                f"Part de vos {c['n']} corrections que le modèle donne juste sans les avoir vues : chacune est prédite par "
                "un modèle entraîné sur toutes les autres. Si « avec » dépasse « sans », vos corrections lui apprennent "
                "quelque chose. Le score « sans » est bas par nature : on corrige justement là où le modèle se trompait.")
                      ).pack(anchor="w", pady=(4, 0))
        else:
            ttk.Label(cadre, style="Aide.TLabel", text="Pas assez de corrections pour mesurer leur effet (il en faut au moins 5)."
                      ).pack(anchor="w")

        # 2. par matiere
        ttk.Label(f, text=f"Par matière (sur {e['n_test']} articles mis de côté, étiquetés par PubMed)",
                  style="Titre.TLabel").pack(anchor="w", pady=(12, 4))
        cols = ("m", "n", "ret", "tete", "evo")
        t = ttk.Treeview(f, columns=cols, show="headings", height=len(e["par_matiere"]))
        for col, titre, larg, anc in (("m", "Matière", 200, "w"), ("n", "Articles", 70, "center"),
                                      ("ret", f"Retrouvée (≥ {e['seuil']:.0%})", 130, "center"),
                                      ("tete", "En 1re position", 120, "center"), ("evo", "Évol. 1re pos.", 90, "center")):
            t.heading(col, text=titre)
            t.column(col, width=larg, anchor=anc, stretch=col == "m")
        pm_prec = prec.get("par_matiere", {})
        for m, v in e["par_matiere"].items():
            t.insert("", "end", values=(m, v["n"], f"{v['retrouvee']:.0%}", f"{v['en_tete']:.0%}",
                                        evolution(v["en_tete"], pm_prec.get(m, {}).get("en_tete"))))
        t.pack(fill="x")
        ttk.Label(f, style="Aide.TLabel", wraplength=640, justify="left", text=(
            f"Retrouvée : la matière atteint le seuil, l'article apparaît bien dans sa section. En 1re position : c'est la "
            f"matière principale proposée. Ensemble : {e['rien_perdu']:.0%} des articles de vos matières sont rangés quelque "
            f"part, et {e['autre_range']:.0%} des articles hors sujet sont rangés quand même (à écarter à la main). "
            "Ces chiffres reposent sur les étiquettes de PubMed : ils bougent peu avec vos corrections.")
                  ).pack(anchor="w", pady=(6, 0))
        ttk.Button(f, text="Fermer", command=self.destroy).pack(side="bottom", anchor="e")


def lire_prefs():
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ecrire_prefs(prefs):
    try:
        PREFS.write_text(json.dumps(prefs, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def nom_fichier_sur(nom):
    return re.sub(r"[^\w-]+", "_", nom.strip()).strip("_") or "anonyme"


def libelle(labels):
    return " + ".join("Hors sujet" if x == AUTRE else x for x in labels)


def lire_texte_csv(path):
    brut = Path(path).read_bytes()
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:          # CSV reenregistre par Excel
        return brut.decode("cp1252")


def lister_rapports():
    """[(stem, chemin html ou None, chemin json ou None)] du plus recent au plus ancien."""
    stems = {}
    for p in RAPPORTS.glob("rapport_*.*"):
        if p.suffix in (".html", ".json"):
            stems.setdefault(p.stem, {})[p.suffix] = p
    out = [(s, d.get(".html"), d.get(".json")) for s, d in stems.items()]
    out.sort(key=lambda t: t[0], reverse=True)
    return out


def charger_rapport(html_path, json_path):
    """Renvoie {"periode", "complet", "note", "articles": [...]} ; repli sur le HTML pour les anciens rapports."""
    if json_path and json_path.exists():
        d = json.loads(json_path.read_text(encoding="utf-8"))
        return {"periode": d["periode"], "complet": True, "note": d.get("note", ""),
                "erreurs": d.get("erreurs", []), "articles": d["articles"]}
    texte = Path(html_path).read_text(encoding="utf-8")
    m_per = re.search(r"^const PERIODE = (.*);$", texte, re.M)
    m_arts = re.search(r"^const ARTS = (.*);$", texte, re.M)
    if not (m_per and m_arts):
        raise ValueError("Ce rapport ne contient pas les donnees attendues (rapport trop ancien ?).")
    arts = json.loads(m_arts.group(1))
    articles = [{"pmid": p, "titre": v["t"], "resume": "", "revue": "", "date": "", "espece": "",
                 "retenu": bool(v["l"]), "motif": "", "matiere": v["l"][0] if v["l"] else "",
                 "confiance": None, "secondaires": [], "meilleure_piste": None, "proposees": v["l"],
                 "url": f"https://pubmed.ncbi.nlm.nih.gov/{p}/", "doi": ""} for p, v in arts.items()]
    return {"periode": json.loads(m_per.group(1)), "complet": False, "note": "", "erreurs": [],
            "articles": articles}


def probas_article(a):
    """Probabilite de chaque matiere ; reconstituee en partie pour les rapports sans le champ 'probas'."""
    if a.get("probas"):
        return a["probas"]
    p = {}
    if a.get("meilleure_piste"):
        p[a["meilleure_piste"][0]] = a["meilleure_piste"][1]
    if a.get("confiance") is not None and a.get("matiere") in MATIERES:
        p[a["matiere"]] = a["confiance"]
    for n, x in a.get("secondaires") or []:
        if x is not None:
            p[n] = x
    return p


ZONE_DE_DOUTE = 0.35        # une matiere entre 35 et 65 % : le modele hesite (environ 1 article retenu sur 5)


def incertitude(a):
    """Score de doute (0 a 1) d'un article retenu, ou None si son classement parait sur.
    Chaque matiere est une question oui/non : le modele hesite le plus quand la probabilite est proche de 50 %.
    Ce sont ces corrections qui apprennent le plus au modele."""
    if not a["retenu"]:
        return None
    p = probas_article(a)
    if not p:
        return None
    u = max(1 - abs(2 * x - 1) for x in p.values())     # 1 a 50 %, 0 a 0 ou 100 %
    return u if u >= 1 - abs(2 * ZONE_DE_DOUTE - 1) else None


def lire_fichier_corrections(path):
    """{pmid: {"labels": [...], "note": str}} + liste d'erreurs (ligne, message)."""
    lignes = list(csv.DictReader(lire_texte_csv(path).splitlines(), delimiter=";"))
    if lignes and not {"pmid", "matiere_corrigee"} <= set(lignes[0]):
        return {}, [(1, "colonnes « pmid » et « matiere_corrigee » introuvables dans l'en-tête")]
    out, erreurs = {}, []
    for i, row in enumerate(lignes, start=2):
        pmid = (row.get("pmid") or "").strip()
        brut = (row.get("matiere_corrigee") or "").strip()
        if not pmid and not brut:
            continue
        if not pmid.isdigit():
            erreurs.append((i, f"PMID absent ou invalide : « {pmid} »"))
            continue
        if not brut:
            erreurs.append((i, f"PMID {pmid} : matière corrigée vide (ligne ignorée)"))
            continue
        labs, rejets = em.interpreter_matieres(brut)
        if rejets:
            erreurs.append((i, f"PMID {pmid} : « {', '.join(rejets)} » ambigu ou inconnu (ligne ignorée)"))
            continue
        ordre = MATIERES + [AUTRE]
        out[pmid] = {"labels": sorted(labs, key=ordre.index), "note": (row.get("note") or "").strip(),
                     "date": em.lire_date_correction(row.get("date"))}
    return out, erreurs


def corrections_du_dossier(dossier, sauf=None):
    """Toutes les corrections des fichiers du dossier (sauf le fichier `sauf`) :
    {pmid: [{"fichier", "date", "labels", "note"}, ...]} de la plus ancienne a la plus recente (meme regle que
    l'entrainement, voir em.anteriorite), donc la derniere entree est celle que l'entrainement retient."""
    sauf = Path(sauf).resolve() if sauf else None
    out = {}
    for f in sorted(Path(dossier).glob("*.csv"), key=lambda f: f.stat().st_mtime):
        if sauf and f.resolve() == sauf:
            continue
        try:
            lues, _erreurs = lire_fichier_corrections(f)
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
        date_fichier = dt.datetime.fromtimestamp(f.stat().st_mtime)
        for p, c in lues.items():
            out.setdefault(p, []).append(dict(c, fichier=f.name, date=c["date"] or date_fichier,
                                              cle=em.anteriorite(c["date"], date_fichier)))
    for l in out.values():
        l.sort(key=lambda e: e["cle"])          # tri stable : a egalite, le fichier lu en dernier l'emporte
    return out


def desaccords(corrections):
    """Articles corriges differemment selon les fichiers (meme sous-ensemble de corrections_du_dossier)."""
    return {p: l for p, l in corrections.items() if len({frozenset(e["labels"]) for e in l}) > 1}


def decrire(e):
    return f"{libelle(e['labels'])} ({e['fichier']}, {e['date']:%d/%m/%Y})"


# --------------------------------------------------------------------------- #
# APPLICATION
# --------------------------------------------------------------------------- #


class Application(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Veille vétérinaire")
        self.geometry("1250x780")
        self.minsize(950, 600)
        self.prefs = lire_prefs()
        self.rapport = None           # rapport affiche
        self.arts = {}                # pmid -> article
        self.corr = {}                # pmid -> {"labels": [...], "note": str}  (votre fichier pour ce rapport)
        self.autres = {}              # pmid -> corrections des autres fichiers (corrections_du_dossier)
        self.modifie = False
        self.pmid_courant = None
        self.maj_en_cours = False     # evite les boucles quand on remplit le panneau

        style = ttk.Style(self)
        style.configure("Titre.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("Aide.TLabel", foreground="#555")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

        self.onglets = ttk.Notebook(self)
        self.onglets.pack(fill="both", expand=True, padx=8, pady=8)
        self.construire_lancement()
        self.construire_rapports()
        self.construire_aide()
        self.protocol("WM_DELETE_WINDOW", self.quitter)
        self.rafraichir_liste()
        self.after(300, self.proposer_entrainement_initial)

    # ------------------------------------------------------------------ #
    # Onglet 1 : nouveau rapport
    # ------------------------------------------------------------------ #

    def construire_lancement(self):
        f = ttk.Frame(self.onglets, padding=14)
        self.onglets.add(f, text="  Nouveau rapport  ")

        # une ligne = un cadre : les colonnes d'une ligne ne decalent pas celles des autres
        ttk.Label(f, text="Période du rapport", style="Titre.TLabel").pack(anchor="w")
        ttk.Label(f, text="Dates au format AAAA-MM-JJ ou JJ/MM/AAAA, ou avec le calendrier. "
                          "Date utilisée : entrée de l'article dans PubMed.", style="Aide.TLabel").pack(anchor="w", pady=(0, 8))

        aujourdhui = dt.date.today()
        self.var_debut = tk.StringVar(value=str(aujourdhui - dt.timedelta(days=30)))
        self.var_fin = tk.StringVar(value=str(aujourdhui))
        dates = ttk.Frame(f)
        dates.pack(anchor="w")
        ttk.Label(dates, text="Date de début :").pack(side="left")
        ttk.Entry(dates, textvariable=self.var_debut, width=12).pack(side="left", padx=(4, 0))
        b1 = ttk.Button(dates, text="\U0001F4C5", width=3, command=lambda: Calendrier(self, self.var_debut, b1))
        b1.pack(side="left", padx=(0, 28))
        Bulle(b1, "Choisir dans le calendrier")
        ttk.Label(dates, text="Date de fin :").pack(side="left")
        ttk.Entry(dates, textvariable=self.var_fin, width=12).pack(side="left", padx=(4, 0))
        b2 = ttk.Button(dates, text="\U0001F4C5", width=3, command=lambda: Calendrier(self, self.var_fin, b2))
        b2.pack(side="left")
        Bulle(b2, "Choisir dans le calendrier")
        ttk.Button(dates, text="Aujourd'hui", command=lambda: self.var_fin.set(str(dt.date.today()))
                   ).pack(side="left", padx=4)

        raccourcis = ttk.Frame(f)
        raccourcis.pack(anchor="w", pady=(8, 0))
        ttk.Label(raccourcis, text="Raccourcis (jusqu'à aujourd'hui) :").pack(side="left")
        for texte, cmd in (("30 derniers jours", lambda: self.periode(jours=30)),
                           ("3 derniers mois", lambda: self.periode(mois=3)),
                           ("6 derniers mois", lambda: self.periode(mois=6))):
            ttk.Button(raccourcis, text=texte, command=cmd).pack(side="left", padx=3)

        ttk.Label(f, text="Options", style="Titre.TLabel").pack(anchor="w", pady=(18, 4))
        seuils = ttk.Frame(f)
        seuils.pack(anchor="w")
        ttk.Label(seuils, text="Seuil de classement (%) :").pack(side="left")
        self.var_seuil = tk.StringVar(value=f"{vv.DEFAULT_THRESHOLD * 100:.0f}")
        ttk.Spinbox(seuils, from_=1, to=90, textvariable=self.var_seuil, width=5).pack(side="left", padx=(4, 28))
        ttk.Label(seuils, text="Matière supplémentaire dès (%) :").pack(side="left")
        self.var_seuil2 = tk.StringVar(value=f"{vv.DEFAULT_SECONDARY * 100:.0f}")
        ttk.Spinbox(seuils, from_=1, to=90, textvariable=self.var_seuil2, width=5).pack(side="left", padx=4)
        ttk.Label(f, text="Un article va dans sa matière la plus probable si elle atteint le seuil de classement ; "
                          "il apparaît aussi dans toute autre matière qui atteint le second seuil.",
                  style="Aide.TLabel").pack(anchor="w", pady=(4, 0))

        lancement = ttk.Frame(f)
        lancement.pack(fill="x", pady=(18, 6))
        self.bouton_lancer = ttk.Button(lancement, text="Lancer le rapport", style="Accent.TButton", command=self.lancer)
        self.bouton_lancer.pack(side="left")
        self.bouton_entrainer = ttk.Button(lancement, text="Réentraîner le modèle", command=self.entrainer)
        self.bouton_entrainer.pack(side="right")
        ttk.Button(lancement, text="Qualité du modèle", command=lambda: FenetreQualite(self)
                   ).pack(side="right", padx=6)
        Bulle(self.bouton_entrainer, "À faire après de nouvelles corrections (quelques minutes la 1re fois)")
        self.etat_lancement = ttk.Label(lancement, text="", style="Aide.TLabel")
        self.etat_lancement.pack(side="left", padx=12)

        ttk.Label(f, text="Journal d'exécution").pack(anchor="w")
        cadre = ttk.Frame(f)
        cadre.pack(fill="both", expand=True)
        self.journal = tk.Text(cadre, height=14, width=60, wrap="word", font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(cadre, command=self.journal.yview)
        self.journal.configure(yscrollcommand=sb.set)
        self.journal.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.file_journal = queue.Queue()

    def periode(self, jours=0, mois=0):
        fin = dt.date.today()
        self.var_fin.set(str(fin))
        self.var_debut.set(str(moins_mois(fin, mois) - dt.timedelta(days=jours)))

    def ecrire_journal(self, texte):
        self.journal.configure(state="normal")
        self.journal.insert("end", texte)
        self.journal.see("end")
        self.journal.configure(state="disabled")

    def lancer(self):
        try:
            d1, d2 = lire_date(self.var_debut.get()), lire_date(self.var_fin.get() or str(dt.date.today()))
            if d1 > d2:
                raise ValueError("La date de début est postérieure à la date de fin.")
            if d2 > dt.date.today():
                raise ValueError("La date de fin est dans le futur.")
            seuil = float(self.var_seuil.get().replace(",", ".")) / 100
            seuil2 = float(self.var_seuil2.get().replace(",", ".")) / 100
            if not (0 < seuil < 1 and 0 < seuil2 < 1):
                raise ValueError("Les seuils doivent être entre 1 et 99 %.")
        except ValueError as e:
            messagebox.showerror("Paramètres invalides", str(e), parent=self)
            return
        self.var_debut.set(str(d1))
        self.var_fin.set(str(d2))
        if not vv.MODEL_PATH.exists():
            if messagebox.askyesno("Modèle absent", "Le modèle n'a pas encore été entraîné sur ce poste : il faut "
                                   "l'entraîner avant le premier rapport (quelques minutes).\n\nL'entraîner maintenant ?",
                                   parent=self):
                self.entrainer()
            return
        cmd = [sys.executable, "-u", str(ICI / "veille_vet.py"), "--from", str(d1), "--to", str(d2),
               "--seuil", f"{seuil:.4f}", "--seuil-secondaire", f"{seuil2:.4f}"]
        self.demarrer("rapport", cmd, f"Rapport du {d1} au {d2}…\n",
                      "En cours (interrogation de PubMed, cela peut prendre une minute)…")

    def entrainer(self):
        if self.modifie:        # l'entrainement lit corrections\*.csv : les corrections non enregistrees seraient ignorees
            rep = messagebox.askyesnocancel(
                "Corrections non enregistrées",
                "Des corrections ne sont pas encore enregistrées : l'entraînement ne les verra pas.\n\n"
                "Les enregistrer avant d'entraîner ?", parent=self)
            if rep is None or (rep and not self.enregistrer()):
                return
        self.onglets.select(0)
        self.demarrer("entrainement", [sys.executable, "-u", str(ICI / "entrainer_modele.py")],
                      "Entraînement du modèle (avec toutes les corrections du dossier corrections\\)…\n",
                      "Entraînement en cours : quelques minutes la 1re fois, plus rapide ensuite grâce au cache…")

    def demarrer(self, tache, cmd, entete, etat):
        """Lance un script en arriere-plan ; sa sortie s'affiche dans le journal."""
        self.tache = tache
        self.journal.configure(state="normal")
        self.journal.delete("1.0", "end")
        self.journal.configure(state="disabled")
        self.ecrire_journal(entete)
        self.bouton_lancer.configure(state="disabled")
        self.bouton_entrainer.configure(state="disabled")
        self.etat_lancement.configure(text=etat)
        threading.Thread(target=self.executer, args=(cmd,), daemon=True).start()
        self.after(150, self.suivre_execution)

    def proposer_entrainement_initial(self):
        if not vv.MODEL_PATH.exists() and messagebox.askyesno(
                "Premier lancement", "Le modèle de classement n'existe pas encore sur ce poste.\n\n"
                "L'entraîner maintenant ? Cela prend quelques minutes (téléchargement depuis PubMed) ; "
                "le journal s'affiche pendant ce temps.", parent=self):
            self.entrainer()

    def executer(self, cmd):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        try:
            proc = subprocess.Popen(cmd, cwd=ICI, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                    text=True, encoding="utf-8", errors="replace",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            derniere = ""
            for ligne in proc.stdout:
                self.file_journal.put(("ligne", ligne))
                if ligne.strip():
                    derniere = ligne.strip()
            self.file_journal.put(("fin", (proc.wait(), derniere)))
        except Exception as e:      # noqa: BLE001
            self.file_journal.put(("fin", (-1, f"Impossible de lancer le script : {e}")))

    def suivre_execution(self):
        try:
            while True:
                genre, val = self.file_journal.get_nowait()
                if genre == "ligne":
                    self.ecrire_journal(val)
                else:
                    self.fin_execution(*val)
                    return
        except queue.Empty:
            pass
        self.after(150, self.suivre_execution)

    def fin_execution(self, code, derniere):
        self.bouton_lancer.configure(state="normal")
        self.bouton_entrainer.configure(state="normal")
        if self.tache == "entrainement":
            try:                                # meme journal que entrainer.bat
                (ICI / "dernier_entrainement.log").write_text(self.journal.get("1.0", "end"), encoding="utf-8")
            except OSError:
                pass
            if code == 0 and vv.MODEL_PATH.exists():
                self.etat_lancement.configure(text="Modèle entraîné : vous pouvez lancer un rapport.")
                self.ecrire_journal("\nModèle entraîné.\n")
                FenetreQualite(self)
            else:
                self.etat_lancement.configure(text="Échec de l'entraînement : voir le journal ci-dessous.")
                if code == -1:
                    self.ecrire_journal(derniere + "\n")
                messagebox.showerror("Échec", "L'entraînement a échoué. Le détail est dans le journal.", parent=self)
            return
        chemin = Path(derniere) if derniere.endswith(".html") else None
        if chemin and not chemin.is_absolute():
            chemin = ICI / chemin
        if code in (0, 3) and chemin and chemin.exists():
            msg = "Rapport créé." if code == 0 else "Rapport créé, mais certaines revues n'ont pas répondu (voir le journal)."
            self.etat_lancement.configure(text=msg)
            self.ecrire_journal(f"\n{msg}\n")
            self.rafraichir_liste()
            if self.ouvrir_rapport_stem(chemin.stem):
                self.onglets.select(1)
        else:
            self.etat_lancement.configure(text="Échec : voir le journal ci-dessous.")
            if code == -1:
                self.ecrire_journal(derniere + "\n")
            messagebox.showerror("Échec", "Le rapport n'a pas pu être créé. Le détail est dans le journal.", parent=self)

    # ------------------------------------------------------------------ #
    # Onglet 2 : rapports et corrections
    # ------------------------------------------------------------------ #

    def construire_rapports(self):
        f = ttk.Frame(self.onglets, padding=8)
        self.onglets.add(f, text="  Rapports et corrections  ")

        haut = ttk.Frame(f)
        haut.pack(fill="x")
        ttk.Label(haut, text="Rapport :").pack(side="left")
        self.var_rapport = tk.StringVar()
        self.choix_rapport = ttk.Combobox(haut, textvariable=self.var_rapport, state="readonly", width=34)
        self.choix_rapport.pack(side="left", padx=4)
        self.choix_rapport.bind("<<ComboboxSelected>>", lambda e: self.ouvrir_rapport_choisi())
        ttk.Button(haut, text="Actualiser", command=self.rafraichir_liste).pack(side="left", padx=2)
        ttk.Button(haut, text="Ouvrir dans le navigateur", command=self.ouvrir_navigateur).pack(side="left", padx=2)
        ttk.Label(haut, text="   Votre prénom :").pack(side="left")
        self.var_prenom = tk.StringVar(value=self.prefs.get("prenom", ""))
        e = ttk.Entry(haut, textvariable=self.var_prenom, width=14)
        e.pack(side="left", padx=4)
        e.bind("<FocusOut>", lambda ev: self.memoriser_prenom())

        filtres = ttk.Frame(f)
        filtres.pack(fill="x", pady=(8, 4))
        ttk.Label(filtres, text="Afficher :").pack(side="left")
        self.var_filtre = tk.StringVar(value="Tous les articles")
        self.choix_filtre = ttk.Combobox(filtres, textvariable=self.var_filtre, state="readonly", width=30, values=(
            ["Tous les articles", PRIORITE, "Retenus", "Corrigés", "Non corrigés"] + MATIERES
            + [vv.OTHER_LABEL, "Écartés (grands animaux, etc.)"]))
        self.choix_filtre.pack(side="left", padx=4)
        Bulle(self.choix_filtre, f"« {PRIORITE} » : les articles au classement douteux, les plus utiles à corriger")
        self.choix_filtre.bind("<<ComboboxSelected>>", lambda e: self.remplir_liste())
        ttk.Label(filtres, text="  Rechercher :").pack(side="left")
        self.var_recherche = tk.StringVar()
        self.var_recherche.trace_add("write", lambda *a: self.remplir_liste())
        ttk.Entry(filtres, textvariable=self.var_recherche, width=30).pack(side="left", padx=4)
        self.info_rapport = ttk.Label(filtres, text="", style="Aide.TLabel")
        self.info_rapport.pack(side="left", padx=10)

        # barre du bas placee AVANT les panneaux : quand la fenetre retrecit, elle reste visible
        bas = ttk.Frame(f)
        bas.pack(side="bottom", fill="x", pady=(8, 0))
        self.lbl_compte = ttk.Label(bas, text="", style="Titre.TLabel")
        self.lbl_compte.pack(side="left")
        ttk.Button(bas, text="Enregistrer les corrections", style="Accent.TButton",
                   command=self.enregistrer).pack(side="right")
        ttk.Button(bas, text="Importer un fichier de corrections…", command=self.importer).pack(side="right", padx=6)
        self.lbl_fichier = ttk.Label(bas, text="", style="Aide.TLabel")
        self.lbl_fichier.pack(side="left", padx=12)

        # separateur deplacable entre la liste et le detail (tailles minimales pour ne rien ecraser)
        panneaux = tk.PanedWindow(f, orient="horizontal", sashwidth=7, sashrelief="raised", bd=0,
                                  background="#d9d9d9", opaqueresize=True)
        panneaux.pack(fill="both", expand=True)

        # liste des articles
        gauche = ttk.Frame(panneaux)
        colonnes = ("corr", "prop", "pct", "revue", "titre")
        self.liste = ttk.Treeview(gauche, columns=colonnes, show="headings", selectmode="browse", height=8)
        for col, titre, larg, mini, ext in (("corr", "Correction", 110, 60, False),
                                            ("prop", "Proposé par le rapport", 150, 80, False),
                                            ("pct", "%", 42, 35, False), ("revue", "Revue", 55, 40, False),
                                            ("titre", "Titre", 250, 120, True)):
            self.liste.heading(col, text=titre, command=lambda c=col: self.trier(c))
            self.liste.column(col, width=larg, minwidth=mini, stretch=ext, anchor="center" if col == "pct" else "w")
        self.titres_colonnes = {c: self.liste.heading(c, "text") for c in colonnes}
        self.tri = None                 # (colonne, decroissant) ; None = ordre par defaut
        sbx = ttk.Scrollbar(gauche, orient="horizontal", command=self.liste.xview)
        self.liste.configure(xscrollcommand=sbx.set)
        sbx.pack(side="bottom", fill="x")
        self.liste.tag_configure("deja", background="#e3eefc")       # corrige dans un autre fichier
        self.liste.tag_configure("corrige", background="#fde7c4")
        self.liste.tag_configure("ecarte", foreground="#888")
        sb = ttk.Scrollbar(gauche, command=self.liste.yview)
        self.liste.configure(yscrollcommand=sb.set)
        self.liste.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.liste.bind("<<TreeviewSelect>>", lambda e: self.afficher_article())
        panneaux.add(gauche, minsize=350, stretch="always")

        # detail + correction (grille : seul le resume s'agrandit ou retrecit)
        droite = ttk.Frame(panneaux, padding=(10, 0, 0, 0))
        panneaux.add(droite, minsize=400, stretch="always")
        def placer_separateur(e):              # une seule fois, quand l'onglet a sa vraie largeur
            if e.width > 800:
                panneaux.sash_place(0, int(e.width * 0.58), 0)
                panneaux.unbind("<Configure>")
        panneaux.bind("<Configure>", placer_separateur)
        droite.columnconfigure(0, weight=1)
        droite.rowconfigure(4, weight=1)
        self.lbl_titre = ttk.Label(droite, text="Choisissez un article dans la liste.", style="Titre.TLabel",
                                   wraplength=380, justify="left")
        self.lbl_titre.grid(row=0, column=0, sticky="ew")
        self.lbl_meta = ttk.Label(droite, text="", style="Aide.TLabel", wraplength=380, justify="left")
        self.lbl_meta.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        liens = ttk.Frame(droite)
        liens.grid(row=2, column=0, sticky="ew", pady=4)
        self.bouton_pubmed = ttk.Button(liens, text="Voir sur PubMed", state="disabled",
                                        command=lambda: self.ouvrir_lien("url"))
        self.bouton_pubmed.pack(side="left")
        self.bouton_doi = ttk.Button(liens, text="DOI", state="disabled", command=lambda: self.ouvrir_lien("doi"))
        self.bouton_doi.pack(side="left", padx=4)
        self.lbl_prop = ttk.Label(droite, text="", wraplength=380, justify="left")
        self.lbl_prop.grid(row=3, column=0, sticky="ew", pady=(2, 4))
        for w in (self.lbl_titre, self.lbl_meta, self.lbl_prop):     # le texte se replie a la largeur du panneau
            w.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(150, e.width - 4)))

        cadre_corr = ttk.LabelFrame(droite, text=" Correction (matières correctes pour cet article) ", padding=8)
        cadre_corr.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        self.vars_matieres = {}
        grille = ttk.Frame(cadre_corr)
        grille.pack(fill="x")
        for i, m in enumerate(MATIERES + [AUTRE]):
            v = tk.BooleanVar()
            self.vars_matieres[m] = v
            ttk.Checkbutton(grille, text="Hors sujet / non retenu" if m == AUTRE else m, variable=v,
                            command=lambda m=m: self.cocher(m)).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 12))
        ligne_note = ttk.Frame(cadre_corr)
        ligne_note.pack(fill="x", pady=(6, 0))
        ttk.Label(ligne_note, text="Note (facultative) :").pack(side="left")
        self.var_note = tk.StringVar()
        self.var_note.trace_add("write", lambda *a: self.noter())
        ttk.Entry(ligne_note, textvariable=self.var_note).pack(side="left", fill="x", expand=True, padx=4)
        boutons = ttk.Frame(cadre_corr)
        boutons.pack(fill="x", pady=(6, 0))
        ttk.Button(boutons, text="Confirmer la proposition", command=self.confirmer).pack(side="left")
        ttk.Button(boutons, text="Annuler ma correction", command=self.annuler_correction).pack(side="left", padx=4)
        self.lbl_etat_corr = ttk.Label(cadre_corr, text="", style="Aide.TLabel", wraplength=360, justify="left")
        self.lbl_etat_corr.pack(fill="x", pady=(4, 0))
        self.lbl_etat_corr.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(150, e.width - 4)))

        cadre_resume = ttk.Frame(droite)
        cadre_resume.grid(row=4, column=0, sticky="nsew")
        self.resume = tk.Text(cadre_resume, wrap="word", width=30, height=4, font=("Segoe UI", 9), relief="flat",
                              background=self.cget("background"), state="disabled")
        sb2 = ttk.Scrollbar(cadre_resume, command=self.resume.yview)
        self.resume.configure(yscrollcommand=sb2.set)
        self.resume.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")

    def memoriser_prenom(self):
        if self.var_prenom.get().strip() != self.prefs.get("prenom", ""):
            self.prefs["prenom"] = self.var_prenom.get().strip()
            ecrire_prefs(self.prefs)

    def rafraichir_liste(self):
        self.liste_rapports = lister_rapports()
        valeurs = [self.nom_affiche(s) for s, _h, _j in self.liste_rapports]
        self.choix_rapport.configure(values=valeurs)
        if self.rapport is None and self.liste_rapports:
            self.ouvrir_rapport_stem(self.liste_rapports[0][0])

    @staticmethod
    def nom_affiche(stem):
        m = re.match(r"rapport_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})$", stem)
        return f"du {m.group(1)} au {m.group(2)}" if m else stem

    def ouvrir_rapport_choisi(self):
        i = self.choix_rapport.current()
        if i >= 0:
            self.ouvrir_rapport_stem(self.liste_rapports[i][0])

    def ouvrir_rapport_stem(self, stem):
        entree = next((t for t in self.liste_rapports if t[0] == stem), None)
        if entree is None:
            return False
        if not self.proposer_enregistrement():
            self.choix_rapport.set(self.nom_affiche(self.rapport["stem"]) if self.rapport else "")
            return False
        try:
            r = charger_rapport(entree[1], entree[2])
        except (OSError, ValueError) as e:
            messagebox.showerror("Rapport illisible", str(e), parent=self)
            return False
        r["stem"], r["html"] = stem, entree[1]
        self.rapport = r
        self.arts = {a["pmid"]: a for a in r["articles"]}
        self.corr, self.modifie = {}, False
        self.choix_rapport.set(self.nom_affiche(stem))
        fichier = self.fichier_corrections()
        if fichier and fichier.exists():
            self.corr, erreurs = lire_fichier_corrections(fichier)
            self.corr = {p: c for p, c in self.corr.items() if p in self.arts}
            self.lbl_fichier.configure(text=f"Corrections reprises de {fichier.name}")
        else:
            self.lbl_fichier.configure(text="")
        # corrections deja faites ailleurs (autres periodes, autres personnes) pour les articles de ce rapport
        self.autres = {p: l for p, l in corrections_du_dossier(CORRECTIONS, sauf=fichier).items() if p in self.arts}
        n_ret = sum(1 for a in r["articles"] if a["retenu"])
        info = f"{len(r['articles'])} articles · {n_ret} retenus"
        n_prio = sum(1 for a in r["articles"] if not self.est_corrige(a["pmid"]) and incertitude(a) is not None)
        if r["complet"]:
            info += f" · {n_prio} à vérifier en priorité"
        else:
            info += " · rapport ancien : relancez-le pour voir résumés et pourcentages"
        self.info_rapport.configure(text=info)
        self.pmid_courant = None
        self.remplir_liste()
        self.maj_compte()
        return True

    def fichier_corrections(self, prenom=None):
        prenom = self.var_prenom.get() if prenom is None else prenom
        if not (self.rapport and prenom.strip()):
            return None
        return CORRECTIONS / f"corrections_{self.rapport['periode']}_{nom_fichier_sur(prenom)}.csv"

    def ouvrir_navigateur(self):
        if self.rapport and self.rapport.get("html"):
            webbrowser.open(Path(self.rapport["html"]).resolve().as_uri())

    def ouvrir_lien(self, cle):
        a = self.arts.get(self.pmid_courant)
        if a and a.get(cle):
            webbrowser.open(a[cle] if cle == "url" else "https://doi.org/" + a[cle])

    def texte_propose(self, a):
        if not a["retenu"]:
            return "Écarté"
        if a["proposees"]:
            return libelle(a["proposees"])
        return vv.OTHER_LABEL

    def correction_ailleurs(self, p):
        """Correction retenue a l'entrainement parmi les AUTRES fichiers (la plus recente), ou None."""
        l = self.autres.get(p)
        return l[-1] if l else None

    def est_corrige(self, p):
        return p in self.corr or p in self.autres

    def base(self, p):
        """Matieres de depart d'un article : correction deja faite ailleurs, sinon proposition du rapport."""
        e = self.correction_ailleurs(p)
        return list(e["labels"]) if e else list(self.arts[p]["proposees"])

    def garder(self, a, filtre, recherche):
        if recherche and recherche not in a["titre"].lower() and recherche not in a["pmid"]:
            return False
        if filtre == PRIORITE:
            return not self.est_corrige(a["pmid"]) and incertitude(a) is not None
        if filtre == "Retenus":
            return a["retenu"]
        if filtre == "Corrigés":
            return self.est_corrige(a["pmid"])
        if filtre == "Non corrigés":
            return not self.est_corrige(a["pmid"])
        if filtre in MATIERES:
            return filtre in a["proposees"] or filtre in self.labels_courants(a["pmid"])
        if filtre == vv.OTHER_LABEL:
            return a["retenu"] and not a["proposees"]
        if filtre.startswith("Écartés"):
            return not a["retenu"]
        return True

    def remplir_liste(self):
        if not self.rapport:
            return
        filtre, recherche = self.var_filtre.get(), self.var_recherche.get().strip().lower()
        self.liste.delete(*self.liste.get_children())
        arts = [a for a in self.rapport["articles"] if self.garder(a, filtre, recherche)]
        ordre = {m: i for i, m in enumerate(MATIERES)}
        if filtre == PRIORITE:              # les plus douteux d'abord
            arts.sort(key=lambda a: -incertitude(a))
        else:
            arts.sort(key=lambda a: (not a["retenu"], ordre.get(a["proposees"][0], 99) if a["proposees"] else 98,
                                     -(a["confiance"] or 0)))
        if self.tri:                        # clic sur un en-tete de colonne
            col, decroissant = self.tri
            arts.sort(key=lambda a: self.cle_tri(a, col), reverse=decroissant)
        for a in arts:
            self.liste.insert("", "end", iid=a["pmid"], values=self.valeurs_ligne(a), tags=self.tags_ligne(a))
        if self.pmid_courant and self.liste.exists(self.pmid_courant):
            self.liste.selection_set(self.pmid_courant)
            self.liste.see(self.pmid_courant)

    def trier(self, col):
        """1er clic : tri (% du plus haut au plus bas, texte de A a Z) ; 2e clic : inverse ; 3e : ordre par defaut."""
        premier = col == "pct"
        if not self.tri or self.tri[0] != col:
            self.tri = (col, premier)
        elif self.tri[1] == premier:
            self.tri = (col, not premier)
        else:
            self.tri = None
        for c, titre in self.titres_colonnes.items():
            fleche = (" ▼" if self.tri[1] else " ▲") if self.tri and self.tri[0] == c else ""
            self.liste.heading(c, text=titre + fleche)
        self.remplir_liste()

    def cle_tri(self, a, col):
        if col == "pct":
            return -1 if a["confiance"] is None else a["confiance"]
        i = ("corr", "prop", "pct", "revue", "titre").index(col)
        v = self.valeurs_ligne(a)[i]
        return (v == "", v.lower())          # cases vides en dernier

    def valeurs_ligne(self, a):
        c, e = self.corr.get(a["pmid"]), self.correction_ailleurs(a["pmid"])
        corr = ("→ " + libelle(c["labels"])) if c else (("déjà : " + libelle(e["labels"])) if e else "")
        pct = "" if a["confiance"] is None else f"{a['confiance']:.0%}"
        return (corr, self.texte_propose(a), pct, a["revue"], a["titre"])

    def tags_ligne(self, a):
        tags = []
        if a["pmid"] in self.corr:
            tags.append("corrige")
        elif a["pmid"] in self.autres:
            tags.append("deja")
        if not a["retenu"]:
            tags.append("ecarte")
        return tags

    def maj_ligne(self, pmid):
        if self.liste.exists(pmid):
            a = self.arts[pmid]
            self.liste.item(pmid, values=self.valeurs_ligne(a), tags=self.tags_ligne(a))

    def afficher_article(self):
        sel = self.liste.selection()
        if not sel:
            return
        p = sel[0]
        self.pmid_courant = p
        a = self.arts[p]
        self.lbl_titre.configure(text=a["titre"] or "(sans titre)")
        meta = [x for x in (a["revue"], a["date"], a["espece"], f"PMID {p}") if x]
        self.lbl_meta.configure(text=" · ".join(meta))
        self.bouton_pubmed.configure(state="normal")
        self.bouton_doi.configure(state="normal" if a.get("doi") else "disabled")

        if not a["retenu"]:
            prop = "Écarté du rapport" + (f" : {a['motif']}" if a["motif"] else "")
        elif a["proposees"]:
            parts = [a["matiere"] + (f" {a['confiance']:.0%}" if a["confiance"] is not None else "")]
            parts += [f"{n} {p_:.0%}" if p_ is not None else n for n, p_ in a["secondaires"]]
            prop = "Proposé : " + " + ".join(parts)
        else:
            prop = vv.OTHER_LABEL
            if a.get("meilleure_piste"):
                n, p_ = a["meilleure_piste"]
                prop += f" (meilleure piste : {n} {p_:.0%})"
        self.lbl_prop.configure(text=prop)

        self.resume.configure(state="normal")
        self.resume.delete("1.0", "end")
        self.resume.insert("1.0", a["resume"] or ("(résumé non disponible)" if self.rapport["complet"]
                                                 else "(résumé non disponible dans ce rapport ancien)"))
        self.resume.configure(state="disabled")
        self.remplir_correction()

    def labels_courants(self, p):
        c = self.corr.get(p)
        return list(c["labels"]) if c else self.base(p)

    def remplir_correction(self):
        p = self.pmid_courant
        self.maj_en_cours = True
        courants = self.labels_courants(p)
        for m, v in self.vars_matieres.items():
            v.set(m in courants)
        self.var_note.set(self.corr.get(p, {}).get("note", ""))
        self.maj_en_cours = False
        self.maj_etat_correction()

    def maj_etat_correction(self):
        p = self.pmid_courant
        c, autres = self.corr.get(p), self.autres.get(p, [])
        lignes = []
        if c:
            lignes.append("Corrigé → " + libelle(c["labels"])
                          + (" (remplace la correction précédente)" if autres else ""))
        if len({frozenset(e["labels"]) for e in autres}) > 1:
            lignes.append("Désaccord entre fichiers : " + " ; ".join(decrire(e) for e in autres)
                          + ". Le plus récent l'emporte, sauf si vous corrigez ici.")
        elif autres:
            e = autres[-1]
            lignes.append(f"Déjà corrigé : {decrire(e)}" + (f" « {e['note']} »" if e["note"] else "")
                          + (". Modifiez les cases pour le remplacer." if not c else ""))
        if not lignes:
            lignes.append("Pas de correction : cochez les bonnes matières si la proposition est fausse.")
        self.lbl_etat_corr.configure(text="\n".join(lignes))

    def definir(self, p, labels, note):
        """Enregistre (en memoire) la correction de l'article p ; la supprime si elle n'apporte rien
        (identique a la correction deja faite ailleurs, ou a defaut a la proposition du rapport)."""
        init = self.base(p)
        if not labels:
            labels = [AUTRE] if (init or note) else []
        if not labels or (sorted(labels) == sorted(init) and not note):
            self.corr.pop(p, None)
        else:
            ordre = MATIERES + [AUTRE]
            self.corr[p] = {"labels": sorted(labels, key=ordre.index), "note": note, "date": dt.datetime.now()}
        self.modifie = True
        self.maj_ligne(p)
        self.maj_etat_correction()
        self.maj_compte()

    def cocher(self, m):
        p = self.pmid_courant
        if not p or self.maj_en_cours:
            return
        if m == AUTRE and self.vars_matieres[AUTRE].get():
            for x in MATIERES:
                self.vars_matieres[x].set(False)
        elif m != AUTRE and self.vars_matieres[m].get():
            self.vars_matieres[AUTRE].set(False)
        labels = [x for x, v in self.vars_matieres.items() if v.get()]
        self.definir(p, labels, self.var_note.get().strip())
        self.remplir_correction()          # "plus rien de coche" devient "Hors sujet"

    def noter(self):
        p = self.pmid_courant
        if not p or self.maj_en_cours:
            return
        self.definir(p, [x for x, v in self.vars_matieres.items() if v.get()], self.var_note.get().strip())

    def confirmer(self):
        """Enregistre explicitement la proposition comme correcte (utile pour l'entrainement)."""
        p = self.pmid_courant
        if not p:
            return
        a = self.arts[p]
        labels = list(a["proposees"]) or [AUTRE]
        note = self.var_note.get().strip() or "proposition confirmée"
        self.corr[p] = {"labels": labels, "note": note, "date": dt.datetime.now()}
        self.modifie = True
        self.maj_ligne(p)
        self.remplir_correction()
        self.maj_compte()

    def annuler_correction(self):
        p = self.pmid_courant
        if p and p in self.corr:
            del self.corr[p]
            self.modifie = True
            self.maj_ligne(p)
            self.remplir_correction()
            self.maj_compte()

    def maj_compte(self):
        n = len(self.corr)
        txt = f"{n} article{'s' if n > 1 else ''} corrigé{'s' if n > 1 else ''}"
        if self.modifie:
            txt += " (non enregistré)"
        n_autres = len(set(self.autres) - set(self.corr))
        if n_autres:
            txt += f" · {n_autres} déjà corrigé{'s' if n_autres > 1 else ''} dans d'autres fichiers"
        self.lbl_compte.configure(text=txt)
        self.title("Veille vétérinaire" + (" *" if self.modifie else ""))

    def importer(self):
        if not self.rapport:
            return
        chemin = filedialog.askopenfilename(parent=self, title="Fichier de corrections à importer",
                                            initialdir=CORRECTIONS, filetypes=[("Corrections CSV", "*.csv")])
        if not chemin:
            return
        lues, erreurs = lire_fichier_corrections(chemin)
        dans_rapport = {p: c for p, c in lues.items() if p in self.arts}
        self.corr.update(dans_rapport)
        self.modifie = self.modifie or bool(dans_rapport)
        self.remplir_liste()
        self.maj_compte()
        if self.pmid_courant:
            self.remplir_correction()
        msg = f"{len(dans_rapport)} corrections importées."
        if len(lues) > len(dans_rapport):
            msg += f"\n{len(lues) - len(dans_rapport)} concernent des articles absents de ce rapport (ignorées)."
        if erreurs:
            msg += "\n\nLignes ignorées :\n" + "\n".join(f"ligne {i} : {m}" for i, m in erreurs[:15])
        messagebox.showinfo("Import", msg, parent=self)

    def enregistrer(self):
        if not self.rapport:
            return False
        if not self.var_prenom.get().strip():
            nom = simpledialog.askstring("Prénom", "Votre prénom (il sert à nommer le fichier) :", parent=self)
            if not nom or not nom.strip():
                return False
            self.var_prenom.set(nom.strip())
        self.memoriser_prenom()
        fichier = self.fichier_corrections()
        CORRECTIONS.mkdir(exist_ok=True)
        with open(fichier, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(ENTETE)
            for p, c in self.corr.items():
                w.writerow([p, self.arts[p]["titre"], "+".join("autre" if x == AUTRE else x for x in c["labels"]),
                            c["note"], c["date"].isoformat(timespec="seconds") if c.get("date") else ""])
        self.modifie = False
        self.maj_compte()
        self.lbl_fichier.configure(text=f"Enregistré : corrections\\{fichier.name}")
        return True

    def proposer_enregistrement(self):
        """True si on peut continuer (enregistre, abandonne, ou rien a enregistrer)."""
        if not self.modifie:
            return True
        rep = messagebox.askyesnocancel("Corrections non enregistrées",
                                        "Enregistrer les corrections de ce rapport avant de continuer ?", parent=self)
        if rep is None:
            return False
        return self.enregistrer() if rep else True

    def quitter(self):
        self.memoriser_prenom()
        if str(self.bouton_lancer.cget("state")) == "disabled" and not messagebox.askyesno(
                "Tâche en cours", "Un rapport ou un entraînement est en cours : il sera interrompu.\n\nQuitter quand même ?",
                parent=self):
            return
        if self.proposer_enregistrement():
            self.destroy()

    # ------------------------------------------------------------------ #
    # Onglet 3 : format des corrections
    # ------------------------------------------------------------------ #

    def construire_aide(self):
        f = ttk.Frame(self.onglets, padding=10)
        self.onglets.add(f, text="  Format des corrections  ")
        cadre = ttk.Frame(f)
        cadre.pack(fill="both", expand=True)
        t = tk.Text(cadre, wrap="word", width=60, height=10, font=("Segoe UI", 10), padx=12, pady=10, relief="flat")
        sb = ttk.Scrollbar(cadre, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t.tag_configure("h", font=("Segoe UI", 12, "bold"), spacing1=10, spacing3=4)
        t.tag_configure("code", font=("Consolas", 10), background="#f2f2f2", lmargin1=20, lmargin2=20)
        t.tag_configure("b", font=("Segoe UI", 10, "bold"))

        matieres = "\n".join(f"    {m}" for m in MATIERES) + "\n    autre        (hors sujet / non retenu)"
        blocs = [
            ("h", "Corriger depuis l'interface (le plus simple)\n"),
            ("", "1. Onglet « Rapports et corrections » : choisissez le rapport et indiquez votre prénom.\n"
                 "2. Cliquez sur un article mal classé, puis cochez la ou les bonnes matières dans le cadre "
                 "« Correction ». « Hors sujet / non retenu » signifie que l'article ne relève d'aucune matière suivie. "
                 "Si la proposition est juste, vous pouvez la valider avec « Confirmer la proposition » (facultatif, "
                 "mais cela aide aussi le modèle). Le filtre « À vérifier en priorité » montre d'abord les articles "
                 "où le modèle hésite : ce sont les corrections les plus utiles. Un article déjà corrigé dans un "
                 "autre fichier apparaît « déjà : … » en bleu ; vous pouvez le recorriger, votre correction "
                 "l'emportera alors.\n"
                 "3. Cliquez sur « Enregistrer les corrections ». Le fichier est écrit directement dans le dossier "
                 "corrections\\ ; un nouvel enregistrement le remplace, il n'y a jamais de doublon.\n"
                 "4. Réentraînez le modèle (bouton « Réentraîner le modèle » de l'onglet « Nouveau rapport ») pour "
                 "qu'il en tienne compte. Pour partager vos corrections, faites un commit et un push du dossier "
                 "corrections\\ sur le dépôt Git.\n"),
            ("h", "Format du fichier (si vous l'écrivez ou le modifiez à la main)\n"),
            ("", "Nom : "), ("code", "corrections_<début>_<fin>_<prénom>.csv"),
            ("", "\n(n'importe quel nom en .csv fonctionne s'il est dans le dossier corrections\\).\n"
                 "Fichier texte CSV, séparateur point-virgule, une ligne d'en-tête puis un article par ligne :\n"),
            ("code", "pmid;titre;matiere_corrigee;note;date\n"
                     "42947482;Factors associated with ... lymphoma ...;Oncologie;;2026-11-27T10:15:00\n"
                     "42866960;... pyothorax: 103 cases ...;Pneumologie / ORL+Infectiologie;deux matières;2026-11-27\n"
                     "42906597;Advances in detection canine science ...;autre;hors sujet;\n"
                     "42915224;Systematic review ... food reactions.;gastro;le début du nom suffit;\n"),
            ("b", "\nColonnes\n"),
            ("", "• pmid (obligatoire) : le numéro PubMed de l'article.\n"
                 "• titre : pour vous relire, il n'est pas utilisé par le modèle.\n"
                 "• matiere_corrigee (obligatoire) : la ou les bonnes matières (voir ci-dessous).\n"
                 "• note : commentaire libre, facultatif, ignoré par le modèle.\n"
                 "• date : facultative, remplie automatiquement par l'interface (AAAA-MM-JJ, avec l'heure si possible). "
                 "Elle sert à départager deux corrections d'un même article.\n"),
            ("b", "\nValeurs acceptées dans matiere_corrigee\n"),
            ("code", matieres + "\n"),
            ("", "• Plusieurs matières : séparez-les par + (ou , ou |), par exemple "), ("code", "onco+hemato"),
            ("", ".\n• Le début d'un nom suffit s'il ne désigne qu'une seule matière : uro, hemato, infectio, endoc, neuro, "
                 "onco, gastro, pancr, pneumo.\n"
                 "• Majuscules et accents sont indifférents (« Gastroentérologie » = « gastroenterologie »).\n"
                 "• « autre » ou « hors sujet » : l'article ne relève d'aucune matière suivie. Si « autre » est combiné "
                 "à une matière, seule la matière est retenue.\n"
                 "• Une ligne dont une valeur est inconnue ou ambiguë est entièrement ignorée à l'entraînement : "
                 "vérifiez vos fichiers avec le bouton ci-dessous.\n"),
            ("b", "\nRègles\n"),
            ("", "• Si un même article est corrigé plusieurs fois, la correction la plus récente (colonne date) "
                 "l'emporte. Une correction sans date compte comme plus ancienne que toute correction datée ; entre "
                 "corrections sans date, c'est le fichier modifié le plus récemment qui l'emporte. La vérification du "
                 "dossier ci-dessous liste les désaccords.\n"
                 "• Les corrections pèsent 5 fois plus que les étiquettes automatiques (MeSH) lors de l'entraînement.\n"
                 "• Avec Excel : « Enregistrer sous » au format « CSV (séparateur : point-virgule) » ; les deux encodages "
                 "(UTF-8 et Windows) sont acceptés.\n"),
        ]
        for tag, texte in blocs:
            t.insert("end", texte, (tag,) if tag else ())
        t.configure(state="disabled")

        bas = ttk.LabelFrame(f, text=" Vérifier un fichier de corrections ", padding=8)
        bas.pack(side="bottom", fill="x", pady=(8, 0), before=cadre)    # reste visible si la fenetre retrecit
        ligne = ttk.Frame(bas)
        ligne.pack(fill="x")
        ttk.Button(ligne, text="Choisir un fichier…", command=self.verifier_fichier).pack(side="left")
        ttk.Button(ligne, text="Vérifier tout le dossier corrections", command=self.verifier_dossier).pack(side="left", padx=6)
        ttk.Button(ligne, text="Ouvrir le dossier corrections", command=self.ouvrir_dossier).pack(side="left")
        self.resultat_verif = tk.Text(bas, height=6, width=60, wrap="word", font=("Consolas", 9), state="disabled")
        self.resultat_verif.pack(fill="x", pady=(6, 0))

    def ecrire_verif(self, texte):
        self.resultat_verif.configure(state="normal")
        self.resultat_verif.delete("1.0", "end")
        self.resultat_verif.insert("1.0", texte)
        self.resultat_verif.configure(state="disabled")

    @staticmethod
    def bilan(chemin):
        try:
            lues, erreurs = lire_fichier_corrections(chemin)
        except (OSError, UnicodeDecodeError, csv.Error) as e:
            return f"{Path(chemin).name} : illisible ({e})"
        txt = f"{Path(chemin).name} : {len(lues)} correction(s) valide(s)"
        if not erreurs:
            return txt + ", aucun problème."
        return txt + f", {len(erreurs)} problème(s) :\n" + "\n".join(f"   ligne {i} : {m}" for i, m in erreurs)

    def verifier_fichier(self):
        chemin = filedialog.askopenfilename(parent=self, title="Fichier de corrections", initialdir=CORRECTIONS,
                                            filetypes=[("Corrections CSV", "*.csv"), ("Tous les fichiers", "*.*")])
        if chemin:
            self.ecrire_verif(self.bilan(chemin))

    def verifier_dossier(self):
        fichiers = sorted(CORRECTIONS.glob("*.csv"))
        if not fichiers:
            self.ecrire_verif("Aucun fichier .csv dans corrections\\.")
            return
        texte = "\n".join(self.bilan(p) for p in fichiers)
        d = desaccords(corrections_du_dossier(CORRECTIONS))
        if d:
            texte += (f"\n\nDésaccords : {len(d)} article(s) corrigé(s) différemment selon les fichiers. "
                      "Le fichier le plus récent l'emporte ; pour trancher, corrigez l'article dans l'interface.")
            for p, l in d.items():
                texte += f"\n   PMID {p} : " + "  |  ".join(decrire(e) for e in l) + f"  →  retenu : {l[-1]['fichier']}"
        else:
            texte += "\n\nAucun désaccord entre les fichiers."
        self.ecrire_verif(texte)

    def ouvrir_dossier(self):
        CORRECTIONS.mkdir(exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(CORRECTIONS)       # noqa: S606 (Windows)
        else:
            webbrowser.open(CORRECTIONS.as_uri())


if __name__ == "__main__":
    Application().mainloop()
