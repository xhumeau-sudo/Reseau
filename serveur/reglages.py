"""Réglages : variables d'environnement (.env) pour les accès, config.json pour les noms et les services."""
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("reseau")


class Reglages:
    def __init__(self, env=None, fichier: Path | None = None):
        e = os.environ if env is None else env
        self.port = int(e.get("PORT") or 18120)
        self.code = e.get("CODE_ACCES", "")
        self.livebox_hote = e.get("LIVEBOX_HOST") or "192.168.1.1"
        self.livebox_mdp = e.get("LIVEBOX_PASSWORD", "")
        self.maison_url = e.get("MAISON_URL", "")
        self.maison_code = e.get("MAISON_CODE", "")
        self.intervalle = min(30.0, max(1.0, float(e.get("INTERVALLE") or 2)))
        c = self._config(fichier or Path(e.get("CONFIG") or "config/config.json"))
        self.titre = c.get("titre") or "Réseau en direct"
        self.nas = c.get("nas", True) is not False
        self.nas_nom = c.get("nas_nom") or ""
        self.services = [s for s in c.get("services", []) if s.get("nom") and str(s.get("port", "")).isdigit()]
        self.appareils = {(k.upper().replace("-", ":") if k.count(":") == 5 or k.count("-") == 5 else k): v
                          for k, v in c.get("appareils", {}).items() if isinstance(v, dict)}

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
