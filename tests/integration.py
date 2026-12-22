"""Lance par integration.sh : pilote l'application contre un vrai Unbound."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import app as A

A.preparer()
A.app.testing = True
c = A.app.test_client()
HOTE = next(iter(A.SERVEURS.values()))['hote']


def post(chemin, attendu=200, **corps):
    r = c.post('/api/' + chemin, json=corps, headers={'X-Jeton': JETON})
    assert r.status_code == attendu, (chemin, r.status_code, r.json)
    if attendu == 200 and 'resultats' in r.json:
        assert all(x['ok'] for x in r.json['resultats']), r.json
    return r.json


def reponse(nom, type_='A', serveur=HOTE):
    r = A.dns.query.udp(A.dns.message.make_query(nom, type_), serveur, 5)
    return A.dns.rcode.to_text(r.rcode()), [x.to_text() for s in r.answer for x in s]


assert c.get('/api/tout').status_code == 401
assert c.post('/api/connexion', json={'mot_de_passe': 'faux'}).status_code == 403
JETON = ''
JETON = post('connexion', mot_de_passe=os.environ['MOT_DE_PASSE'])['jeton']
assert c.post('/api/nom', json={}, headers={'X-Jeton': 'é'.encode().decode('latin-1')}).status_code == 403

# Noms locaux
post('nom', nom='nas.exemple.fr', a=['192.168.1.20'], aaaa=['2001:db8::20'], sous_domaines=True, inverse=True)
assert reponse('nas.exemple.fr') == ('NOERROR', ['192.168.1.20'])
assert reponse('x.nas.exemple.fr', 'AAAA') == ('NOERROR', ['2001:db8::20'])
assert reponse('20.1.168.192.in-addr.arpa', 'PTR') == ('NOERROR', ['nas.'])
if os.environ.get('IPV6'):
    assert reponse('nas.exemple.fr', serveur='::1') == ('NOERROR', ['192.168.1.20'])
    print('IPv6 : OK')

# Une valeur invalide est refusee et rien ne change
t = c.get('/api/tout').json
post('fichier', 409, texte=t['fichier'] + 'local-data: "a.fr A 1.2.3.400"\n', sha=t['fichier_sha'])
post('fichier', 409, texte=t['fichier'] + 'include: "/etc/shadow"\n', sha=t['fichier_sha'])
assert c.get('/api/tout').json['fichier_sha'] == t['fichier_sha']
assert reponse('nas.exemple.fr')[1] == ['192.168.1.20']

# Blocage, exception, retrait
post('blocage', liste='bloques', ajouter=['pub.example', 'café.example'])
assert reponse('a.pub.example')[0] == reponse('xn--caf-dma.example')[0] == 'NXDOMAIN'
assert c.get('/api/tester?nom=a.pub.example').json['origine']['genre'] == 'bloque'
post('blocage', 409, liste='bloques', ajouter=['exemple.fr'])
post('blocage', liste='bloques', retirer=['pub.example', 'xn--caf-dma.example'])
assert c.get('/api/tout').json['bloques'] == []

# Lien symbolique conserve, modification a la main visible, historique
subprocess.run('mv /etc/unbound/a-records.conf /etc/unbound/vrai.conf; ln -s vrai.conf /etc/unbound/a-records.conf', shell=True, check=True)
post('nom', nom='tv.exemple.fr', a=['192.168.1.30'], aaaa=[], sous_domaines=False)
assert Path('/etc/unbound/a-records.conf').is_symlink() and reponse('tv.exemple.fr')[1] == ['192.168.1.30']
h = c.get('/api/historique').json
premier = h[-1]['id']
assert c.get('/api/historique/' + premier).json['diff']
post('historique/' + premier)
assert c.get('/api/tout').json['noms'] == []

e = c.get('/api/etat').json[0]
assert e['actif'], e

# La cle ne permet rien d'autre
for abus in ('id', 'lire; id', '$(id)', '', 'appliquer x'):
    p = subprocess.run(['ssh', '-i', str(A.CLE), '-o', 'BatchMode=yes', '-o', f'UserKnownHostsFile={A.DATA}/ssh/known_hosts', f'unboundgui@{HOTE}', *([abus] if abus else [])],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert p.returncode and 'uid=' not in p.stdout, abus
print('Integration : tout est OK')
