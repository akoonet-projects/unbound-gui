#!/bin/bash
# Relie un serveur DHCP a unbound-gui : ISC dhcpd en lecture seule, ou Kea avec
# modification des reservations. En root :
#   setup-dhcp.sh "ssh-ed25519 AAAA... unbound-gui" [IP du serveur Docker]
#   setup-dhcp.sh --uninstall
# La commande exacte est affichee dans l'interface, onglet DHCP.
set -euo pipefail
umask 022

# Seulement pour la commande affichee par les versions 2026.12.4 et precedentes
BRUT=https://raw.githubusercontent.com/akoonet-projects/keabound-gui/main/server
AGENT=/usr/local/sbin/unbound-gui-dhcp-agent
KEA=/usr/local/sbin/unbound-gui-kea
COMPTE=unboundgui-dhcp
MAISON=/var/lib/unbound-gui-dhcp

stop() { echo "ERREUR : $1" >&2; exit 1; }

desinstaller() {
  rm -f "/etc/sudoers.d/$COMPTE" "$AGENT" "$KEA"
  if id "$COMPTE" >/dev/null 2>&1; then
    loginctl terminate-user "$COMPTE" >/dev/null 2>&1 || true
    for _ in 1 2 3 4 5; do
      if userdel "$COMPTE" 2>/dev/null; then break; fi
      pkill -KILL -u "$COMPTE" 2>/dev/null || true; sleep 1
    done
    ! id "$COMPTE" >/dev/null 2>&1 || stop "compte $COMPTE impossible a supprimer"
  fi
  rm -rf "$MAISON" || true
  echo "Agent et cle retires. La configuration du serveur DHCP reste en place."
}

installer() {
  local cle="${1:-}" source="${2:-}" ici tmp opt droits="en lecture seule"
  [[ "$cle" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._@-]+)?$ ]] || stop "cle publique attendue : copiez la commande affichee dans l'interface, onglet DHCP"
  [[ -z "$source" || "$source" =~ ^[0-9a-fA-F.:]+$ ]] || stop "adresse IP du serveur Docker invalide"
  [ -x /usr/sbin/dhcpd ] || [ -x /usr/sbin/kea-dhcp4 ] || [ -x /usr/sbin/kea-dhcp6 ] || stop "ni Kea ni ISC dhcpd n'est installe sur ce serveur"
  [ -x /usr/sbin/sshd ] || command -v sshd >/dev/null || stop "le serveur SSH n'est pas installe (apt install openssh-server)"
  if ! command -v sudo >/dev/null; then apt-get update -q && apt-get install -y -q sudo; fi

  tmp=$(mktemp)
  ici="$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd || true)"
  if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "$ici/unbound-gui-dhcp-agent" ]; then cp "$ici/unbound-gui-dhcp-agent" "$tmp"
  elif command -v curl >/dev/null; then curl -fsSL "$BRUT/unbound-gui-dhcp-agent" -o "$tmp" || stop "telechargement de l'agent impossible"
  else wget -qO "$tmp" "$BRUT/unbound-gui-dhcp-agent" || stop "telechargement de l'agent impossible"; fi
  if [ "$(head -1 "$tmp")" != '#!/bin/bash' ] || ! bash -n "$tmp"; then rm -f "$tmp"; stop "agent telecharge illisible"; fi
  install -m 755 -o root -g root "$tmp" "$AGENT"; rm -f "$tmp"
  rm -f "$KEA"
  if [ -x /usr/sbin/kea-dhcp4 ] || [ -x /usr/sbin/kea-dhcp6 ]; then
    [ -f "$ici/unbound-gui-kea" ] || stop "pour Kea, utilisez la commande affichee par unbound-gui 2026.12.7 ou plus recent"
    if ! command -v python3 >/dev/null; then apt-get update -q && apt-get install -y -q python3; fi
    if ! command -v openssl >/dev/null || ! command -v ip >/dev/null; then apt-get update -q && apt-get install -y -q openssl iproute2; fi
    install -m 755 -o root -g root "$ici/unbound-gui-kea" "$KEA"
    if python3 -I "$KEA" present; then droits="avec modification des reservations et des reseaux de Kea"; fi
  fi
  "$AGENT" lire >/dev/null || stop "lecture de la configuration DHCP impossible"

  id "$COMPTE" >/dev/null 2>&1 || useradd --system --home-dir "$MAISON" --shell /bin/sh "$COMPTE"
  usermod -p '*' "$COMPTE"
  install -d -m 755 -o root -g root "$MAISON" "$MAISON/.ssh"
  # shellcheck disable=SC2016  # SSH_ORIGINAL_COMMAND doit rester tel quel
  opt='restrict,command="sudo -n /usr/local/sbin/unbound-gui-dhcp-agent \"$SSH_ORIGINAL_COMMAND\""'
  [ -z "$source" ] || opt="from=\"$source\",$opt"
  printf '%s %s\n' "$opt" "$cle" > "$MAISON/.ssh/authorized_keys"
  chmod 644 "$MAISON/.ssh/authorized_keys"
  echo "$COMPTE ALL=(root) NOPASSWD: $AGENT" > "/etc/sudoers.d/$COMPTE"
  chmod 440 "/etc/sudoers.d/$COMPTE"
  visudo -cf "/etc/sudoers.d/$COMPTE" >/dev/null || { rm -f "/etc/sudoers.d/$COMPTE"; stop "regle sudo refusee"; }
  if grep -qi '^allow\(users\|groups\) ' <<<"$(/usr/sbin/sshd -T 2>/dev/null || true)"; then
    echo "ATTENTION : SSH limite les comptes autorises (AllowUsers ou AllowGroups). Ajoutez-y $COMPTE."
  fi
  [ -n "$source" ] || echo "ATTENTION : sans adresse IP du serveur Docker, la cle de l'interface est acceptee depuis n'importe quelle machine."
  echo "OK : $(hostname) est relie, $droits."
}

[ "$(id -u)" = 0 ] || stop "a lancer en root"
case "${1:-}" in
  --uninstall) desinstaller ;;
  *) installer "$@" ;;
esac
