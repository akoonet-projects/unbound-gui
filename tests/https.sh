#!/bin/bash
# L'image Docker obtient, sert et renouvelle un certificat aupres de Pebble, le serveur d'essai de Let's Encrypt.
# Demande Docker et l'image unbound-gui deja construite : bash tests/https.sh
set -euo pipefail
cd "$(dirname "$0")"
T=$(mktemp -d); chmod 755 "$T"; C=(gui pebble dnsessai pont)
fin() { r=$?; [ $r = 0 ] || for c in "${C[@]}"; do echo "--- $c"; docker logs "essai-$c" 2>&1 | tail -n 40; done
  for p in udp tcp; do sudo iptables -D DOCKER-USER -p $p --dport 53 -j REJECT 2>/dev/null || true; done
  for c in "${C[@]}"; do docker rm -f "essai-$c"; done >/dev/null 2>&1 || true; docker network rm essai-https >/dev/null 2>&1 || true; rm -rf "$T"; exit $r; }
trap fin EXIT
docker network create essai-https >/dev/null
docker run -d --name essai-dnsessai --network essai-https ghcr.io/letsencrypt/pebble-challtestsrv:2.8 >/dev/null
docker run -d --name essai-pebble --hostname pebble --network-alias pebble --network essai-https -e PEBBLE_VA_NOSLEEP=1 ghcr.io/letsencrypt/pebble:2.8 -config /test/config/pebble-config.json -dnsserver essai-dnsessai:8053 >/dev/null
docker cp essai-pebble:/test/certs/pebble.minica.pem "$T/ac.pem"; chmod 644 "$T/ac.pem"
# Traduit les demandes de lego (fournisseur « httpreq ») pour le DNS d'essai
cat > "$T/pont.py" <<'P'
import http.server
import json
import urllib.request


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        x = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        corps = {'host': x['fqdn'], 'value': x['value']} if self.path == '/present' else {'host': x['fqdn']}
        urllib.request.urlopen('http://essai-dnsessai:8055/' + ('set-txt' if self.path == '/present' else 'clear-txt'), json.dumps(corps).encode())
        self.send_response(200)
        self.end_headers()


http.server.HTTPServer(('', 8000), H).serve_forever()
P
docker run -d --name essai-pont --network essai-https -v "$T:/t:ro" --entrypoint python unbound-gui /t/pont.py >/dev/null
# Memes restrictions que docker-compose.yml
docker run -d --name essai-gui --network essai-https --read-only --tmpfs /tmp:size=64m --cap-drop ALL --security-opt no-new-privileges --pids-limit 200 -v /data -v "$T:/t:ro" \
  -p 127.0.0.1:18080:8080 -p 127.0.0.1:18443:8443 -e SERVEURS=dns1=192.0.2.1 -e IP_DOCKER=192.0.2.10 -e PORT_HTTPS=18443 -e MESURE_MINUTES=0 \
  -e ACME_SERVEUR=https://pebble:14000/dir -e ACME_CA=/t/ac.pem -e ACME_ATTENTE=2 unbound-gui >/dev/null
for _ in $(seq 30); do curl -fs -o /dev/null http://127.0.0.1:18080/ && break; sleep 1; done
echo mot-de-passe-de-test | docker exec -i essai-gui python app.py motdepasse
docker exec essai-gui lego --version
for f in ovh cloudflare gandiv5 infomaniak ionos scaleway hetzner digitalocean plesk rfc2136; do     # le lego de l'image connait chaque fournisseur propose
  v=$(docker exec essai-gui python -c "import acces; print(' '.join(c[0] for c in acces.FOURNISSEURS['$f'][1]))")
  aide=$(docker exec essai-gui lego --path /tmp dnshelp -c "$f"); for x in $v; do grep -q "\"$x\"" <<< "$aide" || { echo "$f : $x inconnu de lego"; exit 1; }; done
done
# Comme un pare-feu qui refuse ou detourne le DNS sortant
for p in udp tcp; do sudo iptables -I DOCKER-USER -p $p --dport 53 -j REJECT; done
python3 https_image.py "$T"
[ "$(docker exec essai-gui python app.py https)" = https://dns.example.net:18443 ]
docker restart essai-gui >/dev/null; sleep 4      # le certificat est repris au demarrage
curl -fsS -o /dev/null --cacert "$T/racines.pem" --resolve dns.example.net:18443:127.0.0.1 https://dns.example.net:18443/
[ "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' http://127.0.0.1:18080/)" = '302 https://dns.example.net:18443/' ]
docker exec essai-gui python app.py https --libre; [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18080/)" = 200 ]
if docker logs essai-gui 2>&1 | grep -E 'Traceback|essai-pont'; then exit 1; fi
echo 'HTTPS et Let'"'"'s Encrypt : tout est OK'
