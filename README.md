<img src="app/static/icone.svg" alt="" width="96" height="96">

# Keabound-GUI

**Français** · [English](README.en.md)

Une interface web pour gérer vos serveurs DNS **Unbound** et DHCP **Kea** : noms locaux, blocage de domaines, réservations, plan réseau et statistiques. Elle fonctionne avec vos serveurs existants.

*Anciennement Unbound-GUI. Le conteneur et le volume de données gardent le nom `unbound-gui` : une installation existante n'a rien à changer.*

![Accueil](docs/screenshots/accueil.png)

## Sommaire

- [Fonctions](#fonctions)
- [Les six pages](#les-six-pages)
- [Avertissement](#avertissement)
- [Installation](#installation)
- [Ajouter un serveur](#ajouter-un-serveur)
- [Relier un serveur DHCP](#relier-un-serveur-dhcp)
- [Plan réseau](#plan-réseau)
- [Nom et certificat HTTPS](#nom-et-certificat-https)
- [Blocage](#blocage)
- [Mise à jour](#mise-à-jour)
- [Sauvegarde et restauration](#sauvegarde-et-restauration)
- [Réglages](#réglages)
- [Sites demandés et vie privée](#sites-demandés-et-vie-privée)
- [Serveurs racine](#serveurs-racine)
- [Prometheus, Grafana et Zabbix](#prometheus-grafana-et-zabbix)
- [Utilisateurs et mots de passe](#utilisateurs-et-mots-de-passe)
- [Captures](#captures)
- [Ce qui est installé sur les serveurs Unbound](#ce-qui-est-installé-sur-les-serveurs-unbound)
- [Sécurité](#sécurité)
- [Alertes et bannissement](#alertes-et-bannissement)
- [Dépannage](#dépannage)
- [Désinstallation](#désinstallation)
- [Licence](#licence)

## Fonctions

- **Noms locaux** : chercher, ajouter, modifier et supprimer les entrées de `a-records.conf`, regroupées par domaine. Vos commentaires sont conservés et les fautes de frappe probables sont signalées.
- **Résolution inverse** : retrouver un nom à partir de ses adresses IPv4 et IPv6.
- **DHCP** (facultatif) : relier votre serveur DHCP, Kea ou ISC dhcpd, pour voir les appareils du réseau, les nommer dans les statistiques et repérer les conflits d'adresses. Avec Kea, vous gérez aussi les réservations, les plages IPv4 et IPv6, les VLAN et un serveur de secours.
- **Pause du blocage** : le suspendre de 5 minutes à 1 heure pour vérifier un site. Il reprend tout seul.
- **Blocage** : bloquer un domaine à la main, choisir parmi des listes connues (HaGeZi, OISD, StevenBlack, red.flag.domains) ou donner l'adresse d'une autre, ajouter des exceptions. Les listes sont mises à jour chaque nuit.
- **Redirections** : envoyer un domaine interne, ou la résolution inverse d'un réseau, vers vos propres serveurs DNS.
- **Accès au DNS** : choisir quels réseaux peuvent interroger vos serveurs, et repérer un VLAN oublié. L'interface refuse de couper l'accès à tout le monde ou d'ouvrir le DNS à tout Internet.
- **Statistiques** : requêtes, cache, échecs, DNSSEC et types de demandes sur 24 heures, 7 ou 30 jours, activité par heure et par jour de la semaine, avec un accès pour Prometheus ou Zabbix.
- **Sites demandés** (désactivé par défaut) : les sites les plus demandés et les plus bloqués, avec ou sans le détail par appareil, et une carte du monde des serveurs.
- **Tester un nom** : voir ce que répond chaque serveur et quelle règle bloque un nom.
- **Recherche** : un seul champ, en haut, trouve un nom, une adresse, un appareil ou un domaine bloqué.
- **Tri** : dans les listes, cliquez sur le titre d'une colonne pour trier, puis une seconde fois pour inverser l'ordre.
- **Synchronisation** : si les serveurs diffèrent, l'interface montre l'écart et demande quelle version garder.
- **Redémarrage** : redémarrer Unbound sur un serveur, ou sur tous l'un après l'autre, après vérification de la configuration. Recharger ou redémarrer le serveur DHCP.
- **Historique** : savoir qui a modifié quoi, comparer et restaurer une version précédente.
- **HTTPS** : donner un nom à l'interface, avec un certificat de Let's Encrypt renouvelé tout seul, ou le vôtre.
- **Appareils et adresses** : toutes les adresses de vos réseaux, les fiches des appareils, les nouveaux venus, la détection par ping et le réveil à distance.
- **Noms automatiques** : chaque réservation DHCP crée son nom local, dans une liste à part.
- **Langues** : français et anglais. L'interface suit la langue du navigateur, ou celle choisie par un administrateur.
- **Sauvegarde** : télécharger un fichier chiffré de l'interface, pour repartir sur une autre machine.
- **Nouvelles versions** : l'interface annonce chaque nouvelle version, avec la commande à lancer.
- **Mises à jour des serveurs** : l'interface signale les mises à jour d'Unbound et du DHCP proposées par les dépôts de chaque serveur, avec la commande à lancer.
- **Utilisateurs** : plusieurs comptes, en lecture seule ou en lecture et écriture, avec le choix des pages de chacun.

Chaque modification passe par `unbound-checkconf`. Si Unbound la refuse ou ne se recharge pas, l'ancienne version est remise.

![Statistiques](docs/screenshots/statistiques.png)

## Les six pages

| Page | Ce qu'on y fait |
|---|---|
| **Accueil** | Voir si tout fonctionne et ce qui demande votre attention, mettre le blocage en pause, tester un nom |
| **Réseau** | Les appareils, les adresses, les réseaux et les plages DHCP, et qui a accès au DNS |
| **Noms** | Les noms locaux et automatiques, la résolution inverse, les redirections |
| **Blocage** | Les listes, vos domaines bloqués, vos exceptions et le test d'un nom |
| **Activité** | Les statistiques, les sites demandés, l'historique des modifications |
| **Réglages** | Les serveurs, les utilisateurs, puis l'interface : HTTPS, langue, version, sauvegarde |

Chaque utilisateur ne voit que les pages auxquelles il a droit.

![Recherche](docs/screenshots/recherche.png)

## Avertissement

- **Utilisation à vos risques et périls.** Cette application est fournie telle quelle, sans aucune garantie. Elle modifie la configuration de vos serveurs DNS et peut modifier les réseaux et les réservations de votre serveur DHCP : sauvegardez-les avant de l'installer et essayez-la d'abord sur un serveur de test.
- **Responsabilité.** L'auteur dégage toute responsabilité en cas de bug, de coupure de service, de perte de données ou de tout autre dommage lié à son utilisation.
- **Projet indépendant.** L'auteur n'est pas affilié à Unbound ni à NLnet Labs, qui le développe. Ce projet n'est ni approuvé ni soutenu par eux. Unbound est cité uniquement pour indiquer le logiciel que l'application gère.
- **Compatibilité.** Un changement majeur de version d'Unbound peut empêcher l'application de fonctionner. Avant de mettre à jour Unbound, consultez les notes de version de ce projet et faites l'essai sur un seul serveur.

## Installation

Il faut un serveur avec Docker (et Docker Compose), et un ou plusieurs serveurs Unbound sous Debian ou Ubuntu, joignables en SSH.

**1. Sur le serveur Docker**

```bash
git clone https://github.com/akoonet-projects/keabound-gui.git
cd keabound-gui
./install.sh
```

Le script demande l'adresse des serveurs Unbound et le mot de passe du compte `admin`, démarre l'interface, puis affiche la commande de l'étape 2.

**2. Sur chaque serveur Unbound, en root**

Sauvegardez d'abord la configuration :

```bash
cp -a /etc/unbound /root/unbound.sauvegarde
```

Collez ensuite la commande affichée par `install.sh`, disponible aussi dans Réglages > Serveurs. Elle ressemble à ceci :

```bash
d=$(mktemp -d) && curl -fsSo $d/l.tar http://192.168.1.10:8053/liaison.tar && echo "EMPREINTE  $d/l.tar" | sha256sum -c --quiet && tar -xf $d/l.tar -C $d && bash $d/setup.sh "ssh-ed25519 AAAA... unbound-gui" 192.168.1.10
```

Elle prend les scripts sur votre interface, dans la version que vous avez installée, et vérifie leur empreinte avant de les lancer.

Les redirections et réseaux déjà présents dans `unbound.conf` sont repris dans l'interface. Le script vérifie qu'Unbound applique exactement les mêmes règles avant et après ; sinon, il remet tout en place. Les cas particuliers, comme une redirection chiffrée (TLS), restent dans `unbound.conf`.

Si ce serveur ne peut pas joindre l'interface sur le port 8053, copiez-y le dossier `server/` et lancez `bash server/setup.sh` avec les deux mêmes paramètres.

**3. Ouvrez l'interface** : `http://IP_DU_SERVEUR_DOCKER:8053`

## Ajouter un serveur

1. Installez Unbound et SSH sur le nouveau serveur : `apt install unbound openssh-server curl`.
2. Dans Réglages > Serveurs, cliquez sur « Ajouter un serveur ».
3. Choisissez ses réglages, puis lancez en root la commande affichée :

| Choix | Résultat |
|---|---|
| **Copier ceux d'un serveur existant** | Pour un serveur neuf. Il reçoit tout : `unbound.conf`, fichiers inclus, noms, blocages, redirections et réseaux. Les adresses d'écoute sont remplacées par les siennes. |
| **Garder ceux de ce serveur** | Pour un serveur déjà configuré. Gardez ensuite la version d'un serveur **existant** pour lui envoyer noms, blocages, redirections et réseaux. |

Pour la copie :

- L'ancienne configuration est sauvegardée dans `/root/unbound.avant-gui-DATE`. Si Unbound refuse les nouveaux réglages, elle est remise en place.
- La commande est valable 30 minutes et contient une empreinte qui garantit le contenu reçu. Le nouveau serveur doit pouvoir joindre l'interface.
- Les clés et certificats (`*.key`, `*.pem`) ne sont pas copiés. Si vos réglages en utilisent, installez-les d'abord sur le nouveau serveur, hors de `/etc/unbound` ou au même emplacement.
- L'agent du serveur copié doit être à jour (2026.12.3 ou plus récent).

## Relier un serveur DHCP

Facultatif, en IPv4 et IPv6 :

- **Kea** : lecture, et modification des réservations, des réseaux et des plages ;
- **ISC dhcpd** (`dhcpd.conf` et `dhcpd6.conf`) : lecture et redémarrage, sans modification.

Si les deux sont installés, l'agent choisit Kea dès qu'il est en marche. Pour relier votre serveur :

1. Dans Réglages > Serveurs, cliquez sur « Relier un serveur DHCP » et indiquez son adresse.
2. Lancez en root, sur le serveur DHCP, la commande affichée.

Vous obtenez :

- la liste des réservations et des baux en cours, avec un bouton pour créer un nom local ;
- le nom des appareils dans les statistiques ;
- la version de Kea, dans Réglages > Serveurs ;
- des alertes : adresse réservée mais aussi donnée dans une plage dynamique, nom local vers une adresse dynamique, serveur DNS annoncé par le DHCP mais non géré ici, ou l'inverse.

La liste des appareils est lue à chaque affichage et n'est pas enregistrée par l'interface. Les secrets de la configuration DHCP sont masqués avant l'envoi. Les adresses IPv6 d'un appareil sont rattachées à son adresse IPv4 grâce à son adresse MAC, quand son identifiant DHCPv6 la contient. Les appareils qui choisissent seuls leur adresse IPv6 (SLAAC) n'y figurent pas.

![DHCP](docs/screenshots/dhcp.png)

### Surveiller l'occupation des plages

La page Réseau > Réseaux et plages montre, pour chaque plage, les adresses prises sur le total : baux en cours et réservations qui s'y trouvent. À partir de 85 %, un avertissement s'affiche, aussi sur la page Accueil. Les très grandes plages IPv6 ne montrent que le nombre d'adresses prises.

### Gérer les réservations de Kea

Dans Réseau > Appareils, cliquez sur un appareil : sa fiche contient ses adresses actuelles et la façon dont il les reçoit.

| Choix | Effet |
|---|---|
| Par le DHCP, elles peuvent changer | Rien n'est réservé. S'il y avait une réservation, elle est supprimée de Kea. |
| Par le DHCP, toujours les mêmes | Crée ou modifie la réservation dans Kea. |
| Réglées sur l'appareil lui-même | Simple note : les adresses sont gardées dans la fiche, rien ne change dans le DHCP. |

« Réserver », dans la liste, ouvre la même fiche avec le deuxième choix déjà coché. « Ajouter une réservation » sert à un appareil pas encore connecté, et propose la première adresse IPv4 et la première adresse IPv6 libres du réseau choisi. L'adresse peut se trouver dans une plage dynamique : Kea ne la donnera à aucun autre appareil.

![Réservation](docs/screenshots/reservation.png)

- L'agent ne modifie que ce que vous demandez, dans le fichier de configuration de Kea. Le reste du fichier et vos commentaires sont gardés.
- Kea vérifie la nouvelle configuration avant qu'elle ne remplace l'ancienne, puis la relit sans s'arrêter. S'il s'arrêtait, l'ancienne serait remise.
- Les 20 dernières versions sont gardées sur le serveur DHCP, dans `/var/backups/keabound-gui-dhcp`.
- En IPv6, un appareil est reconnu par son DUID, ou par son adresse MAC s'il la transmet.
- Les réservations gardées dans une base de données ou dans un fichier inclus (`<?include`) ne sont pas modifiables ici.

### Gérer les réseaux, les plages et les VLAN de Kea

La page Réseau > Réseaux et plages réunit les réseaux servis par Kea. Un administrateur peut en ajouter, les modifier ou les supprimer, en IPv4, en IPv6 ou les deux : plages, passerelle, serveurs DNS, domaine et durée des baux. En IPv6, le DHCP ne transmet pas la passerelle : c'est votre routeur qui l'annonce aux appareils. L'interface la note seulement, pour ne pas proposer cette adresse à un appareil.

![Réseau d'un VLAN](docs/screenshots/vlan.png)

Pour chaque réseau, indiquez comment les demandes des appareils arrivent au serveur :

- **Par un relais DHCP** : le pare-feu ou le switch du VLAN transmet les demandes. Indiquez-y l'adresse du serveur DHCP, que le formulaire rappelle. En IPv6, le serveur doit avoir une adresse fixe.
- **Par une carte réseau du serveur** : le serveur a une carte dans ce VLAN, par exemple `eth0.30`, avec une adresse dans ce réseau. L'interface ne crée pas cette carte.

À savoir :

- Créer le VLAN sur vos switchs et votre pare-feu, et y régler le relais, reste à faire de votre côté.
- Vérifiez qu'aucun autre DHCP ne sert déjà ce réseau.
- En IPv6, la passerelle est annoncée par votre routeur, pas par le DHCP. Il doit aussi indiquer aux appareils d'utiliser le DHCPv6 (option « Managed » des annonces de routeur).
- L'interface refuse les réseaux et les plages qui se recouvrent, ou une plage qui contient la passerelle, un serveur DNS ou le serveur DHCP.
- L'adresse d'un réseau existant ne se change pas : ajoutez le nouveau, puis supprimez l'ancien. Supprimer un réseau supprime aussi ses réservations.

### Recharger ou redémarrer le DHCP

Les changements faits dans l'interface sont pris en compte tout seuls. Si vous modifiez les fichiers du serveur DHCP à la main, deux actions les appliquent, dans Réglages > Serveurs, menu « Plus » du serveur DHCP :

- **Recharger** (Kea seulement) : Kea relit sa configuration sans s'arrêter.
- **Redémarrer** (Kea et ISC dhcpd) : le service s'arrête et repart, en quelques secondes. S'il était arrêté, il est relancé.

La configuration est vérifiée avant : si elle contient une erreur, elle s'affiche et le serveur continue avec l'ancienne. Avec un serveur de secours, vos modifications y sont ensuite recopiées. Le redémarrage demande systemd.

### Ajouter un serveur DHCP de secours

Un second serveur Kea peut recopier en continu les baux du premier. Si le serveur principal s'arrête, le secours répond à sa place au bout de 30 secondes, avec les mêmes adresses. Quand le principal revient, il récupère les baux et reprend son rôle tout seul.

![Le secours a pris le relais](docs/screenshots/secours.png)

Il vous faut une seconde machine avec Kea 2.0 ou plus récent :

- le même Kea que sur le principal : `apt install kea-dhcp4-server`, et `kea-dhcp6-server` si vous distribuez de l'IPv6 ;
- une adresse IP fixe, et une carte dans les mêmes réseaux que le principal, quel que soit son nom ;
- la même heure que le principal (NTP) : Kea coupe la liaison au-delà d'une minute d'écart ;
- les ports TCP 8067 (IPv4) et 8068 (IPv6) ouverts entre les deux serveurs, dans les deux sens.

Ensuite :

1. Dans Réglages > Serveurs, cliquez sur « Ajouter un serveur de secours ».
2. Lancez sur cette machine, en root, la commande affichée.
3. Cliquez sur « Activer le secours ». Si la liaison ne s'établit pas, tout est remis comme avant.
4. Si un pare-feu ou un switch relaie le DHCP, indiquez-y les deux serveurs.

À savoir :

- Les réseaux et les réservations du secours sont remplacés par ceux du principal. Vos changements faits dans l'interface vont ensuite sur les deux. S'il en manque un, ou si vous modifiez le principal à la main, l'interface le signale et propose « Recopier maintenant ».
- Chaque changement interrompt les réponses du DHCP quelques secondes. Les appareils déjà connectés gardent leur adresse.
- Les modules de Kea et les bases de données ne sont pas recopiés. L'interface refuse un Kea qui garde ses baux ou ses réservations dans une base.
- La liaison est chiffrée. Chaque serveur a sa clé, qui n'en sort pas, et n'accepte que l'autre.
- Si le lien réseau entre les deux serveurs est coupé alors qu'ils marchent tous les deux, chacun répond de son côté jusqu'à son retour. L'interface le signale.
- Tant que le principal est arrêté, les réservations et les réseaux ne se modifient pas. S'il est perdu, « En faire le serveur principal » donne sa place au secours.
- Un secours retiré ne répond plus aux appareils, pour ne pas avoir deux DHCP séparés sur le même réseau.

### Retirer l'agent du serveur DHCP

S'il y a un serveur de secours, retirez-le d'abord dans l'interface.

```bash
rm -f /etc/sudoers.d/keaboundgui-dhcp /usr/local/sbin/keabound-gui-dhcp-agent /usr/local/sbin/keabound-gui-kea
userdel keaboundgui-dhcp
rm -rf /var/lib/keabound-gui-dhcp
```

## Plan réseau

La page Réseau réunit ce que l'interface sait de chaque adresse : DHCP, noms locaux et ce que vous notez vous-même.

![Plan d'adressage](docs/screenshots/plan.png)

![Ajouter un réseau hors DHCP](docs/screenshots/reseau-hors-dhcp.png)

![Première adresse libre](docs/screenshots/adresse-libre.png)

- **Adresses** : une case par adresse. Les réseaux de votre DHCP y sont déjà ; « Ajouter un réseau hors DHCP » note les autres, sans rien changer dans Kea, avec leur site et leur VLAN, en IPv4 (/16 au plus), en IPv6 ou les deux. Un cadre violet entoure le nom des réseaux distribués par le DHCP, un cadre orange celui des autres. La colonne DNS dit si chaque réseau peut interroger vos serveurs Unbound ; cliquez dessus pour changer la règle. En IPv6, seules les adresses connues sont listées.
- **Première adresse libre** ouvre la fiche d'une adresse IPv4 disponible, avec une adresse IPv6 libre du même lieu, de préférence hors des plages DHCP. Vous pouvez les noter, les réserver dans Kea et les nommer en une fois. L'IPv6 commence à `::10`, car les toutes premières servent souvent au routeur.
- **Détecter par ping** montre les adresses IPv4 qui répondent. Celles que vous ne connaissez pas apparaissent en orange : cliquez dessus pour les noter.
- **Appareils** : nom, fabricant, emplacement, notes, première et dernière apparition. Le fabricant vient du registre public de l'IEEE, inclus dans l'application. Beaucoup de téléphones utilisent une adresse MAC aléatoire, qui ne permet pas de le connaître.
- **Nouveaux appareils** : les adresses MAC que votre DHCP n'avait jamais vues. Leur nombre s'affiche dans le menu et sur la page Accueil. À la première lecture, tous les appareils présents sont considérés comme connus.

![Nouveaux appareils](docs/screenshots/plan-nouveaux.png)

L'interface lit le DHCP toutes les 5 minutes. Un appareil dont l'adresse est réglée sur l'appareil lui-même n'y figure pas : trouvez-le par ping, ou notez-le avec « Appareil avec IP fixe ».

Le ping part du serveur Docker, seulement quand vous le demandez. Un appareil éteint, ou qui bloque le ping, n'est pas détecté ; un pare-feu entre deux réseaux peut aussi l'arrêter. Au-delà de 1024 adresses, seules les 256 affichées sont testées. Un appareil sans nom, lieu ni notes est oublié 180 jours après sa dernière apparition. En entreprise, informez les utilisateurs de ce suivi.

### Réveiller un appareil

« Réveiller » envoie un signal Wake-on-LAN. L'appareil doit l'accepter, dans son BIOS et son système. Le signal part de celui de vos serveurs Unbound ou DHCP qui a une carte dans le réseau de l'appareil. Si aucun n'en a, il part à travers le routeur, qui le refuse souvent.

### Noms automatiques

Dans Noms > Noms locaux, sous vos propres noms, « Noms automatiques » crée un nom et une résolution inverse pour chaque réservation DHCP. Choisissez un domaine par réseau : avec `maison.lan`, la réservation « nas » donne `nas.maison.lan`.

![Noms automatiques](docs/screenshots/noms-automatiques.png)

- La liste suit les réservations : changement d'adresse, de nom, ou suppression.
- Un nom écrit à la main l'emporte toujours. Deux réservations de même nom n'en créent qu'un ; la liste l'indique.
- Si le DHCP ne répond pas, les noms restent en place.
- Ils sont écrits dans un bloc à part, à la fin de `a-records.conf`. Ne modifiez pas ce bloc : il est réécrit.

## Nom et certificat HTTPS

L'interface peut s'ouvrir avec un nom complet et en HTTPS, par exemple `https://dns.example.com`. Tout se règle dans Réglages > Interface, « Nom et certificat HTTPS », avec un compte administrateur.

![Accès HTTPS](docs/screenshots/acces.png)

1. **Donnez un nom à l'interface.** S'il n'existe pas encore sur vos serveurs Unbound, un bouton le crée.
2. **Installez un certificat**, de l'une des deux façons :
   - **Let's Encrypt** : gratuit et renouvelé tout seul. Il faut un nom de domaine à vous, et un accès à l'API de votre fournisseur DNS. L'interface y crée un enregistrement temporaire pour prouver que le domaine est à vous. Elle n'a donc pas besoin d'être accessible depuis Internet.
   - **Importer** : votre propre certificat, en PEM ou en PFX, y compris d'une autorité interne. L'interface vous prévient 30 jours avant sa fin.
3. **Ouvrez l'adresse en HTTPS**, puis cochez « Toujours passer en HTTPS ». L'adresse en HTTP renvoie alors vers l'adresse sécurisée.

![Demande à Let's Encrypt](docs/screenshots/lets-encrypt.png)

**Fournisseurs DNS proposés** : OVHcloud, Cloudflare, Gandi, Infomaniak, IONOS, Scaleway, Hetzner, DigitalOcean, Plesk et les serveurs DNS avec mises à jour dynamiques (RFC 2136). « Autre fournisseur » accepte la plupart de [ceux que connaît lego](https://go-acme.github.io/lego/dns/), le programme utilisé.

À savoir :

- Le port HTTPS est `PORT_HTTPS`, dans `.env`. `install.sh` choisit 443 s'il est libre, sinon 8443. Pour le changer, modifiez `.env`, puis lancez `docker compose up -d`. Ouvrez ce port dans votre pare-feu.
- Prenez un jeton limité à la gestion de votre zone DNS. Il est gardé dans le volume Docker, lisible par l'interface seule, et n'est plus jamais affiché.
- Le serveur Docker doit pouvoir joindre en HTTPS Let's Encrypt, l'API de votre fournisseur et un DNS public (1.1.1.1, 8.8.8.8 ou 9.9.9.9). Le port 53 n'est pas nécessaire : s'il est fermé ou détourné, l'interface attend deux minutes que l'enregistrement soit en place, au lieu de le vérifier. `ACME_ATTENTE`, dans `.env`, change cette durée, en secondes.
- Choisissez le fournisseur qui gère le DNS **public** du domaine, pas forcément votre hébergeur. L'interface le reconnaît quand elle peut, et vous le propose.
- Le nom de l'interface apparaît dans les registres publics de certificats, comme pour tout certificat public. Un nom qui se termine par `.lan` ou `.local` ne peut pas en avoir : importez alors le vôtre.
- Les commandes à lancer sur vos serveurs restent en HTTP. Elles vérifient l'empreinte de ce qu'elles téléchargent, et ne transportent aucun secret.
- Pour une autorité interne compatible ACME, comme step-ca, réglez `ACME_SERVEUR` (son adresse) et, si besoin, `ACME_CA` (son certificat racine, à placer dans le volume Docker).

**La page ne s'ouvre plus ?** Cette commande, sur le serveur Docker, la rend de nouveau accessible en HTTP :

```bash
docker compose exec unbound-gui python app.py https --libre
```

## Blocage

### Choisir des listes

Dans Blocage > Listes, « S'abonner à des listes » en propose une quinzaine : publicité et pistage, sécurité, contenus à interdire. Pour la publicité, une seule suffit. « Une autre liste » accepte toute adresse au format hosts, AdBlock, dnsmasq, Unbound, RPZ, ou avec un domaine par ligne.

![Listes proposées](docs/screenshots/catalogue.png)

- Comptez environ 40 Mo de mémoire par 100 000 domaines sur chaque serveur Unbound. La fenêtre donne l'estimation pour les listes cochées.
- Ces listes appartiennent à leurs auteurs. L'interface les télécharge chez eux et ne les modifie pas.

### Mettre le blocage en pause

Un site ne marche plus ? « Mettre en pause », sur la page Accueil ou Blocage, suspend tout le blocage pour 5, 15, 30 ou 60 minutes, sur tous les serveurs. Si le site marche alors, ajoutez une exception pour lui.

![Blocage en pause](docs/screenshots/pause.png)

- Le blocage reprend tout seul, même si l'interface a redémarré entre-temps. Si un serveur ne répond pas à ce moment-là, l'interface réessaie jusqu'à ce qu'il soit revenu.
- Les changements faits pendant la pause sont gardés et s'appliquent à la reprise.

## Mise à jour

```bash
cd keabound-gui     # ou unbound-gui, si vous l'avez installé sous ce nom
git pull
./install.sh
```

Un administrateur voit un bandeau quand une nouvelle version est publiée. La page Réglages > Interface donne la version installée, permet de vérifier tout de suite et d'arrêter la vérification quotidienne. L'interface demande seulement à GitHub le numéro de la dernière version : elle n'envoie rien de votre installation et n'installe rien toute seule.

![Nouvelle version annoncée](docs/screenshots/nouvelle-version.png)

Vos réglages (`.env`) et vos données sont conservés.

> [!WARNING]
> **À partir de la version 2026.12.9, l'agent a changé.** Relancez ensuite la commande de Réglages > Serveurs sur **chaque serveur Unbound**. L'agent a de nouveau changé dans la 2026.12.11, pour corriger une faille : si vous venez d'une version plus ancienne que celle-ci, relancez la commande, même si vous l'aviez déjà fait pour la 2026.12.9.

L'agent change de nouveau avec le réveil à distance, puis avec la version de Kea et les mises à jour des serveurs. Sans la nouvelle version de l'agent, tout le reste continue de marcher.

**Après la 2026.12.21**, les agents et leurs comptes SSH prennent le nom `keabound-gui`. Relancez la commande sur chaque serveur : l'interface passe au nouveau compte sans coupure, puis retire l'ancien. Si SSH limite les comptes autorisés (`AllowUsers` ou `AllowGroups`), ajoutez-y `keaboundgui`, ou `keaboundgui-dhcp` sur le serveur DHCP. L'ancien compte sert tant que le nouveau n'est pas accepté. Les anciennes sauvegardes des serveurs restent dans `/var/backups/unbound-gui` et `/var/backups/unbound-gui-dhcp`.

Depuis la 2026.12.13, vous n'avez plus à vous en souvenir : `install.sh` et l'interface indiquent les serveurs dont l'agent n'est pas à jour, avec la commande à lancer. Le serveur DHCP est vérifié aussi.

### Unbound et Kea

L'interface compare la version installée sur chaque serveur à celle de ses dépôts `apt`, ou `apk` sous Alpine. Une mise à jour s'affiche sur la page Accueil et dans Réglages > Serveurs ; celles de sécurité sont en rouge.

![Mise à jour disponible](docs/screenshots/mise-a-jour.png)

- L'interface prévient seulement : l'agent ne télécharge et n'installe rien.
- Le résultat dépend des listes `apt` du serveur, en général mises à jour chaque jour. Au-delà de 7 jours, l'interface indique qu'elle ne peut pas conclure.
- Debian et Ubuntu corrigent les failles sans changer le numéro principal : une version qui paraît ancienne peut être à jour.
- Sous Alpine, `apk` ne signale pas les mises à jour de sécurité à part, et ses listes ne se mettent pas à jour toutes seules : prévoyez un `apk update` quotidien.
- Un logiciel installé sans `apt` ni `apk` n'est pas suivi.

## Sauvegarde et restauration

Dans Réglages > Interface, « Télécharger une sauvegarde » donne un fichier chiffré avec un mot de passe que vous choisissez. Gardez le fichier et ce mot de passe ailleurs que sur le serveur Docker.

![Sauvegarde](docs/screenshots/sauvegarde.png)

| Dans la sauvegarde | Pas dans la sauvegarde |
|---|---|
| comptes, serveurs, réglages, abonnements aux listes | statistiques et sites demandés |
| historique (les versions les plus anciennes sont laissées si le fichier devient trop gros) | contenu des listes, téléchargé à nouveau |
| clés SSH, certificat HTTPS et identifiants Let's Encrypt | fichier `.env` |

**Pour repartir sur une autre machine** :

1. Installez l'interface avec `./install.sh`. Les réponses données seront remplacées.
2. Dans Réglages > Interface, cliquez sur « Restaurer ». L'interface redémarre, avec les comptes et les mots de passe de la sauvegarde.
3. Si l'adresse IP de la machine a changé, relancez sur chaque serveur Unbound et DHCP la commande de Réglages > Serveurs : ils n'acceptent que l'ancienne adresse.

La restauration ne modifie pas vos serveurs DNS et DHCP. Si l'un d'eux a perdu son contenu, reprenez une version dans Activité > Historique.

**Pour une sauvegarde régulière**, écrivez le mot de passe dans un fichier lisible par root seul, puis ajoutez cette commande à une tâche planifiée du serveur Docker, dans le dossier de l'installation :

```bash
docker compose exec -T unbound-gui python app.py sauvegarde < /root/mot-de-passe-sauvegarde > /chemin/keabound-gui-$(date +%F).sauvegarde
```

## Réglages

Dans `.env`, puis `docker compose up -d` pour les appliquer :

| Réglage | Rôle |
|---|---|
| `SERVEURS` | serveurs au premier démarrage ; ensuite, ils se gèrent dans Réglages > Serveurs. `nom=adresse`, séparés par des virgules (`nom=adresse@port` si SSH n'est pas sur le port 22) |
| `PORT_WEB` | port de l'interface, 8053 par défaut |
| `PORT_HTTPS` | port HTTPS, utilisé une fois un certificat installé, 8443 par défaut |
| `IP_DOCKER` | adresse du serveur Docker, la seule autorisée à utiliser la clé SSH |
| `HEURE_LISTES` | heure de mise à jour des listes, de 0 à 23 |
| `MESURE_MINUTES` | intervalle entre deux relevés de statistiques, 5 par défaut, 0 pour les désactiver |
| `JETON_METRIQUES` | active `/metrics` et le protège ; vide par défaut |
| `MEMOIRE` | mémoire au plus pour le conteneur, `2g` par défaut ; 1,5 million de domaines bloqués en demandent environ 1 Go |
| `HTTPS` | `oui` si l'accès se fait uniquement en HTTPS, derrière votre propre proxy |
| `COMMANDE_MAJ` | commande affichée avec l'annonce d'une nouvelle version, si l'interface est installée par un autre projet ; vide par défaut |

## Sites demandés et vie privée

Cette fonction se règle dans Activité > Sites demandés, bouton « Régler » :

| Mode | Ce qui est enregistré |
|---|---|
| Désactivé (par défaut) | Rien. Choisir ce mode efface ce qui l'a été. |
| Sites seulement | Les sites demandés, sans l'adresse des appareils : elle ne quitte pas le serveur Unbound. |
| Sites et appareils | Les sites demandés par chaque adresse IP. |

En mode « Sites et appareils », cliquez sur un site pour voir quels appareils l'ont demandé et combien de fois, ou sur un appareil pour voir ses sites.

La page montre aussi :

- **Par domaine ou par site** : tous les sous-domaines d'un site regroupés, ou séparés.
- **En échec** : les noms qui n'existent pas et ceux qui finissent en erreur, avec les appareils qui les demandent. Utile pour trouver un appareil mal réglé.
- **Efficacité des listes** : ce que chaque liste a bloqué, et ce qu'elle a été seule à bloquer.

Une option ajoute le **pays des serveurs** : l'interface demande à vos DNS l'adresse IPv4 de chaque site, puis cherche son pays dans une base téléchargée chaque mois ([ip-location-db](https://github.com/sapics/ip-location-db), domaine public). Aucun site n'est transmis à un service de géolocalisation. C'est le pays où l'adresse est déclarée : les grands services mondiaux y figurent souvent aux États-Unis, même s'ils répondent depuis un autre pays. Une **carte du monde** affiche la part de chaque pays, avec une vue Europe. Le fond de carte est inclus dans l'application (Natural Earth, domaine public).

Les données sont comptées par heure et gardées 7 jours, réglables de 1 à 30. Rien de ce qui précède l'activation n'est lu.

La fonction s'appuie sur le journal d'Unbound, qui doit contenir les réponses. Dans la section `server:` de `unbound.conf` :

```
log-replies: yes
```

Ce journal existe sur chaque serveur indépendamment de l'interface : la désactiver ici ne l'arrête pas.

**Ces données montrent la navigation des utilisateurs.** Informez-les et, dans un cadre professionnel, vérifiez vos obligations (RGPD).

![Sites demandés](docs/screenshots/sites.png)

![Activité par heure](docs/screenshots/activite.png)

## Serveurs racine

La page Réglages > Serveurs montre la date de la liste des serveurs racine (`root.hints`) de chaque serveur et permet de la mettre à jour, à la demande ou chaque mois. Elle vient d'[InterNIC](https://www.internic.net/domain/named.root), est contrôlée, puis chargée par Unbound ; en cas de refus, l'ancienne est remise. Si `root-hints` n'est pas défini, Unbound utilise sa liste intégrée et il n'y a rien à faire.

## Prometheus, Grafana et Zabbix

Mettez une longue valeur au hasard dans `JETON_METRIQUES`, puis dans Prometheus :

```yaml
scrape_configs:
  - job_name: unbound
    scrape_interval: 5m
    static_configs:
      - targets: ["IP_DU_SERVEUR_DOCKER:8053"]
    authorization:
      credentials: VOTRE_JETON
```

Dans Zabbix, utilisez un agent HTTP sur `/metrics` avec l'en-tête `Authorization: Bearer VOTRE_JETON`. Les valeurs changent au rythme de `MESURE_MINUTES`.

## Utilisateurs et mots de passe

Le mot de passe choisi à l'installation est celui du compte principal, `admin`. Il est toujours administrateur et ne peut pas être supprimé. La page Réglages > Utilisateurs, visible des administrateurs, sert à créer d'autres comptes :

| Droits | Ce que le compte peut faire |
|---|---|
| Lecture seule | voir les pages choisies |
| Lecture et écriture | voir et modifier les pages choisies |
| Administrateur | tout, y compris les utilisateurs, la liste des serveurs, la liaison DHCP et l'enregistrement des sites demandés |

![Droits d'un utilisateur](docs/screenshots/utilisateur.png)

- Les droits sont contrôlés par le serveur, à chaque demande : une page non permise n'est ni affichée, ni envoyée au navigateur. Un changement s'applique aussitôt, sans attendre une nouvelle connexion.
- **Sites demandés** se règle à part de **Statistiques**, car cette partie montre la navigation des utilisateurs. Elle n'est pas cochée au départ.
- **Historique** liste les modifications de toutes les pages. Comparer deux versions demande aussi l'accès à Noms locaux, Résolution inverse, Blocage, Redirections et Accès au DNS ; restaurer demande de pouvoir les modifier.
- Modifier un nom local met aussi à jour sa résolution inverse, même sans accès à la page Résolution inverse.
- L'historique indique qui a fait chaque modification.

Chacun change son mot de passe en cliquant sur son nom, en haut de la page. Un administrateur peut en donner un nouveau à un autre utilisateur. Pour le compte `admin`, en cas d'oubli, sur le serveur Docker :

```bash
docker compose exec unbound-gui python app.py motdepasse
```

Seules des empreintes (scrypt) sont gardées, dans le volume `donnees` : aucun mot de passe n'est dans `.env`, ni dans l'environnement du conteneur. Changer un mot de passe ferme les autres sessions de ce compte.

## Captures

| Noms locaux | Mes domaines |
|---|---|
| ![Noms locaux](docs/screenshots/noms-locaux.png) | ![Mes domaines](docs/screenshots/domaines.png) |
| **Listes de blocage** | **Tester un nom** |
| ![Listes de blocage](docs/screenshots/blacklist.png) | ![Tester un nom](docs/screenshots/tester.png) |
| **Redirections** | **Accès au DNS** |
| ![Redirections](docs/screenshots/redirections.png) | ![Accès au DNS](docs/screenshots/reseaux.png) |
| **Serveurs différents** | **Serveurs** |
| ![Écart](docs/screenshots/ecart.png) | ![Serveurs](docs/screenshots/serveurs.png) |
| **Utilisateurs** | **Noms locaux, en lecture seule** |
| ![Utilisateurs](docs/screenshots/utilisateurs.png) | ![Lecture seule](docs/screenshots/lecture-seule.png) |

![Résolution inverse](docs/screenshots/inverse.png)

## Ce qui est installé sur les serveurs Unbound

| Élément | Rôle |
|---|---|
| `/usr/local/sbin/keabound-gui-agent` | lit les statistiques et le journal d'Unbound, lit et applique les cinq fichiers ci-dessous, met à jour `root.hints` et redémarre Unbound sur demande |
| compte `keaboundgui` | sans mot de passe, limité à l'agent |
| `/etc/unbound/a-records.conf` | noms locaux et résolution inverse ; gardé tel quel s'il existe |
| `/etc/unbound/blacklist/gestion-manuel.conf` | blocages manuels et exceptions |
| `/etc/unbound/blacklist/gestion-listes.conf` | listes automatiques |
| `/etc/unbound/gestion/zones.conf` | redirections de zones |
| `/etc/unbound/gestion/reseaux.conf` | réseaux autorisés |
| `/var/backups/keabound-gui/` | les 20 dernières versions |

Les lignes `include` nécessaires sont ajoutées à la fin de `unbound.conf`, dont l'original est copié dans `unbound.conf.avant-gui`. Les lignes reprises par l'interface y sont mises en commentaire, avec le préfixe `#unbound-gui#`.

## Sécurité

- **N'exposez pas l'interface sur Internet** : qui y entre contrôle votre DNS. Sans HTTPS, le mot de passe circule en clair sur votre réseau : installez un [certificat](#nom-et-certificat-https), ou placez l'interface derrière votre proxy HTTPS et mettez `HTTPS=oui`.
- La clé SSH ne permet que de lire la configuration d'Unbound (sans les clés), son état, ses statistiques et son journal, de mettre à jour `root.hints`, de redémarrer Unbound et d'appliquer une modification contrôlée. L'agent refait lui-même le contrôle : il n'accepte que les directives prévues.
- Sur le serveur DHCP, la même clé ne permet que de lire la configuration sans ses mots de passe, les baux et, avec Kea, de modifier les réservations, les réseaux et leurs plages, et de régler le serveur de secours. Elle permet aussi de recharger ou de redémarrer le DHCP. Le secours n'accepte du principal que des réseaux et des réservations : ni module à charger, ni fichier à écrire.
- Après 8 mots de passe refusés depuis une adresse, il faut attendre 5 minutes. Un navigateur qui a déjà ouvert une session avec ce compte garde ses propres essais : personne ne peut donc vous bloquer en se trompant exprès. Une session dure 7 jours au plus, et 12 heures sans activité ; « Se déconnecter » la ferme vraiment, même si son cookie a été copié.
- Les paquets Python sont figés avec leur empreinte (`requirements.txt`), et chaque version est comparée à la base des failles connues. `./install.sh` reprend aussi la dernière image Python : relancez-le de temps en temps, même sans nouvelle version.
- Un compte non administrateur ne peut s'abonner qu'à une liste publiée sur Internet. Une liste hébergée dans votre réseau doit être ajoutée par un administrateur : sinon, ce compte pourrait se servir de l'interface pour joindre vos autres machines.
- Les connexions, les mots de passe refusés et les changements d'utilisateurs sont notés, y compris dans le journal du conteneur : `docker compose logs | grep securite`. [Wazuh ou fail2ban](#alertes-et-bannissement) peuvent s'en servir.
- La clé d'un serveur est mémorisée à la première connexion ; si elle change ensuite, l'interface refuse de s'y connecter.
- Le volume `donnees` contient la clé SSH privée, et `.env` peut contenir `JETON_METRIQUES` : ne les partagez pas. Qui administre Docker sur ce serveur contrôle aussi l'interface.

## Alertes et bannissement

L'interface écrit les connexions, les mots de passe refusés et les changements d'utilisateurs dans `securite.log`, dans le volume `donnees`. Le dossier `surveillance` contient deux exemples pour s'en servir. Rien n'est activé d'office : l'interface fait déjà attendre 5 minutes après 8 mots de passe refusés.

**Wazuh**, pour être prévenu. Sur le serveur Wazuh :

```bash
cp surveillance/wazuh/decodeur.xml /var/ossec/etc/decoders/unbound-gui.xml
cp surveillance/wazuh/regles.xml /var/ossec/etc/rules/unbound-gui.xml
chown root:wazuh /var/ossec/etc/{decoders,rules}/unbound-gui.xml
chmod 660 /var/ossec/etc/{decoders,rules}/unbound-gui.xml
systemctl restart wazuh-manager
```

Ajoutez ensuite le contenu de `surveillance/wazuh/agent.xml` à `/var/ossec/etc/ossec.conf` sur le serveur Docker, où l'agent Wazuh doit être installé, puis lancez `systemctl restart wazuh-agent`.

| Événement | Niveau |
|---|---|
| Connexion réussie | 3 |
| Mot de passe refusé | 5 |
| Utilisateur créé, modifié ou supprimé | 8 |
| 5 mots de passe refusés en 5 minutes depuis une adresse | 10 |
| Connexion réussie juste après une telle série, depuis la même adresse | 12 |

**fail2ban**, pour bannir une heure après 8 refus. Sur le serveur Docker, ajoutez d'abord l'adresse de votre poste à `ignoreip` dans `prison.conf`, puis :

```bash
apt install fail2ban iptables
cp surveillance/fail2ban/filtre.conf /etc/fail2ban/filter.d/unbound-gui.conf
cp surveillance/fail2ban/prison.conf /etc/fail2ban/jail.d/unbound-gui.conf
systemctl restart fail2ban
```

L'adresse bannie perd l'accès à tous les conteneurs de ce serveur. Pour la libérer : `fail2ban-client set unbound-gui unbanip ADRESSE`.

**N'utilisez pas cet exemple de fail2ban derrière un proxy** : l'adresse notée est celle du proxy, et le bannir couperait tout le monde.

## Dépannage

| Message | Solution |
|---|---|
| Clé SSH refusée | Relancez la commande de l'étape 2. Vérifiez `AllowUsers` dans `sshd_config` et la valeur de `IP_DOCKER`. |
| Connexion impossible | Ouvrez SSH du serveur Docker vers le serveur Unbound, pare-feu compris. |
| `unbound-control` ne répond pas | Ajoutez le bloc `remote-control` indiqué par le script, puis redémarrez Unbound. |
| « PAS DE RÉPONSE » ou « REFUSED » dans Tester un nom | Autorisez l'adresse du serveur Docker dans Réseau > Accès au DNS. |
| Statistiques par type absentes | Ajoutez `extended-statistics: yes` dans `unbound.conf`. |
| Trop de connexions SSH dans vos journaux | Augmentez `MESURE_MINUTES` : chaque relevé ouvre une connexion. |

Autres erreurs : `docker compose logs`.

## Désinstallation

Sur chaque serveur Unbound, en root :

```bash
rm -f /etc/sudoers.d/keabound-gui /usr/local/sbin/keabound-gui-agent
userdel keaboundgui
rm -rf /var/lib/keabound-gui
```

Vos noms, blocages, redirections et réseaux restent actifs. Sur le serveur Docker : `docker compose down -v` (supprime aussi l'historique et la clé).

## Licence

[MIT + Commons Clause](LICENSE), © 2026 Jérôme Roseau.

- **Autorisé** : utiliser l'application chez vous ou dans votre entreprise, la modifier et la partager gratuitement, en gardant le texte de la licence.
- **Interdit** : la vendre, ou vendre un service dont la valeur repose surtout sur elle, y compris l'hébergement ou l'assistance.

Ce résumé ne remplace pas le [texte de la licence](LICENSE).
