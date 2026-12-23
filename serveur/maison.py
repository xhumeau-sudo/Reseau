"""Appli Maison (allinone), sur le même NAS : donne la liste des appareils quand la Livebox n'est pas lue en direct."""
import json
import urllib.error
import urllib.request


class ErreurMaison(RuntimeError):
    pass


def appareils(adresse: str, code: str = "") -> list[dict]:
    req = urllib.request.Request(adresse.rstrip("/") + "/api/network/devices",
                                 headers={"Authorization": f"Bearer {code}"} if code else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=12) as r:
            brut = json.loads(r.read())["devices"]
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise ErreurMaison("l'appli Maison demande son code d'accès (MAISON_CODE)") from None
        raise ErreurMaison(f"l'appli Maison répond une erreur {exc.code}") from None
    except (OSError, ValueError, KeyError) as exc:
        raise ErreurMaison(f"appli Maison injoignable ({type(exc).__name__})") from None
    liens = {"wifi": "wifi", "cable": "cable"}
    return [{"mac": d["mac"], "nom": d.get("name") or d["mac"], "ip": d.get("ip") or "", "actif": bool(d.get("active")),
             "lien": "invite" if d.get("guest") else liens.get(d.get("kind"), "autre"), "type": d.get("type") or "",
             "prise": "", "vu": d.get("last_seen") or ""} for d in brut]
