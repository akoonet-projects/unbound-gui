# unbound-gui

**Français** · [English](README.en.md)

Une interface web pour gérer plusieurs serveurs DNS Unbound à la fois : noms locaux, résolution inverse et blocage de domaines.

![Noms locaux](docs/screenshots/noms-locaux.png)

## Fonctions

- **Noms locaux** : chercher, ajouter, modifier et supprimer les entrées de `a-records.conf`. Vos commentaires sont conservés et les fautes de frappe probables sont signalées.
- **Résolution inverse** : retrouver un nom à partir d'une adresse IP.
- **Blacklist** : bloquer un domaine à la main, s'abonner à des listes mises à jour chaque nuit, ajouter des exceptions.
- **Tester un nom** : voir ce que répond chaque serveur et quelle règle bloque un nom.
- **Synchronisation** : si les serveurs diffèrent, l'interface montre l'écart et demande quelle version garder.
- **Historique** : comparer et restaurer une version précédente.

Chaque modification passe par `unbound-checkconf`. Si Unbound la refuse ou ne se recharge pas, l'ancienne version est remise.

## Installation

Il faut un serveur avec Docker (et Docker Compose), et un ou plusieurs serveurs Unbound sous Debian ou Ubuntu, joignables en SSH.

**1. Sur le serveur Docker**

```bash
git clone https://github.com/akoonet-projects/unbound-gui.git
cd unbound-gui
./install.sh
```

Le script demande l'adresse des serveurs Unbound et un mot de passe, démarre l'interface, puis affiche la commande de l'étape 2.

**2. Sur chaque serveur Unbound, en root**

Sauvegardez d'abord la configuration :

```bash
cp -a /etc/unbound /root/unbound.sauvegarde
```

Collez ensuite la commande affichée par `install.sh`, disponible aussi dans l'onglet Serveurs. Elle ressemble à ceci :

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup.sh | bash -s -- "ssh-ed25519 AAAA... unbound-gui" 192.168.1.10
```

Sans accès à GitHub depuis ce serveur, copiez-y le dossier `server/` et lancez `bash server/setup.sh` avec les deux mêmes paramètres.

**3. Ouvrez l'interface** : `http://IP_DU_SERVEUR_DOCKER:8053`

## Mise à jour

```bash
cd unbound-gui
git pull
./install.sh
```

Vos réglages (`.env`) et vos données sont conservés. Si `server/` a changé, relancez aussi la commande de l'étape 2.

## Réglages

Dans `.env`, puis `docker compose up -d` pour les appliquer :

| Réglage | Rôle |
|---|---|
| `SERVEURS` | `nom=adresse`, séparés par des virgules (`nom=adresse@port` si SSH n'est pas sur le port 22) |
| `MOT_DE_PASSE` | 12 caractères minimum, entre apostrophes |
| `PORT_WEB` | port de l'interface, 8053 par défaut |
| `IP_DOCKER` | adresse du serveur Docker, la seule autorisée à utiliser la clé SSH |
| `HEURE_LISTES` | heure de mise à jour des listes, de 0 à 23 |
| `HTTPS` | `oui` si l'accès se fait uniquement en HTTPS, derrière un proxy |

## Captures

| Blacklist | Tester un nom |
|---|---|
| ![Blacklist](docs/screenshots/blacklist.png) | ![Tester un nom](docs/screenshots/tester.png) |
| **Serveurs différents** | **Relier un serveur** |
| ![Écart](docs/screenshots/ecart.png) | ![Serveurs](docs/screenshots/serveurs.png) |

## Ce qui est installé sur les serveurs Unbound

| Élément | Rôle |
|---|---|
| `/usr/local/sbin/unbound-gui-agent` | lit et applique les trois fichiers ci-dessous, rien d'autre |
| compte `unboundgui` | sans mot de passe, limité à l'agent |
| `/etc/unbound/a-records.conf` | noms locaux et résolution inverse ; gardé tel quel s'il existe |
| `/etc/unbound/blacklist/gestion-manuel.conf` | blocages manuels et exceptions |
| `/etc/unbound/blacklist/gestion-listes.conf` | listes automatiques |
| `/var/backups/unbound-gui/` | les 20 dernières versions |

Les lignes `include` nécessaires sont ajoutées à la fin de `unbound.conf`, dont l'original est copié dans `unbound.conf.avant-gui`.

## Sécurité

- **N'exposez pas l'interface sur Internet** : qui y entre contrôle votre DNS. Pour du HTTPS, placez-la derrière un proxy.
- La clé SSH ne permet que trois actions : lire les fichiers, lire l'état et appliquer une modification contrôlée.
- Le fichier `.env` et le volume `donnees` contiennent le mot de passe et la clé SSH : ne les partagez pas.

## Dépannage

| Message | Solution |
|---|---|
| Clé SSH refusée | Relancez la commande de l'étape 2. Vérifiez `AllowUsers` dans `sshd_config` et la valeur de `IP_DOCKER`. |
| Connexion impossible | Ouvrez SSH du serveur Docker vers le serveur Unbound, pare-feu compris. |
| `unbound-control` ne répond pas | Ajoutez le bloc `remote-control` indiqué par le script, puis redémarrez Unbound. |
| « PAS DE RÉPONSE » dans Tester un nom | Autorisez l'adresse du serveur Docker dans `access-control`. |

Autres erreurs : `docker compose logs`.

## Désinstallation

Sur chaque serveur Unbound, en root :

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup.sh | bash -s -- --uninstall
```

Vos noms locaux et vos blocages restent actifs. Sur le serveur Docker : `docker compose down -v` (supprime aussi l'historique et la clé).
