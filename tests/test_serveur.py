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
from urllib.parse import urlencode

from serveur import maison
from serveur.__main__ import ESSAIS, PAUSE, VEILLE, fabrique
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

    def test_volets_en_une_seule_case(self):
        v = self.a["2 volets"]
        self.assertEqual(v["infos"], [["Bureau", "fermé"], ["Salon", "ouvert à 25 % (supposé)"]])
        self.assertEqual((v["parent"], v["actif"]), (self.a["Boîtier"]["id"], True))

    def test_nas_a_part(self):
        n = self.e["nas"]
        self.assertNotIn("Mon NAS", self.a)
        self.assertEqual((n["nom"], n["down"], n["up"], n["parent"]), ("Mon NAS", 2, 1, self.a["Switch"]["id"]))
        self.assertEqual(n["infos"], [["Processeur", "5 %"], ["Température", "30 °C"], ["Volume 1", "rempli à 25 %"]])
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

    def ouvrir(self, code, portail=CODE):
        """Vraie carte, branchée sur une fausse allinone qui exige CARTE_CODE."""
        r = reglages()
        r.code_carte = CODE
        FausseMaison.reponse = (200, carte())
        for i, page in enumerate((FausseMaison, None)):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), page or fabrique(Releve(r), code, portail))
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

    def test_un_telephone_saisit_le_code_une_fois(self):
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
        self.assertIn("carte_acces=", recu["Set-Cookie"])                   # prolongé à chaque ouverture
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

    def test_portail_code_long_puis_code_court_a_chaque_ouverture(self):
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
        with patch("serveur.__main__.time.monotonic", return_value=time.monotonic() + VEILLE + 1):
            self.assertEqual(self.demande(f"{url}/api/etat/{jeton}", **p)[0], 403)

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
