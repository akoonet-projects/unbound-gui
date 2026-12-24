"""Lance par kea_clients.sh."""
import csv
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import app as A

A.preparer()
c = A.app.test_client()
JETON = c.post('/api/connexion', json={'mot_de_passe': os.environ['MOT_DE_PASSE']}).json['jeton']
T = Path(os.environ['T'])


def post(chemin, attendu=200, **corps):
    r = c.post('/api/' + chemin, json=corps, headers={'X-Jeton': JETON})
    assert r.status_code == attendu, (chemin, r.status_code, r.json)
    return r.json


def lire():
    x = c.get('/api/dhcp').json
    assert not x['erreur'] and x['reglable'], x
    return x


def demander(ns, carte, v, secondes=12):
    """Un vrai dhclient. -> texte du bail obtenu, ou '' """
    f = T / f'bail-{ns}-{v}'
    f.unlink(missing_ok=True)
    f.touch()
    ici = ['ip', 'netns', 'exec', ns] if ns else []
    subprocess.run([*ici, 'timeout', str(secondes), 'dhclient', f'-{v}', '-1', '-lf', str(f), '-pf', f'{f}.pid', '-sf', '/bin/true', carte], capture_output=True)
    if Path(f'{f}.pid').exists():
        subprocess.run(['kill', Path(f'{f}.pid').read_text().strip()], capture_output=True)
    return f.read_text()


post('dhcp', adresse='192.168.1.5')
x = lire()
assert {(i['nom'], i['vlan']) for i in x['interfaces']} >= {('eth0', None), ('eth0.30', 30)}, x['interfaces']
e = demander('rel', 'e0', 4)                       # appareil du premier reseau, avant toute modification
assert re.search(r'fixed-address 192\.168\.1\.1\d\d;', e), e
assert not demander('c30', 'v30', 4, 6) and not demander('c40', 'e0', 4, 6)

# VLAN 30, par la carte du serveur
v30 = {'nom': 'Invités', 'vlan': '30', 'carte': 'eth0.30', 'reseau4': '10.30.0.0/24', 'plages4': '10.30.0.100 à 10.30.0.199', 'passerelle4': '10.30.0.1', 'dns4': '192.168.1.2', 'domaine4': 'invites.lan', 'duree4': '3600',
       'reseau6': '2001:db8:30::/64', 'plages6': '2001:db8:30::1000 - 2001:db8:30::1fff', 'dns6': '2001:db8:1::2', 'duree6': '3600'}
post('dhcp/reseau', droits=x['droits'], neuf=v30)
e = demander('c30', 'v30', 4)
assert all(re.search(m, e) for m in (r'fixed-address 10\.30\.0\.1\d\d;', r'routers 10\.30\.0\.1;', r'domain-name-servers 192\.168\.1\.2;', r'domain-name "invites\.lan";', r'dhcp-lease-time 3600;')), e
e = demander('c30', 'v30', 6)
assert re.search(r'iaaddr 2001:db8:30::1[0-9a-f]{3} ', e) and 'name-servers 2001:db8:1::2;' in e and 'max-life 3600;' in e, e
print('VLAN par une carte du serveur : OK, en IPv4 et en IPv6')

# VLAN 40, par un relais
x = lire()
post('dhcp/reseau', droits=x['droits'], neuf={'nom': 'Caméras', 'vlan': '40', 'par_relais': True, 'reseau4': '10.40.0.0/24', 'plages4': '10.40.0.50-10.40.0.60', 'passerelle4': '10.40.0.1', 'dns4': '192.168.1.2',
                                              'reseau6': '2001:db8:40::/64', 'plages6': '2001:db8:40::a000 - 2001:db8:40::afff'})
assert lire()['relais'] == ['192.168.1.5', '2001:db8:1::5'], lire()['relais']
e = demander('c40', 'e0', 4)
assert re.search(r'fixed-address 10\.40\.0\.5\d;|fixed-address 10\.40\.0\.60;', e) and 'routers 10.40.0.1;' in e and 'dhcp-lease-time 86400;' in e, e
e = demander('c40', 'e0', 6, 20)
assert re.search(r'iaaddr 2001:db8:40::a[0-9a-f]{3} ', e), e
print('VLAN par un relais : OK, en IPv4 et en IPv6')

# Les baux du premier reseau n'ont pas change de numero : Kea avait numerote 1 le reseau partage, 2 celui-ci
baux = {l['address']: l['subnet_id'] for l in csv.DictReader(open('/var/lib/kea/kea-leases4.csv'))}
conf = {n: i for i, n in re.findall(r'"id": (\d+),\s*"subnet": "([^"]+)"', Path('/etc/kea/kea-dhcp4.conf').read_text())}
vieux = next(a for a in baux if a.startswith('192.168.1.'))
assert baux[vieux] == str(conf['192.168.1.0/24']) and conf['192.168.20.0/24'] == '1', (baux, conf)
assert vieux in demander('rel', 'e0', 4) and '// Configuration ecrite a la main' in Path('/etc/kea/kea-dhcp4.conf').read_text()
print('Baux existants : conserves')

# Une reservation dans le VLAN, puis le retrait du reseau
mac = re.search(r'link/ether (\S+)', subprocess.run(['ip', '-n', 'c30', 'link', 'show', 'v30'], capture_output=True, text=True).stdout)[1]
post('dhcp/reservation', droits=lire()['droits'], neuf={'nom': 'borne', 'mac': mac, 'ip': '10.30.0.10'})
assert 'fixed-address 10.30.0.10;' in demander('c30', 'v30', 4)
post('dhcp/reseau', droits=lire()['droits'], ancien={'4': '10.30.0.0/24', '6': '2001:db8:30::/64'})
assert not demander('c30', 'v30', 4, 6) and re.search(r'fixed-address 192\.168\.1\.1\d\d;', demander('rel', 'e0', 4))
x = lire()
assert [r['reseau'] for r in x['reseaux']] == ['192.168.1.0/24', '10.40.0.0/24', '192.168.20.0/24', '2001:db8:1::/64', '2001:db8:40::/64'], x['reseaux']
assert '"eth0.30"' not in Path('/etc/kea/kea-dhcp4.conf').read_text()
print('Retrait d\'un VLAN : OK, les autres reseaux continuent')
