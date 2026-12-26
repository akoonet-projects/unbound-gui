import importlib.machinery
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ICI.parent / 'app'))
import dhcp as H  # noqa: E402

c = importlib.machinery.SourceFileLoader('agent_kea', str(ICI.parent / 'server/keabound-gui-kea'))
K = importlib.util.module_from_spec(importlib.util.spec_from_loader('agent_kea', c))
c.exec_module(K)

C4, C6 = (ICI / 'kea-dhcp4.conf').read_text(), (ICI / 'kea-dhcp6.conf').read_text()
T = 1798000000


def neuf(ip, mac='', nom='', duid='', v='4'):
    return K.valider({'ip': ip, 'mac': mac, 'nom': nom, 'duid': duid}, v)


def rsv(t, v='4'):
    r = K.analyser(t).get(f'Dhcp{v}')
    return [(K.ips(x, v), x.simple().get('hostname')) for x, _ in K.reservations(r, v)]


def pareil(a, b):
    return K.sans_reservations(K.analyser(a).simple()) == K.sans_reservations(K.analyser(b).simple())


def test_ajout_modification_suppression():
    a = K.changer(C4, '4', None, neuf('192.168.1.150', '02:00:00:00:00:01', 'tele'))
    assert rsv(a)[-1] == (['192.168.1.150'], 'tele') and len(rsv(a)) == 3 and pareil(a, C4)
    for commentaire in ('// Exemple', '# baux', '// Le serveur de fichiers', '/* mot de passe'):
        assert commentaire in a
    b = K.changer(a, '4', '192.168.1.41', neuf('192.168.1.42', 'aa:bb:cc:00:00:01', 'tablette2'))
    x = K.reservations(K.analyser(b).get('Dhcp4'), '4')[1][0].simple()
    assert x['ip-address'] == '192.168.1.42' and x['option-data'][0]['data'] == 'tablette-salon'      # le reste est garde
    for i in ('192.168.1.42', '192.168.1.20', '192.168.1.150'):
        b = K.changer(b, '4', i, None)
    assert rsv(b) == [] and pareil(b, C4)
    assert rsv(K.changer(b, '4', None, neuf('192.168.1.9', '02:00:00:00:00:09'))) == [(['192.168.1.9'], None)]


def test_reseau_sans_reservation_et_changement_de_reseau():
    a = K.changer(C4, '4', None, neuf('192.168.20.70', '02:00:00:00:00:01', 'ampoule'))
    assert rsv(a)[-1] == (['192.168.20.70'], 'ampoule') and pareil(a, C4)
    b = K.changer(a, '4', '192.168.1.20', neuf('192.168.20.71', '00:11:22:33:44:55', 'nas'))
    assert [i for i, _ in rsv(b)] == [['192.168.1.41'], ['192.168.20.70'], ['192.168.20.71']] and pareil(b, C4)


@pytest.mark.parametrize('ancien, n', [
    (None, ('192.168.1.20', '02:00:00:00:00:01')),           # adresse deja reservee
    (None, ('192.168.1.21', '00:11:22:33:44:55')),           # appareil deja reserve
    ('192.168.1.41', ('192.168.1.20', 'aa:bb:cc:00:00:01')),
    (None, ('10.0.0.1', '02:00:00:00:00:01')),               # hors des reseaux
    (None, ('192.168.1.255', '02:00:00:00:00:01')),
    (None, ('192.168.1.0', '02:00:00:00:00:01')),
    (None, ('192.168.1.21', '')),                            # sans identifiant
    ('192.168.1.99', ('192.168.1.98', '02:00:00:00:00:01')),
])
def test_refus(ancien, n, capsys):
    with pytest.raises(SystemExit):
        K.changer(C4, '4', ancien, neuf(*n))


@pytest.mark.parametrize('x', [
    {'ip': '192.168.1.9%a'}, {'ip': '2001:db8::1'}, {'ip': '192.168.1.9', 'mac': '02:00:00:00:00:01", "x": "'}, {'ip': '192.168.1.9', 'nom': 'a"b'},
    {'ip': '192.168.1.9', 'nom': 'a\n'}, {'ip': '192.168.1.9', 'nom': 'x' * 64}, {'ip': ['192.168.1.9']}, 'x', None])
def test_saisie_refusee(x):
    with pytest.raises(SystemExit):
        if isinstance(x, dict) and x.get('nom') == 'a\n':
            x = {**x, 'nom': 'a\nb'}
        K.valider(x, '4')


def test_ipv6():
    a = K.changer(C6, '6', '2001:db8:1::20', neuf('2001:db8:1::30', nom='nas2', v='6'))
    assert rsv(a, '6') == [(['2001:db8:1::30', '2001:db8:1::21'], 'nas2')]
    a = K.changer(a, '6', '2001:db8:1::30', None)
    assert rsv(a, '6') == [(['2001:db8:1::21'], 'nas2')]
    assert rsv(K.changer(a, '6', '2001:db8:1::21', None), '6') == []
    b = K.changer(C6, '6', None, neuf('2001:db8:1::40', '02:00:00:00:00:01', 'tel', '00:04:aa:bb', '6'))
    x = K.reservations(K.analyser(b).get('Dhcp6'), '6')[1][0].simple()
    assert x == {'duid': '00:04:aa:bb', 'hostname': 'tel', 'ip-addresses': ['2001:db8:1::40']} and pareil(b, C6)


def test_reglages_de_kea():
    for avant, apres in (('"valid-lifetime": 86400', '"reservations-in-subnet": false'), ('"valid-lifetime": 86400', '"host-reservation-identifiers": [ "duid" ]'),
                         ('"valid-lifetime": 86400', '"reservations-out-of-pool": true')):
        with pytest.raises(SystemExit):
            K.changer(C4.replace(avant, apres), '4', None, neuf('192.168.1.150', '02:00:00:00:00:01'))


def test_json_abime():
    for t in ('', '{', '{"a"}', '{"a":1 "b":2}', '{"a":1,"a":2}', '[1 2]', '{"a":1} x', '[' * 100, '"\\q"', '{"a":tru}'):
        with pytest.raises(ValueError):
            K.analyser(t)
    assert K.analyser('{"a": [1, 2,], // x\n "b": "//#", }').simple() == {'a': [1, 2], 'b': '//#'}


def test_lecture(monkeypatch, tmp_path, capsys):
    (tmp_path / 'b4.2').write_text('address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state,user_context,pool_id\n'
                                   f'192.168.1.101,02:00:00:00:00:01,,3600,{T + 9},1,0,0,vieux,0,,0\n192.168.1.102,02:00:00:00:00:02,,3600,{T + 9},1,0,0,rendu,0,,0\n')
    (tmp_path / 'b4').write_text('address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state,user_context,pool_id\n'
                                 f'192.168.1.101,02:00:00:00:00:01,,3600,{T + 99},1,0,0,neuf&#x2c<b>,0,,0\n192.168.1.102,02:00:00:00:00:02,,0,{T + 9},1,0,0,rendu,0,,0\n'
                                 f'192.168.1.103,02:00:00:00:00:03,,3600,{T - 9},1,0,0,expire,0,,0\n192.168.1.104,,,3600,{T + 9},1,0,0,refuse,1,,0\n192.168.1.105,02:00:00:00:00:05,,4294967295,0,1,0,0,,0,,0\n\x00,,\n')
    (tmp_path / 'b6').write_text('address,duid,valid_lifetime,expire,subnet_id,pref_lifetime,lease_type,iaid,prefix_len,fqdn_fwd,fqdn_rev,hostname,hwaddr,state\n'
                                 f'2001:db8:1::1abc,00:04:01:02,3600,{T + 9},1,0,0,1,128,0,0,,02:00:00:00:00:01,0\n2001:db8:2::,00:04:01:03,3600,{T + 9},1,0,2,1,64,0,0,,,0\n')
    for v, t in (('4', C4), ('6', C6)):
        (tmp_path / f'c{v}').write_text(t.replace(f'/var/lib/kea/kea-leases{v}.csv', str(tmp_path / f'b{v}')))
    monkeypatch.setattr(K, 'versions', lambda: {v: {'conf': str(tmp_path / f'c{v}')} for v in '46'})
    K.lire()
    sortie = capsys.readouterr().out
    assert 'secret-a-cacher' not in sortie
    conf, baux, notes, droits = H.lire_kea(json.loads(sortie), T)
    assert conf['plages'] == [['192.168.1.100', '192.168.1.199'], ['192.168.20.64', '192.168.20.127'], ['2001:db8:1::1000', '2001:db8:1::1fff']]
    assert conf['dns'] == [{'reseau': '192.168.1.0/24', 'serveurs': ['192.168.1.2', '192.168.1.3']}, {'reseau': '192.168.20.0/24', 'serveurs': ['192.168.1.2', '9.9.9.9']},
                           {'reseau': '2001:db8:1::/64', 'serveurs': ['2001:db8:1::250']}]
    assert [(b['ip'], b['nom'], b['fin']) for b in baux] == [('192.168.1.101', 'neufb', T + 99), ('192.168.1.105', '', None), ('2001:db8:1::1abc', '', T + 9)]
    assert not notes and set(droits) == {'4', '6'}
    l = H.appareils(conf, baux)
    assert [(x['ip'], x['nom'], [i['ip'] for i in x['ip6']]) for x in l] == [
        ('192.168.1.20', 'nas', ['2001:db8:1::20', '2001:db8:1::21']), ('192.168.1.41', 'tablette', []), ('192.168.1.101', 'neufb', ['2001:db8:1::1abc']), ('192.168.1.105', '', [])]
    a = H.alertes({**conf, 'reservations': [*conf['reservations'], {'ip': '192.168.1.150', 'mac': 'x', 'nom': 'y'}]}, {'x.fr': ['192.168.1.160']}, {}, baux, True)
    assert len(a) == 1 and 'Réservez-la' in a[0]       # une reservation dans une plage n'est pas un probleme pour Kea


def test_fichiers_inclus(monkeypatch, tmp_path):
    (tmp_path / 'r').write_text('{ "hw-address": "02:00:00:00:00:01", "ip-address": "192.168.1.9" }')
    (tmp_path / 'c').write_text(f'{{ "Dhcp4": {{ "subnet4": [ {{ "subnet": "192.168.1.0/24", "reservations": [ <?include "{tmp_path}/r"?> ] }} ] }} }}')
    _, n, raison = K.charger('4', {'conf': str(tmp_path / 'c')})
    assert raison and K.ips(K.reservations(n, '4')[0][0], '4') == ['192.168.1.9']


def test_kea_arrete_apres_rechargement(monkeypatch, tmp_path, capsys):
    """Si Kea s'arrete, l'ancien fichier revient."""
    f = tmp_path / 'c4'
    f.write_text(C4)
    monkeypatch.setattr(K, 'SAUVE', str(tmp_path / 'sauve'))
    monkeypatch.setattr(K, 'versions', lambda: {'4': {'conf': str(f), 'pid': 0}})
    monkeypatch.setattr(K, 'verifier', lambda *a: '')
    monkeypatch.setattr(K.subprocess, 'run', lambda *a, **k: None)
    vrai = open
    monkeypatch.setattr(K, 'open', lambda n, *a, **k: vrai(tmp_path / 'verrou' if n == '/run/keabound-gui-dhcp.lock' else n, *a, **k), raising=False)
    demande = {'sha': {'4': K.hashlib.sha256(C4.encode()).hexdigest()}, 'changements': [{'version': '4', 'ancien': '192.168.1.20', 'neuf': None}]}
    for reussi in (False, True):
        monkeypatch.setattr(K, 'recharger', lambda s, r=reussi: r)
        monkeypatch.setattr(K.sys, 'stdin', type('S', (), {'buffer': io.BytesIO(json.dumps(demande).encode()), 'isatty': lambda s: False})())
        if reussi:
            K.modifier()
            assert 'nas' not in f.read_text()
        else:
            with pytest.raises(SystemExit):
                K.modifier()
            assert f.read_text() == C4
    assert not list(tmp_path.glob('.unbound-gui-*'))
