"""Lance par kea.sh : pilote l'application contre un vrai Kea."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import app as A

A.preparer()
c = A.app.test_client()
HOTE = os.environ['IP_DOCKER']
JETON = c.post('/api/connexion', json={'mot_de_passe': os.environ['MOT_DE_PASSE']}).json['jeton']
CONF = {v: Path(f'/etc/kea/kea-dhcp{v}.conf') for v in '46'}


def post(chemin, attendu=200, **corps):
    r = c.post('/api/' + chemin, json=corps, headers={'X-Jeton': JETON})
    assert r.status_code == attendu, (chemin, r.status_code, r.json)
    return r.json


VERSION = subprocess.run(['kea-dhcp4', '-v'], capture_output=True, text=True).stdout.split()[0]


def lire():
    x = c.get('/api/dhcp').json
    assert not x['erreur'] and x['type'] == 'kea' and len(x['droits']) == 2 and all(x['droits'].values()) and x['kea'] == VERSION, x
    return x


def pids():
    return subprocess.run(['pgrep', 'kea-dhcp'], capture_output=True, text=True).stdout.split()


post('dhcp', adresse=HOTE)
assert c.get('/api/agents').json['dhcp'] == 'ok'
x = c.get('/api/paquets').json['dhcp']
assert x['etat'] == 'ok' and x['lu'], x
x, avant, stats = lire(), pids(), {v: (f.stat().st_uid, f.stat().st_gid, f.stat().st_mode) for v, f in CONF.items()}
origine = {v: f.read_text() for v, f in CONF.items()}
assert [(a['ip'], a['nom'], [i['ip'] for i in a['ip6']]) for a in x['appareils']] == [('192.168.1.20', 'nas', ['2001:db8:1::20', '2001:db8:1::21']), ('192.168.1.41', 'tablette', [])], x

# Ajout en IPv4 et en IPv6, puis changement, puis suppression
tele = {'nom': 'tele', 'mac': '02-00-00-00-00-01', 'ip': '192.168.1.150', 'ip6': '2001:db8:1::1050', 'duid': '00:03:00:01:02:00:00:00:00:01'}
post('dhcp/reservation', droits=x['droits'], neuf=tele)
post('dhcp/reservation', 409, droits=x['droits'], neuf={**tele, 'ip': '192.168.1.151'})        # page perimee
x = lire()
t = next(a for a in x['appareils'] if a['nom'] == 'tele')
assert t['ip'] == '192.168.1.150' and t['mac'] == '02:00:00:00:00:01' and t['ip6'][0]['ip'] == '2001:db8:1::1050', t
post('dhcp/reservation', droits=x['droits'], ancien={'ip': '192.168.1.150', 'ip6': ['2001:db8:1::1050']}, neuf={**tele, 'nom': 'salon', 'ip': '192.168.1.60'})
x = lire()
assert [a['ip'] for a in x['appareils'] if a['nom'] == 'salon'] == ['192.168.1.60'], x
assert '// Le serveur de fichiers' in CONF['4'].read_text()

# Plan reseau : memes reservations, et reveil par ce serveur
p = c.get('/api/plan').json
assert not p['erreur'] and p['droits']['4'] and {'192.168.1.20', '192.168.1.60', '2001:db8:1::20'} <= {i['ip'] for i in p['adresses'] if i['reserve']} and any(r['reseau'] == '192.168.1.0/24' and r['dhcp'] for r in p['reseaux']), p
A.SERVEURS = {}
assert post('plan/reveiller', mac=tele['mac'], reseau='203.0.113.0/24')['direct'] is False

# Refus : rien ne change
fige = {v: f.read_text() for v, f in CONF.items()}
for faux in ({**tele, 'ip': '192.168.1.20'}, {**tele, 'ip': '10.0.0.1'}, {**tele, 'mac': 'zz'}, {**tele, 'nom': 'a"b'}, {**tele, 'ip': '192.168.1.61'}, {'nom': 'x'}):
    e = post('dhcp/reservation', 409, droits=x['droits'], neuf=faux)['erreur']
    assert e and 'Traceback' not in e, e
post('dhcp/reservation', 409, droits={}, neuf=tele)
assert fige == {v: f.read_text() for v, f in CONF.items()}

post('dhcp/reservation', droits=x['droits'], ancien={'ip': '192.168.1.60', 'ip6': ['2001:db8:1::1050']}, neuf=None)
assert [a['nom'] for a in lire()['appareils']] == ['nas', 'tablette']
assert pids() == avant                    # Kea n'a jamais ete arrete
assert stats == {v: (f.stat().st_uid, f.stat().st_gid, f.stat().st_mode) for v, f in CONF.items()}
assert not [f for f in os.listdir('/etc/kea') if f.startswith('.')]
assert origine['6'].split() == CONF['6'].read_text().split()
assert len(os.listdir('/var/backups/keabound-gui-dhcp')) >= 5 and os.stat('/var/backups/keabound-gui-dhcp').st_mode & 0o77 == 0

# La cle ne permet rien d'autre
for abus in ('', 'id', 'present', 'lire x', 'modifier x'):
    p = subprocess.run(['ssh', '-i', str(A.CLE), '-o', 'BatchMode=yes', '-o', f'UserKnownHostsFile={A.DATA}/ssh/known_hosts', f'keaboundgui-dhcp@{HOTE}', *([abus] if abus else [])],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert p.returncode and 'Commande refusee' in p.stderr, (abus, p)
p = subprocess.run(['ssh', '-i', str(A.CLE), '-o', 'BatchMode=yes', '-o', f'UserKnownHostsFile={A.DATA}/ssh/known_hosts', f'keaboundgui-dhcp@{HOTE}', 'modifier'],
                   capture_output=True, text=True, input='[' * 5000)
assert p.returncode and 'Traceback' not in p.stderr, p
assert 'secret-a-cacher' not in A.ssh_vers({'hote': HOTE, 'port': 22}, 'keaboundgui-dhcp', 'lire').decode()
print('Reservations de Kea : OK')
