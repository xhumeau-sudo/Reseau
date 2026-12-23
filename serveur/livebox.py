"""Livebox d'Orange : appareils connectés et compteurs d'octets, par l'API locale de sa page d'administration.

Compteurs lus (mêmes appels que le logiciel libre LiveboxMonitor) :
- NeMo.Intf.<interface>.getNetDevStats : la fibre et chaque prise Ethernet ;
- NeMo.Intf.<wifi>.getStationStats : chaque appareil Wi-Fi, un par un.
Côté Livebox, ce qui est « envoyé » (Tx) vers un appareil est ce que l'appareil reçoit : le sens est inversé partout,
sauf pour la fibre.
"""
import http.cookiejar
import json
import re
import threading
import urllib.error
import urllib.request

TYPE = "application/x-sah-ws-4-call+json"
MAC = re.compile(r"([0-9A-F]{2}:){5}[0-9A-F]{2}")


class ErreurLivebox(RuntimeError):
    pass


def norme_mac(mac) -> str:
    return str(mac or "").strip().upper().replace("-", ":")


def lien(d: dict) -> str:
    """cable, wifi, invite ou autre, d'après l'interface de rattachement."""
    intf = " ".join(str(d.get(k, "")) for k in ("InterfaceName", "Layer2Interface", "Tags")).lower()
    if "guest" in intf:
        return "invite"
    if any(m in intf for m in ("wl", "wifi", "vap")):
        return "wifi"
    return "cable" if "eth" in intf else "autre"


class Livebox:
    def __init__(self, hote: str, mot_de_passe: str, utilisateur: str = "admin"):
        self.adresse = f"http://{hote}/ws"
        self.utilisateur, self.mot_de_passe = utilisateur, mot_de_passe
        self._contexte = None
        self._verrou = threading.Lock()
        self._http = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _poster(self, corps: dict, entetes: dict) -> dict:
        req = urllib.request.Request(self.adresse, json.dumps(corps).encode(), {"Content-Type": TYPE, **entetes})
        with self._http.open(req, timeout=8) as r:
            return json.loads(r.read() or b"{}")

    def _connexion(self):
        rep = self._poster({"service": "sah.Device.Information", "method": "createContext",
                            "parameters": {"applicationName": "webui", "username": self.utilisateur,
                                           "password": self.mot_de_passe}}, {"Authorization": "X-Sah-Login"})
        self._contexte = (rep.get("data") or {}).get("contextID")
        if not self._contexte:
            raise ErreurLivebox("mot de passe refusé par la Livebox (LIVEBOX_PASSWORD)")

    def appeler(self, service: str, methode: str, parametres: dict | None = None, encore: bool = True):
        try:
            with self._verrou:
                if not self._contexte:
                    self._connexion()
                rep = self._poster({"service": service, "method": methode, "parameters": parametres or {}},
                                   {"X-Context": self._contexte, "Authorization": f"X-Sah {self._contexte}"})
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403) and encore and self._contexte:
                self._contexte = None
                return self.appeler(service, methode, parametres, encore=False)
            if exc.code in (401, 403):
                self._contexte = None
                raise ErreurLivebox("mot de passe refusé par la Livebox (LIVEBOX_PASSWORD)") from None
            raise ErreurLivebox(f"la Livebox répond une erreur {exc.code}") from None
        except (OSError, ValueError) as exc:
            raise ErreurLivebox(f"Livebox injoignable ({type(exc).__name__})") from None
        res = rep.get("result", rep)
        erreurs = rep.get("errors") or (res.get("errors") if isinstance(res, dict) else None)
        if erreurs:
            code = str(erreurs[0].get("error")) if isinstance(erreurs[0], dict) else ""
            if encore and code in ("13", "196618"):          # session expirée
                self._contexte = None
                return self.appeler(service, methode, parametres, encore=False)
            raise ErreurLivebox(f"la Livebox refuse {service}.{methode}")
        if not isinstance(res, dict):
            return res
        st = res.get("status")
        return res.get("data") if isinstance(st, bool) and res.get("data") is not None else st

    # ---------- ce qui est branché ----------
    def appareils(self) -> list[dict]:
        brut = self.appeler("Devices", "get", {"expression": "physical and !self and !voice", "flags": "no_recurse"})
        out = []
        for d in brut or []:
            mac = norme_mac(d.get("PhysAddress") or d.get("Key"))
            if not MAC.fullmatch(mac):
                continue
            v4 = d.get("IPv4Address")
            ip = d.get("IPAddress") or (v4[0].get("Address", "") if isinstance(v4, list) and v4 else "")
            out.append({"mac": mac, "nom": d.get("Name") or d.get("HostName") or mac, "ip": ip,
                        "actif": bool(d.get("Active")), "lien": lien(d), "type": d.get("DeviceType") or "",
                        "prise": str(d.get("Layer2Interface") or d.get("InterfaceName") or ""),
                        "vu": d.get("LastConnection") or ""})
        return out

    def internet(self) -> dict:
        wan = self.appeler("NMC", "getWANStatus") or {}
        etat = str(wan.get("ConnectionState") or "").lower()
        ok = str(wan.get("LinkState") or "").lower() == "up" and etat in ("bound", "connected", "up", "")
        try:
            modele = (self.appeler("DeviceInfo", "get") or {}).get("ProductClass") or "Livebox"
        except ErreurLivebox:
            modele = "Livebox"
        return {"enligne": ok, "modele": modele}

    # ---------- compteurs ----------
    def interfaces(self) -> dict:
        """{"fibre": clé ou None, "ethernet": [clés], "wifi": [clés]}"""
        brut = self.appeler("HomeLan.Interface", "get") or {}
        fibre, wan, eth, wifi = None, None, [], []
        for cle, e in brut.items():
            alias, nom = e.get("Alias"), e.get("FriendlyName") or ""
            if alias == "Eth":
                eth.append(cle)
            elif alias == "WiFi":
                wifi.append(cle)
            elif nom in ("WAN_GPON", "WAN_XGSPON"):
                fibre = cle
            elif nom == "WAN_Ethernet":
                wan = cle
        return {"fibre": fibre or wan, "ethernet": eth, "wifi": wifi}

    def compteur(self, interface: str) -> tuple[int, int]:
        """Octets (reçus, envoyés) par la Livebox sur cette interface."""
        d = self.appeler(f"NeMo.Intf.{interface}", "getNetDevStats")
        if not isinstance(d, dict) or "RxBytes" not in d:
            raise ErreurLivebox(f"pas de compteur sur {interface}")
        return int(d["RxBytes"]), int(d.get("TxBytes", 0))

    def stations(self, interface: str) -> dict[str, tuple[int, int]]:
        """{MAC: (octets descendus vers l'appareil, octets montés)} pour une borne Wi-Fi."""
        d = self.appeler(f"NeMo.Intf.{interface}", "getStationStats")
        return {norme_mac(s.get("MACAddress")): (int(s.get("TxBytes", 0)), int(s.get("RxBytes", 0)))
                for s in (d if isinstance(d, list) else []) if s.get("MACAddress")}
