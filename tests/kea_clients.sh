#!/bin/bash
# De vrais clients DHCP demandent une adresse a Kea, dans des reseaux crees par l'interface :
#   VLAN 30, par une carte du serveur ; VLAN 40, par un relais. En IPv4 et en IPv6.
# A lancer en root sur une machine jetable, avec Kea, isc-dhcp-client et isc-dhcp-relay :
#   unshare -m -n -p -f --mount-proc bash tests/kea_clients.sh
set -euo pipefail
[ -n "${CI:-}" ] || { echo "A lancer sur une machine jetable, avec CI=1" >&2; exit 1; }
cd "$(dirname "$0")/.."
T=$(mktemp -d); chmod 755 "$T"
for d in etc:/etc/kea lib:/var/lib/kea bk:/var/backups/keabound-gui-dhcp run:/run; do
  mkdir -p "$T/${d%%:*}" "${d#*:}"; mount --bind "$T/${d%%:*}" "${d#*:}"
done
mkdir -p /run/sshd /run/kea /run/netns; chown _kea:_kea /etc/kea /var/lib/kea /run/kea; mount -t sysfs sys /sys 2>/dev/null || true

# Serveur : une carte, et une carte dans le VLAN 30. Le « switch » porte le client, le relais et son client.
sysctl -qw net.ipv6.conf.all.accept_dad=0 net.ipv6.conf.default.accept_dad=0 net.ipv6.conf.default.forwarding=0
ip link set lo up
for n in c30 rel c40; do ip netns add $n; ip netns exec $n sysctl -qw net.ipv6.conf.default.accept_dad=0 net.ipv6.conf.all.accept_dad=0; ip -n $n link set lo up; done
ip link add eth0 type veth peer name port0; ip link set port0 up
ip addr add 192.168.1.5/24 dev eth0; ip -6 addr add 2001:db8:1::5/64 dev eth0; ip link set eth0 up
ip link add link eth0 name eth0.30 type vlan id 30; ip addr add 10.30.0.5/24 dev eth0.30; ip -6 addr add 2001:db8:30::5/64 dev eth0.30; ip link set eth0.30 up
ip link add br0 type bridge vlan_filtering 0; ip link set br0 up; ip link set port0 master br0
for n in c30 rel; do ip link add "p$n" type veth peer name e0 netns $n; ip link set "p$n" master br0 up; ip -n $n link set e0 up; done
ip -n c30 link add link e0 name v30 type vlan id 30; ip -n c30 link set v30 up
ip -n rel addr add 192.168.1.1/24 dev e0; ip -n rel -6 addr add 2001:db8:1::1/64 dev e0
ip link add tmp0 type veth peer name tmp1; ip link set tmp0 netns rel name bas; ip link set tmp1 netns c40 name e0
ip -n rel link set bas up; ip -n c40 link set e0 up; ip -n rel addr add 10.40.0.1/24 dev bas; ip -n rel -6 addr add 2001:db8:40::1/64 dev bas
ip netns exec rel sysctl -qw net.ipv4.ip_forward=1 net.ipv6.conf.all.forwarding=1
ip route add 10.40.0.0/24 via 192.168.1.1; ip -6 route add 2001:db8:40::/64 via 2001:db8:1::1

# Kea demarre sans numero de reseau, comme beaucoup de configurations ecrites a la main
cat > /etc/kea/kea-dhcp4.conf <<'C'
{ "Dhcp4": {
  // Configuration ecrite a la main
  "interfaces-config": { "interfaces": [ "eth0" ] },
  "control-socket": { "socket-type": "unix", "socket-name": "/run/kea/essai4" },
  "lease-database": { "type": "memfile", "name": "/var/lib/kea/kea-leases4.csv", "lfc-interval": 0 },
  "valid-lifetime": 86400, "renew-timer": 40000, "rebind-timer": 70000,
  "subnet4": [ { "subnet": "192.168.1.0/24", "pools": [ { "pool": "192.168.1.100 - 192.168.1.199" } ] } ],
  "shared-networks": [ { "name": "autres", "subnet4": [ { "subnet": "192.168.20.0/24" } ] } ]
} }
C
cat > /etc/kea/kea-dhcp6.conf <<'C'
{ "Dhcp6": {
  "interfaces-config": { "interfaces": [ "eth0" ] },
  "control-socket": { "socket-type": "unix", "socket-name": "/run/kea/essai6" },
  "lease-database": { "type": "memfile", "name": "/var/lib/kea/kea-leases6.csv", "lfc-interval": 0 },
  "subnet6": [ { "id": 1, "subnet": "2001:db8:1::/64", "interface": "eth0", "pools": [ { "pool": "2001:db8:1::1000 - 2001:db8:1::1fff" } ] } ]
} }
C
[ -z "${SANS_ID_REFUSE:-}" ] || sed -i 's/{ "subnet": "192.168.1.0/{ "id": 2, "subnet": "192.168.1.0/;s/{ "subnet": "192.168.20/{ "id": 1, "subnet": "192.168.20/' /etc/kea/kea-dhcp4.conf
chown _kea:_kea /etc/kea/*.conf; chmod 640 /etc/kea/*.conf
export KEA_LOCKFILE_DIR=/run/kea
for v in 4 6; do       # ouvrir les ports 67 et 547 et ecouter la carte demande ces droits
  setpriv --reuid=_kea --regid=_kea --init-groups --inh-caps=-all,+net_bind_service,+net_raw --ambient-caps=-all,+net_bind_service,+net_raw "kea-dhcp$v" -c "/etc/kea/kea-dhcp$v.conf" > "$T/kea$v.log" 2>&1 &
done
/usr/sbin/sshd; sleep 3
DATA=$T/data; mkdir "$DATA"; export T DATA SERVEURS="dns1=192.168.1.5" IP_DOCKER=192.168.1.5 MOT_DE_PASSE=mot-de-passe-de-test PYTHONDONTWRITEBYTECODE=1
python3 -c 'import sys; sys.path.insert(0, "app"); import app; app.preparer()'
bash server/setup-dhcp.sh "$(cat "$DATA/ssh/id_ed25519.pub")" 192.168.1.5
fin() { r=$?; [ $r = 0 ] || tail -n 25 "$T"/kea?.log "$T"/rel?.log; bash server/setup-dhcp.sh --uninstall >/dev/null || true; exit $r; }
trap fin EXIT
ip netns exec rel dhcrelay -4 -d -i bas -i e0 192.168.1.5 > "$T/rel4.log" 2>&1 &
ip netns exec rel dhcrelay -6 -d -l bas -u 2001:db8:1::5%e0 > "$T/rel6.log" 2>&1 &
python3 tests/kea_clients.py
# Avant la creation du VLAN, Kea signale des demandes d'un reseau inconnu : c'est normal
if grep -E 'RECONFIGURATION_FAIL| ERROR | FATAL ' "$T"/kea?.log | grep -v bad-packets; then exit 1; fi
echo 'Clients DHCP : tout est OK'
