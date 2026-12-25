import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import dhcp as H

CONF = (Path(__file__).parent / 'dhcpd.conf').read_text()
BAUX = (Path(__file__).parent / 'dhcpd.leases').read_text()
T = 1798000000                            # 22 decembre 2026


def test_config():
    c = H.lire_config(CONF)
    assert c['reservations'] == [{'ip': '192.168.1.20', 'mac': '00:11:22:33:44:55', 'nom': 'nas'},
                                 {'ip': '192.168.1.41', 'mac': 'aa:bb:cc:00:00:01', 'nom': 'tablette-salon'}]
    assert c['plages'] == [['192.168.1.100', '192.168.1.199'], ['192.168.20.50', '192.168.20.50'], ['192.168.20.60', '192.168.20.90']]
    assert c['dns'] == [{'reseau': '192.168.1.0/24', 'serveurs': ['192.168.1.2', '192.168.1.3']},
                        {'reseau': '192.168.20.0/24', 'serveurs': ['192.168.1.2', '9.9.9.9']}]


def test_baux():
    b = {x['ip']: x for x in H.lire_baux(BAUX, T)}
    assert set(b) == {'192.168.1.101', '192.168.1.104', '192.168.1.105'}     # expire et libere exclus
    assert b['192.168.1.101']['nom'] == 'portable-neuf'                       # la derniere entree compte
    assert b['192.168.1.104']['fin'] is None
    assert b['192.168.1.105']['nom'] == 'scriptalert1script'                  # nom choisi par l'appareil : nettoye


def test_alertes():
    c = H.lire_config(CONF)
    a = H.alertes(c, {'nas.exemple.fr': ['192.168.1.20'], 'imp.exemple.fr': ['192.168.1.150'], 'ext.fr': ['8.8.8.8']}, {'192.168.1.2': 'dns1', '192.168.1.3': 'dns2', '2001:db8::1': 'dns1'})
    assert len(a) == 3 and 'imp.exemple.fr' in a[0] and '9.9.9.9' in a[1] and "n'annonce pas dns2" in a[2], a



def test_reservation_dans_une_plage():
    c = H.lire_config('subnet 10.0.0.0 netmask 255.255.255.0 { range 10.0.0.10 10.0.0.90; } host nas { hardware ethernet 00:00:00:00:00:01; fixed-address 10.0.0.20; } host tv { hardware ethernet 00:00:00:00:00:02; fixed-address 10.0.0.21; }')
    a = H.alertes(c, {}, {}, [{'ip': '10.0.0.20', 'mac': '00:00:00:00:00:09', 'nom': 'iphone', 'fin': None}])
    l = H.appareils(c, [{'ip': '10.0.0.20', 'mac': '00:00:00:00:00:09', 'nom': 'iphone', 'fin': None}])
    assert [x['nom'] for x in l] == ['iphone', 'nas', 'tv']
    assert 'utilisée par iphone' in a[0] and a[1]['texte'].startswith('2 adresses') and a[1]['code'] == 'range 10.0.0.10 10.0.0.19;\nrange 10.0.0.22 10.0.0.90;', a
    f = H.sans_reservations
    assert f('10.0.0.10', '10.0.0.20', ['10.0.0.11']) == ['range 10.0.0.10;', 'range 10.0.0.12 10.0.0.20;']
    assert f('10.0.0.10', '10.0.0.12', ['10.0.0.10', '10.0.0.12']) == ['range 10.0.0.11;'] and f('10.0.0.1', '10.0.0.1', ['10.0.0.1']) == []
    # IPv6 : dhcpd exclut lui-meme les adresses reservees
    c6 = H.lire_config('subnet6 2001:db8::/64 { range6 2001:db8::10 2001:db8::90; } host nas { hardware ethernet 00:00:00:00:00:01; fixed-address6 2001:db8::20; }')
    assert H.alertes(c6, {}, {}) == []




def test_alertes_sans_bruit():
    grande = H.lire_config('subnet6 2001:db8:1::/64 { range6 2001:db8:1::/64; } host nas { hardware ethernet 00:00:00:00:00:01; fixed-address6 2001:db8:1::20; }')
    assert H.alertes(grande, {'cloud.fr': ['2001:db8:1::206']}, {}) == []
    pris = H.alertes(grande, {}, {}, [{'ip': '2001:db8:1::20', 'mac': '00:00:00:00:00:09', 'nom': '', 'fin': None}])
    assert len(pris) == 1 and 'conflit' in pris[0]            # un vrai conflit reste signale
    petite = H.lire_config('subnet 10.0.0.0 netmask 255.255.255.0 { range 10.0.0.10 10.0.0.90; }')
    a = H.alertes(petite, {f'n{i}.fr': [f'10.0.0.{20 + i}'] for i in range(8)}, {})
    assert len(a) == 1 and a[0].startswith('8 noms') and a[0].endswith('et 3 autres.'), a


def test_ipv6():
    c = H.lire_config((Path(__file__).parent / 'dhcpd6.conf').read_text())
    assert c['plages'] == [['2001:db8:1::1000', '2001:db8:1::1fff'], ['2001:db8:2::', '2001:db8:2::ffff']]
    assert [(x['ip'], x['mac']) for x in c['reservations']] == [('2001:db8:1::20', '00:11:22:33:44:55'), ('2001:db8:1::21', '02:00:00:00:00:09')]
    b = H.lire_baux6((Path(__file__).parent / 'dhcpd6.leases').read_text(), T)
    assert [(x['ip'], x['mac']) for x in b] == [('2001:db8:1::1abc', '02:00:00:00:01:04'), ('2001:db8:1::1abd', '02:00:00:00:01:05')]
    a = H.alertes(c, {'x.fr': ['2001:db8:1::1005']}, {'2001:db8:1::250': 'dns1', '2001:db8:1::251': 'dns2', '192.168.1.2': 'dns1'}, b)
    assert len(a) == 2 and 'x.fr' in a[0] and '2620:fe::fe' in a[1], a
    # IPv4 et IPv6 du meme appareil sur une seule ligne
    v4 = H.lire_config(CONF)
    l = H.appareils({k: v4[k] + c[k] for k in v4}, [{'ip': '192.168.1.104', 'mac': '02:00:00:00:01:04', 'nom': 'tel', 'fin': None}, *b])
    assert [(x['nom'], x['ip'], [i['ip'] for i in x['ip6']]) for x in l] == [
        ('nas', '192.168.1.20', ['2001:db8:1::20']), ('tablette-salon', '192.168.1.41', []), ('tel', '192.168.1.104', ['2001:db8:1::1abc']),
        ('cam', '', ['2001:db8:1::21']), ('', '', ['2001:db8:1::1abd'])], l


def test_texte_abime():
    for t in ('', '}}}', 'subnet {', 'lease 1.2.3.4 {', 'host "x', 'range;', 'subnet a netmask b { range 1 2; }', '{ }', 'host { }', 'subnet6 x { range6 y; }', 'subnet 1.2.3.4 { }', 'ia-na "" { iaaddr x { } }', 'host a { host-identifier; }'):
        H.lire_config(t)
        H.lire_baux(t)
        H.lire_baux6(t)


def test_reseaux_et_plages():
    c = {'plages': [['192.168.1.100', '192.168.1.199'], ['2001:db8:1::10', '2001:db8:1::20'], ['10.0.0.5', '10.0.0.5']],
         'dns': [{'reseau': '192.168.1.0/24', 'serveurs': ['192.168.1.2']}, {'reseau': '2001:db8:1::/64', 'serveurs': []}, {'reseau': '192.168.20.0/24', 'serveurs': []}]}
    assert [(r['reseau'], r['plages']) for r in H.reseaux(c)] == [('192.168.1.0/24', [['192.168.1.100', '192.168.1.199']]), ('2001:db8:1::/64', [['2001:db8:1::10', '2001:db8:1::20']]), ('192.168.20.0/24', [])]


def test_occupation_des_plages():
    baux = [{'ip': f'192.168.1.{i}'} for i in range(100, 109)] + [{'ip': '192.168.1.200'}, {'ip': '2001:db8::1005'}]
    c = {'plages': [['192.168.1.100', '192.168.1.109'], ['192.168.2.1', '192.168.2.100'], ['2001:db8::1000', '2001:db8::1fff'], ['2001:db8:1::', '2001:db8:1::ffff:ffff:ffff'], ['192.168.1.109', '192.168.1.100']],
         'reservations': [{'ip': '192.168.1.100'}, {'ip': '192.168.2.7'}, {'ip': '192.168.3.1'}]}
    p = H.occupation(c, baux)
    assert [(x['pris'], x['total'], bool(x['texte'])) for x in p] == [(9, 10, True), (1, 100, False), (1, 4096, False), (0, None, False)]
    assert 'presque pleine : 9 adresses prises sur 10' in p[0]['texte']
    c['reservations'].append({'ip': '192.168.1.109'})
    assert 'est pleine' in H.occupation(c, baux)[0]['texte']
    assert [x['debut'] for x in H.occupation(c, baux, ['4'])] == ['2001:db8::1000', '2001:db8:1::']
