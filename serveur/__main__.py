"""Serveur de la carte : la page (web/) et son état (/api/etat). Bibliothèque standard de Python seulement."""
import base64
import hmac
import json
import logging
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .reglages import Reglages
from .releve import Releve

WEB = Path(__file__).resolve().parent.parent / "web"


def fabrique(releve, code: str):
    class Page(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(WEB), **k)

        def _autorise(self) -> bool:
            if not code:
                return True
            genre, _, val = self.headers.get("Authorization", "").partition(" ")
            try:
                donne = base64.b64decode(val).partition(b":")[2] if genre.lower() == "basic" else b""
            except ValueError:
                donne = b""
            if hmac.compare_digest(donne, code.encode()):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Reseau", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.end_headers()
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
    releve.demarrer()
    logging.info("Carte du réseau : http://<adresse du NAS>:%s", r.port)
    ThreadingHTTPServer(("0.0.0.0", r.port), fabrique(releve, r.code)).serve_forever()
