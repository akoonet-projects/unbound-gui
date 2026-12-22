#!/bin/bash
# Verifie l'adaptation des adresses d'ecoute (setup.sh), dans un reseau isole. En root.
set -euo pipefail
if [ "${1:-}" != dedans ]; then exec unshare -mn bash "$0" dedans; fi
mkdir -p /etc/unbound; D=$(mktemp -d); mount --bind "$D" /etc/unbound
ip link set lo up; ip link add eth9 type veth peer name eth8; ip link set eth8 up
[ ! -e /proc/sys/net/ipv6/conf/eth9 ] || sysctl -qw net.ipv6.conf.eth9.disable_ipv6=0 net.ipv6.conf.eth9.accept_dad=0
ip link set eth9 up; ip addr add 192.168.5.12/24 dev eth9; ip addr add 10.8.0.12/16 dev eth9
V6=""; if ip addr add 2001:db8:5::12/64 dev eth9 nodad 2>/dev/null; then V6=1; fi
eval "$(sed -n '/^adresse_locale() {/,/^}/p; /^adapter_adresses() {/,/^}/p' "$(dirname "$0")/../server/setup.sh")"
cat > /etc/unbound/unbound.conf <<X
server:
  interface: 192.168.5.10
  interface: 192.168.5.101@853
  interface: "10.8.0.10"   # interne
  interface: 172.31.9.10
  interface: 127.0.0.1
  interface: ::1
  outgoing-interface: 192.168.5.10
  access-control: 192.168.5.10/32 allow
X
[ -z "$V6" ] || printf '  interface: 2001:db8:5::10\n  interface: 2001:db8:99::10\n' >> /etc/unbound/unbound.conf
adapter_adresses "" >/dev/null
attendu='server:
  interface: 192.168.5.12
  interface: 192.168.5.12@853
  interface: "10.8.0.12"   # interne
#unbound-gui#   interface: 172.31.9.10
  interface: 127.0.0.1
  interface: ::1
  outgoing-interface: 192.168.5.12
  access-control: 192.168.5.10/32 allow'
[ -z "$V6" ] || attendu+=$'\n  interface: 2001:db8:5::12\n#unbound-gui#   interface: 2001:db8:99::10'
diff <(echo "$attendu") /etc/unbound/unbound.conf
printf 'server:\n  interface: 172.31.9.10\n' > /etc/unbound/unbound.conf
if adapter_adresses "" >/dev/null; then echo "ERREUR : aucune adresse utilisable, non signale"; exit 1; fi
echo "Adresses : tout est OK${V6:+ (IPv6 compris)}"
