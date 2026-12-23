# Réseau en direct

Carte animée du réseau de la maison : tout ce qui est connecté à la Livebox (câble, Wi-Fi, invités), le NAS avec ses
disques et ses services, et les débits qui circulent. Un petit serveur Python sans dépendance et une page web.

Voir la carte sans rien brancher : ouvrir `/?exemple` (appareils et chiffres inventés, signalés comme tels).

## Installer sur le NAS (Container Manager)

1. Copier le projet dans un dossier du NAS, par exemple `/volume1/docker/reseau`.
2. Copier `.env.exemple` en `.env` et le remplir.
3. Facultatif : copier `config/config.exemple.json` en `config/config.json` (services du NAS, noms, icônes).
4. Container Manager › Projet › Créer, choisir le dossier, Construire. La carte est sur `http://<NAS>:18120`.

`.env` et `config/config.json` ne vont jamais sur GitHub : ce dépôt est public.

## D'où viennent les données

| Quoi | Source | Réglage |
|---|---|---|
| Liste des appareils | Livebox, ou appli Maison (`serveur/maison.py`) | `LIVEBOX_PASSWORD`, sinon `MAISON_URL` et `MAISON_CODE` |
| Débit d'Internet, de chaque appareil Wi-Fi et de chaque prise Ethernet | compteurs de la Livebox | `LIVEBOX_PASSWORD` |
| Débit, processeur, mémoire et disques du NAS | `/proc` | aucun |
| Services du NAS : en marche, connexions en cours | ports du NAS | `services` dans `config.json` |

- Un débit jamais mesuré s'affiche « non mesuré », pas zéro. Deux appareils sur la même prise de la Livebox (derrière un
  switch) partagent un seul débit, affiché comme tel.
- Le débit d'un service n'est pas mesurable : la carte montre ses connexions. Un service publié par le réseau « bridge »
  de Docker peut rester à zéro connexion.
- Personne ne regarde la carte : la Livebox n'est plus interrogée au bout de 30 secondes.
- `CODE_ACCES` protège la carte par un code. Sans lui, toute personne sur le réseau de la maison peut l'ouvrir.

## Tests

    python -m unittest discover -s tests -t .

Icônes : Material Design Icons (Apache 2.0) et Simple Icons (CC0). Les noms utilisables sont dans `web/icones.js`.
