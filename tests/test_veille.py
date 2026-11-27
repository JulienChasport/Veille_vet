"""
Tests de la veille (sans reseau ni modele).  Lancer depuis le dossier du projet :
    python -m unittest discover -s tests -v

Les tests parcourent la liste des matieres plutot que de les ecrire en dur :
ajouter une matiere (ex. Cardiologie) ne demande pas de les modifier.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import veille_vet as vv            # noqa: E402
import entrainer_modele as em      # noqa: E402
import interface as ui             # noqa: E402

AUTRE = vv.CLASS_OTHER


def setUpModule():
    vv.log = lambda *a, **k: None        # pas de journal pendant les tests


def ecrire(dossier, nom, texte, encodage="utf-8-sig"):
    p = Path(dossier) / nom
    p.write_bytes(texte.encode(encodage))
    return p


class InterpretationDesMatieres(unittest.TestCase):
    """Valeurs de la colonne matiere_corrigee : ce que l'entrainement accepte ou ignore."""

    def test_chaque_matiere_par_son_nom_complet(self):
        for m in vv.CATEGORIES:
            with self.subTest(m=m):
                self.assertEqual(em.interpreter_matieres(m), ({m}, []))

    def test_chaque_matiere_a_une_requete_mesh(self):
        self.assertEqual(list(em.MESH), list(vv.CATEGORIES),
                         "ajouter une matiere dans CATEGORIES (veille_vet.py) ET dans MESH (entrainer_modele.py)")

    def test_abreviations_documentees(self):
        attendu = {"uro": "Uronephrologie", "hemato": "Hematologie / immunologie", "infectio": "Infectiologie",
                   "endoc": "Endocrinologie", "neuro": "Neurologie", "onco": "Oncologie",
                   "gastro": "Gastroenterologie", "pancr": "Pancreas / hepatologie", "pneumo": "Pneumologie / ORL"}
        for abr, m in attendu.items():
            if m in vv.CATEGORIES:
                with self.subTest(abr=abr):
                    self.assertEqual(em.interpreter_matieres(abr), ({m}, []))

    def test_accents_et_majuscules_indifferents(self):
        self.assertEqual(em.interpreter_matieres("Gastroentérologie")[0], {"Gastroenterologie"})
        self.assertEqual(em.interpreter_matieres("ONCOLOGIE")[0], {"Oncologie"})
        self.assertEqual(em.interpreter_matieres("  Hématologie / Immunologie ")[0], {"Hematologie / immunologie"})

    def test_plusieurs_matieres_et_separateurs(self):
        for valeur in ("onco+hemato", "onco, hemato", "onco|hemato", "Oncologie+Hematologie / immunologie"):
            with self.subTest(valeur=valeur):
                self.assertEqual(em.interpreter_matieres(valeur), ({"Oncologie", "Hematologie / immunologie"}, []))

    def test_hors_sujet(self):
        for valeur in ("autre", "Autre", "hors sujet", "Hors sujet / non retenu"):
            with self.subTest(valeur=valeur):
                self.assertEqual(em.interpreter_matieres(valeur), ({AUTRE}, []))
        self.assertEqual(em.interpreter_matieres("autre+onco")[0], {"Oncologie"}, "une matiere l'emporte sur 'autre'")

    def test_ambigu_ou_inconnu_signale(self):
        self.assertEqual(em.interpreter_matieres("p"), (set(), ["p"]))              # pancreas ou pneumologie ?
        labs, rejets = em.interpreter_matieres("onco+matiere_inexistante")
        self.assertEqual(rejets, ["matiere_inexistante"])


class LectureDesFichiersDeCorrections(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dossier = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_fichier_utf8_comme_ceux_de_l_interface(self):
        p = ecrire(self.dossier, "c.csv", "pmid;titre;matiere_corrigee;note\r\n"
                                          "111;Titre A;Oncologie+Hematologie / immunologie;à vérifier\r\n"
                                          "222;Titre B;autre;\r\n")
        lues, erreurs = ui.lire_fichier_corrections(p)
        self.assertEqual(erreurs, [])
        self.assertEqual(lues["111"], {"labels": ["Hematologie / immunologie", "Oncologie"], "note": "à vérifier",
                                       "date": None})
        self.assertEqual(lues["222"]["labels"], [AUTRE])

    def test_fichier_reenregistre_par_excel_en_cp1252(self):
        p = ecrire(self.dossier, "c.csv", "pmid;titre;matiere_corrigee;note\r\n333;Été;gastro;très bien\r\n", "cp1252")
        lues, erreurs = ui.lire_fichier_corrections(p)
        self.assertEqual((erreurs, lues["333"]["note"]), ([], "très bien"))

    def test_colonnes_manquantes(self):
        p = ecrire(self.dossier, "c.csv", "id;matiere\r\n1;onco\r\n")
        lues, erreurs = ui.lire_fichier_corrections(p)
        self.assertEqual(lues, {})
        self.assertEqual(erreurs[0][0], 1)

    def test_lignes_invalides_signalees_avec_leur_numero(self):
        p = ecrire(self.dossier, "c.csv", "pmid;titre;matiere_corrigee\r\n"
                                          "abc;x;onco\r\n"          # ligne 2 : pmid invalide
                                          "444;x;\r\n"              # ligne 3 : matiere vide
                                          "555;x;p\r\n"             # ligne 4 : ambigu
                                          "666;x;neuro\r\n")        # ligne 5 : valide
        lues, erreurs = ui.lire_fichier_corrections(p)
        self.assertEqual(list(lues), ["666"])
        self.assertEqual([i for i, _m in erreurs], [2, 3, 4])

    def test_interface_et_entrainement_lisent_pareil(self):
        ecrire(self.dossier, "c.csv", "pmid;titre;matiere_corrigee\r\n1;x;onco+hemato\r\n2;x;Hors sujet\r\n"
                                      "3;x;p\r\n4;x;Gastroentérologie\r\n")
        lues_ui, _ = ui.lire_fichier_corrections(Path(self.dossier) / "c.csv")
        lues_em = em.lire_corrections(str(Path(self.dossier) / "*.csv"))
        self.assertEqual({p: set(c["labels"]) for p, c in lues_ui.items()}, lues_em)

    def test_le_fichier_le_plus_recent_l_emporte(self):
        ancien = ecrire(self.dossier, "a.csv", "pmid;titre;matiere_corrigee\r\n7;x;onco\r\n")
        recent = ecrire(self.dossier, "b.csv", "pmid;titre;matiere_corrigee\r\n7;x;neuro\r\n")
        t = time.time()
        os.utime(recent, (t - 3600, t - 3600))      # b.csv plus ancien que a.csv malgre l'ordre alphabetique
        os.utime(ancien, (t, t))
        self.assertEqual(em.lire_corrections(str(Path(self.dossier) / "*.csv"))["7"], {"Oncologie"})


class DateDesCorrections(unittest.TestCase):
    """La colonne 'date' fait foi : la date des fichiers sur le disque change a chaque git clone/pull."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.motif = str(Path(self.tmp.name) / "*.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def fichier(self, nom, lignes, age_disque):
        p = ecrire(self.tmp.name, nom, "pmid;titre;matiere_corrigee;note;date\r\n" + "".join(l + "\r\n" for l in lignes))
        t = time.time() - age_disque
        os.utime(p, (t, t))
        return p

    def deux_choix(self):
        """Ce que retiennent l'entrainement et l'interface pour le PMID 1."""
        return (em.lire_corrections(self.motif)["1"],
                set(ui.corrections_du_dossier(self.tmp.name)["1"][-1]["labels"]))

    def test_la_date_ecrite_l_emporte_sur_la_date_du_fichier(self):
        self.fichier("recent.csv", ["1;x;neuro;;2026-11-20T09:00:00"], age_disque=3600)
        self.fichier("telecharge_apres.csv", ["1;x;onco;;2026-10-02T09:00:00"], age_disque=0)   # git pull recent
        self.assertEqual(self.deux_choix(), ({"Neurologie"}, {"Neurologie"}))

    def test_sans_date_compte_comme_plus_ancien(self):
        self.fichier("date.csv", ["1;x;neuro;;2026-01-01"], age_disque=3600)
        self.fichier("sans_date.csv", ["1;x;onco;;"], age_disque=0)
        self.assertEqual(self.deux_choix(), ({"Neurologie"}, {"Neurologie"}))

    def test_sans_date_des_deux_cotes_le_fichier_le_plus_recent(self):
        self.fichier("a.csv", ["1;x;neuro;;"], age_disque=3600)
        self.fichier("b.csv", ["1;x;onco;;"], age_disque=0)
        self.assertEqual(self.deux_choix(), ({"Oncologie"}, {"Oncologie"}))

    def test_formats_de_date(self):
        attendu = dt.datetime(2026, 11, 27, 10, 15)
        for v in ("2026-11-27T10:15:00", "2026-11-27 10:15", "27/11/2026 10:15"):   # interface, Excel
            self.assertEqual(em.lire_date_correction(v), attendu)
        self.assertEqual(em.lire_date_correction("27/11/2026"), dt.datetime(2026, 11, 27))
        self.assertIsNone(em.lire_date_correction(""))
        self.assertIsNone(em.lire_date_correction("hier"))

    def test_date_ecrite_par_l_interface_relue(self):
        d = dt.datetime(2026, 11, 27, 10, 15, 42)
        self.assertEqual(em.lire_date_correction(d.isoformat(timespec="seconds")), d)


class CorrectionsDeTousLesFichiers(unittest.TestCase):
    """Corrections deja faites dans d'autres fichiers (autres periodes, autres personnes) et desaccords."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d, t = self.tmp.name, time.time()
        self.a = ecrire(d, "a.csv", "pmid;titre;matiere_corrigee\r\n1;x;onco\r\n2;x;neuro\r\n")
        self.b = ecrire(d, "b.csv", "pmid;titre;matiere_corrigee\r\n1;x;hemato\r\n3;x;autre\r\n")
        self.c = ecrire(d, "c.csv", "pmid;titre;matiere_corrigee\r\n2;x;Neurologie\r\n")
        for i, p in enumerate((self.b, self.c, self.a)):       # ordre chronologique : b, c, puis a
            os.utime(p, (t - 300 + i * 100, t - 300 + i * 100))

    def tearDown(self):
        self.tmp.cleanup()

    def test_du_plus_ancien_au_plus_recent(self):
        toutes = ui.corrections_du_dossier(self.tmp.name)
        self.assertEqual([e["fichier"] for e in toutes["1"]], ["b.csv", "a.csv"])
        self.assertEqual(toutes["1"][-1]["labels"], ["Oncologie"])          # celle que l'entrainement retient

    def test_meme_choix_que_l_entrainement(self):
        toutes = ui.corrections_du_dossier(self.tmp.name)
        retenues = em.lire_corrections(str(Path(self.tmp.name) / "*.csv"))
        self.assertEqual({p: set(l[-1]["labels"]) for p, l in toutes.items()}, retenues)

    def test_exclut_son_propre_fichier(self):
        toutes = ui.corrections_du_dossier(self.tmp.name, sauf=self.a)
        self.assertEqual([e["fichier"] for e in toutes["1"]], ["b.csv"])

    def test_desaccords(self):
        d = ui.desaccords(ui.corrections_du_dossier(self.tmp.name))
        self.assertEqual(list(d), ["1"])      # 2 : meme matiere dans deux fichiers, pas un desaccord


class Dates(unittest.TestCase):
    def test_formats_acceptes(self):
        for s in ("2026-03-05", "05/03/2026", "05-03-2026", " 2026-03-05 "):
            self.assertEqual(ui.lire_date(s), dt.date(2026, 3, 5))
        with self.assertRaises(ValueError):
            ui.lire_date("31/02/2026")

    def test_raccourcis_en_mois(self):
        self.assertEqual(ui.moins_mois(dt.date(2026, 11, 27), 3), dt.date(2026, 8, 27))
        self.assertEqual(ui.moins_mois(dt.date(2026, 2, 15), 6), dt.date(2025, 8, 15))
        self.assertEqual(ui.moins_mois(dt.date(2026, 5, 31), 3), dt.date(2026, 2, 28))   # fin de mois


class PrioriteDeVerification(unittest.TestCase):
    @staticmethod
    def art(probas, retenu=True):
        return {"retenu": retenu, "probas": probas}

    def test_hesitation_detectee(self):
        self.assertIsNotNone(ui.incertitude(self.art({"Oncologie": 0.5, "Neurologie": 0.02})))
        self.assertIsNotNone(ui.incertitude(self.art({"Oncologie": 0.97, "Neurologie": 0.4})))

    def test_classement_sur_ignore(self):
        self.assertIsNone(ui.incertitude(self.art({"Oncologie": 0.95, "Neurologie": 0.03})))
        self.assertIsNone(ui.incertitude(self.art({"Oncologie": 0.04})))
        self.assertIsNone(ui.incertitude(self.art({"Oncologie": 0.5}, retenu=False)))

    def test_le_plus_douteux_d_abord(self):
        self.assertGreater(ui.incertitude(self.art({"Oncologie": 0.5})), ui.incertitude(self.art({"Oncologie": 0.62})))


class RapportEtInterface(unittest.TestCase):
    """Chaine complete sans reseau ni modele : article -> rapport HTML + JSON -> lecture par l'interface."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def articles(self):
        bruts = [
            {"pmid": "1", "journal": "JVIM", "date": "2026", "title": "Chemotherapy for lymphoma in dogs",
             "abstract": "Dogs with multicentric lymphoma received CHOP chemotherapy.", "mesh": [], "keywords": [],
             "pubtypes": [], "doi": "", "url": "u1"},
            {"pmid": "2", "journal": "AJVR", "date": "2026", "title": "Lameness in horses",
             "abstract": "Equine study of 40 horses.", "mesh": [], "keywords": [], "pubtypes": [], "doi": "", "url": "u2"},
        ]
        arts = [vv.filtrer_espece(b) for b in bruts]
        for a in arts:
            if a["keep"]:
                vv.matieres_mots_cles(a)
        return arts

    def test_html_sans_code_de_correction(self):
        page = vv.build_html(self.articles(), dt.date(2026, 10, 1), dt.date(2026, 10, 31), "edat", [])
        self.assertNotIn("<script", page)
        self.assertIn("interface.bat", page)

    def test_json_relu_par_l_interface(self):
        d = Path(self.tmp.name)
        vv.write_json(d / "rapport_2026-10-01_2026-10-31.json", self.articles(),
                      dt.date(2026, 10, 1), dt.date(2026, 10, 31), "note", [])
        r = ui.charger_rapport(None, d / "rapport_2026-10-01_2026-10-31.json")
        self.assertTrue(r["complet"])
        self.assertEqual(r["periode"], "2026-10-01_2026-10-31")
        par_pmid = {a["pmid"]: a for a in r["articles"]}
        self.assertEqual(par_pmid["1"]["proposees"][0], "Oncologie")
        self.assertFalse(par_pmid["2"]["retenu"])

    def test_anciens_rapports_html_toujours_lisibles(self):
        html = ("<html><script>\nconst PERIODE = \"2026-09-01_2026-09-30\";\n"
                "const ARTS = {\"9\": {\"t\": \"Titre <\\/b>\", \"l\": [\"Oncologie\"]}};\nconst X = 1;</script>")
        p = ecrire(self.tmp.name, "rapport_2026-09-01_2026-09-30.html", html, "utf-8")
        r = ui.charger_rapport(p, None)
        self.assertFalse(r["complet"])
        self.assertEqual(r["articles"][0]["titre"], "Titre </b>")
        self.assertEqual(r["articles"][0]["proposees"], ["Oncologie"])


class HistoriqueEntrainements(unittest.TestCase):
    def test_ajout_et_limite(self):
        with tempfile.TemporaryDirectory() as d:
            chemin = Path(d) / "h.json"
            for i in range(55):
                em.enregistrer_historique(chemin, {"i": i})
            hist = json.loads(chemin.read_text(encoding="utf-8"))
            self.assertEqual((len(hist), hist[-1]["i"]), (50, 54))

    def test_evolution(self):
        self.assertEqual(ui.evolution(0.70, 0.67), "+3 pts")
        self.assertEqual(ui.evolution(0.70, 0.70), "=")
        self.assertEqual(ui.evolution(0.70, None), "")


if __name__ == "__main__":
    unittest.main()
