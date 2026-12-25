"""Lance par https.sh, contre l'image en marche."""
import http.client
import json
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

T = Path(sys.argv[1])


class Page:
    def __init__(self, contexte=None):
        self.contexte, self.cookies, self.jeton = contexte, {}, ''
        self.jeton = self('connexion', mot_de_passe='mot-de-passe-de-test')['jeton']

    def __call__(self, chemin, attendu=200, **corps):
        if self.contexte:
            c = http.client.HTTPSConnection('dns.example.net', 18443, context=self.contexte, timeout=30)
            c._create_connection = lambda *a, **k: socket.create_connection(('127.0.0.1', 18443), 30)
        else:
            c = http.client.HTTPConnection('127.0.0.1', 18080, timeout=30)
        c.request('POST' if corps or chemin.endswith('/renouveler') else 'GET', '/api/' + chemin, json.dumps(corps) if corps or chemin.endswith('/renouveler') else None,
                  {'Content-Type': 'application/json', 'X-Jeton': self.jeton, 'Cookie': '; '.join(f'{k}={v}' for k, v in self.cookies.items())})
        r = c.getresponse()
        x = json.loads(r.read())
        for v in r.headers.get_all('Set-Cookie') or []:
            k, _, v = v.partition(';')[0].partition('=')
            self.cookies[k] = v
        if self.contexte:
            self.numero = c.sock and c.sock.getpeercert()['serialNumber']
        assert r.status == attendu, (chemin, r.status, x)
        return x


def attendre(p):
    for _ in range(120):
        x = p('acces')
        if not x['en_cours']:
            return x
        time.sleep(1)
    raise AssertionError('trop long')


p = Page()
# Chaque lecture, sur l'application demarree pour de vrai : aucune ne doit finir en erreur interne
for chemin in subprocess.run(['docker', 'exec', 'essai-gui', 'python', '-c', "import app; print('\\n'.join(sorted(r.rule for r in app.app.url_map.iter_rules() if r.rule.startswith('/api/') and 'GET' in r.methods and '<' not in r.rule)))"],
                             capture_output=True, text=True, check=True).stdout.split():
    for suite in ('', '?periode=24h&appareil=&grouper=1', '?nom=example.net'):
        c = http.client.HTTPConnection('127.0.0.1', 18080, timeout=60)
        c.request('GET', chemin + suite, headers={'Cookie': '; '.join(f'{k}={v}' for k, v in p.cookies.items())})
        assert c.getresponse().status < 500, chemin + suite
p('acces/nom', nom='dns.example.net')
q = {'email': 'admin@example.net', 'fournisseur': 'autre', 'accord': True}
p('acces/acme', **q, valeurs={'code': 'httpreq', 'variables': 'HTTPREQ_ENDPOINT=http://essai-dnsessai:1'})
x = attendre(p)
assert x['erreur'].startswith('Le fournisseur DNS ne répond pas') and not x['actif'] and 'essai-dnsessai' not in x['erreur'], x
print('Refus explique :', x['erreur'])
# Port 53 refuse au conteneur (https.sh) : le domaine doit quand meme etre trouve. Seul le faux jeton est rejete
x = p('acces/dns')
assert x['zone'] == 'example.net' and x['serveurs'], x
p('acces/acme', **{**q, 'fournisseur': 'cloudflare'}, valeurs={'CF_DNS_API_TOKEN': 'faux-jeton-0123456789-0123456789-01234567'})
x = attendre(p)
print('Faux jeton :', x['erreur'])
# Vrai Cloudflare : depuis GitHub, il lui arrive de ne pas repondre
assert x['erreur'].startswith(('Identifiants refusés', 'Le fournisseur DNS ne répond pas')) and not any(m in x['erreur'] for m in ('REFUSED', 'could not find zone', 'start of authority', 'faux-jeton', 'DNS call error')) and 'cloudflare' in x['erreur'], x['erreur']
p('acces/acme', **q, valeurs={'code': 'httpreq', 'variables': 'HTTPREQ_ENDPOINT=http://essai-pont:8000'})
x = attendre(p)
assert x['actif'] and x['source'] == 'acme' and not x['erreur'] and x['certificat']['noms'] == ['dns.example.net'], x
print('Obtenu :', x['certificat'])
racines = subprocess.run(['docker', 'exec', 'essai-pont', 'python', '-c', "import ssl,urllib.request as u; c=ssl._create_unverified_context(); print(u.urlopen('https://pebble:15000/roots/0', context=c).read().decode())"], capture_output=True, text=True, check=True).stdout
(T / 'racines.pem').write_text(racines)
s = Page(ssl.create_default_context(cadata=racines))           # chaine complete, verifiee avec la seule racine
assert s('acces')['securise']
s('acces/redirection', oui=True)
avant = s.numero
s('acces/renouveler')
assert not attendre(s)['erreur']
s('acces')
assert s.numero and s.numero != avant, 'le nouveau certificat doit servir aussitot'
print('Renouvele et servi sans redemarrage')
