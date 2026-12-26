#!/bin/bash
# Test de bout en bout avec un vrai Unbound et un vrai serveur SSH.
# ATTENTION : modifie /etc/unbound. A lancer en root dans un conteneur jetable :
# (SYSTEMD=1 : sur une machine jetable avec systemd et journald)
#   docker run --rm -v "$PWD:/src:ro" -w /src debian:trixie bash tests/integration.sh
set -euo pipefail
[ -f /.dockerenv ] || [ -n "${CI:-}" ] || { echo "A lancer dans un conteneur jetable" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -y -q unbound curl iproute2 openssh-server sudo procps python3-flask python3-waitress python3-dnspython >/dev/null
apt-get install -y -q isc-dhcp-server >/dev/null 2>&1 || echo 'isc-dhcp-server indisponible : test DHCP saute'
unbound -V | head -1
IP=$(hostname -I | awk '{print $1}')
cat > /etc/unbound/unbound.conf <<X
server:
  interface: $IP
  interface: 127.0.0.1
  access-control: $IP/32 allow # Conteneur
  access-control: 192.168.77.0/24 allow
  domain-insecure: "ancienne.lan"
  log-replies: yes
  extended-statistics: yes
  root-hints: "/etc/unbound/root.hints"
X
cp tests/root.hints /etc/unbound/root.hints
if [ -z "${SYSTEMD:-}" ]; then
  printf '  use-syslog: no\n  logfile: /var/log/unbound.log\n' >> /etc/unbound/unbound.conf
  install -o unbound -m 640 /dev/null /var/log/unbound.log
fi
if [ -e /proc/net/if_inet6 ] && grep -q '^0\{31\}1' /proc/net/if_inet6; then printf '  interface: ::1\n' >> /etc/unbound/unbound.conf; export IPV6=1; fi
cat >> /etc/unbound/unbound.conf <<X
remote-control:
  control-enable: yes
  control-interface: 127.0.0.1
  control-use-cert: no
forward-zone:
  name: "ancienne.lan"
  forward-addr: 192.0.2.53
forward-zone:
  name: "chiffree.example"
  forward-tls-upstream: yes
  forward-addr: 192.0.2.54@853#dns.example
X
if [ -n "${SYSTEMD:-}" ]; then
  systemctl restart unbound; systemctl start ssh
else
  unbound -c /etc/unbound/unbound.conf
  mkdir -p /run/sshd; /usr/sbin/sshd
fi
sleep 1
export DATA=/tmp/donnees SERVEURS="dns1=$IP" MOT_DE_PASSE=mot-de-passe-de-test PYTHONDONTWRITEBYTECODE=1
mkdir -p "$DATA/ssh"
ssh-keygen -q -t ed25519 -N '' -C unbound-gui -f "$DATA/ssh/id_ed25519"
bash server/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
bash server/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP" >/dev/null    # relance sans danger
[ "$(grep -c '^ *include' /etc/unbound/unbound.conf)" = 3 ]
# Faux DNS d'entreprise, interroge par une redirection
cat > /tmp/entreprise.conf <<X
server:
  interface: $IP@5355
  access-control: 0.0.0.0/0 allow
  username: ""
  pidfile: ""
  chroot: ""
  local-zone: "entreprise.lan" static
  local-data: "srv.entreprise.lan A 192.168.103.50"
  local-zone: "103.168.192.in-addr.arpa" static
  local-data-ptr: "192.168.103.50 srv.entreprise.lan"
remote-control:
  control-enable: no
X
install -m 755 "$(command -v unbound)" /tmp/faux-dns      # hors du profil AppArmor d'Unbound
/tmp/faux-dns -c /tmp/entreprise.conf
if [ -x /usr/sbin/dhcpd ]; then       # exemples valides pour le vrai dhcpd, puis lus par l'agent
  cp tests/dhcpd.conf /etc/dhcp/dhcpd.conf; cp tests/dhcpd.leases /var/lib/dhcp/dhcpd.leases
  cp tests/dhcpd6.conf /etc/dhcp/dhcpd6.conf; cp tests/dhcpd6.leases /var/lib/dhcp/dhcpd6.leases
  /usr/sbin/dhcpd -6 -t -cf /etc/dhcp/dhcpd6.conf 2>/dev/null
  /usr/sbin/dhcpd -t -cf /etc/dhcp/dhcpd.conf 2>/dev/null
  bash server/setup-dhcp.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
fi
python3 tests/integration.py
if [ -x /usr/sbin/dhcpd ]; then bash server/setup-dhcp.sh --uninstall; fi
# Un serveur relie avant le changement de nom
bash server/setup.sh --uninstall
bash tests/ancien_nom.sh /tmp/ancien
bash /tmp/ancien/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
python3 tests/passage.py avant dns "$IP"
bash server/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
python3 tests/passage.py apres dns "$IP"
# Une vraie mise a jour en attente, si les depots gardent aussi une version plus ancienne
ancienne=$(apt-cache madison unbound | awk -F'|' '{ gsub(/ /, "", $2); print $2 }' | sort -u -V | head -1)
if [ -z "${SYSTEMD:-}" ] && [ "$ancienne" != "$(dpkg-query -W -f '${Version}' unbound)" ] && apt-get install -y -q --allow-downgrades "unbound=$ancienne" >/dev/null 2>&1; then
  /usr/local/sbin/keabound-gui-agent paquets | tee /tmp/paquets
  grep -F "paquet=unbound $ancienne " /tmp/paquets | grep -E ' (securite|normale) libre$'
  apt-mark hold unbound >/dev/null; grep -q '^paquet=unbound .* retenu$' <<<"$(/usr/local/sbin/keabound-gui-agent paquets)"
else
  echo 'une seule version dans les depots : mise a jour en attente non testee'
fi
bash server/setup.sh --uninstall
if id keaboundgui 2>/dev/null || id unboundgui 2>/dev/null; then echo 'ERREUR : compte encore present'; exit 1; fi
unbound-checkconf
