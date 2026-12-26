#!/bin/bash
# Redemarrage de dhcpd par l'agent, avec systemd. A lancer en root sur une machine jetable, avec CI=1.
set -euo pipefail
[ -n "${CI:-}" ] || { echo "A lancer sur une machine jetable, avec CI=1" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -q isc-dhcp-server >/dev/null
A=server/keabound-gui-dhcp-agent
ip link add name essai0 type dummy; ip addr add 192.0.2.1/24 dev essai0; ip link set essai0 up
echo 'INTERFACESv4="essai0"' > /etc/default/isc-dhcp-server
bon='subnet 192.0.2.0 netmask 255.255.255.0 { range 192.0.2.100 192.0.2.199; }'
echo "$bon" > /etc/dhcp/dhcpd.conf
systemctl reset-failed isc-dhcp-server; systemctl restart isc-dhcp-server; sleep 2
avant=$(pgrep -x dhcpd)
if bash $A relire 2>/tmp/e; then exit 1; fi; grep -q 'ne sait pas relire' /tmp/e
bash $A redemarrer; milieu=$(pgrep -x dhcpd); [ "$milieu" != "$avant" ]
echo 'subnet {' > /etc/dhcp/dhcpd.conf
if bash $A redemarrer 2>/tmp/e; then exit 1; fi; cat /tmp/e
grep -q "n'a pas été redémarré" /tmp/e; [ "$(pgrep -x dhcpd)" = "$milieu" ]
systemctl stop isc-dhcp-server
if bash $A redemarrer 2>/tmp/e; then exit 1; fi; cat /tmp/e; grep -q 'ne démarre pas' /tmp/e
echo "$bon" > /etc/dhcp/dhcpd.conf; bash $A redemarrer; pgrep -x dhcpd >/dev/null
systemctl stop isc-dhcp-server; ip link del essai0
echo 'Redemarrer dhcpd : OK'
