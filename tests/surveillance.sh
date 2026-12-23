#!/bin/bash
# Essaie les exemples de surveillance/ : un vrai fail2ban devant un vrai conteneur, et un vrai Wazuh.
# En root, sur une machine jetable, avec Docker et fail2ban. Lance par GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")/.."
WAZUH=${WAZUH:-wazuh/wazuh-manager:4.14.1}
JOURNAL=/var/lib/docker/volumes/unbound-gui_donnees/_data/securite.log
echec() { echo "ECHEC : $1" >&2; tail -n 20 "$JOURNAL" >&2 || true; tail -n 20 /var/log/fail2ban.log >&2 || true; exit 1; }

docker build -q -t unbound-gui . >/dev/null
docker run -d --name surveille --read-only --tmpfs /tmp --cap-drop ALL -p 8053:8080 -v unbound-gui_donnees:/data -e SERVEURS=dns1=192.0.2.1 -e TZ=Europe/Paris unbound-gui >/dev/null
for _ in $(seq 20); do curl -fs http://127.0.0.1:8053/ >/dev/null && break; sleep 1; done
echo mot-de-passe-de-test | docker exec -i surveille python app.py motdepasse

# Deux visiteurs, chacun avec sa propre adresse
for n in 2 3; do
  ip netns add "c$n"; ip link add "l$n" type veth peer name e0 netns "c$n"
  ip addr add "10.99.$n.1/24" dev "l$n"; ip link set "l$n" up
  ip -n "c$n" addr add "10.99.$n.2/24" dev e0; ip -n "c$n" link set e0 up; ip -n "c$n" link set lo up; ip -n "c$n" route add default via "10.99.$n.1"
done
entrer() { ip netns exec "c$1" curl -s -m 4 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d "{\"nom\":\"$2\",\"mot_de_passe\":\"$3\"}" "http://10.99.$1.1:8053/api/connexion" || true; }

[ "$(entrer 2 admin mot-de-passe-de-test)" = 200 ] || echec "connexion impossible"
install -m 644 surveillance/fail2ban/filtre.conf /etc/fail2ban/filter.d/unbound-gui.conf
install -m 644 surveillance/fail2ban/prison.conf /etc/fail2ban/jail.d/unbound-gui.conf
systemctl restart fail2ban; sleep 4
fail2ban-client status unbound-gui

for _ in 1 2 3 4; do entrer 2 admin faux >/dev/null; entrer 2 'x depuis 10.99.3.2' faux >/dev/null; done
for _ in $(seq 20); do [[ "$(fail2ban-client status unbound-gui)" != *10.99.2.2* ]] || break; sleep 1; done
fail2ban-client status unbound-gui | tail -1
[[ "$(fail2ban-client status unbound-gui)" =~ Banned\ IP\ list:[[:space:]]*10\.99\.2\.2$ ]] || echec "l'attaquant, et lui seul, devait etre banni"
[ "$(entrer 2 admin mot-de-passe-de-test)" = 000 ] || echec "l'adresse bannie passe encore"
[ "$(entrer 3 admin mot-de-passe-de-test)" = 200 ] || echec "l'autre visiteur est bloque"
fail2ban-client set unbound-gui unbanip 10.99.2.2 >/dev/null; sleep 1
[ "$(entrer 2 admin faux)" != 000 ] || echec "toujours bloquee apres la levee"
echo "fail2ban : OK"
cp "$JOURNAL" /tmp/securite.log

docker run -d --name wazuh "$WAZUH" >/dev/null
for _ in $(seq 60); do [[ "$(docker exec wazuh /var/ossec/bin/wazuh-control status 2>/dev/null)" != *'analysisd is running'* ]] || break; sleep 3; done
docker cp surveillance/wazuh/decodeur.xml wazuh:/var/ossec/etc/decoders/unbound-gui.xml
docker cp surveillance/wazuh/regles.xml wazuh:/var/ossec/etc/rules/unbound-gui.xml
docker exec wazuh sh -c 'chown root:wazuh /var/ossec/etc/decoders/unbound-gui.xml /var/ossec/etc/rules/unbound-gui.xml; chmod 660 /var/ossec/etc/decoders/unbound-gui.xml /var/ossec/etc/rules/unbound-gui.xml; /var/ossec/bin/wazuh-analysisd -t'
docker exec wazuh /var/ossec/bin/wazuh-control restart >/dev/null; sleep 10
H=2026-12-23T20:15:00+01:00
{
  cat /tmp/securite.log
  echo "$H interface-dns: admin a créé l'utilisateur lea (lecture)"
  echo "$H interface-dns: admin a supprimé l'utilisateur lea"
  echo "$H interface-dns: admin connecté depuis 10.99.2.2"
} | tee /dev/stderr | docker exec -i wazuh /var/ossec/bin/wazuh-logtest > /tmp/logtest 2>&1
tr '\t' ' ' < /tmp/logtest | grep -E "program_name|full event|  name: |id: '|level: '|srcip: |dstuser: |description: "
regle() { [ "$(grep -c "id: '$1'" /tmp/logtest)" -ge "$2" ] || echec "regle $1 absente"; }
regle 118501 4; regle 118502 1; regle 118503 1; regle 118504 1; regle 118505 2
for x in "srcip: '10.99.2.2'" "dstuser: 'un compte inconnu'" "dstuser: 'admin'"; do grep -q "$x" /tmp/logtest || echec "champ mal lu : $x"; done
echo "Wazuh : OK"
