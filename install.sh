#!/bin/bash
# Installe ou met a jour Keabound-GUI sur le serveur Docker : ./install.sh
set -euo pipefail
cd "$(dirname "$0")"

stop() { echo "ERREUR : $1" >&2; exit 1; }
command -v docker >/dev/null || stop "Docker n'est pas installe : https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || stop "le module « docker compose » est absent"
docker info >/dev/null 2>&1 || stop "Docker ne repond pas : lancez ce script en root ou avec un compte du groupe docker"

# Premier port libre pour le HTTPS : 443 donne une adresse sans numero de port
port_https() {
  local p
  for p in 443 8443 9443; do
    [ -n "$(ss -Hltn "sport = :$p" 2>/dev/null)" ] || { echo $p; return; }
  done
  echo 8443
}

if [ ! -f .env ]; then
  echo "Configuration de Keabound-GUI"
  echo
  serveurs="" premier="" n=1
  while :; do
    if [ $n = 1 ]; then read -rp "Adresse IP du serveur Unbound n° 1 : " ip
    else read -rp "Adresse IP du serveur Unbound n° $n (Entree pour terminer) : " ip; fi
    if [ -z "$ip" ]; then [ $n -gt 1 ] && break; continue; fi
    [[ "$ip" =~ ^[0-9a-fA-F.:]+$ ]] || { echo "  Adresse invalide"; continue; }
    read -rp "  Son nom [dns$n] : " nom; nom=${nom:-dns$n}
    [[ "$nom" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,29}$ ]] || { echo "  Nom invalide : lettres, chiffres, point et tiret, 30 caracteres au plus"; continue; }
    [[ ",$serveurs" != *",$nom="* ]] || { echo "  Ce nom est deja pris"; continue; }
    serveurs="${serveurs:+$serveurs,}$nom=$ip"; premier=${premier:-$ip}; n=$((n + 1))
  done
  read -rp "Port web [8053] : " port; port=${port:-8053}
  [[ "$port" =~ ^[0-9]+$ ]] || stop "port invalide"
  # Adresse avec laquelle ce serveur joint le premier Unbound
  source_ip=$(ip route get "$premier" 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p' | head -1 || true)
  ( umask 077; cat > .env <<X
COMPOSE_PROJECT_NAME=unbound-gui
SERVEURS=$serveurs
PORT_WEB=$port
PORT_HTTPS=$(port_https)
IP_DOCKER=$source_ip
HEURE_LISTES=4
MESURE_MINUTES=5
JETON_METRIQUES=
HTTPS=non
TZ=$(cat /etc/timezone 2>/dev/null || echo Europe/Paris)
X
  )
fi

if ! grep -q '^PORT_HTTPS=.' .env; then     # versions precedentes
  sed -i '/^PORT_HTTPS=$/d' .env
  [ -z "$(tail -c1 .env)" ] || echo >> .env
  echo "PORT_HTTPS=$(port_https)" >> .env
  echo "Port HTTPS choisi : $(sed -n 's/^PORT_HTTPS=//p' .env). Il servira quand un certificat sera installe ; il se change dans .env."
fi

# Docker nomme le volume de donnees d'apres le dossier. Ce nom est fixe ici : renommer le dossier ne fait plus perdre les donnees
if ! grep -q '^COMPOSE_PROJECT_NAME=.' .env; then
  projet=$(docker inspect -f '{{ index .Config.Labels "com.docker.compose.project" }}' unbound-gui 2>/dev/null || true)
  if [[ "$projet" =~ ^[a-z0-9][a-z0-9_-]*$ ]]; then
    [ -z "$(tail -c1 .env)" ] || echo >> .env
    echo "COMPOSE_PROJECT_NAME=$projet" >> .env
  fi
fi

# --pull : derniere image Python, avec ses correctifs de securite
docker compose build --pull
docker compose up -d

echo -n "Demarrage"
commande=""
for _ in $(seq 30); do
  if commande=$(docker compose exec -T unbound-gui python app.py commande 2>/dev/null </dev/null) && [ -n "$commande" ]; then break; fi
  commande=""; echo -n "."; sleep 1
done
echo
[ -n "$commande" ] || stop "l'interface ne demarre pas : docker compose logs"

# Mot de passe : seule son empreinte est gardee, dans le volume Docker
outil() { docker compose exec -T unbound-gui python app.py "$@"; }
if grep -q '^MOT_DE_PASSE=.' .env; then   # laisse l'interface reprendre celui des versions precedentes
  for _ in $(seq 20); do outil motdepasse --present </dev/null && break; sleep 1; done
fi
if ! outil motdepasse --present </dev/null; then
  while :; do
    read -rsp "Mot de passe du compte admin (12 caracteres minimum, Entree pour en generer un) : " mdp; echo
    if [ -z "$mdp" ]; then
      mdp=$(head -c 256 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-20)
      echo "Mot de passe genere, a noter maintenant : $mdp"
    else
      [ ${#mdp} -ge 12 ] || { echo "  Trop court"; continue; }
      read -rsp "Encore une fois : " mdp2; echo
      [ "$mdp" = "$mdp2" ] || { echo "  Les deux saisies different"; continue; }
    fi
    printf '%s\n' "$mdp" | outil motdepasse && break
  done
fi
if grep -q '^MOT_DE_PASSE=' .env; then     # versions precedentes : il etait en clair ici
  sed -i '/^MOT_DE_PASSE=/d' .env
  docker compose up -d
  echo "Ancien mot de passe retire de .env. Il reste valable pour vous connecter."
fi

lire() { sed -n "s/^$1=//p" .env; }
adresse=$(lire IP_DOCKER)
echo
# Dit quels serveurs sont a relier, ou ont un agent a mettre a jour
outil agents </dev/null || { echo "Lancez cette commande en root sur CHAQUE serveur Unbound :"; echo; echo "$commande"; }
echo
https=$(outil https </dev/null || true)
echo "Ouvrez ensuite ${https:-http://${adresse:-IP_DE_CE_SERVEUR}:$(lire PORT_WEB)}"
