#!/bin/bash
# Installe ou met a jour unbound-gui sur le serveur Docker : ./install.sh
set -euo pipefail
cd "$(dirname "$0")"

stop() { echo "ERREUR : $1" >&2; exit 1; }
command -v docker >/dev/null || stop "Docker n'est pas installe : https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || stop "le module « docker compose » est absent"
docker info >/dev/null 2>&1 || stop "Docker ne repond pas : lancez ce script en root ou avec un compte du groupe docker"

if [ ! -f .env ]; then
  echo "Configuration de unbound-gui"
  echo
  serveurs="" premier="" n=1
  while :; do
    if [ $n = 1 ]; then read -rp "Adresse IP du serveur Unbound n° 1 : " ip
    else read -rp "Adresse IP du serveur Unbound n° $n (Entree pour terminer) : " ip; fi
    if [ -z "$ip" ]; then [ $n -gt 1 ] && break; continue; fi
    [[ "$ip" =~ ^[0-9a-fA-F.:]+$ ]] || { echo "  Adresse invalide"; continue; }
    read -rp "  Son nom [dns$n] : " nom; nom=${nom:-dns$n}
    [[ "$nom" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "  Nom invalide : lettres, chiffres, point et tiret seulement"; continue; }
    [[ ",$serveurs" != *",$nom="* ]] || { echo "  Ce nom est deja pris"; continue; }
    serveurs="${serveurs:+$serveurs,}$nom=$ip"; premier=${premier:-$ip}; n=$((n + 1))
  done
  while :; do
    read -rsp "Mot de passe de l'interface (12 caracteres minimum, Entree pour en generer un) : " mdp; echo
    genere=""
    if [ -z "$mdp" ]; then mdp=$(head -c 256 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-20); genere=oui; break; fi
    [ ${#mdp} -ge 12 ] || { echo "  Trop court"; continue; }
    [[ "$mdp" != *"'"* && "$mdp" != *\\* ]] || { echo "  Apostrophe et barre oblique inverse non acceptees"; continue; }
    read -rsp "Encore une fois : " mdp2; echo
    [ "$mdp" = "$mdp2" ] && break; echo "  Les deux saisies different"
  done
  read -rp "Port web [8053] : " port; port=${port:-8053}
  [[ "$port" =~ ^[0-9]+$ ]] || stop "port invalide"
  # Adresse avec laquelle ce serveur joint le premier Unbound
  source_ip=$(ip route get "$premier" 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p' | head -1 || true)
  ( umask 077; cat > .env <<X
SERVEURS=$serveurs
MOT_DE_PASSE='$mdp'
PORT_WEB=$port
IP_DOCKER=$source_ip
HEURE_LISTES=4
MESURE_MINUTES=5
JETON_METRIQUES=
HTTPS=non
TZ=$(cat /etc/timezone 2>/dev/null || echo Europe/Paris)
X
  )
  [ -z "$genere" ] || echo "Mot de passe genere : $mdp   (conserve dans .env)"
fi

docker compose up -d --build

echo -n "Demarrage"
commande=""
for _ in $(seq 30); do
  if commande=$(docker compose exec -T unbound-gui python app.py commande 2>/dev/null) && [ -n "$commande" ]; then break; fi
  commande=""; echo -n "."; sleep 1
done
echo
[ -n "$commande" ] || stop "l'interface ne demarre pas : docker compose logs"

lire() { sed -n "s/^$1=//p" .env; }
adresse=$(lire IP_DOCKER)
echo
echo "1. Lancez cette commande en root sur CHAQUE serveur Unbound :"
echo
echo "$commande"
echo
echo "2. Ouvrez http://${adresse:-IP_DE_CE_SERVEUR}:$(lire PORT_WEB)"
