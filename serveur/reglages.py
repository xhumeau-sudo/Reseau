"""Réglages : .env pour les accès, config/config.json (facultatif) pour les noms et les icônes."""
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("reseau")


def _fiches(d) -> dict:
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


class Reglages:
    def __init__(self, env=None, fichier: Path | None = None):
        e = os.environ if env is None else env
        self.port = int(e.get("PORT") or 18120)
        self.code_acces = e.get("CODE_ACCES", "").strip()
        self.maison_url = e.get("MAISON_URL") or "http://127.0.0.1:8080"
        self.code_carte = e.get("CARTE_CODE", "").strip()
        self.donnees = e.get("DONNEES") or "donnees"
        self.intervalle = min(30.0, max(1.0, float(e.get("INTERVALLE") or 2)))
        c = self._config(fichier or Path(e.get("CONFIG") or "config/config.json"))
        self.titre = c.get("titre") or "Réseau en direct"
        self.nas_nom = c.get("nas_nom") or ""
        self.services, self.appareils = _fiches(c.get("services")), _fiches(c.get("appareils"))

    @staticmethod
    def _config(f: Path) -> dict:
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            return c if isinstance(c, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            log.error("%s illisible, ignoré : %s", f, exc)
            return {}
