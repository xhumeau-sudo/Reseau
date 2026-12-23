"""Serveur de la carte : la page (web/) et son état (/api/etat). Bibliothèque standard de Python seulement."""
import base64
import hmac
import json
import logging
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .reglages import Reglages
from .releve import Releve

CODE_MIN = 24          # longueur minimale de CODE_ACCES ; plus court ou absent : la carte reste fermée
WEB = Path(__file__).resolve().parent.parent / "web"


def code_presente(entete: str) -> bytes:
    """Code envoyé par un programme (Bearer) ou par un navigateur (Basic : le mot de passe, quel que soit l'utilisateur)."""
    genre, _, val = entete.partition(" ")
    val = val.strip().encode("latin-1", "replace")
    if genre.lower() == "bearer":
        return val
    try:
        return base64.b64decode(val).partition(b":")[2] if genre.lower() == "basic" else b""
    except ValueError:
        return b""


def fabrique(releve, code: str):
    ferme = len(code) < CODE_MIN

    class Page(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(WEB), **k)

        def _autorise(self) -> bool:
            if not ferme and hmac.compare_digest(code_presente(self.headers.get("Authorization", "")), code.encode()):
                return True
            texte = (f"Carte fermée : CODE_ACCES est absent ou fait moins de {CODE_MIN} caractères dans le fichier .env."
                     if ferme else "Code d'accès de la carte absent ou incorrect.")
            corps = texte.encode()
            self.send_response(503 if ferme else 401)
            if not ferme:
                self.send_header("WWW-Authenticate", 'Basic realm="Reseau", charset="UTF-8"')
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corps)
            return False

        def do_GET(self):
            chemin = self.path.split("?")[0]
            if chemin == "/sante":
                return self._json({"ok": True})
            if not self._autorise():
                return None
            return self._json(releve.etat()) if chemin == "/api/etat" else super().do_GET()

        def do_HEAD(self):
            if self._autorise():
                super().do_HEAD()

        def _json(self, d):
            corps = json.dumps(d, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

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
