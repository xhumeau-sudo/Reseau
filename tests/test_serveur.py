import base64
import datetime as dt
import hmac
import http.client
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote, urlencode

from serveur import histoire, maison
from serveur.__main__ import CONFIRMER, ESSAIS, PAUSE, SESSION, fabrique
from serveur.histoire import Histoire
from serveur.reglages import Reglages
from serveur.releve import Releve

A = "2026-01-01T12:00:00+01:00"
CODE = "code-de-test-pour-la-carte-0123456789"
REP = "mac:02:00:00:00:00:09"


def m(v):
    return {"v": v, "a": A if v is not None else None}


def appareil(ident, **k):
    d = {"id": ident, "nom": ident, "type": "inconnu", "type_source": None, "piece": None, "ip": None, "mac": ident.removeprefix("mac:"),
         "connecte": m(True), "derniere_connexion": None, "invite": False, "equipement_reseau": False,
         "lien": {"type": "wifi_5", "port": "vap5", "signal_dbm": m(None)}, "parent": "livebox", "parent_statut": "confirme",
         "debit": {"descendant_bps": m(None), "montant_bps": m(None), "source": None}, "en_ligne_allinone": m(None), "mesures": {}}
    return {**d, **k}


def cable(port="ETH0"):
    return {"type": "cable", "port": port, "signal_dbm": m(None)}


def carte(**k):
    volet = {"type": "volet", "mac": None, "connecte": m(None), "en_ligne_allinone": m(True), "parent": "allinone:passerelle",
             "lien": {"type": "radio", "port": None, "signal_dbm": m(None)}}
    return {
        "format": 1, "genere_a": A,
        "sources": {"compteurs": {"quoi": "débits", "derniere": A, "a_jour": True}, "ping": {"quoi": "ping", "derniere": None, "a_jour": False}},
        "internet": {"connecte": m(True), "type_lien": m("x"), "ping_ms": m(4), "descendant_bps": m(8000), "montant_bps": m(None)},
        "livebox": {"id": "livebox", "modele": "Livebox", "interfaces": [
            {"id": "vap5", "nom": "5", "type": "wifi", "descendant_bps": m(80), "montant_bps": m(8)},
            {"id": "vap2", "nom": "2", "type": "wifi", "descendant_bps": m(None), "montant_bps": m(8)},
            {"id": "ETH0", "nom": "eth", "type": "cable", "descendant_bps": m(800), "montant_bps": m(1600)}]},
        "appareils": [
            appareil("mac:02:00:00:00:00:01", nom="Tel", type="telephone", ip="192.0.2.5",
                     debit={"descendant_bps": m(800), "montant_bps": m(80), "source": "compteurs_wifi"}),
            appareil("mac:02:00:00:00:00:02", nom="Galaxy-Tab", type="telephone", connecte=m(False), invite=True),
            appareil(REP, nom="Rep", type="repeteur", lien=cable(), parent="suppose:switch-ETH0", parent_statut="suppose"),
            appareil("mac:02:00:00:00:00:03", nom="Prise", type="prise", parent=REP, mesures={"puissance_w": m(7.5), "allumee": m(True)}),
            appareil("suppose:switch-ETH0", nom="Switch", type="switch", mac=None, lien=cable(), connecte=m(None), parent_statut="suppose"),
            appareil("allinone:nas", nom="Mon NAS", type="nas", lien=cable(), parent="suppose:switch-ETH0", parent_statut="suppose"),
            appareil("allinone:passerelle", nom="Boîtier", type="passerelle"),
            appareil("allinone:v1", **{**volet, "nom": "Salon", "mesures": {"ouverture_pct": m(25), "position": "supposee"}}),
            appareil("allinone:v2", **{**volet, "nom": "Bureau", "mesures": {"ouverture_pct": m(0), "position": "confirmee"}})],
        "nas": {"id": "allinone:nas", "modele": "DS", "processeur_pct": m(5), "memoire_pct": m(None), "temperature_c": m(30),
                "reseau": [{"interface": "eth0", "descendant_bps": m(16), "montant_bps": m(8)}, {"interface": "eth1", "descendant_bps": m(None), "montant_bps": m(0)}],
                "disques": [{"id": "sata1", "nom": "Drive 1", "etat": m("normal"), "temperature_c": m(25), "lecture_octets_s": m(10), "ecriture_octets_s": m(None)}],
                "volumes": [{"nom": "Volume 1", "total_octets": m(200), "utilise_octets": m(50)}],
                "services": [{"nom": "Jellyfin", "port": 1, "en_marche": m(True)}, {"nom": "Autre", "port": 2, "en_marche": m(False)}], "conteneurs": []}, **k}


def reglages(**conf):
    with TemporaryDirectory() as d:
        f = Path(d) / "c.json"
        f.write_text(json.dumps(conf), encoding="utf-8")
        return Reglages({"CARTE_CODE": CODE}, f)


class TraductionTest(unittest.TestCase):
    def setUp(self):
        self.e = maison.traduire(carte(), reglages())
        self.a = {a["nom"]: a for a in self.e["appareils"]}

    def test_debits_en_octets_et_inconnu_jamais_zero(self):
        self.assertEqual((self.e["internet"]["down"], self.e["internet"]["up"]), (1000, None))
        self.assertEqual((self.a["Tel"]["down"], self.a["Tel"]["up"]), (100, 10))
        self.assertIsNone(self.a["Rep"]["down"])
        self.assertEqual((self.e["wifi"]["down"], self.e["wifi"]["up"]), (10, 2))

    def test_aucune_adresse_mac_ne_sort(self):
        self.assertNotIn("02:00:00", json.dumps(self.e))

    def test_parents(self):
        self.assertEqual(self.a["Tel"]["parent"], "livebox")
        self.assertEqual(self.a["Prise"]["parent"], self.a["Rep"]["id"])
        self.assertEqual((self.a["Rep"]["parent"], self.a["Rep"]["suppose"]), (self.a["Switch"]["id"], True))

    def test_switch_suppose_visible_avec_le_debit_de_sa_prise(self):
        s = self.a["Switch"]
        self.assertEqual((s["actif"], s["deduit"], s["down"], s["up"]), (True, True, 100, 200))

    def test_capacite_connue_seulement_sur_la_box(self):
        """Un lien n'est dit saturé que si on sait ce qu'il peut porter."""
        c = carte()
        c["livebox"]["interfaces"][2]["lien_mbps"] = m(1000)
        a = {x["nom"]: x.get("capacite") for x in maison.traduire(c, reglages())["appareils"]}
        self.assertEqual((a["Switch"], a["Rep"], a["Tel"]), (1000, None, None))

    def test_volets_en_une_seule_case(self):
        v = self.a["2 volets"]
        self.assertEqual(v["infos"], [["Bureau", "fermé"], ["Salon", "ouvert à 25 % (supposé)"]])
        self.assertEqual((v["parent"], v["actif"]), (self.a["Boîtier"]["id"], True))

    def test_nas_a_part(self):
        n = self.e["nas"]
        self.assertNotIn("Mon NAS", self.a)
        self.assertEqual((n["nom"], n["down"], n["up"], n["parent"]), ("Mon NAS", 2, 1, self.a["Switch"]["id"]))
        self.assertEqual(n["infos"], [["Modèle", "DS"], ["Processeur", "5 %"], ["Température", "30 °C"], ["Volume 1", "rempli à 25 %, 0 Go libres"]])
        self.assertEqual((n["disques"][0]["lecture"], n["disques"][0]["ecriture"]), (10, None))
        self.assertEqual([(s["nom"], s["ok"]) for s in n["services"]], [("Jellyfin", True), ("Autre", False)])

    def test_mesures_lisibles(self):
        self.assertEqual(self.a["Prise"]["infos"], [["Allumé", "oui"], ["Puissance", "7,5 W"]])
        self.assertEqual(self.a["Prise"]["valeur"], "7,5 W")
        self.assertEqual((self.a["Galaxy-Tab"]["icone"], self.a["Galaxy-Tab"]["lien"], self.a["Galaxy-Tab"]["actif"]), ("tablette", "invite", False))

    def test_noms_personnels(self):
        e = maison.traduire(carte(), reglages(appareils={"192.0.2.5": {"nom": "Mon tel"}, "Rep": {"masquer": True}}, services={"Autre": {"masquer": True}}))
        noms = [a["nom"] for a in e["appareils"]]
        self.assertIn("Mon tel", noms)
        self.assertNotIn("Rep", noms)
        self.assertEqual(len(e["nas"]["services"]), 1)

    def test_source_essentielle_en_panne_dite(self):
        c = carte()
        c["sources"]["compteurs"]["a_jour"] = False
        self.assertEqual(maison.traduire(c, reglages())["erreurs"], ["Pas de mesure récente : débits"])

    def test_nas_inconnu(self):
        c = carte(appareils=[])
        c["nas"].update(modele=None, services=[])
        self.assertIsNone(maison.traduire(c, reglages())["nas"])


class InstallesTest(unittest.TestCase):
    def test_tout_ce_qui_est_installe_sur_le_nas(self):
        """Un conteneur sans service connu d'allinone (Radarr…) a sa case ; un conteneur annexe est dans la fiche du principal."""
        c = carte()
        c["nas"]["services"].append({"nom": "Vidéos", "port": 3, "en_marche": m(True)})
        c["nas"]["conteneurs"] = [{"nom": n, "en_marche": m(v)} for n, v in
                                  (("radarr", True), ("jellyfin", True), ("autre-updater", True), ("autre", False), ("mon-outil", False), ("videos", True))]
        e = maison.traduire(c, reglages())
        s = {x["nom"]: x for x in e["nas"]["services"]}
        self.assertEqual(list(s), ["Jellyfin", "Autre", "Vidéos", "Mon outil", "Radarr"])
        self.assertEqual((s["Radarr"]["ok"], s["Radarr"]["port"], s["Radarr"]["icone"], s["Mon outil"]["ok"]), (True, None, "radarr", False))
        self.assertEqual(s["Autre"]["conteneurs"], [["autre", "arrêté"], ["autre-updater", "en marche"]])
        self.assertIn(["Conteneurs", "4 en marche sur 6"], e["nas"]["infos"])


class CommandesTest(unittest.TestCase):
    TOUT = ["allumer", "couper", "demarrer", "base", "redemarrer", "exploser"]

    def test_la_carte_refuse_ce_qui_couperait_le_reseau(self):
        """Même si allinone l'annonçait par erreur."""
        c = carte()
        for a in c["appareils"]:
            a["commandes"] = self.TOUT
        c["appareils"].append(appareil("mac:02:00:00:00:00:77", nom="Prise box salon", type="prise", commandes=self.TOUT))
        c["nas"]["conteneurs"] = [{"nom": n, "en_marche": m(True), "commandes": self.TOUT} for n in ("radarr", "domotique", "homeadmin", "reseau", "jellyfin-tailscale")]
        e = maison.traduire(c, reglages())
        a = {x["nom"]: x.get("commandes", []) for x in e["appareils"]}
        self.assertEqual(a["Prise"], ["allumer", "couper", "demarrer", "base"])
        self.assertEqual([a[n] for n in ("Rep", "Switch", "Boîtier", "Prise box salon")], [[]] * 4)
        self.assertEqual([k for k in e["cibles"] if k.startswith("c:")], ["c:radarr"])
        self.assertEqual(e["cibles"]["c:radarr"], {"id": "radarr", "genre": "conteneur", "commandes": ["redemarrer"]})
        self.assertNotIn(maison.identifiant(c["nas"]["id"]), e["cibles"])

    def test_volets_commandables_un_par_un(self):
        c = carte()
        for a in c["appareils"]:
            if a["type"] in ("volet", "passerelle"):
                a["commandes"] = ["ouvrir", "fermer", "stop", *self.TOUT]
        e = maison.traduire(c, reglages())
        v = next(a for a in e["appareils"] if a["genre"] == "volet")["volets"]
        self.assertEqual([(x["nom"], x["etat"], x["commandes"]) for x in v],
                         [("Bureau", "fermé", ["ouvrir", "fermer", "stop"]), ("Salon", "ouvert à 25 % (supposé)", ["ouvrir", "fermer", "stop"])])
        self.assertEqual({k: x["id"] for k, x in e["cibles"].items()}, {x["id"]: i for x, i in zip(v, ("allinone:v2", "allinone:v1"))})      # jamais la passerelle

    def test_rien_d_annonce_rien_de_permis(self):
        self.assertEqual(maison.traduire(carte(), reglages())["cibles"], {})


class HistoireTest(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d, self.t = d.name, dt.datetime(2026, 1, 5, 12).timestamp()
        self.h = self.neuve()

    def neuve(self):
        h = Histoire(self.d, lambda: self.t)
        self.addCleanup(h.bd.close)
        return h

    def passe(self, apres=300, **k):
        self.t += apres
        base = {"actif": True, "suivi": True, "d": None, "u": None, "source": "compteurs_wifi", "down": None, "up": None, "releves": None}
        self.h.noter({i: {**base, **v} for i, v in k.items()})

    def test_total_par_compteurs(self):
        self.passe(tel={"d": 1000, "u": 100})
        self.passe(tel={"d": 4000, "u": 150})
        self.passe(tel={"d": 500, "u": 10})                      # compteur reparti de zéro : au moins ce qu'il a compté depuis
        self.assertEqual(self.h.resume()["jour"], {"tel": [3500, 60]})
        r = self.h.details("tel")
        self.assertEqual([list(p[1:]) for p in r["points"]], [[300, 1, 3000, 50], [300, 1, 500, 10]])
        self.assertEqual([list(j) for j in r["jours"]], [["2026-01-05", 3500, 60, 600, 0]])

    def test_total_estime_sans_compteur(self):
        for _ in range(2):
            self.passe(pc={"down": 10, "up": 2, "source": "releves_livebox"})
        self.assertEqual([list(j) for j in self.h.details("pc")["jours"]], [["2026-01-05", 3000, 600, 300, 1]])

    def test_total_exact_avec_les_releves_de_la_box(self):
        self.passe(pc={"releves": [[1, 5, 5], [2, 5, 5]], "down": 9})
        self.passe(pc={"releves": [[2, 5, 5], [3, 100, 1], [4, 50, 1]], "down": 9})
        self.assertEqual([list(j) for j in self.h.details("pc")["jours"]], [["2026-01-05", 150, 2, 300, 0]])

    def test_releves_de_la_box_tels_qu_allinone_les_envoie(self):
        """15 minutes de relevés à chaque lecture : chacun compte une seule fois, et le total n'est pas estimé."""
        def lire(fin):
            c = carte()
            a = next(x for x in c["appareils"] if x["nom"] == "Prise")
            a["debit"] = {**a["debit"], "source": "releves_livebox", "releves": [[dt.datetime.fromtimestamp(fin - 30 * k, dt.timezone.utc).isoformat(), 300, 30] for k in reversed(range(30))]}
            e = maison.traduire(c, reglages())
            i = next(x["id"] for x in e["appareils"] if x["nom"] == "Prise")
            self.h.noter({i: e["mesures"][i]})
            return i
        lire(self.t)
        self.t += 300
        i = lire(self.t)
        self.assertEqual([list(j) for j in self.h.details(i)["jours"]], [["2026-01-05", 3000, 300, 300, 0]])

    def test_absent_et_trou_ne_se_confondent_pas(self):
        self.passe(tel={"d": 0, "u": 0})
        self.passe(tel={"actif": False})
        self.passe(3600, tel={"d": 9000, "u": 0})                # une heure sans passage : rien n'est inventé
        self.passe(tel={"d": 9500, "u": 0})
        r = self.h.details("tel")
        self.assertEqual([list(p[1:]) for p in r["points"]], [[300, 0, None, None], [300, 1, 500, 0]])
        self.assertEqual(r["jours"][0][3], 300)

    def test_appareil_jamais_vu(self):
        self.passe(a={}, b={"actif": False})
        self.assertEqual(self.h.resume()["nouveaux"], {})        # premier passage : tout ce qui est là est connu
        self.passe(a={}, b={}, c={}, internet={"suivi": False})
        self.assertEqual(list(self.h.resume()["nouveaux"]), ["c"])
        self.assertEqual(list(self.neuve().resume()["nouveaux"]), ["c"])
        self.assertFalse(self.h.reconnaitre("a"))
        self.assertTrue(self.h.reconnaitre("c"))
        self.passe(c={})
        self.assertEqual(self.neuve().resume()["nouveaux"], {})

    def test_tout_survit_a_un_redemarrage(self):
        self.passe(tel={"d": 0, "u": 0})
        self.passe(tel={"d": 70, "u": 7})
        self.assertTrue(self.h.placer("tel", -4, 9))
        r = self.neuve().resume()
        self.assertEqual((r["jour"], r["places"]), ({"tel": [70, 7]}, {"tel": [-4, 9]}))
        self.t += 86400
        self.assertEqual(self.h.resume()["jour"], {})

    def test_la_memoire_reste_petite(self):
        self.passe(tel={})
        for _ in range(5):
            self.passe(tel={})
        self.passe(3 * 86400, tel={})
        self.assertEqual(self.h.bd.execute("SELECT COUNT(*) FROM point").fetchone()[0], 0)

    def test_debit_et_connexions_de_chaque_service(self):
        c = carte()
        mac = next(a for a in c["appareils"] if a.get("mac") and a["id"] != c["nas"]["id"])
        def ct(nom, d, hote=False, de=None):
            return {"nom": nom, "en_marche": m(True), "descendant_bps": m(d), "montant_bps": m(d), "reseau_hote": hote, "reseau_de": de}
        c["nas"]["conteneurs"] = [ct("synchro", 800), ct("jeu", 80), ct("jeu-tailscale", 80, de="jeu"), ct("portail", None, True), ct("portail-updater", 8)]
        c["nas"]["connexions"] = [{"service": s, "avec": a, "nombre": m(k)} for s, a, k in (
            ("jeu", "internet", 3), ("jeu-tailscale", "internet", 1), ("portail", mac["id"], 2), (None, "livebox", 19), ("portail", None, 1), ("DSM", "tailscale", 1), ("synchro", "internet", None))]
        n = maison.traduire(c, reglages())["nas"]
        s = {x["nom"]: x for x in n["services"]}
        self.assertEqual([(s[k]["down"], s[k]["hote"]) for k in ("Synchro", "Jeu", "Portail")], [(100, False), (10, False), (None, True)])   # ni compté deux fois, ni celui de l'annexe
        ident = maison.identifiant("mac:" + mac["mac"].upper())
        self.assertEqual([(x["service"], x["avec"], x["nombre"]) for x in n["connexions"]],
                         [("s:Jeu", "internet", 4), ("s:Portail", ident, 2), (None, "livebox", 19), ("s:Portail", None, 1), (None, "tailscale", 1)])
        self.assertEqual(maison.traduire(carte(), reglages())["nas"]["connexions"], [])

    def test_processeur_et_memoire_du_nas_et_de_chaque_service(self):
        c = carte()
        c["nas"]["memoire_pct"] = m(46)
        c["nas"]["conteneurs"] = [{"nom": "radarr", "en_marche": m(True), "processeur_pct": m(1.5), "memoire_octets": m(1000), "descendant_bps": m(800)},
                                  {"nom": "radarr-db", "en_marche": m(True), "processeur_pct": m(0.5), "memoire_octets": m(None)},
                                  {"nom": "sonarr", "en_marche": m(True)}, {"nom": "arrete", "en_marche": m(False), "processeur_pct": m(0), "memoire_octets": m(0)}]
        c["nas"]["processus"] = [{"nom": "synoindexd", "processeur_pct": m(3), "memoire_octets": m(7)}]
        e = maison.traduire(c, reglages())
        s = {x["nom"]: (x["cpu"], x["mem"]) for x in e["nas"]["services"]}
        self.assertEqual((s["Radarr"], s["Sonarr"], s["Arrete"]), ((2.0, 1000), (None, None), (None, None)))
        self.assertEqual([(x["down"], x["up"]) for x in e["nas"]["services"] if x["nom"] in ("Radarr", "Sonarr")], [(100, None), (None, None)])
        self.assertEqual(e["nas"]["processus"], [{"nom": "synoindexd", "cpu": 3, "mem": 7}])
        self.assertEqual(e["charges"], {"nas": (5, 46), "s:Radarr": (2.0, 1000)})
        for _ in range(2):
            self.t += 300
            self.h.noter({"tel": {"actif": True, "suivi": True, "d": None, "u": None, "source": "", "down": None, "up": None, "releves": None}}, e["charges"])
        self.assertEqual([p[1:] for p in self.h.charge("nas")["points"]], [(300, 5, 46)])
        self.assertEqual([p[1:] for p in self.h.charge("s:Sonarr")["points"]], [(300, None, None)])     # inconnu, jamais zéro

    def test_dossier_interdit_la_carte_marche_quand_meme(self):
        with self.assertLogs("reseau", "ERROR"):
            h = Histoire("/dev/null/x")
        h.noter({"a": {}})
        self.assertEqual((h.resume()["memoire"], h.placer("a", 1, 1), h.details("a")["points"]), (False, False, []))

    def test_un_passage_rate_n_arrete_rien(self):
        tours, notes = [], []

        class R:
            def etat(self):
                if len(tours) == 1:            # premier tour
                    raise RuntimeError
            def mesures(self):
                return {}
            def charges(self):
                return {}
        class H:
            def noter(self, x, charges):
                notes.append(x)
        with self.assertLogs("reseau", "ERROR"):
            histoire.suivre(R(), H(), lambda s: None, lambda: tours.append(1) or len(tours) <= 3)
        self.assertEqual(len(notes), 2)

    def test_identifiant_garde_quand_allinone_reconnait_l_appareil(self):
        """« mac:… » devient « allinone:… » le jour où allinone pilote l'appareil : même appareil, même historique."""
        avant, apres = carte(), carte()
        for a in apres["appareils"]:
            if a["nom"] in ("Prise", "Rep"):
                a["id"] = "allinone:" + a["nom"]
            if a["parent"] == REP:
                a["parent"] = "allinone:Rep"
        for e in (avant, apres):
            e["ids"] = {a["nom"]: (a["id"], a["parent"]) for a in maison.traduire(e, reglages())["appareils"]}
        self.assertEqual(avant["ids"], apres["ids"])

    def test_reponse_incomplete_pas_de_passage(self):
        c = carte()
        self.assertIn("internet", maison.traduire(c, reglages())["mesures"])
        c["sources"]["compteurs"]["a_jour"] = False
        self.assertEqual(maison.traduire(c, reglages())["mesures"], {})


class FausseMaison(BaseHTTPRequestHandler):
    reponse = (200, {})

    def do_GET(self):
        code, corps = type(self).reponse
        if self.path != "/api/network/map" or self.headers.get("Authorization") != f"Bearer {CODE}":
            code, corps = 401, {}
        b = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    recues, statut, erreur, duree, plus = [], 200, None, 0, {}

    def do_POST(self):
        recu = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).recues.append((self.path, self.headers["Authorization"], recu))
        time.sleep(self.duree)
        b = json.dumps({"error": self.erreur} if self.erreur else {"ok": self.statut == 200, **self.plus}).encode()
        self.send_response(self.statut)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


class LectureTest(unittest.TestCase):
    def setUp(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), FausseMaison)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"
        FausseMaison.reponse = (200, carte())

    def test_bon_code(self):
        self.assertEqual(maison.lire(self.url, CODE)["format"], 1)

    def test_erreurs_dites_clairement(self):
        for code, reponse, texte in (("", (200, {}), "absent"), ("faux", (200, {}), "refuse le code"), (CODE, (403, {}), "refuse cette adresse"),
                                     (CODE, (404, {}), "12.60"), (CODE, (500, {}), "erreur 500"), (CODE, (200, {"format": 2}), "changé de format")):
            FausseMaison.reponse = reponse
            with self.assertRaisesRegex(maison.ErreurMaison, texte):
                maison.lire(self.url, code)
        with self.assertRaisesRegex(maison.ErreurMaison, "injoignable"):
            maison.lire("http://127.0.0.1:1", CODE)


class ReleveTest(unittest.TestCase):
    def test_plusieurs_ecrans_une_seule_lecture_puis_dernier_etat_garde(self):
        t, n, panne = [0.0], [], []

        def lire(url, code):
            n.append(1)
            if panne:
                raise maison.ErreurMaison("allinone injoignable")
            return carte()
        r = Releve(reglages(), lire, lambda: t[0])
        for _ in range(5):
            self.assertEqual(r.etat()["erreurs"], [])
        self.assertEqual(len(n), 1)
        t[0] = 5.0
        panne.append(1)
        e = r.etat()
        self.assertEqual((e["pret"], e["erreurs"], len(e["appareils"])), (True, ["allinone injoignable"], 7))

    def test_jamais_lu(self):
        def lire(url, code):
            return {"format": 1}
        with self.assertLogs("reseau", "ERROR"):
            e = Releve(reglages(), lire).etat()
        self.assertFalse(e["pret"])
        self.assertIn("inattendue", e["erreurs"][0])


class AccesTest(unittest.TestCase):
    ACCES = "code-invente-pour-les-tests-1"
    histoire = None

    def ouvrir(self, code, portail=CODE):
        """Vraie carte, branchée sur une fausse allinone qui exige CARTE_CODE."""
        r = reglages()
        r.code_carte = CODE
        FausseMaison.reponse = (200, carte())
        for i, page in enumerate((FausseMaison, None)):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), page or fabrique(Releve(r, histoire=self.histoire), code, portail))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.addCleanup(srv.server_close)
            self.addCleanup(srv.shutdown)
            if not i:
                r.maison_url = f"http://127.0.0.1:{srv.server_port}"
        return f"http://127.0.0.1:{srv.server_port}"

    def demande(self, url, methode="GET", corps=None, **entetes):
        """Statut, texte et en-têtes, sans suivre les renvois."""
        hote, _, chemin = url.removeprefix("http://").partition("/")
        c = http.client.HTTPConnection(hote, timeout=5)
        self.addCleanup(c.close)
        c.request(methode, "/" + chemin, corps, {k.replace("_", "-"): v for k, v in entetes.items()})
        rep = c.getresponse()
        return rep.status, rep.read().decode("utf-8", "replace"), rep.headers

    def saisir(self, url, code, **entetes):
        return self.demande(url + "/entrer", "POST", urlencode({"code": code}), Content_Type="application/x-www-form-urlencoded", **entetes)

    def test_sans_le_bon_code_tout_est_refuse(self):
        url = self.ouvrir(self.ACCES)
        faux = [{}, {"Cookie": "carte_acces="}, {"Cookie": "carte_acces=faux"}, {"Cookie": f"carte_acces={self.ACCES}"}]
        faux += [{"Authorization": a} for a in ("Bearer", "Bearer ", "Bearer faux", f"Bearer {self.ACCES[:-1]}", f"Bearer {CODE[:-1]}", "Bearer \xe9", self.ACCES)]
        for chemin in ("/", "/index.html", "/carte.js", "/api/etat", "/api/etat?exemple", f"/api/etat?code={self.ACCES}", "//carte.js",
                       "/icone-192.png/../carte.js", "/entree.html"):
            for entetes in faux:
                with self.subTest(chemin=chemin, entetes=entetes):
                    statut, corps, recu = self.demande(url + chemin, **entetes)
                    self.assertEqual((statut, recu["Set-Cookie"]), (401, None))
                    self.assertNotIn("carte.js", corps)
                    self.assertNotIn("appareils", corps)
        self.assertEqual(self.demande(url + "/", "HEAD")[:2], (401, ""))

    def test_un_programme_entre_avec_le_code(self):
        statut, corps, _ = self.demande(self.ouvrir(self.ACCES) + "/api/etat", Authorization=f"Bearer {self.ACCES}")
        etat = json.loads(corps)
        self.assertEqual((statut, etat["pret"], etat["erreurs"], len(etat["appareils"])), (200, True, [], 7))
        self.assertNotIn(self.ACCES, corps)
        self.assertNotIn(CODE, corps)

    def test_affichee_par_allinone_rien_de_secret_dans_les_reponses(self):
        """allinone va chercher la carte avec le code et la donne au navigateur : ni code ni cookie ne doivent y être."""
        url, secrets = self.ouvrir(self.ACCES), (self.ACCES, CODE, "carte_acces=")
        for chemin in ("/?integre", "/index.html", "/carte.js", "/icones.js", "/exemple.js", "/style.css", "/api/etat"):
            statut, corps, recu = self.demande(url + chemin, Authorization=f"Bearer {self.ACCES}")
            self.assertEqual((statut, recu["Set-Cookie"]), (200, None), chemin)
            for s in secrets:
                self.assertNotIn(s, corps + str(recu))

    def test_adresses_relatives(self):
        """allinone sert la carte sous un sous-dossier : aucune adresse de la page ne part de la racine."""
        web = Path(__file__).resolve().parent.parent / "web"
        for f in ("index.html", "carte.js", "style.css", "manifest.webmanifest"):
            self.assertNotRegex((web / f).read_text(encoding="utf-8"), r"""(?:src|href|fetch\(|url\()\s*[=:]?\s*["']?/""", f)

    def test_un_telephone_saisit_le_code_valable_30_minutes(self):
        url = self.ouvrir(self.ACCES)
        for faux in ("", "faux", CODE):
            statut, corps, recu = self.saisir(url, faux)
            self.assertEqual((statut, recu["Set-Cookie"]), (401, None))
            self.assertIn("Code incorrect", corps)
        statut, _, recu = self.saisir(url, f" {self.ACCES} ")               # espaces d'un copier-coller
        self.assertEqual((statut, recu["Location"]), (303, "./"))
        self.assertIn("HttpOnly", recu["Set-Cookie"])
        self.assertNotIn(self.ACCES, recu["Set-Cookie"])
        self.assertNotIn("Secure", recu["Set-Cookie"])
        self.assertIn("Secure", self.saisir(url, self.ACCES, X_Forwarded_Proto="https")[2]["Set-Cookie"])
        cookie = "autre=1; " + recu["Set-Cookie"].split(";")[0]
        self.assertEqual(self.demande(url + "/api/etat", Cookie=cookie)[0], 200)
        statut, corps, recu = self.demande(url + "/", Cookie=cookie)
        self.assertEqual((statut, "carte.js" in corps), (200, True))
        self.assertIsNone(recu["Set-Cookie"])                               # rouvrir la carte ne prolonge pas
        with patch("serveur.__main__.time.monotonic", return_value=time.monotonic() + SESSION + 1):
            self.assertEqual(self.demande(url + "/api/etat", Cookie=cookie)[0], 401)
        autre = self.ouvrir("un-autre-code-invente-pour-les-tests")         # code changé : les téléphones doivent le ressaisir
        self.assertEqual(self.demande(autre + "/api/etat", Cookie=cookie)[0], 401)

    def test_envoi_demesure_refuse(self):
        url = self.ouvrir(self.ACCES)
        self.assertEqual(self.demande(url + "/entrer", "POST", None, Content_Length="999999999")[0], 404)
        self.assertEqual(self.demande(url + "/api/etat", "POST", "x")[0], 404)

    def test_icone_et_manifeste_avant_le_code(self):
        url = self.ouvrir(self.ACCES)
        statut, corps, recu = self.demande(url + "/manifest.webmanifest")
        self.assertEqual((statut, recu["Content-Type"]), (200, "application/manifest+json"))
        for i in json.loads(corps)["icons"]:
            self.assertEqual(self.demande(f"{url}/{i['src']}")[0], 200)

    def test_code_absent_ou_trop_court_carte_fermee(self):
        for code in ("", "x" * 7):
            url = self.ouvrir(code)
            vide = hmac.new(code.encode(), b"carte-reseau", "sha256").hexdigest()
            for statut, corps, _ in (self.demande(url + "/api/etat"), self.demande(url + "/"), self.saisir(url, code),
                                     self.demande(url + "/api/etat", Authorization=f"Bearer {code}"), self.demande(url + "/api/etat", Cookie=f"carte_acces={vide}")):
                self.assertEqual(statut, 503)
                self.assertIn("Carte fermée", corps)
        self.assertEqual(self.demande(self.ouvrir("x" * 8) + "/", Authorization="Bearer " + "x" * 8)[0], 200)

    def test_trop_de_codes_faux_bloque_un_moment(self):
        """Un code de 8 caractères ne doit pas pouvoir être deviné en les essayant tous."""
        url = self.ouvrir(self.ACCES)
        cookie = self.saisir(url, self.ACCES)[2]["Set-Cookie"].split(";")[0]
        for _ in range(30):                                                 # une appli mal réglée répète le même code : pas de blocage
            self.assertEqual(self.demande(url + "/api/etat", Authorization="Bearer ancien-code")[0], 401)
        for i in range(ESSAIS - 1):
            self.assertEqual(self.saisir(url, f"faux-{i}")[0], 401)
        statut, corps, recu = self.saisir(url, self.ACCES)
        self.assertEqual((statut, recu["Set-Cookie"]), (429, None))
        self.assertIn("Trop d'essais", corps)
        self.assertEqual(self.demande(url + "/api/etat", Authorization=f"Bearer {self.ACCES}")[0], 429)
        self.assertEqual(self.demande(url + "/api/etat", Cookie=cookie)[0], 200)     # déjà reconnu : rien ne change
        with patch("serveur.__main__.time.monotonic", return_value=time.monotonic() + PAUSE + 1):
            self.assertEqual(self.saisir(url, self.ACCES)[0], 303)

    def preuve(self, url, code):
        defi = json.loads(self.demande(url + "/api/defi", Authorization=f"Bearer {CODE}")[1])["defi"]
        return f"{url}/api/ouvrir/{defi}/{hmac.new(code.encode(), defi.encode(), 'sha256').hexdigest()}"

    def test_portail_code_long_puis_code_court_valable_30_minutes(self):
        """Le portail garde CARTE_CODE ; les données ne viennent qu'après la saisie de CODE_ACCES dans la page."""
        url, p = self.ouvrir("court-é8"), {"Authorization": f"Bearer {CODE}"}
        for chemin in ("/?integre", "/carte.js", "/style.css"):
            self.assertEqual(self.demande(url + chemin, **p)[0], 200)
        for chemin in ("/api/etat", "/api/etat/", "/api/etat/faux", "/api/ouvrir/faux/faux", "/api/ouvrir/faux"):
            statut, corps, _ = self.demande(url + chemin, **p)
            self.assertEqual(statut, 403, chemin)
            self.assertNotIn("appareils", corps)
        self.assertEqual(self.demande(self.preuve(url, "faux-code"), **p)[0], 403)
        bonne = self.preuve(url, "court-é8")
        self.assertEqual(self.demande(bonne)[0], 401)                        # sans le code du portail : rien
        statut, corps, recu = self.demande(bonne, **p)
        self.assertEqual((statut, recu["Set-Cookie"]), (200, None))
        jeton = json.loads(corps)["jeton"]
        self.assertEqual(self.demande(bonne, **p)[0], 403)                   # une preuve ne sert qu'une fois
        statut, corps, _ = self.demande(f"{url}/api/etat/{jeton}", **p)
        self.assertEqual((statut, len(json.loads(corps)["appareils"])), (200, 7))
        self.assertEqual(self.demande(f"{url}/api/etat/{jeton}")[0], 401)
        with patch("serveur.__main__.time.monotonic", return_value=time.monotonic() + SESSION + 1):
            self.assertEqual(self.demande(f"{url}/api/etat/{jeton}", **p)[0], 403)

    def test_choix_faits_sur_la_carte(self):
        """Places et appareils reconnus : par un portail avec une session ouverte ; en direct, jamais depuis un autre site."""
        with TemporaryDirectory() as d:
            self.histoire = h = Histoire(d)
            url, p, b64 = self.ouvrir(self.ACCES), {"Authorization": f"Bearer {CODE}"}, "czpKZWxseWZpbg"          # s:Jellyfin
            self.assertEqual(self.demande(f"{url}/api/place/faux/{b64}/3/-2", **p)[0], 403)
            jeton = json.loads(self.demande(self.preuve(url, self.ACCES), **p)[1])["jeton"]
            self.assertEqual(self.demande(f"{url}/api/place/{jeton}/{b64}/3/-2", **p)[0], 200)
            self.assertEqual(json.loads(self.demande(f"{url}/api/etat/{jeton}", **p)[1])["places"], {"s:Jellyfin": [3, -2]})
            for faux in (f"place/{jeton}/{b64}/3", f"place/{jeton}/{b64}/x/1", f"place/{jeton}/{b64}/999/1", f"place/{jeton}/é/1/1", f"connu/{jeton}/{b64}"):
                self.assertIn(self.demande(f"{url}/api/{quote(faux)}", **p)[0], (400, 404), faux)
            cookie = {"Cookie": self.saisir(url, self.ACCES)[2]["Set-Cookie"].split(";")[0]}
            self.assertEqual(self.demande(f"{url}/api/ranger", **cookie)[0], 403)
            self.assertEqual(h.places, {"s:Jellyfin": [3, -2]})
            self.assertEqual(self.demande(f"{url}/api/ranger", X_Carte="1", **cookie)[0], 200)
            self.assertEqual(h.places, {})
            self.assertEqual(json.loads(self.demande(f"{url}/api/historique/{b64}", **cookie)[1])["points"], [])
            h.bd.close()

    def test_commande_confirmee_une_seule_fois(self):
        url, p = self.ouvrir(self.ACCES), {"Authorization": f"Bearer {CODE}"}
        c = carte()
        c["appareils"][3]["commandes"] = ["couper"]                          # la prise
        FausseMaison.reponse, FausseMaison.recues, FausseMaison.statut = (200, c), [], 200
        self.addCleanup(setattr, FausseMaison, "statut", 200)
        jeton = json.loads(self.demande(self.preuve(url, self.ACCES), **p)[1])["jeton"]

        def dire(*chemin, **entetes):
            statut, corps, _ = self.demande(f"{url}/api/" + "/".join(chemin), **(entetes or p))
            return json.loads(corps) if statut == 200 else statut
        etat = dire("etat", jeton)
        self.assertNotIn("cibles", etat)
        prise = base64.urlsafe_b64encode(next(a["id"] for a in etat["appareils"] if a["nom"] == "Prise").encode()).decode().rstrip("=")
        self.assertEqual(dire("preparer", "faux", prise, "couper"), 403)
        self.assertFalse(dire("preparer", jeton, prise, "allumer")["ok"])     # pas annoncée
        self.assertFalse(dire("agir", jeton, "inventee")["ok"])
        self.assertEqual(FausseMaison.recues, [])                            # préparer ne fait rien
        conf = dire("preparer", jeton, prise, "couper")["confirmation"]
        self.assertEqual(dire("agir", jeton, conf), {"ok": True})
        self.assertEqual(dire("agir", jeton, conf), {"ok": True})            # redemander le résultat n'envoie rien de plus
        self.assertEqual(FausseMaison.recues, [("/api/network/map/commande", f"Bearer {CODE}",
                                               {"id": "mac:02:00:00:00:00:03", "genre": "appareil", "commande": "couper", "demande": conf})])
        tard = dire("preparer", jeton, prise, "couper")["confirmation"]
        with patch("serveur.__main__.time.monotonic", return_value=time.monotonic() + CONFIRMER + 1):
            self.assertIn("tardive", dire("agir", jeton, tard)["erreur"])
        for statut, mot in ((403, "interdit"), (502, "ne répond pas"), (500, "500")):
            FausseMaison.statut = statut
            self.assertIn(mot, dire("agir", jeton, dire("preparer", jeton, prise, "couper")["confirmation"])["erreur"])
        # Un volet ne dit pas s'il a bougé : la page doit le savoir
        FausseMaison.statut, FausseMaison.plus = 200, {"etat": {"confirme": False}}
        self.addCleanup(setattr, FausseMaison, "plus", {})
        self.assertEqual(dire("agir", jeton, dire("preparer", jeton, prise, "couper")["confirmation"]), {"ok": True, "verifiee": False})
        # Les mots d'allinone sont montrés, sauf pour le code refusé
        self.addCleanup(setattr, FausseMaison, "erreur", None)
        FausseMaison.erreur = "« Prise » ne répond pas : l'état relu n'a pas changé"
        for statut, mot in ((400, "relu"), (502, "relu"), (401, "code de la carte")):
            FausseMaison.statut = statut
            self.assertIn(mot, dire("agir", jeton, dire("preparer", jeton, prise, "couper")["confirmation"])["erreur"])
        # En direct, une demande venue d'un autre site n'a pas l'en-tête de la carte
        cookie = self.saisir(url, self.ACCES)[2]["Set-Cookie"].split(";")[0]
        self.assertEqual(dire("preparer", prise, "couper", Cookie=cookie), 403)
        self.assertTrue(dire("preparer", prise, "couper", Cookie=cookie, X_Carte="1")["ok"])

    def test_commande_lente_suivie_sans_la_renvoyer(self):
        """allinone peut mettre 100 s à répondre, les relais des portails coupent à 7 s."""
        url, p, c = self.ouvrir(self.ACCES), {"Authorization": f"Bearer {CODE}"}, carte()
        c["appareils"][3]["commandes"] = ["couper"]
        FausseMaison.reponse, FausseMaison.recues, FausseMaison.statut, FausseMaison.duree = (200, c), [], 200, 0.6
        self.addCleanup(setattr, FausseMaison, "duree", 0)
        jeton = json.loads(self.demande(self.preuve(url, self.ACCES), **p)[1])["jeton"]
        etat = json.loads(self.demande(f"{url}/api/etat/{jeton}", **p)[1])
        prise = base64.urlsafe_b64encode(next(a["id"] for a in etat["appareils"] if a["nom"] == "Prise").encode()).decode().rstrip("=")
        conf = json.loads(self.demande(f"{url}/api/preparer/{jeton}/{prise}/couper", **p)[1])["confirmation"]
        with patch("serveur.__main__.ATTENTE", 0.1):
            reponses = [json.loads(self.demande(f"{url}/api/agir/{jeton}/{conf}", **p)[1])]
            while reponses[-1].get("encours") and len(reponses) < 50:
                reponses.append(json.loads(self.demande(f"{url}/api/agir/{jeton}/{conf}", **p)[1]))
        self.assertEqual([reponses[0], reponses[-1]], [{"encours": True}, {"ok": True}])
        self.assertEqual(len(FausseMaison.recues), 1)
        self.assertGreaterEqual(maison.ATTENTE_COMMANDE, 100)

    def test_portail_trop_de_codes_faux(self):
        url, p = self.ouvrir(self.ACCES), {"Authorization": f"Bearer {CODE}"}
        for _ in range(ESSAIS):
            self.assertEqual(self.demande(self.preuve(url, "faux-code"), **p)[0], 403)
        self.assertEqual(self.demande(self.preuve(url, self.ACCES), **p)[0], 429)
        self.assertEqual(self.demande(url + "/?integre", **p)[0], 200)
        self.assertEqual(self.saisir(url, self.ACCES)[0], 303)               # le reste de la maison n'est pas bloqué

    def test_code_du_portail_trop_court_ignore(self):
        for court in ("", "x" * 23):
            self.assertEqual(self.demande(self.ouvrir(self.ACCES, court) + "/", Authorization=f"Bearer {court}")[0], 401)

    def test_sante_sans_code_ne_dit_rien_du_reseau(self):
        self.assertEqual(self.demande(self.ouvrir(self.ACCES) + "/sante")[:2], (200, '{"ok": true}'))


class ReglagesTest(unittest.TestCase):
    def test_config_abimee_ignoree(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "c.json"
            f.write_text("{pas du json")
            with self.assertLogs("reseau", "ERROR"):
                self.assertEqual(Reglages({}, f).services, {})


if __name__ == "__main__":
    unittest.main()
