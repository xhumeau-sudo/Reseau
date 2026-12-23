"""Mémoire de la carte, dans un seul petit fichier : débits et présence de la journée, totaux par jour, appareils déjà vus et
places choisies. Un passage toutes les 5 minutes, que quelqu'un regarde la carte ou non.

Rien n'est inventé : un passage manqué laisse un trou, et un total calculé sur des débits de 30 s est dit estimé."""
import datetime as dt
import logging
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger("reseau")

PAS = 300                    # secondes entre deux passages
TROU = 2.5 * PAS             # au-delà, on ne sait pas ce qui s'est passé entre deux passages
GARDE_POINTS, GARDE_JOURS = 2 * 86400, 400
BORNE_CASE = 60              # place la plus éloignée du centre, en cases
TABLES = """
CREATE TABLE IF NOT EXISTS passage (t INTEGER PRIMARY KEY, dt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS point (t INTEGER, id TEXT, d INTEGER, u INTEGER, PRIMARY KEY (t, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS charge (t INTEGER, id TEXT, cpu REAL, mem REAL, PRIMARY KEY (t, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS jour (j TEXT, id TEXT, d INTEGER, u INTEGER, present INTEGER NOT NULL, estime INTEGER NOT NULL, PRIMARY KEY (j, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vu (id TEXT PRIMARY KEY, premier INTEGER NOT NULL, connu INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS place (id TEXT PRIMARY KEY, x INTEGER NOT NULL, y INTEGER NOT NULL) WITHOUT ROWID;
"""


def _plus(a, b):
    return a if b is None else b if a is None else a + b


def octets_depuis(neuf: dict, vieux: dict, duree: float) -> tuple:
    """(descendus, montés, estimé) entre deux passages.
    - compteur cumulé : la différence. Reparti de zéro (tous les 4 Go, ou appareil reconnecté) : ce qu'il compte depuis, au moins ;
    - relevés de la box (toutes les 30 s) : leur somme ;
    - sinon le débit du moment, tenu pour tout l'intervalle : estimé."""
    if neuf["releves"] is not None:
        fin = max((r[0] for r in vieux["releves"] or []), default=vieux["a"])
        pris = [r for r in neuf["releves"] if r[0] > fin]
        return (sum(r[1] for r in pris), sum(r[2] for r in pris), False) if pris else (None, None, False)
    if neuf["source"] == vieux["source"] and None not in (neuf["d"], vieux["d"], neuf["u"], vieux["u"]):
        d, u = (n - v if n >= v else n for n, v in ((neuf["d"], vieux["d"]), (neuf["u"], vieux["u"])))
        return d, u, False
    if neuf["d"] is None and neuf["down"] is not None:
        return round(neuf["down"] * duree), round((neuf["up"] or 0) * duree), True
    return None, None, False


class Histoire:
    def __init__(self, dossier, horloge=time.time):
        self._horloge, self._verrou, self.bd = horloge, threading.Lock(), None
        self._avant, self._t = {}, None
        try:
            Path(dossier).mkdir(parents=True, exist_ok=True)
            self.bd = sqlite3.connect(Path(dossier) / "histoire.db", check_same_thread=False, isolation_level=None)
            self.bd.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;" + TABLES)
        except (OSError, sqlite3.Error) as exc:
            self.bd = None
            log.error("Historique impossible dans %s : %s", dossier, exc)
        self._relire()

    def _relire(self) -> None:
        self.places, self.nouveaux, self.jour, self._j = {}, {}, {}, ""
        if self.bd:
            self.places = {i: [x, y] for i, x, y in self.bd.execute("SELECT id, x, y FROM place")}
            self.nouveaux = dict(self.bd.execute("SELECT id, premier FROM vu WHERE connu = 0"))
            self._jour_courant(self._horloge())

    def _jour_courant(self, t: float) -> str:
        j = dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d")
        if j != self._j:
            self._j = j
            self.jour = {i: list(r) for i, *r in self.bd.execute("SELECT id, d, u, present, estime FROM jour WHERE j = ?", (j,))}
        return j

    # ---------- un passage ----------
    def noter(self, mesures: dict, charges: dict | None = None) -> None:
        """{id: {actif, suivi, d, u, source, down, up, releves}} : l'état de tout ce qui est connecté, maintenant.
        charges : {id: (processeur %, mémoire)}, relevé du moment."""
        if not self.bd or not mesures:
            return
        with self._verrou:
            t = int(self._horloge())
            neufs = {i: {**m, "a": t} for i, m in mesures.items()}
            duree = t - self._t if self._t else None
            self.bd.execute("BEGIN")
            try:
                self._decouvrir(neufs, t)
                if duree and 0 < duree <= TROU:
                    self._ajouter(neufs, t, duree)
                    self.bd.executemany("INSERT OR REPLACE INTO charge VALUES (?, ?, ?, ?)", [(t, i, *x) for i, x in (charges or {}).items()])
                self.bd.execute("DELETE FROM charge WHERE t < ?", (t - GARDE_POINTS,))
                self.bd.execute("DELETE FROM passage WHERE t < ?", (t - GARDE_POINTS,))
                self.bd.execute("DELETE FROM point WHERE t < ?", (t - GARDE_POINTS,))
                self.bd.execute("DELETE FROM jour WHERE j < ?", (dt.datetime.fromtimestamp(t - GARDE_JOURS * 86400).strftime("%Y-%m-%d"),))
                self.bd.execute("COMMIT")
            except sqlite3.Error:
                self.bd.execute("ROLLBACK")
                raise
            self._avant, self._t = neufs, t

    def _decouvrir(self, neufs: dict, t: int) -> None:
        """Tout premier passage : ce qui est là est connu. Ensuite, un appareil jamais vu est signalé jusqu'à ce qu'on le reconnaisse."""
        connus = {i for i, in self.bd.execute("SELECT id FROM vu")}
        for i, m in neufs.items():
            if m["suivi"] and i not in connus:
                self.bd.execute("INSERT INTO vu VALUES (?, ?, ?)", (i, t, 0 if connus else 1))
                if connus:
                    self.nouveaux[i] = t

    def _ajouter(self, neufs: dict, t: int, duree: int) -> None:
        self.bd.execute("INSERT OR REPLACE INTO passage VALUES (?, ?)", (t, duree))
        j = self._jour_courant(t - duree / 2)
        for i, m in neufs.items():
            if not m["actif"]:
                continue
            vieux = self._avant.get(i)
            d, u, estime = octets_depuis(m, vieux, duree) if vieux and vieux["actif"] else (None, None, False)
            self.bd.execute("INSERT OR REPLACE INTO point VALUES (?, ?, ?, ?)", (t, i, d, u))
            r = self.jour.get(i) or [None, None, 0, 0]
            r = self.jour[i] = [_plus(r[0], d), _plus(r[1], u), r[2] + duree, int(bool(r[3] or estime))]
            self.bd.execute("INSERT OR REPLACE INTO jour VALUES (?, ?, ?, ?, ?, ?)", (j, i, *r))

    # ---------- lecture ----------
    def resume(self) -> dict:
        """Ce que la carte montre en permanence : total du jour, appareils jamais vus, places."""
        if not self.bd:
            return {"memoire": False, "jour": {}, "nouveaux": {}, "places": {}}
        with self._verrou:
            self._jour_courant(self._horloge())
            return {"memoire": True, "jour": {i: r[:2] for i, r in self.jour.items()}, "nouveaux": dict(self.nouveaux), "places": dict(self.places)}

    def details(self, ident: str) -> dict:
        """Les dernières 24 heures d'un élément, passage par passage : [heure, durée, présent, octets descendus, montés]."""
        if not self.bd:
            return {"points": [], "jours": [], "pas": PAS}
        with self._verrou:
            t = self._horloge()
            points = self.bd.execute("SELECT p.t, p.dt, q.id IS NOT NULL, q.d, q.u FROM passage p LEFT JOIN point q ON q.t = p.t AND q.id = ? "
                                     "WHERE p.t > ? ORDER BY p.t", (ident, int(t - 86400))).fetchall()
            jours = self.bd.execute("SELECT j, d, u, present, estime FROM jour WHERE id = ? AND j > ? ORDER BY j DESC",
                                    (ident, dt.datetime.fromtimestamp(t - 7 * 86400).strftime("%Y-%m-%d"))).fetchall()
            debut = self.bd.execute("SELECT MIN(j) FROM jour").fetchone()[0]
            return {"heure": t, "pas": PAS, "aujourdhui": self._jour_courant(t), "debut": debut, "points": points, "jours": jours}

    def charge(self, ident: str) -> dict:
        """Les dernières 24 heures de processeur et de mémoire : [heure, durée, processeur, mémoire], inconnus compris."""
        if not self.bd:
            return {"points": []}
        with self._verrou:
            t = self._horloge()
            return {"heure": t, "points": self.bd.execute("SELECT p.t, p.dt, c.cpu, c.mem FROM passage p LEFT JOIN charge c ON c.t = p.t AND c.id = ? "
                                                          "WHERE p.t > ? ORDER BY p.t", (ident, int(t - 86400))).fetchall()}

    # ---------- choix faits sur la carte ----------
    def placer(self, ident: str, x: int, y: int) -> bool:
        if not self.bd or not ident or len(ident) > 80 or max(abs(x), abs(y)) > BORNE_CASE or len(self.places) >= 500 and ident not in self.places:
            return False
        with self._verrou:
            self.bd.execute("INSERT OR REPLACE INTO place VALUES (?, ?, ?)", (ident, x, y))
            self.places[ident] = [x, y]
        return True

    def ranger(self) -> bool:
        if not self.bd:
            return False
        with self._verrou:
            self.bd.execute("DELETE FROM place")
            self.places = {}
        return True

    def reconnaitre(self, ident: str) -> bool:
        if not self.bd or ident not in self.nouveaux:
            return False
        with self._verrou:
            self.bd.execute("UPDATE vu SET connu = 1 WHERE id = ?", (ident,))
            self.nouveaux.pop(ident, None)
        return True


REVEIL = 20                  # allinone relit ses sources quand on l'interroge : la première réponse peut être vieille


def suivre(releve, histoire, dormir=time.sleep, continuer=lambda: True) -> None:
    """Le passage régulier. Une erreur laisse un trou dans l'historique, jamais un arrêt."""
    while continuer():
        debut = time.monotonic()
        try:
            releve.etat()
            dormir(REVEIL)
            histoire.noter(releve.mesures(), releve.charges())       # une source essentielle manque : rien, donc un trou
        except Exception:                                  # noqa: BLE001
            log.exception("Passage de l'historique manqué")
        dormir(max(1.0, PAS - (time.monotonic() - debut)))
