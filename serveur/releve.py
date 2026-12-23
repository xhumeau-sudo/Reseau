"""Dernier état connu, partagé par tous les écrans ouverts : allinone n'est lu que si quelqu'un regarde la carte."""
import logging
import threading
import time

from . import maison

log = logging.getLogger("reseau")


class Releve:
    def __init__(self, reglages, lire=maison.lire, horloge=time.monotonic):
        self.r, self._lire, self._horloge = reglages, lire, horloge
        self._verrou = threading.Lock()
        self._etat, self._le = None, float("-inf")

    def etat(self) -> dict:
        with self._verrou:
            if self._horloge() - self._le >= self.r.intervalle * 0.8:
                self._etat = self._relire()
                self._le = self._horloge()
            return self._etat

    def _relire(self) -> dict:
        try:
            return maison.traduire(self._lire(self.r.maison_url, self.r.code_carte), self.r)
        except maison.ErreurMaison as exc:
            erreur = str(exc)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            log.exception("Réponse d'allinone inattendue")
            erreur = f"réponse d'allinone inattendue ({type(exc).__name__})"
        if self._etat and self._etat["pret"]:             # la carte garde le dernier état, avec son heure
            return {**self._etat, "erreurs": [erreur]}
        return {"pret": False, "titre": self.r.titre, "erreurs": [erreur]}
