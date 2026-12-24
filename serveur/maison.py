"""Seul fichier qui connaît allinone (l'appli Maison) : lit GET /api/network/map et le traduit pour la page.

Format 1 : chaque mesure est {"v": valeur ou null, "a": heure ou null}. Une valeur inconnue reste inconnue, jamais zéro.
La page ne reçoit ni adresse MAC ni code d'accès. Débits rendus en octets par seconde.
"""
import datetime as dt
import hashlib
import json
import logging
import re
import unicodedata
import urllib.error
import urllib.request

log = logging.getLogger("reseau")
FORMAT = 1
ICONES = {"lampe": "ampoule", "decodeur_tv": "decodeur", "tv": "tele", "routeur": "livebox", "passerelle": "maison",
          "ordinateur": "ordinateur", "inconnu": "appareil"}
ICONES_SERVICES = {"jellyfin": "jellyfin", "seerr": "oeil", "uptime kuma": "uptimekuma", "searxng": "searxng",
                   "passerelle eufy": "camera", "homeassistant": "homeassistant", "radarr": "radarr", "sonarr": "sonarr",
                   "prowlarr": "recherche", "reseau": "switch"}
# Conteneur dont le nom ne dit pas quel service d'allinone il fait tourner
CONTENEURS = {"domotique": "allinone", "eufy-security-ws": "passerelle eufy"}
# Mesures montrées dans la fiche : clé d'allinone → (libellé, écriture)
OUI_NON = {True: "oui", False: "non"}
MESURES = {
    "allumee": ("Allumé", OUI_NON.get), "luminosite_pct": ("Luminosité", lambda v: f"{v} %"),
    "puissance_w": ("Puissance", lambda v: f"{_fr(v)} W"), "puissance_va": ("Puissance", lambda v: f"{_fr(v)} VA"),
    "etat": ("État", str), "batterie_pct": ("Batterie", lambda v: f"{v} %"), "bac_plein": ("Bac plein", OUI_NON.get),
    "surveillance": ("Surveillance", {"off": "désactivée", "disarmed": "désactivée", "away": "absence", "home": "maison", "schedule": "programmée",
                                      "mixed": "différente selon les caméras"}.get),
    "chaine": ("Chaîne", str), "lecture": ("Lecture", {True: "en cours", False: "arrêtée"}.get),
    "volume_pct": ("Volume", lambda v: f"{v} %"), "activee": ("Activée", OUI_NON.get),
}
SIGNAL = ((-55, "excellent"), (-67, "bon"), (-75, "moyen"), (float("-inf"), "faible"))
# Sources dont l'absence se voit sur la carte
RELEVES = ("compteurs", "equipements", "livebox")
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


# ---------- commandes ----------
# allinone décide de ce qui est permis et le revérifie ; la carte refuse en plus, d'elle-même, ce qui couperait le réseau
COMMANDES = ("allumer", "couper", "demarrer", "base", "redemarrer")
VOLET = ("ouvrir", "fermer", "stop")
INTOUCHABLES = {"routeur", "switch", "repeteur", "nas", "passerelle"}
CONTENEURS_INTOUCHABLES = re.compile(r"domotique|allinone|homeadmin|reseau|tailscale", re.I)


def _permises(x: dict, genre: str) -> list[str]:
    nom = str(x.get("nom") or "")
    if genre == "conteneur":
        interdit, connues = CONTENEURS_INTOUCHABLES.search(nom), ("redemarrer",)
    else:
        interdit, connues = x.get("type") in INTOUCHABLES or x.get("equipement_reseau") or re.search(r"box\b", nom, re.I), VOLET if x.get("type") == "volet" else COMMANDES[:4]
    annoncees = x.get("commandes")
    return [c for c in connues if c in annoncees] if isinstance(annoncees, list) and not interdit else []


ATTENTE_COMMANDE = 100     # secondes : allinone relit l'appareil avant de dire « fait », et un conteneur met du temps à repartir


def _raison(exc) -> str:
    """Pourquoi allinone n'a pas fait la commande, dans ses mots s'il les donne."""
    try:
        dite = json.loads(exc.read(4000)).get("error")
    except (OSError, ValueError, AttributeError):
        dite = None
    if exc.code != 401 and isinstance(dite, str) and dite.strip():
        return dite.strip().rstrip(".")[:200]
    return {400: "All-in-One n'a pas compris la demande", 401: "All-in-One refuse le code de la carte", 403: "All-in-One interdit cette commande",
            404: "All-in-One ne connaît pas cet élément", 429: "trop de commandes, attends une minute",
            502: "l'appareil ne répond pas"}.get(exc.code, f"erreur {exc.code} d'All-in-One")


def commander(adresse: str, code: str, cible: dict, commande: str, demande: str) -> bool:
    """Une commande, envoyée une seule fois. Lève ErreurMaison avec la raison si elle n'est pas faite.
    Faux : ordre accepté sans qu'on puisse vérifier (les volets ne disent pas s'ils ont bougé)."""
    corps = json.dumps({"id": cible["id"], "genre": cible["genre"], "commande": commande, "demande": demande}).encode()
    req = urllib.request.Request(adresse.rstrip("/") + "/api/network/map/commande", corps, method="POST",
                                 headers={"Authorization": f"Bearer {code}", "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=ATTENTE_COMMANDE) as r:
            d = json.loads(r.read())
            if d.get("ok") is not True:
                raise ErreurMaison("All-in-One n'a pas confirmé la commande")
            return (d.get("etat") or {}).get("confirme") is not False
    except urllib.error.HTTPError as exc:
        raise ErreurMaison(_raison(exc)) from None
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("Commande sans réponse : %s", type(exc).__name__)
        raise ErreurMaison("pas de réponse d'All-in-One, regarde si c'est fait avant de recommencer") from None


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


def _capacite(a: dict, vitesses: dict) -> int | None:
    """Mb/s que le câble peut porter : connu seulement pour ce qui est branché sur la box."""
    return vitesses.get(a["lien"].get("port")) if a["lien"].get("type") == "cable" and a.get("parent") == "livebox" else None


def _infos(a: dict, vitesses: dict) -> list:
    out = [["Pièce", a["piece"]]] if a.get("piece") else []
    for cle, (nom, ecrire) in MESURES.items():
        v = _v(a["mesures"].get(cle)) if isinstance(a["mesures"].get(cle), dict) else None
        if v is not None:
            out.append([nom, ecrire(v)])
    if _v(a.get("en_ligne_allinone")) is False and _v(a.get("connecte")):
        out.append(["Réponse à All-in-One", "aucune"])
    signal = _v(a["lien"].get("signal_dbm"))
    if signal is not None:
        out.append(["Signal Wi-Fi", f"{next(mot for seuil, mot in SIGNAL if signal >= seuil)} ({signal} dBm)"])
    vitesse = _capacite(a, vitesses)
    if vitesse:
        out.append(["Vitesse de la prise", f"{_fr(vitesse / 1000)} Gb/s" if vitesse >= 1000 else f"{vitesse} Mb/s"])
    return out


def _octets_cumules(liste: list[dict]) -> tuple:
    """Compteurs cumulés ajoutés ; inconnus si l'un d'eux manque (la somme ferait un faux saut)."""
    paires = [(_v((x.get("octets") or {}).get("descendants")), _v((x.get("octets") or {}).get("montants"))) for x in liste]
    if not paires or any(None in p for p in paires):
        return None, None
    return sum(d for d, _ in paires), sum(u for _, u in paires)


def _mesure(liste: list[dict], actif=True, suivi=False, source="compteur", releves=None) -> dict:
    d, u = _octets_cumules(liste)
    debits = _somme(liste)
    return {"actif": bool(actif), "suivi": suivi, "d": d, "u": u, "source": source, "down": debits["down"], "up": debits["up"], "releves": releves}


def _releves(debit: dict):
    """Relevés de la box pour un appareil sans compteur, si allinone les donne : [heure, octets descendus, octets montés]."""
    r = debit.get("releves")
    return [[t, d, u] for h, d, u in r if (t := _ts(h)) and None not in (d, u)] if isinstance(r, list) else None


def _stables(c: dict) -> dict:
    """L'identifiant d'allinone change quand il reconnaît un appareil ; l'adresse MAC, non. Elle le remplace partout où il sert."""
    nouveaux, pris = {}, set()
    for a in c["appareils"]:
        mac = str(a.get("mac") or "").upper()
        if mac and "mac:" + mac not in pris:
            nouveaux[a["id"]] = "mac:" + mac
            pris.add("mac:" + mac)
    def neuf(i):
        return nouveaux.get(i, i)
    nas = {**c["nas"], "id": neuf(c["nas"]["id"])}
    if nas.get("connexions"):
        nas["connexions"] = [{**x, "avec": neuf(x.get("avec"))} for x in nas["connexions"]]
    return {**c, "nas": nas,
            "appareils": [{**a, "id": neuf(a["id"]), "id_source": a["id"], "parent": neuf(a["parent"]) if a.get("parent") else a.get("parent")} for a in c["appareils"]]}


def _valeur(a: dict) -> str:
    """Le chiffre écrit sous le nom, sur la carte."""
    va, w = _v(a["mesures"].get("puissance_va")), _v(a["mesures"].get("puissance_w"))
    return f"{_fr(va)} VA" if va is not None else f"{_fr(w)} W" if w else ""


def _lien(a: dict) -> str:
    t = a["lien"].get("type") or ""
    if t.startswith("wifi"):
        return "invite" if a.get("invite") else "wifi"
    return t if t in ("cable", "radio") else "autre"


def _appareil(a: dict, noms: dict, ports: dict, vitesses: dict) -> dict:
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
            "deduit": suppose, "infos": _infos(a, vitesses), "valeur": _valeur(a), "allume": _v(a["mesures"].get("allumee")), "commandes": _permises(a, "appareil"), "capacite": _capacite(a, vitesses), "releve_lent": a["debit"].get("source") == "releves_livebox",
            **(ports.get(a["lien"].get("port"), _debit({})) if suppose else _debit(a["debit"])),
            "masquer": bool(perso.get("masquer"))}


def _volets(bruts: list[dict]) -> list[dict]:
    """Les volets, en radio derrière leur passerelle, n'ont ni adresse ni débit : une seule case par passerelle."""
    par: dict[str, list] = {}
    for a in bruts:
        par.setdefault(a["parent"], []).append(a)
    out = []
    for parent, lst in par.items():
        infos, un_par_un = [], []
        for a in sorted(lst, key=lambda a: a["nom"] or ""):
            v = _v(a["mesures"].get("ouverture_pct"))
            etat = "inconnu" if v is None else "fermé" if v == 0 else "ouvert" if v == 100 else f"ouvert à {v} %"
            etat += " (supposé)" if v is not None and a["mesures"].get("position") == "supposee" else ""
            infos.append([a["nom"], etat])
            un_par_un.append({"id": identifiant(a["id"]), "nom": a["nom"], "etat": etat, "commandes": _permises(a, "appareil")})
        n = len(lst)
        out.append({"id": identifiant("volets:" + parent), "nom": f"{n} volet{'s' if n > 1 else ''}", "icone": "volet", "genre": "volet",
                    "ip": "", "lien": "radio", "bande": "", "actif": any(_v(a.get("en_ligne_allinone")) for a in lst), "vu": "",
                    "parent": identifiant(parent), "suppose": False, "deduit": True, "infos": infos, "volets": un_par_un, "valeur": "",
                    "releve_lent": False, **_debit({}), "masquer": False})
    return out


def _cartes(n: dict) -> list[dict]:
    """Cartes réseau du NAS ; Tailscale passe déjà par l'une d'elles."""
    return [x for x in n["reseau"] if not x["interface"].startswith("tailscale")]


def _charge(x: dict) -> dict:
    """Processeur (part du NAS entier, en %), mémoire (octets) et débit ; inconnus tant qu'allinone ne les donne pas.
    Un conteneur qui emprunte le réseau d'un autre en répète le débit : il n'est pas compté une deuxième fois."""
    d = {} if x.get("reseau_de") else x
    return {"cpu": _v(x.get("processeur_pct")), "mem": _v(x.get("memoire_octets")), "down": _octets(d.get("descendant_bps")), "up": _octets(d.get("montant_bps"))}


def _charges(liste: list[dict]) -> dict:
    """Somme des charges connues ; inconnue si aucune ne l'est."""
    return {k: sum(v) if (v := [c[k] for c in liste if c[k] is not None]) else None for k in ("cpu", "mem", "down", "up")}


def _installes(n: dict) -> list[dict]:
    """Tout ce qui est installé sur le NAS : les services d'allinone, puis les conteneurs qu'aucun d'eux ne représente.
    Un conteneur annexe (« appli-updater » à côté de « appli ») est dit dans la fiche du principal."""
    def cle(nom):
        return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", nom).casefold())
    out = [{"nom": s["nom"], "port": s["port"], "ok": _v(s["en_marche"]), "conteneurs": []} for s in n["services"]]
    par = {cle(s["nom"]): s for s in out}
    chefs = {}
    for c in sorted(n.get("conteneurs") or [], key=lambda c: (len(c["nom"]), c["nom"])):
        nom, marche = c["nom"], _v(c["en_marche"])
        chef = next((chefs[p] for p in chefs if nom.startswith((p + "-", p + "_"))), None) or par.get(cle(CONTENEURS.get(nom, nom)))
        if chef is None:
            chef = {"nom": re.sub(r"[-_]+", " ", nom)[:60].capitalize(), "port": None, "ok": marche, "conteneurs": []}
            out.append(chef)
        if _permises(c, "conteneur"):
            chef.setdefault("commandes", []).append({"id": "c:" + nom, "nom": nom, "commandes": _permises(c, "conteneur")})
        if marche:
            chef.setdefault("charges", []).append(_charge(c))
            chef["hote"] = chef.get("hote", False) or c.get("reseau_hote") is True
        chef["conteneurs"].append([nom, "état inconnu" if marche is None else "en marche" if marche else "arrêté"])
        chefs.setdefault(nom, chef)
    return out[:len(n["services"])] + sorted(out[len(n["services"]):], key=lambda s: s["nom"])


def _connexions(n: dict, services: list[dict]) -> list[dict]:
    """Qui est relié à quoi : service du NAS (son « histoire », ou None si le programme n'a pas de nom) et appareil, « internet »… Un nombre, pas un débit."""
    par = {nom: s["histoire"] for s in services for nom, _ in s["conteneurs"]}
    par.update({s["histoire"][2:]: s["histoire"] for s in services})
    somme: dict = {}
    for x in n.get("connexions") or []:
        nombre, avec = _v(x.get("nombre")), x.get("avec")
        if nombre:
            cle = (par.get(x.get("service")), avec if avec in (None, "internet", "livebox", "tailscale") else identifiant(avec))
            somme[cle] = somme.get(cle, 0) + nombre
    return [{"service": s, "avec": a, "nombre": k} for (s, a), k in somme.items()]


def _nas(n: dict, moi: dict | None, reglages) -> dict | None:
    if not (moi or n.get("modele") or n.get("services")):
        return None
    infos = [["Modèle", n["modele"]]] if n.get("modele") else []
    infos += [[nom, f"{v} {unite}"] for nom, unite, v in (
        ("Processeur", "%", _v(n["processeur_pct"])), ("Mémoire", "%", _v(n["memoire_pct"])),
        ("Température", "°C", _v(n["temperature_c"]))) if v is not None]
    for vol in n["volumes"]:
        t, u = _v(vol["total_octets"]), _v(vol["utilise_octets"])
        if t and u is not None:
            infos.append([vol["nom"], f"rempli à {round(100 * u / t)} %, {_fr(round((t - u) / 1e12, 1))} To libres" if t - u >= 1e12 else
                          f"rempli à {round(100 * u / t)} %, {round((t - u) / 1e9)} Go libres"])
        etat = _v(vol.get("etat"))
        if etat and etat != "normal":
            infos.append([f"État de {vol['nom']}", etat])
    conteneurs = [_v(x["en_marche"]) for x in n.get("conteneurs") or []]
    if conteneurs:
        infos.append(["Conteneurs", f"{sum(1 for x in conteneurs if x)} en marche sur {len(conteneurs)}"])
    services = []
    for s in _installes(n):
        perso = reglages.services.get(s["nom"], {})
        if not perso.get("masquer"):
            charges = _charges(s.pop("charges", []))
            if s.get("hote"):                 # sur le réseau du NAS : le débit d'un conteneur annexe ne dirait pas le sien
                charges.update(down=None, up=None)
            services.append({**s, **charges, "histoire": "s:" + s["nom"], "nom": perso.get("nom") or s["nom"], "icone": perso.get("icone") or ICONES_SERVICES.get(s["nom"].lower(), "serveur")})
    disques = [{"id": d["id"], "nom": d["nom"], "lecture": _v(d["lecture_octets_s"]), "ecriture": _v(d["ecriture_octets_s"]),
                "infos": ([["Modèle", d["modele"]]] if d.get("modele") else []) + [["État", {"normal": "bon"}.get(v, v)] for v in [_v(d["etat"])] if v]
                + [["Température", f"{t} °C"] for t in [_v(d["temperature_c"])] if t is not None]}
               for d in sorted(n["disques"], key=lambda d: d["nom"] or "")]
    return {"id": (moi or {}).get("id", "nas"), "nom": reglages.nas_nom or (moi or {}).get("nom") or n.get("modele") or "NAS",
            "ip": (moi or {}).get("ip", ""), "parent": (moi or {}).get("parent", "livebox"), "suppose": (moi or {}).get("suppose", True), "capacite": (moi or {}).get("capacite"),
            "charge": {"cpu": _v(n["processeur_pct"]), "mem": _v(n["memoire_pct"]), "utilise": _v(n.get("memoire_utilisee_octets")),
                       "total": _v(n.get("memoire_totale_octets")), "mesure": _ts((n["processeur_pct"] or {}).get("a"))},
            "processus": [{"nom": str(p["nom"])[:60], "cpu": _v(p.get("processeur_pct")), "mem": _v(p.get("memoire_octets"))} for p in n.get("processus") or [] if p.get("nom")][:20],
            **_somme(_cartes(n)), "infos": infos, "disques": disques, "services": services, "connexions": _connexions(n, services)}


def traduire(c: dict, reglages) -> dict:
    c = _stables(c)
    prises = {i["id"]: i for i in c["livebox"]["interfaces"]}
    ports, vitesses = {k: _debit(i) for k, i in prises.items()}, {k: v for k, i in prises.items() if (v := _v(i.get("lien_mbps")))}
    volets = [a for a in c["appareils"] if a["type"] == "volet" and a["lien"].get("type") == "radio" and a.get("parent")]
    bruts = [a for a in c["appareils"] if a not in volets]
    appareils = [_appareil(a, reglages.appareils, ports, vitesses) for a in bruts] + _volets(volets)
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
    wifis = [i for i in c["livebox"]["interfaces"] if i["type"].startswith("wifi")]
    actifs = {a["id"]: a["actif"] for a in appareils}
    mesures = {identifiant(a["id"]): _mesure([a["debit"]] if not a["id"].startswith("suppose:") else [prises.get(a["lien"].get("port")) or {}],
                                             actifs.get(identifiant(a["id"]), _v(a.get("connecte"))), a["id"].startswith("mac:"),
                                             a["debit"].get("source") or "", _releves(a["debit"]))
               for a in bruts if a["lien"].get("type")}
    mesures.update(internet=_mesure([net], _v(net["connecte"])), wifi=_mesure(wifis))
    if nas:
        nas["histoire"] = identifiant(c["nas"]["id"])
        mesures[nas["histoire"]] = _mesure(_cartes(c["nas"]), True, c["nas"]["id"].startswith("mac:"))
    charges = {}
    if nas:
        charges = {"nas": nas["charge"], **{s["histoire"]: s for s in nas["services"]}}
        charges = {i: (x["cpu"], x["mem"]) for i, x in charges.items() if (x["cpu"], x["mem"]) != (None, None)}
    if not all(sources[n]["a_jour"] for n in RELEVES if n in sources):       # réponse incomplète : pas de passage dans l'historique
        mesures = {}
    cibles = {identifiant(a["id"]): {"id": a["id_source"], "genre": "appareil", "commandes": p} for a in bruts + volets if (p := _permises(a, "appareil"))}
    cibles.update({"c:" + x["nom"]: {"id": x["nom"], "genre": "conteneur", "commandes": p} for x in c["nas"].get("conteneurs") or []
                   if (p := _permises(x, "conteneur"))})
    return {"pret": True, "titre": reglages.titre, "intervalle": reglages.intervalle, "heure": _ts(c["genere_a"]),
            "debits_a": _ts((sources.get("compteurs") or {}).get("derniere")),
            "erreurs": [f"Pas de mesure récente : {s['quoi']}" for n, s in sources.items() if n in ESSENTIELLES and not s["a_jour"]],
            "internet": {"enligne": _v(net["connecte"]), "latence": _v(net["ping_ms"]), "modele": c["livebox"].get("modele") or "Livebox",
                         "marche_s": _v(c["livebox"].get("en_marche_depuis_s")), "lien": _v(net.get("type_lien")) or "", **_debit(net)},
            "wifi": _somme(wifis), "mesures": mesures, "charges": charges, "cibles": cibles,
            "nas": nas, "appareils": sorted((a for a in appareils if not a.pop("masquer")), key=lambda a: (a["nom"].casefold(), a["id"]))}
