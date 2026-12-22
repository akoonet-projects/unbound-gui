#!/bin/bash
# Relie un serveur Unbound a unbound-gui. En root :
#   setup.sh "ssh-ed25519 AAAA... unbound-gui" [IP du serveur Docker]
#   setup.sh --uninstall
# La commande exacte est affichee dans l'interface, onglet Serveurs.
# Peut etre relance sans danger (mise a jour de l'agent).
set -euo pipefail
umask 022

BRUT=https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server
CONF=/etc/unbound/unbound.conf
AGENT=/usr/local/sbin/unbound-gui-agent
MAISON=/var/lib/unbound-gui

stop() { echo "ERREUR : $1" >&2; exit 1; }

# Une session SSH a peine fermee peut laisser un processus, qui bloquerait userdel
supprimer_compte() {
  id "$1" >/dev/null 2>&1 || return 0
  loginctl terminate-user "$1" >/dev/null 2>&1 || true
  for _ in 1 2 3 4 5; do
    userdel "$1" 2>/dev/null && return 0
    pkill -KILL -u "$1" 2>/dev/null || true
    sleep 1
  done
  userdel "$1" || stop "compte $1 impossible a supprimer"
}

desinstaller() {
  rm -f /etc/sudoers.d/unbound-gui "$AGENT"
  supprimer_compte unboundgui
  rm -rf "$MAISON" || true
  echo "Agent et cle retires. La configuration d'Unbound et les blocages restent en place."
}

ajouter_a_la_conf() {   # $1 = texte ; remet le fichier en etat si Unbound le refuse
  local copie
  copie=$(mktemp); cp -p "$CONF" "$copie"
  [ -f "$CONF.avant-gui" ] || cp -p "$CONF" "$CONF.avant-gui"
  printf '\n# Ajoute par unbound-gui\n%s\n' "$1" >> "$CONF"
  if ! unbound-checkconf >/dev/null; then
    cp -p "$copie" "$CONF"; rm -f "$copie"; stop "ajout refuse par Unbound, unbound.conf remis en etat"
  fi
  rm -f "$copie"
}

# Ce qu'Unbound applique vraiment : reseaux autorises, redirections, zones sans DNSSEC
photo() {
  unbound-checkconf -o access-control | sort -u
  unbound-control list_forwards | sort
  unbound-control list_insecure | sort
}

# Deplace les redirections et reseaux de unbound.conf vers les fichiers geres.
# Rien ne doit changer pour Unbound : sinon, tout est remis comme avant.
importer() {
  local dossier=/etc/unbound/gestion copie neuf avant n
  if [ -f $dossier/zones.conf ] && [ -f $dossier/reseaux.conf ]; then return 0; fi
  install -d -m 755 $dossier
  unbound-control reload >/dev/null; sleep 1
  avant=$(photo); copie=$(mktemp); neuf=$(mktemp); cp -p "$CONF" "$copie"
  if awk -v zones=$dossier/zones.conf -v reseaux=$dossier/reseaux.conf -f "$1" "$CONF" "$CONF" > "$neuf" && [ -s "$neuf" ]; then
    [ -f "$CONF.avant-gui" ] || cp -p "$CONF" "$CONF.avant-gui"
    cat "$neuf" > "$CONF"
    printf '\n# Ajoute par unbound-gui\ninclude: "/etc/unbound/gestion/*.conf"\n' >> "$CONF"
    chmod 644 $dossier/*.conf
    if unbound-checkconf >/dev/null 2>&1 && unbound-control reload >/dev/null && sleep 1 && [ "$(photo)" = "$avant" ]; then
      n=$(grep -c '^forward-zone:' $dossier/zones.conf || true)
      echo "Repris de unbound.conf : $n redirection(s), $(grep -c 'access-control:' $dossier/reseaux.conf || true) reseau(x)."
      rm -f "$copie" "$neuf"; return 0
    fi
  fi
  cat "$copie" > "$CONF"; rm -f "$copie" "$neuf"
  printf 'server:\n' > $dossier/zones.conf; printf 'server:\n' > $dossier/reseaux.conf; chmod 644 $dossier/*.conf
  ajouter_a_la_conf 'include: "/etc/unbound/gestion/*.conf"'
  echo "Redirections et reseaux de unbound.conf laisses en place : leur reprise aurait change le comportement d'Unbound."
}

installer() {
  local cle="$1" source="$2" ici tmp import opt f
  [[ "$cle" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._@-]+)?$ ]] || stop "cle publique attendue : copiez la commande affichee dans l'interface, onglet Serveurs"
  [[ -z "$source" || "$source" =~ ^[0-9a-fA-F.:]+$ ]] || stop "adresse IP du serveur Docker invalide"

  command -v unbound-checkconf >/dev/null || stop "Unbound n'est pas installe"
  unbound-checkconf >/dev/null || stop "la configuration actuelle d'Unbound est invalide : corrigez-la d'abord"
  unbound-control status >/dev/null 2>&1 || stop "unbound-control ne repond pas. Ajoutez a $CONF puis redemarrez Unbound :
remote-control:
  control-enable: yes
  control-interface: 127.0.0.1
  control-use-cert: no"
  command -v sshd >/dev/null || [ -x /usr/sbin/sshd ] || stop "le serveur SSH n'est pas installe (apt install openssh-server)"
  if ! command -v sudo >/dev/null; then apt-get update -q && apt-get install -y -q sudo; fi

  # Agent et outil d'import : a cote de ce script (depot clone), sinon telecharges
  tmp=$(mktemp) import=$(mktemp)
  ici="$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd || true)"
  if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "$ici/unbound-gui-agent" ]; then
    cp "$ici/unbound-gui-agent" "$tmp"; cp "$ici/importer.awk" "$import"
  elif command -v curl >/dev/null; then
    { curl -fsSL "$BRUT/unbound-gui-agent" -o "$tmp" && curl -fsSL "$BRUT/importer.awk" -o "$import"; } || stop "telechargement de l'agent impossible"
  else
    { wget -qO "$tmp" "$BRUT/unbound-gui-agent" && wget -qO "$import" "$BRUT/importer.awk"; } || stop "telechargement de l'agent impossible"
  fi
  if [ "$(head -1 "$tmp")" != '#!/bin/bash' ] || ! bash -n "$tmp"; then rm -f "$tmp"; stop "agent telecharge illisible"; fi
  install -m 755 -o root -g root "$tmp" "$AGENT"; rm -f "$tmp"

  # Compte sans mot de passe, limite a l'agent
  id unboundgui >/dev/null 2>&1 || useradd --system --home-dir "$MAISON" --shell /bin/sh unboundgui
  usermod -p '*' unboundgui
  install -d -m 755 -o root -g root "$MAISON" "$MAISON/.ssh"
  # shellcheck disable=SC2016  # SSH_ORIGINAL_COMMAND doit rester tel quel
  opt='restrict,command="sudo -n /usr/local/sbin/unbound-gui-agent \"$SSH_ORIGINAL_COMMAND\""'
  [ -z "$source" ] || opt="from=\"$source\",$opt"
  printf '%s %s\n' "$opt" "$cle" > "$MAISON/.ssh/authorized_keys"
  chmod 644 "$MAISON/.ssh/authorized_keys"
  echo "unboundgui ALL=(root) NOPASSWD: $AGENT" > /etc/sudoers.d/unbound-gui
  chmod 440 /etc/sudoers.d/unbound-gui
  visudo -cf /etc/sudoers.d/unbound-gui >/dev/null || { rm -f /etc/sudoers.d/unbound-gui; stop "regle sudo refusee"; }

  # Fichiers geres
  install -d -m 755 /etc/unbound/blacklist
  [ -f /etc/unbound/a-records.conf ] || install -m 644 /dev/null /etc/unbound/a-records.conf
  for f in gestion-manuel gestion-listes; do
    [ -f "/etc/unbound/blacklist/$f.conf" ] || printf 'server:\n' > "/etc/unbound/blacklist/$f.conf"
  done
  if ! grep -rqsE '^[[:space:]]*include(-toplevel)?:.*a-records\.conf' "$CONF" /etc/unbound/unbound.conf.d/; then
    ajouter_a_la_conf $'server:\n  include: "/etc/unbound/a-records.conf"'
  fi
  if ! grep -qE '^[[:space:]]*include(-toplevel)?:.*gestion-\*\.conf' "$CONF"; then
    ajouter_a_la_conf 'include: "/etc/unbound/blacklist/gestion-*.conf"'
  fi
  importer "$import"; rm -f "$import"
  unbound-control reload >/dev/null

  # Ancienne version de l'outil (unbound-ui)
  rm -f /etc/sudoers.d/unbound-ui /usr/local/sbin/unbound-ui-agent
  supprimer_compte unboundui; rm -rf /var/lib/unbound-ui || true

  if grep -qi '^allow\(users\|groups\) ' <<<"$(/usr/sbin/sshd -T 2>/dev/null || true)"; then
    echo "ATTENTION : SSH limite les comptes autorises (AllowUsers ou AllowGroups). Ajoutez-y unboundgui."
  fi
  echo "OK : $(hostname) est relie. Cliquez sur « Relire les serveurs » dans l'interface."
}

[ "$(id -u)" = 0 ] || stop "a lancer en root"
case "${1:-}" in
  --uninstall) desinstaller ;;
  *) installer "${1:-}" "${2:-}" ;;
esac
