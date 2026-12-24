# Réseau en direct

Carte animée du réseau de la maison : tout ce qui est connecté, par où ça passe (box, switch, répéteur, Wi-Fi), le NAS avec
ses disques et ses services, et les débits qui circulent. Un petit serveur Python sans dépendance et une page web.

Voir la carte sans rien brancher : ouvrir le fichier `web/index.html?exemple` dans un navigateur, ou `/?exemple` sur le serveur (appareils et chiffres inventés, signalés comme tels).

## Installer sur le NAS, le plus simple

1. Container Manager › Projet › Créer : nom `reseau`, dossier `/volume1/docker/reseau`, « Créer un fichier docker-compose.yml ».
2. Coller [docker-compose.nas.yml](docker-compose.nas.yml) et remplir les deux codes entre les guillemets.
3. Terminer. La carte est sur `http://<NAS>:18120`. Redémarrer le conteneur la met à jour.

Facultatif : déposer son `config.json` (noms et icônes) dans `/volume1/docker/reseau`, puis redémarrer le conteneur.

## Installer en construisant l'image soi-même

1. Dans allinone, Administration › Carte du réseau : choisir un code de 24 caractères au moins.
2. Copier ce projet dans un dossier du NAS, par exemple `/volume1/docker/reseau`.
3. Copier `.env.exemple` en `.env` et y mettre le même code (`CARTE_CODE`), puis un autre code de 8 caractères au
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
- Sur le NAS : les services d'allinone, puis tous les conteneurs qu'aucun d'eux ne représente. Les conteneurs annexes
  (`appli-updater`…) sont dans la fiche du principal.
- Personne ne regarde la carte : allinone n'est interrogé que toutes les 5 minutes, pour l'historique.

## Déplacer les éléments, filtrer

À la souris, glisser un élément le pose dans une autre case. Au doigt : rester appuyé dessus puis glisser. Ailleurs, la carte défile. Les places sont gardées par le serveur
(`/api/place/…`), les mêmes sur tous les écrans. « Tout ranger », visible dès qu'un élément est déplacé, remet la disposition automatique.

Le filtre montre tout, les absents aussi, le Wi-Fi, le câble ou le NAS, sans rien déplacer.

Un lien va du gris au turquoise selon son débit. Il devient rouge à 80 % de ce qu'il peut porter, seulement quand allinone donne
cette limite : aujourd'hui, les prises de la box.

## Commandes

La carte ne commande rien elle-même : elle montre un bouton pour chaque commande qu'allinone annonce (`commandes` dans
`/api/network/map`) et la lui envoie (`POST /api/network/map/commande`). Rien d'annoncé : aucun bouton.

- Chaque commande se confirme. La confirmation sert une fois et expire après 30 secondes ; allinone revérifie tout.
- Volets : un par un dans la fiche. Position supposée, mouvement jamais dit vérifié ; Stop proposé seulement après un ordre, sans confirmation.
- allinone relit l'appareil avant de répondre, jusqu'à 100 secondes. La page redemande le résultat, rien n'est envoyé deux fois.
- La carte refuse d'elle-même la box, les switchs, les répéteurs, le NAS, les passerelles, une prise dont le nom parle d'une box,
  et les conteneurs d'allinone, HomeAdmin, Tailscale et de la carte.

## Toucher un flux

Toucher un lien ouvre sa fiche : débit, part utilisée de ce qu'il peut porter, qui l'utilise et les dernières 24 heures. Des liens
posés sur le même tracé sont proposés ensemble. Le contenu (site, vidéo, fichier) n'est pas connu, et la fiche le dit. Débit de
chaque service du NAS : `nas.conteneurs[].descendant_bps` et `.montant_bps`, s'ils existent (pas mesurable pour un service sur le
réseau du NAS, `reseau_hote`). « Relié à » vient de `nas.connexions` : un nombre de connexions, jamais un volume.

## Processeur et mémoire

« Charge du NAS » (ou l'onglet « Charge » de sa fiche) : processeur et mémoire du NAS, ce qui consomme le plus, et les dernières
24 heures, un relevé toutes les 5 minutes. Champs lus chez allinone : `nas.processeur_pct`, `nas.memoire_pct` et, s'ils existent,
`nas.memoire_utilisee_octets`, `nas.memoire_totale_octets`, `nas.conteneurs[].processeur_pct` (part du NAS entier) et
`.memoire_octets`, `nas.processus[]`. Un champ absent n'est jamais deviné.

## Historique

Toutes les 5 minutes, la carte note ce qui a circulé et qui est là (`serveur/histoire.py`, un petit fichier SQLite dans le
dossier `DONNEES`, gardé d'une mise à jour à l'autre). Points gardés 2 jours, totaux par jour gardés 400 jours.

- Appareil avec un compteur (Wi-Fi de la box, NAS, Internet) : total exact, à un redémarrage du compteur près.
- Appareil en câble ou derrière un répéteur : total estimé sur des relevés de 30 s, écrit avec « ≈ ».
- Un passage manqué laisse un trou ; il n'est jamais comblé ni compté comme une absence.
- Un appareil jamais vu est signalé sur la carte jusqu'à « Je le connais ». Les appareils présents au premier passage sont connus.

## Code d'accès de la carte

`CODE_ACCES` (8 caractères au moins) est obligatoire : absent ou trop court, la carte reste fermée et le dit.

- Téléphone ou ordinateur : un écran demande le code, valable 30 minutes. Le cookie ne contient pas le code.
- Autre programme : en-tête `Authorization: Bearer <code>`, par exemple sur `/api/etat`.
- Sans le bon code : réponse 401, ni page ni données. Répondent sans code : `/sante` (« ok »), l'écran de saisie, le nom et
  l'icône de l'appli.
- Dans un portail (HomeAdmin, allinone) : le portail garde `CARTE_CODE` et l'envoie en `Authorization: Bearer`. La carte
  s'affiche alors, mais demande `CODE_ACCES`, valable 30 minutes, avant de donner la moindre donnée. La page ne l'envoie pas :
  elle signe un défi (`web/preuve.js`).
- Dix codes faux différents depuis la même adresse : réponse 429 pendant 5 minutes.
- Changer le code déconnecte tous les appareils : modifier `.env`, puis recréer le conteneur (Container Manager › Projet › Arrêter, puis Construire).

`CARTE_CODE` (24 caractères au moins) est le code entre programmes : la carte le donne à allinone pour lire les données, et un
portail le donne à la carte pour l'afficher.

## Afficher la carte dans une autre appli

L'appli (allinone, HomeAdmin) la montre dans un cadre (`iframe`) dont l'adresse est chez elle, par exemple `/api/carte-reseau/?integre`.
Son serveur va chercher chaque fichier sur `http://127.0.0.1:18120/…` avec `Authorization: Bearer <CARTE_CODE>` : le navigateur ne
voit jamais le code, et la carte n'a pas besoin d'être ouverte ailleurs que sur le NAS.

- L'adresse du cadre finit par `/` (avant le `?`) : toutes les adresses de la page sont relatives.
- `GET` suffit, aussi pour les choix faits sur la carte (`/api/connu/…`, `/api/place/…`). `/api/etat` est demandé toutes les 2 secondes tant que la carte est visible.
- `?integre` enlève le titre, que l'appli affiche déjà.

## Sur le téléphone (Android)

La carte s'affiche en grand et se parcourt au doigt, dans tous les sens ; le petit plan en bas montre où l'on est et y mène d'un toucher.
Pincer pour tout voir ou zoomer. Elle s'adapte au téléphone debout ou couché. Le bouton Retour ferme la fiche ou la liste.

Pour l'avoir comme une appli : ouvrir la carte dans Chrome, menu ⋮ › Ajouter à l'écran d'accueil. Chrome n'installe une vraie
appli, en plein écran, que depuis une adresse en https. Avec Tailscale, une fois, en SSH sur le NAS :

    sudo /var/packages/Tailscale/target/bin/tailscale serve --bg --https=8443 http://127.0.0.1:18120

La carte est alors sur `https://<nom-du-nas>.<réseau>.ts.net:8443`, à la maison comme dehors, Tailscale allumé. Un port à part évite
de gêner une autre appli déjà installée depuis la même adresse. Pour l'arrêter : la même commande suivie de `off`.

## Tests

    python -m unittest discover -s tests -t .

Icônes : Material Design Icons (Apache 2.0) et Simple Icons (CC0). Les noms utilisables sont dans `web/icones.js`.
