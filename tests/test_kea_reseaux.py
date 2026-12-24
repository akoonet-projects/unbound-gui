"""Reseaux et VLAN ecrits dans Kea : seul ce qui est demande change."""
import ipaddress
import random

import pytest
from test_kea import C4, C6, K

CARTES = [{'nom': 'eth0', 'vlan': None, 'adresses': ['192.168.1.5/24', '2001:db8:1::5/64']}, {'nom': 'eth0.30', 'vlan': 30, 'adresses': ['192.168.30.5/24']}]
BASE = {'reseau': '192.168.30.0/24', 'plages': [['192.168.30.100', '192.168.30.199']], 'passerelle': '192.168.30.1', 'dns': ['192.168.1.2'], 'domaine': 'invites.lan',
        'duree': 3600, 'nom': 'Invités', 'vlan': 30, 'carte': '', 'par_relais': False, 'relais': []}


@pytest.fixture(autouse=True)
def sans_baux(monkeypatch):
    monkeypatch.setattr(K, 'lire_baux', lambda r, v: (['address,subnet_id\n10.0.0.1,7\n'], ''))


def changer(t, ancien, v='4', neuf=True, **k):
    n = K.valider_reseau({**BASE, **k}, v) if neuf else None
    return K.changer_reseau(t, v, ipaddress.ip_network(ancien) if ancien else None, n, CARTES)


def reseau(t, r, v='4'):
    _, s, chemin = K.situer(t, v, ipaddress.ip_network(r))
    return s and s.simple(), chemin


def meme_reste(a, b, r, v='4', garder=False):
    r = ipaddress.ip_network(r)
    x, y = (K.epure(K.analyser(t).simple(), v, r, garder, False) for t in (a, b))
    assert x == y


def test_ajout_et_suppression():
    a = changer(C4, None)
    s, _ = reseau(a, '192.168.30.0/24')
    assert s == {'id': 8, 'subnet': '192.168.30.0/24', 'pools': [{'pool': '192.168.30.100 - 192.168.30.199'}], 'valid-lifetime': 3600,
                 'option-data': [{'name': 'domain-name-servers', 'data': '192.168.1.2'}, {'name': 'domain-name', 'data': 'invites.lan'}, {'name': 'routers', 'data': '192.168.30.1'}],
                 'user-context': {'unbound-gui': {'nom': 'Invités', 'vlan': 30}}}
    meme_reste(C4, a, '192.168.30.0/24')
    assert all(x in a for x in ('// Exemple', '# baux', '// Le serveur de fichiers', '/* mot de passe'))
    assert K.analyser(changer(a, '192.168.30.0/24', neuf=False)).simple() == K.analyser(C4).simple()
    b = changer(C4, '192.168.20.0/24', neuf=False)                 # dans un reseau partage
    assert reseau(b, '192.168.20.0/24')[0] is None and reseau(b, '192.168.1.0/24')[0]


def test_modification():
    a = changer(C4, '192.168.1.0/24', reseau='192.168.1.0/24', plages=[['192.168.1.100', '192.168.1.199'], ['192.168.1.210', '192.168.1.220']], passerelle='192.168.1.254', dns=[], domaine='', duree=None, nom='Maison', vlan=None)
    s, _ = reseau(a, '192.168.1.0/24')
    assert [p['pool'] for p in s['pools']] == ['192.168.1.100 - 192.168.1.199', '192.168.1.210 - 192.168.1.220'] and s['option-data'] == [{'name': 'routers', 'data': '192.168.1.254'}]
    assert len(s['reservations']) == 2 and 'valid-lifetime' not in s
    meme_reste(C4, a, '192.168.1.0/24', garder=True)
    b = changer(a, '192.168.1.0/24', reseau='192.168.1.0/24', plages=[], passerelle='', dns=['192.168.1.9'], domaine='x.lan', duree=600, nom='', vlan=None)
    s, _ = reseau(b, '192.168.1.0/24')
    assert s['pools'] == [] and 'user-context' not in s and {o['name']: o['data'] for o in s['option-data']} == {'domain-name-servers': '192.168.1.9', 'domain-name': 'x.lan'}
    assert changer(b, '192.168.1.0/24', reseau='192.168.1.0/24', plages=[], passerelle='', dns=['192.168.1.9'], domaine='x.lan', duree=600, nom='', vlan=None) == b      # rien a changer


def test_option_par_code_et_plage_en_cidr():
    a = changer(C4, '192.168.20.0/24', reseau='192.168.20.0/24', plages=[['192.168.20.64', '192.168.20.127']], passerelle='', dns=['192.168.1.2'], domaine='', duree=None, nom='', vlan=None)
    s, _ = reseau(a, '192.168.20.0/24')
    assert s == {'id': 2, 'subnet': '192.168.20.0/24', 'pools': [{'pool': '192.168.20.64/26'}], 'option-data': [{'code': 6, 'data': '192.168.1.2'}]}


def test_carte_et_ecoute():
    a = changer(C4, None, carte='eth0.30')
    d = K.analyser(a).simple()['Dhcp4']
    assert d['interfaces-config'] == {'interfaces': ['eth0.30']} and reseau(a, '192.168.30.0/24')[0]['interface'] == 'eth0.30'
    b = changer(a, '192.168.30.0/24', par_relais=True, relais=['192.168.30.254'])     # passage au relais : la carte ajoutee n'est plus ecoutee
    d = K.analyser(b).simple()['Dhcp4']
    assert d['interfaces-config'] == {'interfaces': []} and reseau(b, '192.168.30.0/24')[0]['relay'] == {'ip-addresses': ['192.168.30.254']}
    assert K.analyser(changer(a, '192.168.30.0/24', neuf=False)).simple() == K.analyser(C4).simple()
    c = C4.replace('"interfaces": [ ]', '"interfaces": [ "eth0/192.168.1.5", "eth0.30" ]')
    c = changer(changer(c, None, carte='eth0.30'), '192.168.30.0/24', neuf=False)      # deja ecoutee avant nous : on n'y touche pas
    assert K.analyser(c).simple()['Dhcp4']['interfaces-config'] == {'interfaces': ['eth0/192.168.1.5', 'eth0.30']}


def test_ipv6():
    k = {'reseau': '2001:db8:30::/64', 'plages': [['2001:db8:30::1000', '2001:db8:30::1fff']], 'passerelle': '', 'dns': ['2001:db8:1::250']}
    a = changer(C6, None, '6', **k)
    s, _ = reseau(a, '2001:db8:30::/64', '6')
    assert s['valid-lifetime'] == 3600 and s['preferred-lifetime'] == 2700 and s['option-data'] == [{'name': 'dns-servers', 'data': '2001:db8:1::250'}, {'name': 'domain-search', 'data': 'invites.lan'}]
    assert K.analyser(changer(a, '2001:db8:30::/64', '6', neuf=False)).simple() == K.analyser(C6).simple()


def test_relais_ipv6():
    k = {'reseau': '2001:db8:40::/64', 'plages': [], 'passerelle': '', 'dns': [], 'par_relais': True}
    ecoute = lambda t: K.analyser(t).simple()['Dhcp6']['interfaces-config']['interfaces']      # noqa: E731
    c = C6.replace('"interfaces": [ ]', '"interfaces": [ "eth0" ]')
    CARTES[0]['fixes6'] = ['2001:db8:1::5']
    a = changer(c, None, '6', **k)
    assert ecoute(a) == ['eth0', 'eth0/2001:db8:1::5'] and ecoute(changer(a, None, '6', **{**k, 'reseau': '2001:db8:41::/64'})) == ecoute(a)
    CARTES[0]['fixes6'] = []                                   # adresse donnee par une box : elle peut changer
    with pytest.raises(SystemExit):
        changer(c, None, '6', **k)


def test_numeros():
    sans = C4.replace('"id": 1, ', '').replace('"id": 2, ', '')
    a = changer(sans, None)
    assert [(s.simple()['subnet'], s.simple()['id']) for s, _ in K.reseaux(K.analyser(a).get('Dhcp4'), '4')] == [('192.168.1.0/24', 2), ('192.168.30.0/24', 8), ('192.168.20.0/24', 1)]
    with pytest.raises(SystemExit):
        changer(C4.replace('"id": 1, ', ''), None)


def test_configuration_minimale():
    for t in ('{"Dhcp4": {}}', '{ "Dhcp4": { "subnet4": [] } }', '{"Dhcp4":{"interfaces-config":{}}}'):
        a = changer(t, None, carte='eth0.30')
        assert reseau(a, '192.168.30.0/24')[0]['interface'] == 'eth0.30' and K.analyser(a).simple()['Dhcp4']['interfaces-config'] == {'interfaces': ['eth0.30']}
        assert K.epure(K.analyser(t).simple(), '4', ipaddress.ip_network('192.168.30.0/24'), False, False).get('reseaux') == []


def test_delais_herites():
    t = C4.replace('"valid-lifetime": 86400,', '"valid-lifetime": 86400, "renew-timer": 40000, "rebind-timer": 70000,')
    s, _ = reseau(changer(t, None, duree=1000), '192.168.30.0/24')
    assert (s['valid-lifetime'], s['renew-timer'], s['rebind-timer']) == (1000, 500, 800)


@pytest.mark.parametrize('k', [
    {'reseau': '192.168.1.0/25', 'plages': [], 'passerelle': ''}, {'reseau': '192.168.0.0/16', 'plages': [], 'passerelle': ''},      # recouvre un autre reseau
    {'reseau': '192.168.1.0/24', 'plages': [], 'passerelle': ''},                             # existe deja
    {'plages': [['192.168.31.1', '192.168.31.9']]}, {'plages': [['192.168.30.9', '192.168.30.5']]}, {'plages': [['192.168.30.0', '192.168.30.9']]},
    {'plages': [['192.168.30.200', '192.168.30.255']]}, {'plages': [['192.168.30.1', '192.168.30.9']]},                                # reseau, diffusion, passerelle
    {'plages': [['192.168.30.10', '192.168.30.20'], ['192.168.30.20', '192.168.30.30']]}, {'plages': [['192.168.30.5', '192.168.30.9']]},   # chevauchement, serveur
    {'plages': [['192.168.30.100', '192.168.30.199']], 'dns': ['192.168.30.150']},
    {'passerelle': '192.168.31.1'}, {'passerelle': '192.168.30.255'}, {'carte': 'eth9'}, {'carte': 'eth0'}, {'carte': 'eth0.30', 'vlan': 31},
    {'reseau': '224.0.0.0/24', 'plages': [], 'passerelle': ''}, {'reseau': '192.168.30.0/31', 'plages': [], 'passerelle': ''}])
def test_incoherences(k, capsys):
    with pytest.raises(SystemExit):
        changer(C4, None, **k)
    assert 'illisible' not in capsys.readouterr().err


@pytest.mark.parametrize('k', [
    {'reseau': '192.168.30.1/24'}, {'reseau': '2001:db8::/64'}, {'plages': [['x', 'y']]}, {'plages': 'x'}, {'plages': [['1.1.1.1']]}, {'dns': ['a"b']}, {'dns': 'x'}, {'domaine': 'a"b'}, {'domaine': 5},
    {'duree': 5}, {'duree': '3600'}, {'duree': True}, {'vlan': 0}, {'vlan': 4095}, {'vlan': 1.5}, {'nom': 'x' * 41}, {'nom': 'a\nb'}, {'nom': None}, {'relais': ['1.1.1.1'], 'carte': 'eth0'}, {'relais': ['1.1.1.1']}, {'par_relais': True, 'carte': 'eth0'}, {'par_relais': 1}, {'par_relais': True, 'relais': [1]},
    {'passerelle': 'fe80::1%eth0'}, {'dns': ['1.1.1.1'] * 9}])
def test_demande_invalide(k, capsys):
    with pytest.raises(SystemExit):
        K.valider_reseau({**BASE, **k}, '4')
    assert 'illisible' in capsys.readouterr().err


def test_au_hasard():
    """Suites de changements au hasard : le fichier reste lisible, et rien d'autre ne bouge."""
    alea = random.Random(4)
    for _ in range(60):
        t = C4 if alea.random() < .7 else C4.replace('\n', ' ').replace('// Exemple de configuration Kea, avec commentaires', '').replace('# baux', '').replace('// Le serveur de fichiers', '')
        for _ in range(8):
            la = [str(K.reseau(s)) for s, _ in K.reseaux(K.analyser(t).get('Dhcp4'), '4')]
            r, ancien = f'192.168.{alea.choice([1, 20, 30, 40])}.0/24', None
            ancien = r if r in la else None
            p = r[:-4]
            neuf = not ancien or alea.random() < .7
            k = {'reseau': r, 'plages': alea.sample([[p + '50', p + '59'], [p + '64', p + '127'], [p + '130', p + '140'], [p + '200', p + '200']], alea.randint(0, 4)),
                 'passerelle': alea.choice(['', p + '1']), 'dns': alea.choice([[], ['192.168.1.2'], ['9.9.9.9', '1.1.1.1']]), 'domaine': alea.choice(['', 'a.lan']), 'duree': alea.choice([None, 600, 7200]),
                 'nom': alea.choice(['', 'Été "x"']), 'vlan': alea.choice([None, 30]), 'carte': 'eth0.30' if r.startswith('192.168.30') and alea.random() < .5 else ''}
            a = changer(t, ancien, neuf=neuf, **k)
            meme_reste(t, a, r, garder=bool(ancien and neuf))
            s, chemin = reseau(a, r)
            assert bool(s) == neuf
            if neuf:
                assert sorted(K.bornes(x['pool']) for x in s['pools']) == sorted(k['plages'])
                assert (K.option(chemin[-1], 'routers', 3) or ['']) == [k['passerelle']] and (K.option(chemin[-1], 'domain-name-servers', 6) or []) == k['dns']
                assert s.get('valid-lifetime') == k['duree'] and s.get('interface', '') == k['carte'] and K.perso(chemin[-1]).get('nom', '') == k['nom']
            t = a
