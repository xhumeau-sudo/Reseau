"""Démarrage sur le NAS : prend le programme sur GitHub dans /programme, puis le lance. GitHub injoignable : dernière copie gardée."""
import io
import os
import shutil
import tarfile
import urllib.request

BASE = os.environ.get("PROGRAMME", "/programme")
NEUF, BON = BASE + "/neuf", BASE + "/bon"

try:
    octets = urllib.request.urlopen("https://codeload.github.com/xhumeau-sudo/Reseau/tar.gz/HEAD", timeout=30).read()
    shutil.rmtree(NEUF, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(octets)) as t:
        t.extractall(NEUF, filter="data")
    dossier = os.path.join(NEUF, os.listdir(NEUF)[0])
    if not os.path.exists(dossier + "/serveur/__main__.py"):
        raise OSError("programme incomplet")
    shutil.rmtree(BON, ignore_errors=True)
    os.rename(dossier, BON)
    print("Programme à jour", flush=True)
except Exception as e:
    print("Mise à jour impossible, dernière copie gardée :", e, flush=True)
os.environ.setdefault("DONNEES", BASE + "/donnees")      # historique et places : gardés d'une mise à jour à l'autre
os.chdir(BON)
os.execvp("python3", ["python3", "-m", "serveur"])
