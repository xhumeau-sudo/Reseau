"""Relevé en continu : assemble la Livebox, l'appli Maison et le NAS en un seul état, lu par la page.

Personne ne regarde la carte : plus rien n'est interrogé (la Livebox est tranquille).
"""
import hashlib
import logging
import socket
import threading
import time

from . import maison, nas
from .debit import Compteurs
from .livebox import ErreurLivebox, Livebox

log = logging.getLogger("reseau")
LISTE_TOUTES_LES = 15
SERVICES_TOUTES_LES = 10
LATENCE_TOUTES_LES = 30
REPOS_APRES = 30


def identifiant(mac: str) -> str:
    """La page reçoit un identifiant stable, jamais l'adresse MAC."""
    return hashlib.sha256(mac.encode()).hexdigest()[:10]


def latence():
    t = time.monotonic()
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=2):
            return round((time.monotonic() - t) * 1000)
    except OSError:
        return None


class Releve:
    def __init__(self, reglages, livebox=None, horloge=time.monotonic):
        self.r = reglages
        self.horloge = horloge
        self.box = livebox or (Livebox(reglages.livebox_hote, reglages.livebox_mdp) if reglages.livebox_mdp else None)
        self.debits = Compteurs()
        self.erreurs: dict[str, str] = {}
        self._gardes: dict[str, tuple[float, object]] = {}
        self._cpu = None
        self._etat = {"pret": False, "erreurs": []}
        self._vu = 0.0
        self._reveil = threading.Event()

    # ---------- boucle ----------
    def demarrer(self):
        threading.Thread(target=self._boucle, daemon=True).start()

    def etat(self) -> dict:
        self._vu = self.horloge()
        self._reveil.set()
        return self._etat

    def _boucle(self):
        while True:
            if self.horloge() - self._vu > REPOS_APRES:
                self._reveil.clear()
                self._reveil.wait()
            debut = self.horloge()
            try:
                self._etat = self.relever()
            except Exception:                       # la carte garde le dernier état connu et son heure
                log.exception("Relevé impossible")
            time.sleep(max(0.2, self.r.intervalle - (self.horloge() - debut)))

    # ---------- outils ----------
    def _garde(self, cle: str, duree: float, lire):
        """Valeur relue au plus toutes les `duree` secondes ; en cas d'échec, la dernière connue reste."""
        t = self.horloge()
        ancien = self._gardes.get(cle)
        if ancien and t - ancien[0] < duree:
            return ancien[1]
        try:
            val = lire()
            self.erreurs.pop(cle, None)
        except (ErreurLivebox, maison.ErreurMaison) as exc:
            self.erreurs[cle] = str(exc)
            val = ancien[1] if ancien else None
        self._gardes[cle] = (t, val)
        return val

    def _debit(self, cle, paire) -> dict:
        t = self.horloge()
        return {"down": self.debits.lire((cle, "d"), paire[0], t), "up": self.debits.lire((cle, "u"), paire[1], t)}

    # ---------- relevé ----------
    def relever(self) -> dict:
        t = self.horloge()
        liste = self._garde("liste", LISTE_TOUTES_LES, self._liste)
        internet = {**(self._garde("internet", LISTE_TOUTES_LES, self.box.internet) or {} if self.box else {})}
        internet["latence"] = self._garde("latence", LATENCE_TOUTES_LES, latence)
        if "enligne" not in internet:
            internet["enligne"] = internet["latence"] is not None
        fibre, prises, stations = self._livebox_debits()
        internet.update(fibre)
        appareils = self._appareils(liste or [], prises, stations)
        le_nas = self._nas(appareils)
        self.debits.oublier_avant(t - 120)
        return {"pret": True, "heure": time.time(), "intervalle": self.r.intervalle, "titre": self.r.titre,
                "source": "livebox" if self.box else ("maison" if self.r.maison_url else None),
                "liste_ok": liste is not None, "erreurs": sorted(set(self.erreurs.values())),
                "internet": internet, "nas": le_nas, "appareils": appareils}

    def _liste(self):
        if self.box:
            return self.box.appareils()
        if self.r.maison_url:
            return maison.appareils(self.r.maison_url, self.r.maison_code)
        raise ErreurLivebox("aucune source : renseigne LIVEBOX_PASSWORD (ou MAISON_URL) dans le fichier .env")

    def _livebox_debits(self):
        """Débits de la fibre, de chaque prise Ethernet et de chaque appareil Wi-Fi. Une interface muette n'arrête rien."""
        fibre, prises, stations = {"down": None, "up": None}, {}, {}
        intf = self._garde("interfaces", 600, self.box.interfaces) if self.box else None
        if not intf:
            return fibre, prises, stations
        muettes = self._gardes.setdefault("muettes", (0, {}))[1]

        def essayer(cle, lire):
            if muettes.get(cle, 0) > self.horloge():
                return None
            try:
                return lire(cle)
            except ErreurLivebox as exc:
                muettes[cle] = self.horloge() + 60
                log.info("%s : %s", cle, exc)
                return None

        if intf["fibre"]:
            c = essayer(intf["fibre"], self.box.compteur)
            if c:
                fibre = self._debit("fibre", c)
        for cle in intf["ethernet"]:
            c = essayer(cle, self.box.compteur)
            if c:
                prises[cle] = self._debit(cle, (c[1], c[0]))      # Livebox → appareil = descente
        for cle in intf["wifi"]:
            for mac, c in (essayer(cle, self.box.stations) or {}).items():
                stations[mac] = self._debit((cle, mac), c)
        return fibre, prises, stations

    def _appareils(self, liste, prises, stations) -> list[dict]:
        par_prise: dict[str, int] = {}
        for d in liste:
            if d["actif"] and d["lien"] == "cable":
                par_prise[d["prise"]] = par_prise.get(d["prise"], 0) + 1
        out = []
        for d in liste:
            perso = self.r.appareils.get(d["mac"]) or self.r.appareils.get(d["nom"]) or {}
            if perso.get("masquer"):
                continue
            a = {"id": identifiant(d["mac"]), "nom": perso.get("nom") or d["nom"], "icone": perso.get("icone") or "",
                 "ip": d["ip"], "type": d["type"], "lien": d["lien"], "actif": d["actif"], "vu": d["vu"],
                 "down": None, "up": None}
            if d["actif"]:
                if d["mac"] in stations:
                    a.update(stations[d["mac"]])
                elif d["lien"] == "cable" and d["prise"] in prises:
                    n = par_prise[d["prise"]]
                    if n == 1:
                        a.update(prises[d["prise"]])
                    else:                       # plusieurs appareils derrière la même prise : débit commun, dit comme tel
                        a["partage"] = {"appareils": n, **prises[d["prise"]]}
            out.append(a)
        return sorted(out, key=lambda a: (a["nom"].casefold(), a["id"]))

    def _nas(self, appareils):
        carte = nas.carte_principale()
        c = nas.octets_reseau(carte) if carte else None
        if not c or not self.r.nas:
            return None
        ip = self._garde("ip", 300, lambda: nas.adresse_locale(self.r.livebox_hote))
        lui = next((a for a in appareils if a["ip"] and a["ip"] == ip), None)
        out = {"nom": self.r.nas_nom or (lui or {}).get("nom") or "NAS", "ip": ip, "cpu": self._processeur(),
               "ram": nas.memoire_pct(), **self._debit("nas", c), "disques": [], "services": []}
        if lui:
            out["id"] = lui["id"]
            appareils.remove(lui)               # dessiné à part, avec ses disques et ses services
        for nom, (lu, ecrit) in nas.octets_disques().items():
            d = self._debit(("disque", nom), (lu, ecrit))
            out["disques"].append({"nom": nom, "lecture": d["down"], "ecriture": d["up"]})
        ecoute, qui, nombre = nas.connexions()
        for s in self.r.services:
            port = int(s["port"])
            ok = port in ecoute or self._garde(f"port {port}", SERVICES_TOUTES_LES, lambda p=port: nas.repond(p))
            out["services"].append({"nom": s["nom"], "icone": s.get("icone", ""), "couleur": s.get("couleur", ""),
                                    "port": port, "ok": bool(ok), "connexions": nombre.get(port, 0)})
            for a in appareils:
                if a["ip"] and a["ip"] in qui.get(port, ()):
                    a.setdefault("services", []).append(s["nom"])
        return out

    def _processeur(self):
        avant, self._cpu = self._cpu, nas.temps_processeur()
        if not avant or not self._cpu or self._cpu[1] <= avant[1]:
            return None
        return round(100 * (self._cpu[0] - avant[0]) / (self._cpu[1] - avant[1]))
