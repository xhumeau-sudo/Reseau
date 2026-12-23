"""Seul fichier qui connaît allinone (l'appli Maison) : lit GET /api/network/map et le traduit pour la page.

Format 1 : chaque mesure est {"v": valeur ou null, "a": heure ou null}. Une valeur inconnue reste inconnue, jamais zéro.
La page ne reçoit ni adresse MAC ni code d'accès. Débits rendus en octets par seconde.
"""
import datetime as dt
import hashlib
import json
import re
import urllib.error
import urllib.request

FORMAT = 1
ICONES = {"lampe": "ampoule", "decodeur_tv": "decodeur", "tv": "tele", "routeur": "livebox", "passerelle": "maison",
          "ordinateur": "ordinateur", "inconnu": "appareil"}
ICONES_SERVICES = {"jellyfin": "jellyfin", "seerr": "oeil", "uptime kuma": "surveillance", "searxng": "recherche",
                   "passerelle eufy": "camera", "homeassistant": "homeassistant"}
# Mesures montrées dans la fiche : clé d'allinone → (libellé, écriture)
OUI_NON = {True: "oui", False: "non"}
MESURES = {
    "allumee": ("Allumé", OUI_NON.get), "luminosite_pct": ("Luminosité", lambda v: f"{v} %"),
    "puissance_w": ("Puissance", lambda v: f"{_fr(v)} W"), "puissance_va": ("Puissance", lambda v: f"{_fr(v)} VA"),
    "etat": ("État", str), "batterie_pct": ("Batterie", lambda v: f"{v} %"), "bac_plein": ("Bac plein", OUI_NON.get),
    "chaine": ("Chaîne", str), "lecture": ("Lecture", {True: "en cours", False: "arrêtée"}.get),
    "volume_pct": ("Volume", lambda v: f"{v} %"), "activee": ("Activée", OUI_NON.get),
}
# Sources dont l'absence se voit sur la carte
ESSENTIELLES = ("compteurs", "equipements", "livebox", "internet", "nas_charge", "services")


class ErreurMaison(RuntimeError):
    pass


def _fr(v) -> str:
    return f"{v:g}".replace(".", ",")


def lire(adresse: str, code: str) -> dict:
    if not code:
        raise ErreurMaison("code d'accès absent : CARTE_CODE dans le fichier .env (le même que dans allinone, "
                           "Administration › Carte du réseau)")
    req = urllib.request.Request(adresse.rstrip("/") + "/api/network/map", headers={"Authorization": f"Bearer {code}"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=12) as r:
            carte = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        raise ErreurMaison({401: "allinone refuse le code de la carte (CARTE_CODE)",
                            403: "allinone refuse cette adresse : MAISON_URL doit être celle du réseau de la maison ou de Tailscale",
                            404: "allinone n'a pas encore la route de la carte (version 12.60 au moins)"
                            }.get(exc.code, f"allinone répond une erreur {exc.code}")) from None
    except (OSError, ValueError) as exc:
        raise ErreurMaison(f"allinone injoignable ({type(exc).__name__})") from None
    if carte.get("format") != FORMAT:
        raise ErreurMaison(f"allinone a changé de format ({carte.get('format')}) : serveur/maison.py est à adapter")
    return carte


# ---------- traduction ----------
def _v(mesure):
    return (mesure or {}).get("v")


def _ts(iso):
    try:
        return dt.datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def _octets(mesure):
    v = _v(mesure)
    return None if v is None else v / 8


def _debit(d: dict) -> dict:
    a = _ts((d.get("descendant_bps") or {}).get("a") or (d.get("montant_bps") or {}).get("a"))
    return {"down": _octets(d.get("descendant_bps")), "up": _octets(d.get("montant_bps")), "mesure": a}


def _somme(liste: list[dict]) -> dict:
    """Total des débits connus ; inconnu si aucun ne l'est."""
    ds = [_debit(x) for x in liste]
    out = {k: sum(x) if (x := [d[k] for d in ds if d[k] is not None]) else None for k in ("down", "up")}
    return {**out, "mesure": max((d["mesure"] for d in ds if d["mesure"]), default=None)}


def identifiant(texte: str) -> str:
    """Stable, et sans l'adresse MAC que contient l'identifiant d'allinone."""
    return texte if texte == "livebox" else hashlib.sha256(texte.encode()).hexdigest()[:10]


def _infos(a: dict) -> list:
    out = [["Pièce", a["piece"]]] if a.get("piece") else []
    for cle, (nom, ecrire) in MESURES.items():
        v = _v(a["mesures"].get(cle)) if isinstance(a["mesures"].get(cle), dict) else None
        if v is not None:
            out.append([nom, ecrire(v)])
    signal = _v(a["lien"].get("signal_dbm"))
    if signal is not None:
        out.append(["Signal Wi-Fi", f"{signal} dBm"])
    return out


def _valeur(a: dict) -> str:
    """Le chiffre écrit sous le nom, sur la carte."""
    va, w = _v(a["mesures"].get("puissance_va")), _v(a["mesures"].get("puissance_w"))
    return f"{_fr(va)} VA" if va is not None else f"{_fr(w)} W" if w else ""


def _lien(a: dict) -> str:
    t = a["lien"].get("type") or ""
    if t.startswith("wifi"):
        return "invite" if a.get("invite") else "wifi"
    return t if t in ("cable", "radio") else "autre"


def _appareil(a: dict, noms: dict, ports: dict) -> dict:
    perso = next((noms[k] for k in (a.get("mac"), a.get("ip"), a.get("nom")) if k and k in noms), {})
    nom, typ = a.get("nom") or a.get("ip") or "Appareil", a.get("type") or "inconnu"
    if typ == "telephone" and re.search(r"\btab\b|ipad", nom, re.I):
        typ = "tablette"
    suppose = a["id"].startswith("suppose:")
    return {"id": identifiant(a["id"]), "nom": perso.get("nom") or nom, "icone": perso.get("icone") or ICONES.get(typ, typ),
            "genre": typ, "ip": a.get("ip") or "", "lien": _lien(a),
            "bande": {"wifi_2_4": "2,4 GHz", "wifi_5": "5 GHz", "wifi_6": "6 GHz"}.get(a["lien"].get("type"), ""),
            "actif": bool(_v(a.get("connecte"))), "vu": a.get("derniere_connexion") or "",
            "parent": identifiant(a["parent"]) if a.get("parent") else "livebox", "suppose": a.get("parent_statut") != "confirme",
            "deduit": suppose, "infos": _infos(a), "valeur": _valeur(a), "releve_lent": a["debit"].get("source") == "releves_livebox",
            **(ports.get(a["lien"].get("port"), _debit({})) if suppose else _debit(a["debit"])),
            "masquer": bool(perso.get("masquer"))}


def _volets(bruts: list[dict]) -> list[dict]:
    """Les volets, en radio derrière leur passerelle, n'ont ni adresse ni débit : une seule case par passerelle."""
    par: dict[str, list] = {}
    for a in bruts:
        par.setdefault(a["parent"], []).append(a)
    out = []
    for parent, lst in par.items():
        infos = []
        for a in sorted(lst, key=lambda a: a["nom"] or ""):
            v = _v(a["mesures"].get("ouverture_pct"))
            etat = "inconnu" if v is None else "fermé" if v == 0 else "ouvert" if v == 100 else f"ouvert à {v} %"
            infos.append([a["nom"], etat + (" (supposé)" if v is not None and a["mesures"].get("position") == "supposee" else "")])
        n = len(lst)
        out.append({"id": identifiant("volets:" + parent), "nom": f"{n} volet{'s' if n > 1 else ''}", "icone": "volet", "genre": "volet",
                    "ip": "", "lien": "radio", "bande": "", "actif": any(_v(a.get("en_ligne_allinone")) for a in lst), "vu": "",
                    "parent": identifiant(parent), "suppose": False, "deduit": True, "infos": infos, "valeur": "",
                    "releve_lent": False, **_debit({}), "masquer": False})
    return out


def _nas(n: dict, moi: dict | None, reglages) -> dict | None:
    if not (moi or n.get("modele") or n.get("services")):
        return None
    infos = [[nom, f"{v} {unite}"] for nom, unite, v in (
        ("Processeur", "%", _v(n["processeur_pct"])), ("Mémoire", "%", _v(n["memoire_pct"])),
        ("Température", "°C", _v(n["temperature_c"]))) if v is not None]
    for vol in n["volumes"]:
        t, u = _v(vol["total_octets"]), _v(vol["utilise_octets"])
        if t and u is not None:
            infos.append([vol["nom"], f"rempli à {round(100 * u / t)} %"])
    services = []
    for s in n["services"]:
        perso = reglages.services.get(s["nom"], {})
        if not perso.get("masquer"):
            services.append({"nom": perso.get("nom") or s["nom"], "port": s["port"], "ok": _v(s["en_marche"]),
                             "icone": perso.get("icone") or ICONES_SERVICES.get(s["nom"].lower(), "serveur")})
    disques = [{"id": d["id"], "nom": d["nom"], "lecture": _v(d["lecture_octets_s"]), "ecriture": _v(d["ecriture_octets_s"]),
                "infos": [["État", {"normal": "bon"}.get(v, v)] for v in [_v(d["etat"])] if v]
                + [["Température", f"{t} °C"] for t in [_v(d["temperature_c"])] if t is not None]}
               for d in sorted(n["disques"], key=lambda d: d["nom"] or "")]
    return {"id": (moi or {}).get("id", "nas"), "nom": reglages.nas_nom or (moi or {}).get("nom") or n.get("modele") or "NAS",
            "ip": (moi or {}).get("ip", ""), "parent": (moi or {}).get("parent", "livebox"), "suppose": (moi or {}).get("suppose", True),
            **_somme(n["reseau"]), "infos": infos, "disques": disques, "services": services}


def traduire(c: dict, reglages) -> dict:
    ports = {i["id"]: _debit(i) for i in c["livebox"]["interfaces"]}
    volets = [a for a in c["appareils"] if a["type"] == "volet" and a["lien"].get("type") == "radio" and a.get("parent")]
    bruts = [a for a in c["appareils"] if a not in volets]
    appareils = [_appareil(a, reglages.appareils, ports) for a in bruts] + _volets(volets)
    actifs_derriere = {a["parent"] for a in appareils if a["actif"]}
    for a in appareils:                       # un switch supposé ne se voit que par ce qui est branché derrière
        if a["deduit"] and a["genre"] == "switch":
            a["actif"] = a["id"] in actifs_derriere
    moi = next((a for a in appareils if a["id"] == identifiant(c["nas"]["id"])), None)
    nas = _nas(c["nas"], moi, reglages)
    if nas and moi:
        appareils.remove(moi)
    sources = c["sources"]
    net = c["internet"]
    return {"pret": True, "titre": reglages.titre, "intervalle": reglages.intervalle, "heure": _ts(c["genere_a"]),
            "debits_a": _ts((sources.get("compteurs") or {}).get("derniere")),
            "erreurs": [f"Pas de mesure récente : {s['quoi']}" for n, s in sources.items() if n in ESSENTIELLES and not s["a_jour"]],
            "internet": {"enligne": _v(net["connecte"]), "latence": _v(net["ping_ms"]), "modele": c["livebox"].get("modele") or "Livebox", **_debit(net)},
            "wifi": _somme([i for i in c["livebox"]["interfaces"] if i["type"].startswith("wifi")]),
            "nas": nas, "appareils": sorted((a for a in appareils if not a.pop("masquer")), key=lambda a: (a["nom"].casefold(), a["id"]))}
