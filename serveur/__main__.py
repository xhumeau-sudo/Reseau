"""Serveur de la carte : la page (web/) et son état (/api/etat). Bibliothèque standard de Python seulement."""
import hmac
import json
import logging
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .reglages import Reglages
from .releve import Releve

CODE_MIN = 24          # longueur minimale de CODE_ACCES ; plus court ou absent : la carte reste fermée
WEB = Path(__file__).resolve().parent.parent / "web"
ENTREE = (WEB / "entree.html").read_text(encoding="utf-8")
COOKIE = "carte_acces"
DUREE = 400 * 86400    # la plus longue durée que Chrome accepte, relancée à chaque ouverture
# Rien de la maison dedans : l'écran de saisie et l'icône de l'écran d'accueil en ont besoin avant le code
PUBLICS = {"/manifest.webmanifest", "/icone-192.png", "/icone-512.png"}


def fabrique(releve, code: str):
    ferme = len(code) < CODE_MIN
    # Le cookie ne contient pas le code ; changer le code le rend sans valeur
    jeton = hmac.new(code.encode(), b"carte-reseau", "sha256").hexdigest()

    def egal(a: str, b: str) -> bool:
        return not ferme and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())

    class Page(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json"}

        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(WEB), **k)

        def _autorise(self) -> bool:
            """Un programme envoie le code (Authorization: Bearer) ; un navigateur, le cookie reçu après la saisie."""
            genre, _, val = self.headers.get("Authorization", "").partition(" ")
            return genre.lower() == "bearer" and egal(val.strip(), code) or self._reconnu()

        def _reconnu(self) -> bool:
            cookies = (c.strip().partition("=") for c in self.headers.get("Cookie", "").split(";"))
            return any(n == COOKIE and egal(v, jeton) for n, _, v in cookies)

        def _refuse(self, faux=False):
            texte = (f"Carte fermée : CODE_ACCES est absent ou fait moins de {CODE_MIN} caractères dans le fichier .env." if ferme
                     else "Code incorrect. Vérifie-le et recommence." if faux else "Code d'accès de la carte absent ou incorrect.")
            page = self.path.split("?")[0] in ("/", "/index.html", "/entrer")
            if page:
                erreur = f'<p class="erreur" role="alert">{texte}</p>' if ferme or faux else ""
                texte = ENTREE.replace("{{classe}}", "ferme" if ferme else "").replace("{{erreur}}", erreur)
            self._envoie(503 if ferme else 401, texte, "text/html" if page else "text/plain",
                         {} if ferme else {"WWW-Authenticate": 'Bearer realm="Reseau"'})

        def _cookie(self) -> str:
            sur = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            return f"{COOKIE}={jeton}; Path=/; Max-Age={DUREE}; HttpOnly; SameSite=Lax{sur}"

        def do_GET(self):
            chemin = self.path.split("?")[0]
            if chemin == "/sante":
                return self._json({"ok": True})
            if chemin in PUBLICS:
                return super().do_GET()
            if not self._autorise():
                return self._refuse()
            if chemin == "/entrer":
                return self._envoie(303, "", "text/plain", {"Location": "./"})
            return self._json(releve.etat()) if chemin == "/api/etat" else super().do_GET()

        def do_HEAD(self):
            if self.path.split("?")[0] in PUBLICS or self._autorise():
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
            if not egal(champs.get("code", [""])[0].strip(), code):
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
        logging.error("Carte fermée : CODE_ACCES doit faire au moins %s caractères (fichier .env)", CODE_MIN)
    logging.info("Carte du réseau : http://<adresse du NAS>:%s", r.port)
    ThreadingHTTPServer(("0.0.0.0", r.port), fabrique(releve, r.code_acces)).serve_forever()
