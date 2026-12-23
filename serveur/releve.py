"""Dernier état connu, partagé par tous les écrans ouverts et par l'historique : allinone n'est lu qu'à leur demande."""
import logging
import threading
import time

from . import maison

log = logging.getLogger("reseau")


class Releve:
    def __init__(self, reglages, lire=maison.lire, horloge=time.monotonic, histoire=None):
        self.r, self._lire, self._horloge = reglages, lire, horloge
        self._verrou, self.histoire, self._mesures = threading.Lock(), histoire, {}
        self._etat, self._le = None, float("-inf")

    def etat(self) -> dict:
        with self._verrou:
            if self._horloge() - self._le >= self.r.intervalle * 0.8:
                self._etat = self._relire()
                self._le = self._horloge()
            return {**self._etat, **self.histoire.resume()} if self.histoire else self._etat

    def mesures(self) -> dict:
        """Compteurs et présence pour l'historique ; rien si allinone ne vient pas de répondre."""
        self.etat()
        with self._verrou:
            return self._mesures

    def _relire(self) -> dict:
        try:
            etat = maison.traduire(self._lire(self.r.maison_url, self.r.code_carte), self.r)
            self._mesures = etat.pop("mesures")
            return etat
        except maison.ErreurMaison as exc:
            erreur = str(exc)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            log.exception("Réponse d'allinone inattendue")
            erreur = f"réponse d'allinone inattendue ({type(exc).__name__})"
        self._mesures = {}
        if self._etat and self._etat["pret"]:             # la carte garde le dernier état, avec son heure
            return {**self._etat, "erreurs": [erreur]}
        return {"pret": False, "titre": self.r.titre, "erreurs": [erreur]}
