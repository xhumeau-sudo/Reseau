# Réseau en direct

Carte animée du réseau de la maison : tout ce qui est connecté, par où ça passe (box, switch, répéteur, Wi-Fi), le NAS avec
ses disques et ses services, et les débits qui circulent. Un petit serveur Python sans dépendance et une page web.

Voir la carte sans rien brancher : ouvrir `/?exemple` (appareils et chiffres inventés, signalés comme tels).

## Installer sur le NAS (Container Manager)

1. Dans allinone, Administration › Carte du réseau : choisir un code de 24 caractères au moins.
2. Copier ce projet dans un dossier du NAS, par exemple `/volume1/docker/reseau`.
3. Copier `.env.exemple` en `.env` et y mettre le même code (`CARTE_CODE`), puis un autre code de 24 caractères au
   moins pour ouvrir la carte (`CODE_ACCES`).
4. Facultatif : copier `config/config.exemple.json` en `config/config.json` (noms et icônes à soi).
5. Container Manager › Projet › Créer, choisir le dossier, Construire. La carte est sur `http://<NAS>:18120`.

`.env` et `config/config.json` ne vont jamais sur GitHub : ce dépôt est public.

## D'où viennent les données

D'allinone seulement, par `GET /api/network/map` (format 1). `serveur/maison.py` est le seul fichier qui connaît ce format.

- La carte se met à jour toutes les 2 secondes, mais chaque mesure a son rythme : environ 5 s pour Internet, le Wi-Fi de la
  box et le NAS, 30 s pour ce qui est en câble ou derrière un répéteur. La fiche d'un appareil donne l'heure de la mesure.
- Une valeur inconnue s'affiche « non mesuré », jamais zéro.
- Trait en tirets longs : branchement supposé (par exemple un switch que la box ne voit pas).
- Les volets en radio, sans adresse ni débit, tiennent en une case ; sa fiche les donne un par un.
- Le débit d'un service du NAS n'est pas connu : la carte dit seulement s'il est en marche.
- Personne ne regarde la carte : allinone n'est plus interrogé.

## Code d'accès de la carte

`CODE_ACCES` (24 caractères au moins) est obligatoire : absent ou trop court, la carte reste fermée et le dit.

- Navigateur : n'importe quel nom d'utilisateur, le code en mot de passe.
- Autre programme : en-tête `Authorization: Bearer <code>`, par exemple sur `/api/etat`.
- Sans le bon code : réponse 401, ni page ni données. Seul `/sante` répond sans code, et ne dit que « ok ».
- Pour le changer : modifier `.env`, puis recréer le conteneur (Container Manager › Projet › Arrêter, puis Construire).

`CARTE_CODE` est l'autre sens : le code que la carte donne à allinone pour lire les données.

## Tests

    python -m unittest discover -s tests -t .

Icônes : Material Design Icons (Apache 2.0) et Simple Icons (CC0). Les noms utilisables sont dans `web/icones.js`.
