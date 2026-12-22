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
    a = H.alertes(c, {'nas.exemple.fr': ['192.168.1.20'], 'imp.exemple.fr': ['192.168.1.150'], 'ext.fr': ['8.8.8.8']}, {'dns1': '192.168.1.2', 'dns2': '192.168.1.3'})
    assert len(a) == 3 and 'imp.exemple.fr' in a[0] and '9.9.9.9' in a[1] and "n'annonce pas dns2" in a[2], a



def test_reservation_dans_une_plage():
    c = H.lire_config('subnet 10.0.0.0 netmask 255.255.255.0 { range 10.0.0.10 10.0.0.90; } host nas { hardware ethernet 00:00:00:00:00:01; fixed-address 10.0.0.20; } host tv { hardware ethernet 00:00:00:00:00:02; fixed-address 10.0.0.21; }')
    a = H.alertes(c, {}, {}, [{'ip': '10.0.0.20', 'mac': '00:00:00:00:00:09', 'nom': 'iphone', 'fin': None}])
    l = H.appareils(c, [{'ip': '10.0.0.20', 'mac': '00:00:00:00:00:09', 'nom': 'iphone', 'fin': None}])
    assert [x['nom'] for x in l] == ['iphone', 'nas', 'tv']
    assert 'utilisée par iphone' in a[0] and '10.0.0.21' in a[1], a


def test_texte_abime():
    for t in ('', '}}}', 'subnet {', 'lease 1.2.3.4 {', 'host "x', 'range;', 'subnet a netmask b { range 1 2; }', '{ }', 'host { }'):
        H.lire_config(t)
        H.lire_baux(t)
