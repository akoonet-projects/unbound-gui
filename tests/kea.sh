#!/bin/bash
# Test de bout en bout avec un vrai Kea et un vrai serveur SSH.
# ATTENTION : modifie /etc/kea. A lancer en root dans un conteneur jetable :
# (SYSTEMD=1 : sur une machine jetable avec systemd et AppArmor)
#   docker run --rm -v "$PWD:/src:ro" -w /src debian:trixie bash tests/kea.sh
set -euo pipefail
[ -f /.dockerenv ] || [ -n "${CI:-}" ] || { echo "A lancer dans un conteneur jetable" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -y -q kea-dhcp4-server kea-dhcp6-server openssh-server sudo procps python3-flask python3-waitress python3-dnspython >/dev/null
kea-dhcp4 -v
IP=$(hostname -I | awk '{print $1}')
for v in 4 6; do install -m 640 -o _kea -g _kea "tests/kea-dhcp$v.conf" "/etc/kea/kea-dhcp$v.conf"; done
# Prise de commande, pour demander a Kea ce qu'il a vraiment charge (sans systemd : AppArmor choisit son dossier)
if [ -z "${SYSTEMD:-}" ]; then
  for v in 4 6; do sed -i "s#\"Dhcp$v\": {#&\n    \"control-socket\": { \"socket-type\": \"unix\", \"socket-name\": \"/run/kea/essai$v\" },#" "/etc/kea/kea-dhcp$v.conf"; done
fi
if [ -n "${SYSTEMD:-}" ]; then
  systemctl restart kea-dhcp4-server kea-dhcp6-server; systemctl start ssh
else
  export KEA_LOCKFILE_DIR=/run/verrous-kea
  install -d -m 750 -o _kea -g _kea /run/kea "$KEA_LOCKFILE_DIR" /var/lib/kea      # 750 : exige par Kea 2.6.3
  for v in 4 6; do setpriv --reuid=_kea --regid=_kea --init-groups "kea-dhcp$v" -c "/etc/kea/kea-dhcp$v.conf" > "/tmp/kea$v.log" 2>&1 & done
  mkdir -p /run/sshd; /usr/sbin/sshd
fi
sleep 3
DATA=$(mktemp -d); export DATA SERVEURS="dns1=$IP" IP_DOCKER="$IP" MOT_DE_PASSE=mot-de-passe-de-test PYTHONDONTWRITEBYTECODE=1
python3 app/app.py commande >/dev/null 2>&1 || true
python3 -c 'import sys; sys.path.insert(0, "app"); import app; app.preparer()'
bash server/setup-dhcp.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP" | tee /tmp/relie
grep -q 'avec modification' /tmp/relie
PYTHONPATH=tests python3 tests/kea_reseaux.py      # lance aussi kea.py
python3 tests/kea_liaison.py "$IP"
python3 tests/kea_relance.py
for v in 4 6; do      # Kea a bien relu son fichier, sans erreur
  if [ -n "${SYSTEMD:-}" ]; then journalctl -u "kea-dhcp$v-server" --no-pager > "/tmp/kea$v.log"; fi
  grep -q 'DYNAMIC_RECONFIGURATION' "/tmp/kea$v.log"
  if grep -E 'RECONFIGURATION_FAIL|ERROR' "/tmp/kea$v.log"; then exit 1; fi
done
# Un serveur relie avant le changement de nom
bash server/setup-dhcp.sh --uninstall
bash tests/ancien_nom.sh /tmp/ancien
bash /tmp/ancien/setup-dhcp.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
python3 tests/passage.py avant dhcp "$IP"
bash server/setup-dhcp.sh "$(cat "$DATA/ssh/id_ed25519.pub")" "$IP"
python3 tests/passage.py apres dhcp "$IP"
bash server/setup-dhcp.sh --uninstall
[ ! -e /usr/local/sbin/keabound-gui-kea ]
echo 'Kea : tout est OK'
