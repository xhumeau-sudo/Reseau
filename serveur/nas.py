"""Le NAS sur lequel tourne le conteneur, lu dans /proc : aucun compte ni mot de passe.

Le conteneur est sur le réseau de l'hôte (network_mode: host) : /proc/net/* montre donc le trafic et les connexions du
NAS lui-même. /proc/diskstats, /proc/stat et /proc/meminfo sont ceux du NAS dans tous les cas.
"""
import re
import socket
from pathlib import Path

PROC = Path("/proc")
DISQUE = re.compile(r"(sd[a-z]+|sata\d+|sas\d+|nvme\d+n\d+)$")
SECTEUR = 512


def _lire(nom: str) -> str:
    try:
        return (PROC / nom).read_text()
    except OSError:
        return ""


def adresse_locale(vers: str) -> str:
    """Adresse IP du NAS sur le réseau de la maison (aucun paquet n'est envoyé)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((vers, 80))
            return s.getsockname()[0]
    except OSError:
        return ""


def carte_principale() -> str:
    for ligne in _lire("net/route").splitlines()[1:]:
        c = ligne.split()
        if len(c) > 2 and c[1] == "00000000":
            return c[0]
    return ""


def octets_reseau(carte: str):
    """(reçus, envoyés) ou None."""
    for ligne in _lire("net/dev").splitlines():
        nom, _, reste = ligne.partition(":")
        if reste and nom.strip() == carte:
            c = reste.split()
            return int(c[0]), int(c[8])
    return None


def octets_disques() -> dict[str, tuple[int, int]]:
    """{disque: (octets lus, octets écrits)}"""
    out = {}
    for ligne in _lire("diskstats").splitlines():
        c = ligne.split()
        if len(c) > 9 and DISQUE.match(c[2]):
            out[c[2]] = int(c[5]) * SECTEUR, int(c[9]) * SECTEUR
    return dict(sorted(out.items()))


def temps_processeur():
    """(occupé, total) en tics, ou None."""
    m = re.match(r"cpu\s+([\d ]+)", _lire("stat"))
    if not m:
        return None
    v = [int(x) for x in m[1].split()][:8]
    return sum(v) - v[3] - v[4], sum(v)


def memoire_pct():
    m = dict(re.findall(r"^(\w+):\s+(\d+)", _lire("meminfo"), re.M))
    if "MemTotal" not in m or "MemAvailable" not in m:
        return None
    return round(100 * (1 - int(m["MemAvailable"]) / int(m["MemTotal"])))


def _ip(hexa: str) -> str:
    """Adresse de /proc/net/tcp ou tcp6 (« ::ffff:a.b.c.d » rendue en IPv4)."""
    if len(hexa) == 32:
        if hexa[:24] != "0000000000000000FFFF0000":
            return "::1" if hexa == "00000000000000000000000001000000" else "ipv6:" + hexa.lower()
        hexa = hexa[24:]
    return ".".join(str(b) for b in reversed(bytes.fromhex(hexa)))


def connexions() -> tuple[set[int], dict[int, set[str]], dict[int, int]]:
    """(ports à l'écoute, {port: adresses connectées}, {port: nombre de connexions}), sans celles du NAS à lui-même."""
    ecoute, qui, nombre = set(), {}, {}
    for f in ("net/tcp", "net/tcp6"):
        for ligne in _lire(f).splitlines()[1:]:
            c = ligne.split()
            if len(c) < 4:
                continue
            ici, port = c[1].rsplit(":", 1)
            port = int(port, 16)
            if c[3] == "0A":
                ecoute.add(port)
            elif c[3] == "01":
                loin = _ip(c[2].rsplit(":", 1)[0])
                if loin.startswith("127.") or loin == "::1" or loin == _ip(ici):
                    continue
                qui.setdefault(port, set()).add(loin)
                nombre[port] = nombre.get(port, 0) + 1
    return ecoute, qui, nombre


def repond(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False
