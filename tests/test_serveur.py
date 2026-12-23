import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from serveur import maison, nas
from serveur.debit import TOUR, Debit
from serveur.livebox import ErreurLivebox, Livebox, lien
from serveur.reglages import Reglages
from serveur.releve import Releve

DEVS = [
    {"Key": "aa:00:00:00:00:01", "Name": "PC", "Active": True, "Layer2Interface": "eth1", "IPAddress": "192.168.1.20"},
    {"Key": "aa:00:00:00:00:02", "Name": "TV", "Active": True, "Layer2Interface": "eth2", "IPAddress": "192.168.1.21"},
    {"Key": "aa:00:00:00:00:03", "Name": "Console", "Active": True, "Layer2Interface": "eth2"},
    {"Key": "aa:00:00:00:00:04", "Name": "Tel", "Active": True, "Layer2Interface": "vap5g0priv0"},
    {"Key": "aa:00:00:00:00:05", "Name": "Vieux", "Active": False, "Layer2Interface": "vap5g0priv0"},
    {"Key": "pas-une-mac", "Name": "?"},
]
INTF = {"veip0": {"FriendlyName": "WAN_GPON"}, "eth1": {"Alias": "Eth"}, "eth2": {"Alias": "Eth"},
        "vap5g0priv0": {"Alias": "WiFi", "FriendlyName": "5GHz"}, "muet": {"Alias": "WiFi", "FriendlyName": "6GHz"}}


class FausseLivebox(BaseHTTPRequestHandler):
    octets = 0
    connexions = 0
    expire = False

    def do_POST(self):
        c = type(self)
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s, m = q["service"], q["method"]
        if m == "createContext":
            c.connexions += 1
            ok = q["parameters"]["password"] == "bon"
            return self.rep({"status": 0, "data": {"contextID": "ctx"}} if ok else {"status": 1})
        if c.expire:
            c.expire = False
            return self.rep({"result": {"status": None, "errors": [{"error": 196618}]}})
        n = c.octets
        r = {"Devices": DEVS, "HomeLan.Interface": INTF, "NeMo.Intf.veip0": {"RxBytes": n * 3, "TxBytes": n},
             "NeMo.Intf.eth1": {"RxBytes": n, "TxBytes": n * 2}, "NeMo.Intf.eth2": {"RxBytes": n, "TxBytes": n},
             "NeMo.Intf.vap5g0priv0": [{"MACAddress": "AA:00:00:00:00:04", "TxBytes": n * 5, "RxBytes": n}]}.get(s)
        if s == "NMC":
            return self.rep({"result": {"status": True, "data": {"LinkState": "up", "ConnectionState": "Bound"}}})
        if s == "DeviceInfo":
            return self.rep({"result": {"status": {"ProductClass": "Livebox 6"}}})
        return self.rep({"result": {"status": r}} if r is not None else {"result": {"errors": [{"error": 1}]}})

    def rep(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


class DebitTest(unittest.TestCase):
    def test_debit_simple_et_premiere_mesure_inconnue(self):
        d = Debit()
        self.assertIsNone(d.ajouter(1000, 10))
        self.assertEqual(d.ajouter(3000, 12), 1000)

    def test_compteur_qui_repasse_par_zero(self):
        d = Debit()
        d.ajouter(TOUR - 500, 0)
        self.assertEqual(d.ajouter(500, 1), 1000)

    def test_compteur_fige_un_instant_puis_vraiment_a_l_arret(self):
        d = Debit()
        d.ajouter(0, 0)
        d.ajouter(2000, 2)
        self.assertEqual(d.ajouter(2000, 4), 1000)
        self.assertEqual(d.ajouter(2000, 9), 0)

    def test_remise_a_zero_n_est_pas_un_debit(self):
        d = Debit()
        d.ajouter(TOUR * 5, 0)
        self.assertIsNone(d.ajouter(10, 2))


class LiveboxTest(unittest.TestCase):
    def setUp(self):
        FausseLivebox.octets = FausseLivebox.connexions = 0
        FausseLivebox.expire = False
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FausseLivebox)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.hote = f"127.0.0.1:{self.srv.server_port}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_releve_complet(self):
        t = [100.0]
        r = Releve(Reglages({}, Path("absent")), Livebox(self.hote, "bon"), lambda: t[0])
        with mock.patch("serveur.releve.latence", return_value=9), mock.patch.object(nas, "carte_principale", return_value=""):
            r.relever()
            FausseLivebox.octets, t[0] = 2000, 102.0
            e = r.relever()
        a = {x["nom"]: x for x in e["appareils"]}
        self.assertEqual(sorted(a), ["Console", "PC", "TV", "Tel", "Vieux"])
        self.assertEqual((e["internet"]["down"], e["internet"]["up"]), (3000, 1000))
        self.assertEqual((a["PC"]["down"], a["PC"]["up"]), (2000, 1000))
        self.assertEqual((a["Tel"]["down"], a["Tel"]["up"]), (5000, 1000))
        self.assertIsNone(a["TV"]["down"], "deux appareils sur la même prise : débit jamais attribué à un seul")
        self.assertEqual(a["TV"]["partage"], {"appareils": 2, "down": 1000, "up": 1000})
        self.assertIsNone(a["Vieux"]["down"])
        self.assertNotIn("AA:00:00", json.dumps(e).upper(), "aucune adresse MAC ne sort")
        self.assertEqual(e["erreurs"], [])

    def test_session_expiree_reconnectee(self):
        b = Livebox(self.hote, "bon")
        b.appareils()
        FausseLivebox.expire = True
        self.assertEqual(len(b.appareils()), 5)
        self.assertEqual(FausseLivebox.connexions, 2)

    def test_mauvais_mot_de_passe_dit_clairement(self):
        with self.assertRaisesRegex(ErreurLivebox, "mot de passe"):
            Livebox(self.hote, "faux").appareils()

    def test_livebox_injoignable_garde_la_liste(self):
        t = [0.0]
        r = Releve(Reglages({}, Path("absent")), Livebox(self.hote, "bon"), lambda: t[0])
        with mock.patch("serveur.releve.latence", return_value=None), mock.patch.object(nas, "carte_principale", return_value=""):
            r.relever()
            r.box.adresse = "http://127.0.0.1:1/ws"
            t[0] = 20.0
            e = r.relever()
        self.assertEqual(len(e["appareils"]), 5)
        self.assertTrue(any("injoignable" in x for x in e["erreurs"]))


class FausseMaison(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.headers.get("Authorization") == "Bearer code" and self.path == "/api/network/devices"
        b = json.dumps({"devices": [{"mac": "AA:00:00:00:00:01", "name": "Tel", "ip": "192.168.1.9", "active": True,
                                     "kind": "wifi", "guest": True, "type": "", "last_seen": ""}]}).encode()
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


class MaisonTest(unittest.TestCase):
    def test_liste_par_maison_et_code_refuse(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), FausseMaison)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}"
        d = maison.appareils(url, "code")[0]
        self.assertEqual((d["nom"], d["lien"], d["actif"]), ("Tel", "invite", True))
        with self.assertRaisesRegex(maison.ErreurMaison, "code d'accès"):
            maison.appareils(url, "faux")


class DiversTest(unittest.TestCase):
    def test_lien(self):
        self.assertEqual(lien({"Layer2Interface": "eth0"}), "cable")
        self.assertEqual(lien({"Layer2Interface": "vap2g0guest0"}), "invite")
        self.assertEqual(lien({"Layer2Interface": "wl0"}), "wifi")
        self.assertEqual(lien({}), "autre")

    def test_proc_du_nas(self):
        with TemporaryDirectory() as d, mock.patch.object(nas, "PROC", Path(d)):
            (Path(d) / "net").mkdir()
            (Path(d) / "net/tcp").write_text(
                "sl local rem st\n0: 00000000:1F90 00000000:0000 0A\n1: 0A01A8C0:1F90 1401A8C0:C000 01\n"
                "2: 0100007F:1F90 0100007F:C001 01\n")
            (Path(d) / "net/tcp6").write_text(
                "sl local rem st\n0: 0000000000000000FFFF00000A01A8C0:01BD 0000000000000000FFFF00001501A8C0:C000 01\n")
            (Path(d) / "diskstats").write_text("8 0 sata1 1 0 10 0 1 0 20 0 0 0 0\n8 1 sata1p1 1 0 10 0 1 0 20 0 0 0 0\n")
            ecoute, qui, n = nas.connexions()
            self.assertEqual(ecoute, {8080})
            self.assertEqual(qui, {8080: {"192.168.1.20"}, 445: {"192.168.1.21"}})
            self.assertEqual(n, {8080: 1, 445: 1})
            self.assertEqual(nas.octets_disques(), {"sata1": (5120, 10240)})

    def test_config_abimee_ignoree(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "c.json"
            f.write_text("{pas du json")
            with self.assertLogs("reseau", "ERROR"):
                self.assertEqual(Reglages({}, f).services, [])


if __name__ == "__main__":
    unittest.main()
