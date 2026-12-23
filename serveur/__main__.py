"""Serveur de la carte : la page (web/) et son état (/api/etat). Bibliothèque standard de Python seulement."""
import hmac
import json
import logging
import secrets
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .reglages import Reglages
from .releve import Releve

CODE_MIN = 8           # longueur minimale de CODE_ACCES ; plus court ou absent : la carte reste fermée
ESSAIS, PAUSE = 10, 300   # codes faux différents acceptés par adresse, puis attente en secondes
PORTAIL_MIN = 24         # longueur minimale de CARTE_CODE, que le portail (HomeAdmin, allinone) envoie pour afficher la page
VEILLE, DEFI = 1800, 120 # secondes : accès du portail oublié sans nouvelle lecture ; durée de vie d'un défi
WEB = Path(__file__).resolve().parent.parent / "web"
ENTREE = (WEB / "entree.html").read_text(encoding="utf-8")
COOKIE = "carte_acces"
DUREE = 400 * 86400    # la plus longue durée que Chrome accepte, relancée à chaque ouverture
# Rien de la maison dedans : l'écran de saisie et l'icône de l'écran d'accueil en ont besoin avant le code
PUBLICS = {"/manifest.webmanifest", "/icone-192.png", "/icone-512.png"}


def fabrique(releve, code: str, portail: str = ""):
    ferme = len(code) < CODE_MIN
    # Le cookie ne contient pas le code ; changer le code le rend sans valeur
    jeton = hmac.new(code.encode(), b"carte-reseau", "sha256").hexdigest()

    def egal(a: str, b: str) -> bool:
        return not ferme and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())

    defis, acces = {}, {}                   # valeur aléatoire -> heure limite
    faux, verrou = {}, threading.Lock()     # adresse -> {code faux (empreinte): heure}

    def donner(ou: dict, duree: int) -> str:
        with verrou:
            t = time.monotonic()
            for k in [k for k, fin in ou.items() if fin < t] + list(ou)[:-500]:
                ou.pop(k, None)
            v = secrets.token_urlsafe(24)
            ou[v] = t + duree
            return v

    def vivant(jeton: str) -> bool:
        with verrou:
            if acces.get(jeton, 0) < time.monotonic():
                return False
            acces[jeton] = time.monotonic() + VEILLE
            return True

    def essai(adresse: str, propose: str, attendu: str = code):
        """True : bon code ; False : code faux ; None : trop de codes faux, il faut attendre (même avec le bon)."""
        with verrou:
            limite = time.monotonic() - PAUSE
            for a in list(faux):
                faux[a] = {e: h for e, h in faux[a].items() if h > limite}
                if not faux[a]:
                    del faux[a]
            if len(faux.get(adresse, ())) >= ESSAIS:
                return None
            if egal(propose, attendu):
                return True
            if propose and not ferme:       # le même code faux répété (appli mal réglée) ne compte qu'une fois
                faux.setdefault(adresse, {})[hmac.new(jeton.encode(), propose.encode("utf-8", "replace"), "sha256").digest()] = time.monotonic()
            return False

    class Page(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json"}

        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(WEB), **k)

        bloque = False

        def _essai(self, propose: str) -> bool:
            r = essai(self.client_address[0], propose)
            self.bloque = r is None
            return bool(r)

        def _autorise(self) -> bool:
            """Un programme envoie le code (Authorization: Bearer) ; un navigateur, le cookie reçu après la saisie."""
            genre, _, val = self.headers.get("Authorization", "").partition(" ")
            return self._reconnu() or genre.lower() == "bearer" and self._essai(val.strip())

        def _portail(self) -> bool:
            """Le portail affiche la page avec son code long ; les données attendent le code court, saisi dans la page."""
            genre, _, val = self.headers.get("Authorization", "").partition(" ")
            return len(portail) >= PORTAIL_MIN and genre.lower() == "bearer" and egal(val.strip(), portail)

        def _api_portail(self, chemin: str):
            """La page ne renvoie jamais le code : elle prouve qu'elle le connaît en signant un défi à usage unique."""
            quoi, _, reste = chemin.removeprefix("/api/").partition("/")
            if quoi == "defi":
                return self._json({"defi": donner(defis, DEFI)})
            if quoi == "etat" and vivant(reste):
                return self._json(releve.etat())
            if quoi == "ouvrir":
                defi, _, preuve = reste.partition("/")
                with verrou:
                    bon = defis.pop(defi, 0) >= time.monotonic()
                r = essai("portail", preuve, hmac.new(code.encode(), defi.encode(), "sha256").hexdigest()) if bon else False
                if r:
                    return self._json({"jeton": donner(acces, VEILLE)})
                if r is None:
                    return self._envoie(429, "Trop d'essais avec un code faux. Attends 5 minutes et recommence.", "text/plain")
            return self._envoie(403, "Code d'accès de la carte à saisir.", "text/plain")

        def _reconnu(self) -> bool:
            cookies = (c.strip().partition("=") for c in self.headers.get("Cookie", "").split(";"))
            return any(n == COOKIE and egal(v, jeton) for n, _, v in cookies)

        def _refuse(self, faux=False):
            texte = (f"Carte fermée : CODE_ACCES est absent ou fait moins de {CODE_MIN} caractères." if ferme
                     else "Trop d'essais avec un code faux. Attends 5 minutes et recommence." if self.bloque
                     else "Code incorrect. Vérifie-le et recommence." if faux else "Code d'accès de la carte absent ou incorrect.")
            page = self.path.split("?")[0] in ("/", "/index.html", "/entrer")
            if page:
                erreur = f'<p class="erreur" role="alert">{texte}</p>' if ferme or faux or self.bloque else ""
                texte = ENTREE.replace("{{classe}}", "ferme" if ferme else "").replace("{{erreur}}", erreur)
            self._envoie(503 if ferme else 429 if self.bloque else 401, texte, "text/html" if page else "text/plain",
                         {} if ferme else {"Retry-After": str(PAUSE)} if self.bloque else {"WWW-Authenticate": 'Bearer realm="Reseau"'})

        def _cookie(self) -> str:
            sur = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            return f"{COOKIE}={jeton}; Path=/; Max-Age={DUREE}; HttpOnly; SameSite=Lax{sur}"

        def do_GET(self):
            chemin = self.path.split("?")[0]
            if chemin == "/sante":
                return self._json({"ok": True})
            if chemin in PUBLICS:
                return super().do_GET()
            if self._portail():
                return self._api_portail(chemin) if chemin.startswith("/api/") else super().do_GET()
            if not self._autorise():
                return self._refuse()
            if chemin == "/entrer":
                return self._envoie(303, "", "text/plain", {"Location": "./"})
            return self._json(releve.etat()) if chemin == "/api/etat" else super().do_GET()

        def do_HEAD(self):
            if self.path.split("?")[0] in PUBLICS or self._portail() or self._autorise():
                return super().do_HEAD()
            return self._refuse()

        def do_POST(self):
            try:
                taille = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                taille = -1
            if self.path != "/entrer" or not 0 <= taille <= 4096:
                self.close_connection = True
                return self._envoie(404, "Adresse inconnue.", "text/plain")
            champs = parse_qs(self.rfile.read(taille).decode("utf-8", "replace"))
            if not self._essai(champs.get("code", [""])[0].strip()):
                return self._refuse(faux=True)
            return self._envoie(303, "", "text/plain", {"Location": "./", "Set-Cookie": self._cookie()})

        def _envoie(self, statut, texte, genre, entetes=None):
            corps = texte.encode()
            self.send_response(statut)
            for k, v in {"Content-Type": f"{genre}; charset=utf-8", "Content-Length": str(len(corps)), **(entetes or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corps)

        def _json(self, d):
            self._envoie(200, json.dumps(d, ensure_ascii=False), "application/json")

        def send_response(self, statut, message=None):
            super().send_response(statut, message)
            # Chaque ouverture prolonge l'accès d'un appareil. Jamais de cookie en réponse à un programme : allinone, qui
            # affiche la carte dans son appli, le transmettrait au navigateur.
            if statut == 200 and self.command == "GET" and self.path.split("?")[0] == "/" and self._reconnu():
                self.send_header("Set-Cookie", self._cookie())

        def end_headers(self):
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            super().end_headers()

        def log_message(self, *a):
            pass

    return Page


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    r = Reglages()
    releve = Releve(r)
    if len(r.code_acces) < CODE_MIN:
        logging.error("Carte fermée : CODE_ACCES doit faire au moins %s caractères", CODE_MIN)
    logging.info("Carte du réseau : http://<adresse du NAS>:%s", r.port)
    ThreadingHTTPServer(("0.0.0.0", r.port), fabrique(releve, r.code_acces, r.code_carte)).serve_forever()
