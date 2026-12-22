#!/bin/bash
# Test de bout en bout avec un vrai Unbound et un vrai serveur SSH.
# ATTENTION : modifie /etc/unbound. A lancer en root dans un conteneur jetable :
#   docker run --rm -v "$PWD:/src:ro" -w /src debian:trixie bash tests/integration.sh
set -euo pipefail
[ -f /.dockerenv ] || [ -n "${CI:-}" ] || { echo "A lancer dans un conteneur jetable" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -y -q unbound openssh-server sudo procps python3-flask python3-waitress python3-dnspython >/dev/null
unbound -V | head -1
IP=$(hostname -I | awk '{print $1}')
cat > /etc/unbound/unbound.conf <<X
server:
  interface: $IP
  interface: 127.0.0.1
  access-control: $IP/32 allow
X
if [ -e /proc/net/if_inet6 ] && grep -q '^0\{31\}1' /proc/net/if_inet6; then printf '  interface: ::1\n' >> /etc/unbound/unbound.conf; export IPV6=1; fi
cat >> /etc/unbound/unbound.conf <<X
remote-control:
  control-enable: yes
  control-interface: 127.0.0.1
  control-use-cert: no
X
unbound -c /etc/unbound/unbound.conf
mkdir -p /run/sshd; /usr/sbin/sshd
sleep 1
export DATA=/tmp/donnees SERVEURS="dns1=$IP" MOT_DE_PASSE=mot-de-passe-de-test PYTHONDONTWRITEBYTECODE=1
mkdir -p "$DATA/ssh"
ssh-keygen -q -t ed25519 -N '' -C unbound-gui -f "$DATA/ssh/id_ed25519"
bash server/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
bash server/setup.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP" >/dev/null    # relance sans danger
[ "$(grep -c '^ *include' /etc/unbound/unbound.conf)" = 2 ]
python3 tests/integration.py
bash server/setup.sh --uninstall
unbound-checkconf
