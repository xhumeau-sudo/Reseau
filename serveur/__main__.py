"""Serveur de la carte : la page (web/) et ses données (/api/…). Bibliothèque standard de Python seulement."""
import base64
import hmac
import json
import logging
import secrets
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .histoire import Histoire, suivre
from .maison import ErreurMaison
from .reglages import Reglages
from .releve import Releve

CODE_MIN = 8           # longueur minimale de CODE_ACCES ; plus court ou absent : la carte reste fermée
ESSAIS, PAUSE = 10, 300   # codes faux différents acceptés par adresse, puis attente en secondes
PORTAIL_MIN = 24         # longueur minimale de CARTE_CODE, que le portail (HomeAdmin, allinone) envoie pour afficher la page
SESSION, DEFI = 1800, 120   # secondes : le code reste valable 30 minutes après sa saisie, partout ; durée de vie d'un défi
WEB = Path(__file__).resolve().parent.parent / "web"
ENTREE = (WEB / "entree.html").read_text(encoding="utf-8")
CONFIRMER = 30         # secondes pour confirmer une commande ; une confirmation ne sert qu'une fois
ATTENTE, GARDER = 5, 600   # secondes : réponse à la page au plus tard (les relais coupent à 7 s) ; résultat d'une commande gardé
COOKIE = "carte_acces"
# Rien de la maison dedans : l'écran de saisie et l'icône de l'écran d'accueil en ont besoin avant le code
PUBLICS = {"/manifest.webmanifest", "/icone-192.png", "/icone-512.png"}


def _texte(b64: str) -> str:
    """Identifiant reçu dans une adresse : base64 d'URL, que les relais des portails laissent passer."""
    return base64.b64decode(b64 + "=" * (-len(b64) % 4), altchars=b"-_", validate=True).decode()


def fabrique(releve, code: str, portail: str = ""):
    ferme = len(code) < CODE_MIN
    sel = secrets.token_bytes(16)

    def egal(a: str, b: str) -> bool:
        return not ferme and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())

    defis, acces, confirmations = {}, {}, {}      # valeur aléatoire -> heure limite
    a_faire = {}                            # confirmation -> (élément, commande)
    resultats = {}                          # confirmation -> {le, fini, reponse} : commandes envoyées à allinone
    faux, verrou = {}, threading.Lock()     # adresse -> {code faux (empreinte): heure}

    def donner(ou: dict, duree: int) -> str:
        with verrou:
            t = time.monotonic()
            for k in [k for k, fin in ou.items() if fin < t] + list(ou)[:-500]:
                ou.pop(k, None)
            v = secrets.token_urlsafe(24)
            ou[v] = t + duree
            return v

    def agir(conf: str) -> dict:
        """Envoie la commande une seule fois, à part : allinone peut mettre 100 s à répondre. La page redemande avec la même
        confirmation tant que la réponse est « encours »."""
        with verrou:
            t = time.monotonic()
            for k in [k for k, r in resultats.items() if r["fini"].is_set() and r["le"] < t - GARDER]:
                del resultats[k]
            r = resultats.get(conf)
            if not r:
                bon, quoi_faire = confirmations.pop(conf, 0) >= t, a_faire.pop(conf, None)
                if not (bon and quoi_faire):
                    return {"ok": False, "erreur": "confirmation trop tardive, recommence"}
                r = resultats[conf] = {"le": t, "fini": threading.Event(), "reponse": None}
                threading.Thread(target=executer, args=(r, quoi_faire, conf), daemon=True).start()
        return r["reponse"] if r["fini"].wait(ATTENTE) else {"encours": True}

    def executer(r: dict, quoi_faire: tuple, conf: str) -> None:
        try:
            r["reponse"] = {"ok": True} if releve.commander(*quoi_faire, conf) else {"ok": True, "verifiee": False}
            logging.info("Commande faite : %s", quoi_faire[1])
        except ErreurMaison as exc:
            r["reponse"] = {"ok": False, "erreur": str(exc)}
        except Exception:
            logging.exception("Commande interrompue")
            r["reponse"] = {"ok": False, "erreur": "résultat inconnu, regarde si c'est fait avant de recommencer"}
        finally:
            r["fini"].set()

    def vivant(jeton: str) -> bool:
        with verrou:
            return not ferme and acces.get(jeton, 0) >= time.monotonic()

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
                faux.setdefault(adresse, {})[hmac.new(sel, propose.encode("utf-8", "replace"), "sha256").digest()] = time.monotonic()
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
            session, _, suite = reste.partition("/")
            if quoi == "defi":
                return self._json({"defi": donner(defis, DEFI)})
            if quoi != "ouvrir" and vivant(session):
                return self._donnees(quoi, suite, True)
            if quoi == "ouvrir":
                defi, _, preuve = reste.partition("/")
                with verrou:
                    bon = defis.pop(defi, 0) >= time.monotonic()
                r = essai("portail", preuve, hmac.new(code.encode(), defi.encode(), "sha256").hexdigest()) if bon else False
                if r:
                    return self._json({"jeton": donner(acces, SESSION)})
                if r is None:
                    return self._envoie(429, "Trop d'essais avec un code faux. Attends 5 minutes et recommence.", "text/plain")
            return self._envoie(403, "Code d'accès de la carte à saisir.", "text/plain")

        def _donnees(self, quoi: str, suite: str, ecrire: bool):
            """Lectures, et les choix faits sur la carte. Tout passe en GET : les relais des portails ne laissent passer que ça."""
            histoire, args = releve.histoire, suite.split("/") if suite else []
            try:
                if quoi == "etat" and not args:
                    return self._json(releve.etat())
                if histoire and quoi == "historique" and len(args) == 1:
                    return self._json(histoire.details(_texte(args[0])))
                if histoire and quoi == "charge" and len(args) == 1:
                    return self._json(histoire.charge(_texte(args[0])))
                if quoi in ("preparer", "agir") and not ecrire:
                    return self._envoie(403, "Demande refusée.", "text/plain")
                if quoi == "preparer" and len(args) == 2:
                    ident = _texte(args[0])
                    if not releve.permise(ident, args[1]):
                        return self._json({"ok": False, "erreur": "cette commande n'est pas permise"})
                    c = donner(confirmations, CONFIRMER)
                    with verrou:
                        for vieille in [k for k in a_faire if k not in confirmations]:
                            del a_faire[vieille]
                        a_faire[c] = (ident, args[1])
                    return self._json({"ok": True, "confirmation": c})
                if quoi == "agir" and len(args) == 1:
                    return self._json(agir(args[0]))
                choix = histoire and {("place", 3): lambda i, x, y: histoire.placer(_texte(i), int(x), int(y)), ("ranger", 0): histoire.ranger,
                                      ("connu", 1): lambda i: histoire.reconnaitre(_texte(i))}.get((quoi, len(args)))
                if choix and not ecrire:
                    return self._envoie(403, "Demande refusée.", "text/plain")
                if choix:
                    return self._json({"ok": True}) if choix(*args) else self._envoie(400, "Choix refusé.", "text/plain")
            except ValueError:
                return self._envoie(400, "Demande mal formée.", "text/plain")
            return self._envoie(404, "Adresse inconnue.", "text/plain")

        def _reconnu(self) -> bool:
            cookies = (c.strip().partition("=") for c in self.headers.get("Cookie", "").split(";"))
            return any(n == COOKIE and vivant(v) for n, _, v in cookies)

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
            return f"{COOKIE}={donner(acces, SESSION)}; Path=/; Max-Age={SESSION}; HttpOnly; SameSite=Lax{sur}"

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
            if chemin.startswith("/api/"):         # un autre site ne peut pas ajouter cet en-tête : lui ne change rien
                return self._donnees(*chemin.removeprefix("/api/").partition("/")[::2], self.headers.get("X-Carte") == "1")
            return super().do_GET()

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
    histoire = Histoire(r.donnees)
    releve = Releve(r, histoire=histoire)
    threading.Thread(target=suivre, args=(releve, histoire), daemon=True).start()
    if len(r.code_acces) < CODE_MIN:
        logging.error("Carte fermée : CODE_ACCES doit faire au moins %s caractères", CODE_MIN)
    logging.info("Carte du réseau : http://<adresse du NAS>:%s", r.port)
    ThreadingHTTPServer(("0.0.0.0", r.port), fabrique(releve, r.code_acces, r.code_carte)).serve_forever()
