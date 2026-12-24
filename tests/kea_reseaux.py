"""Lance par kea.sh, apres kea.py : reseaux et VLAN dans un vrai Kea."""
import json
import os
import socket
from pathlib import Path

from kea import CONF, c, lire, pids, post

avant, x = pids(), lire()
origine = {v: f.read_text() for v, f in CONF.items()}
assert x['reglable'] and [(r['v'], r['reseau'], r['reservations']) for r in x['reseaux']] == [('4', '192.168.1.0/24', 2), ('4', '192.168.20.0/24', 0), ('6', '2001:db8:1::/64', 1)], x['reseaux']
invites = {'nom': 'Invités', 'vlan': '30', 'reseau4': '10.30.0.0/24', 'plages4': '10.30.0.100 - 10.30.0.199', 'passerelle4': '10.30.0.1', 'dns4': '10.30.0.2, 10.30.0.3', 'domaine4': 'invites.lan', 'duree4': '3600',
           'reseau6': '2001:db8:30::/64', 'plages6': '2001:db8:30::1000 - 2001:db8:30::1fff', 'dns6': '2001:db8:30::2'}
post('dhcp/reseau', droits=x['droits'], neuf=invites)
post('dhcp/reseau', 409, droits=x['droits'], neuf={**invites, 'reseau4': '10.31.0.0/24'})        # page perimee
x = lire()
g = [r for r in x['reseaux'] if r['vlan'] == 30]
assert [(r['v'], r['nom'], r['plages'], r['propre']['dns'], r['propre']['duree']) for r in g] == [
    ('4', 'Invités', [['10.30.0.100', '10.30.0.199']], ['10.30.0.2', '10.30.0.3'], 3600), ('6', 'Invités', [['2001:db8:30::1000', '2001:db8:30::1fff']], ['2001:db8:30::2'], None)], g


def kea(v, commande):
    """Interroge Kea lui-meme, s'il a une prise de commande."""
    p = json.loads('{"4": "/run/kea/essai4", "6": "/run/kea/essai6"}')[v]
    if not Path(p).exists():
        return None
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(p)
        s.sendall(json.dumps({'command': commande}).encode())
        r = b''
        while y := s.recv(65536):
            r += y
    return json.loads(r)['arguments']


# Kea utilise vraiment ces reseaux
for v in '46':
    d = kea(v, 'config-get')
    if d:
        assert any(s['subnet'] == {'4': '10.30.0.0/24', '6': '2001:db8:30::/64'}[v] and s['pools'] for s in d[f'Dhcp{v}'][f'subnet{v}']), d
        print(f'Kea IPv{v} a bien charge le reseau')

fige = {v: f.read_text() for v, f in CONF.items()}
for faux in ({'reseau4': '10.30.0.0/25'}, {'reseau4': '10.40.0.5/24'}, {'reseau4': '10.40.0.0'}, {'plages4': '10.30.0.1 - 10.30.0.9'}, {'plages4': 'abc'}, {'vlan': '5000'}, {'duree4': '3'}, {'carte': 'absente0'},
             {'dns4': 'x'}, {'relais': 'zz', 'par_relais': True}, {'nom': 'x' * 41}, {'domaine4': 'a"b'}):
    e = post('dhcp/reseau', 409, droits=x['droits'], ancien={'4': '10.30.0.0/24'}, neuf={**invites, 'reseau6': '', **faux})['erreur']
    assert e and 'Traceback' not in e and 'illisible' not in e, (faux, e)
post('dhcp/reseau', 409, droits=x['droits'], neuf={})
assert fige == {v: f.read_text() for v, f in CONF.items()}

# Reservation dans le nouveau reseau, puis suppression du tout
post('dhcp/reservation', droits=x['droits'], neuf={'nom': 'borne', 'mac': '02:00:00:00:30:01', 'ip': '10.30.0.10'})
x = lire()
post('dhcp/reseau', droits=x['droits'], ancien={'4': '10.30.0.0/24', '6': '2001:db8:30::/64'}, neuf={**invites, 'reseau6': '', 'plages4': '', 'duree4': ''})
x = lire()
g = [r for r in x['reseaux'] if r['vlan'] == 30]
assert len(g) == 1 and g[0]['plages'] == [] and g[0]['reservations'] == 1 and g[0]['propre']['duree'] is None, g
post('dhcp/reseau', droits=x['droits'], ancien={'4': '10.30.0.0/24'})
assert [r['reseau'] for r in lire()['reseaux']] == ['192.168.1.0/24', '192.168.20.0/24', '2001:db8:1::/64']
assert {v: t.split() for v, t in origine.items()} == {v: f.read_text().split() for v, f in CONF.items()}
assert pids() == avant and not [f for f in os.listdir('/etc/kea') if f.startswith('.')]
assert c.get('/api/dhcp').json['alertes'] is not None
print('Reseaux de Kea : OK')
