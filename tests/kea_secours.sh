#!/bin/bash
# Deux serveurs Kea relies par l'interface, puis la panne de chacun, avec de vrais clients DHCP.
# A lancer en root sur une machine jetable (SANS_IPV6=1 si elle n'a pas l'IPv6) :
#   unshare -m -n -p -f --mount-proc bash tests/kea_secours.sh
set -euo pipefail
[ -n "${CI:-}" ] || { echo "A lancer sur une machine jetable, avec CI=1" >&2; exit 1; }
cd "$(dirname "$0")/.."
T=$(mktemp -d); chmod 755 "$T"; export T
mkdir -p "$T/run" /etc/kea /var/lib/kea /var/backups/keabound-gui-dhcp; mount --bind "$T/run" /run; mkdir -p /run/netns
mount -t sysfs sys /sys 2>/dev/null || true
sysctl -qw net.ipv6.conf.default.accept_dad=0 2>/dev/null || true
ip link set lo up; for b in br0 br30; do ip link add name $b type bridge; ip link set $b up; done
carte() {     # $1 = machine, $2 = carte, $3 = switch
  ip link add name "$3$1" type veth peer name "$2" netns "$1"; ip link set "$3$1" master "$3" up; ip -n "$1" link set "$2" up
}
machine() {   # $1 = nom, $2 = carte
  ip netns add "$1"; ip netns exec "$1" sysctl -qw net.ipv6.conf.default.accept_dad=0 net.ipv6.conf.all.accept_dad=0 2>/dev/null || true
  ip -n "$1" link set lo up; carte "$1" "$2" br0
}
six() { [ -n "${SANS_IPV6:-}" ] || "$@"; }
machine pri eth0; machine sec lan0; for n in c1 c2 c3; do machine $n e0; done
ip addr add 192.168.1.2/24 dev br0
n=5
for x in pri:eth0 sec:lan0; do      # les cartes ne portent pas le meme nom sur les deux serveurs
  s=${x%:*} c=${x#*:}
  ip -n "$s" addr add 192.168.1.$n/24 dev "$c"; six ip -n "$s" -6 addr add 2001:db8:1::$n/64 dev "$c"
  carte "$s" "$c.30" br30; ip -n "$s" addr add 10.30.0.$n/24 dev "$c.30"; n=6
done
carte c3 v30 br30

for s in pri sec; do mkdir -p "$T/$s"/{etc,lib,bk}; done
cat > "$T/pri/etc/kea-dhcp4.conf" <<'C'
{ "Dhcp4": {
  // Configuration ecrite a la main
  "interfaces-config": { "interfaces": [ "eth0" ] },
  "lease-database": { "type": "memfile", "name": "/var/lib/kea/kea-leases4.csv", "lfc-interval": 0 },
  "valid-lifetime": 86400,
  "option-data": [ { "name": "domain-name", "data": "maison.lan" } ],
  "subnet4": [ { "subnet": "192.168.1.0/24", "pools": [ { "pool": "192.168.1.100 - 192.168.1.199" } ],
    "reservations": [ { "hw-address": "02:00:00:00:00:99", "ip-address": "192.168.1.50", "hostname": "nas" } ] } ]
} }
C
cat > "$T/pri/etc/kea-dhcp6.conf" <<'C'
{ "Dhcp6": {
  "interfaces-config": { "interfaces": [ "eth0" ] },
  "lease-database": { "type": "memfile", "name": "/var/lib/kea/kea-leases6.csv", "lfc-interval": 0 },
  "subnet6": [ { "subnet": "2001:db8:1::/64", "interface": "eth0", "pools": [ { "pool": "2001:db8:1::1000 - 2001:db8:1::1fff" } ] } ]
} }
C
for v in 4 6; do echo "{ \"Dhcp$v\": { // Kea tout juste installe
  \"interfaces-config\": { \"interfaces\": [ ] }, \"lease-database\": { \"type\": \"memfile\", \"name\": \"/var/lib/kea/kea-leases$v.csv\", \"lfc-interval\": 0 }, \"valid-lifetime\": 4000 } }" > "$T/sec/etc/kea-dhcp$v.conf"; done
chown -R _kea:_kea "$T"/{pri,sec}/{etc,lib}; chmod 640 "$T"/{pri,sec}/etc/*.conf
cp -a "$T/pri/etc/kea-dhcp4.conf" "$T/origine4.conf"

# Chaque serveur a ses processus et ses fichiers : tuer le premier processus, c'est couper le courant
cat > "$T/allumer.sh" <<'C'
#!/bin/bash
s=$1; for d in etc:/etc/kea lib:/var/lib/kea bk:/var/backups/keabound-gui-dhcp; do mount --bind "$T/$s/${d%%:*}" "${d#*:}"; done
mount -t tmpfs tmpfs /run; mkdir -p /run/sshd /run/kea; chown _kea:_kea /run/kea; chmod 750 /run/kea; export KEA_LOCKFILE_DIR=/run/kea
for v in 4 $([ -n "${SANS_IPV6:-}" ] || echo 6); do
  setpriv --reuid=_kea --regid=_kea --init-groups --inh-caps=-all,+net_bind_service,+net_raw --ambient-caps=-all,+net_bind_service,+net_raw "kea-dhcp$v" -c "/etc/kea/kea-dhcp$v.conf" >> "$T/$s-kea$v.log" 2>&1 &
done
sleep 2; [ -z "${CLE:-}" ] || bash server/setup-dhcp.sh "$CLE" 192.168.1.2 || touch "$T/echec"
/usr/sbin/sshd; touch "$T/$s.pret"; sleep infinity
C
export SERVEURS="dns1=192.168.1.5" IP_DOCKER=192.168.1.2 MOT_DE_PASSE=mot-de-passe-de-test PYTHONDONTWRITEBYTECODE=1 DATA=$T/data; mkdir "$DATA"
python3 -c 'import sys; sys.path.insert(0, "app"); import app; app.preparer()'
fin() {
  r=$?; [ $r = 0 ] || tail -n 30 "$T"/*-kea?.log
  bash server/setup-dhcp.sh --uninstall >/dev/null || true; exit $r
}
trap fin EXIT
python3 tests/kea_secours.py
if grep -E 'RECONFIGURATION_FAIL| ERROR | FATAL ' "$T"/*-kea?.log | grep -v 'HA_\|bad-packets'; then exit 1; fi
echo 'Serveur de secours : tout est OK'
