"""Serveur DHCP de secours : etat affiche, et copie du principal sans rien accepter de dangereux de lui."""
import copy
import ipaddress
import json

import dhcp as H
import pytest
from test_kea import C4, C6, K

ICI = [{'nom': 'lan0', 'vlan': None, 'adresses': ['192.168.1.6/24', '2001:db8:1::6/64'], 'fixes6': ['2001:db8:1::6']}, {'nom': 'lan0.30', 'vlan': 30, 'adresses': ['192.168.30.6/24'], 'fixes6': []}]
SOURCES = {'eth0': ['192.168.1.0/24', '2001:db8:1::/64'], 'eth0.30': ['192.168.30.0/24'], 'eth1': ['10.9.9.0/24']}
VIERGE = '{ "Dhcp4": { // neuf\n  "interfaces-config": { "interfaces": [ ] }, "lease-database": { "type": "memfile" }, "valid-lifetime": 4000, "authoritative": true } }'


def exporte(t=C4, v='4', ecoute=('eth0',)):
    return {'partage': K.partage(K.simple(K.numeroter(t, v), v), v), 'ecoute': list(ecoute), 'cartes': SOURCES}


def ha(a, b, pa='x', pb='x', versions='4'):
    def un(role, etat, partage):
        return None if etat is None else {'versions': {v: {'partage': partage, 'ha': {'role': role, 'etat': etat}} for v in versions}}
    return H.liaison(un('principal', a, pa), un('secours', b, pb))


@pytest.mark.parametrize('a, b, niveau, texte', [
    ('hot-standby', 'hot-standby', 'ok', 'secours est prêt'), (None, None, 'erreur', 'Ni le serveur principal'), (None, 'partner-down', 'alerte', 'a pris le relais'),
    (None, 'hot-standby', 'alerte', 'ne joint pas'), ('muet', 'hot-standby', 'alerte', 'arrêté sur le serveur principal'), ('partner-down', None, 'alerte', 'est seul'), ('hot-standby', 'muet', 'alerte', 'est seul'),
    ('partner-down', 'partner-down', 'erreur', 'port TCP 8067'), ('waiting', 'syncing', 'attente', 'synchronisent'), ('waiting', 'partner-down', 'alerte', 'revient'), ('partner-down', 'ready', 'attente', 'revient'),
    ('terminated', 'hot-standby', 'erreur', 'horloges'), ('muet', 'muet', 'erreur', 'aucun des deux')])
def test_etat(a, b, niveau, texte):
    x = ha(a, b)
    assert x['niveau'] == niveau and texte in x['texte'], x


def test_etat_par_version():
    assert ha('hot-standby', 'hot-standby', 'x', 'y')['a_jour'] is False and ha(None, 'partner-down')['a_jour'] is None
    p, s = ({'versions': {v: {'partage': 'x', 'ha': {'etat': 'hot-standby'}} for v in '46'}} for _ in 'ab')
    del p['versions']['6']                   # Kea IPv6 arrete sur le principal
    s['versions']['6']['ha']['etat'] = 'partner-down'
    x = H.liaison(p, s)
    assert x['niveau'] == 'alerte' and 'IPv4 : le serveur principal répond' in x['texte'] and 'IPv6 : le serveur principal ne répond plus' in x['texte']
    p['versions']['4']['ha'] = None
    assert H.liaison(p, s)['niveau'] == 'erreur'


def test_copie():
    a = K.recopier(VIERGE, '4', exporte(), ICI)
    d = K.simple(a, '4')
    assert d['interfaces-config'] == {'interfaces': ['lan0']} and '// neuf' in a and 'authoritative' not in d
    assert K.empreinte(d, '4') == K.empreinte(K.simple(K.numeroter(C4, '4'), '4'), '4') != K.empreinte(K.simple(VIERGE, '4'), '4')
    assert K.recopier(a, '4', exporte(), ICI) == a


def test_cartes_de_chacun():
    x = exporte(ecoute=['eth0', 'eth0.30', 'eth1', '*'])
    x['partage']['subnet4'].append({'id': 30, 'subnet': '192.168.30.0/24', 'interface': 'eth0.30'})
    d = K.simple(K.recopier(VIERGE, '4', x, ICI), '4')
    assert d['subnet4'][-1]['interface'] == 'lan0.30' and d['interfaces-config']['interfaces'] == ['lan0', 'lan0.30', '*']
    x['partage']['subnet4'][-1]['interface'] = 'eth1'
    with pytest.raises(SystemExit):
        K.recopier(VIERGE, '4', x, ICI)
    x6 = exporte(C6, '6', ['eth0', 'eth0/2001:db8:1::5'])
    assert K.simple(K.recopier(VIERGE.replace('Dhcp4', 'Dhcp6'), '6', x6, ICI), '6')['interfaces-config']['interfaces'] == ['lan0', 'lan0/2001:db8:1::6']


def test_rien_de_dangereux_ne_vient_du_principal():
    x = exporte()
    x['partage'].update({'hooks-libraries': [{'library': '/tmp/pirate.so'}], 'control-socket': {'socket-name': '/tmp/x'}, 'loggers': [{'output': '/etc/cron.d/x'}], 'lease-database': {'name': '/etc/passwd'},
                         'hosts-databases': [{}], 'config-control': {}, 'data-directory': '/etc', 'server-tag': 'x', 'dhcp4o6-port': 5})
    d = K.simple(K.recopier(VIERGE, '4', x, ICI), '4')
    assert not {'hooks-libraries', 'control-socket', 'loggers', 'hosts-databases', 'config-control', 'data-directory', 'server-tag', 'dhcp4o6-port'} & set(d) and d['lease-database'] == {'type': 'memfile'}
    for mauvais in ({}, {**x, 'partage': 3}, {**x, 'cartes': 'eth0'}, {**x, 'ecoute': [3]}, {**x, 'partage': {'subnet4': [{'subnet': '10.0.0.0/8'}]}}, {**x, 'partage': {'subnet4': 'x'}}, {**x, 'partage': {'shared-networks': [3]}}):
        with pytest.raises(SystemExit):
            K.recopier(VIERGE, '4', mauvais, ICI)


@pytest.mark.parametrize('t, v', [(C4, '4'), (C6, '6'), (VIERGE, '4')])
def test_liaison_posee_puis_retiree(monkeypatch, t, v):
    monkeypatch.setattr(K, 'modules', lambda: '/usr/lib/kea/hooks')
    monkeypatch.setattr(K, 'version_kea', lambda v: (2, 2))
    a = K.avec_liaison(t, v, 'principal', '192.168.1.5', '2001:db8:1::6')
    assert K.haute_dispo(K.analyser(a).get(f'Dhcp{v}')) == {'role': 'principal', 'adresses': {'principal': '192.168.1.5', 'secours': '2001:db8:1::6'}}
    assert 'restrict-commands' not in a                # inconnu de Kea 2.2
    K.intact(t, a, v, K.LIAISON)
    assert K.analyser(K.avec_liaison(a, v, 'principal', '192.168.1.5', '2001:db8:1::6')).simple() == K.analyser(a).simple()
    b = K.sans_liaison(a, v)
    assert K.analyser(b).simple() == K.analyser(t).simple() and b.count('//') == t.count('//') and b.count('/*') == t.count('/*')


def test_liaison_reglee_a_la_main():
    t = json.dumps({'Dhcp4': {'hooks-libraries': [{'library': '/x/libdhcp_ha.so', 'parameters': {'high-availability': [{'this-server-name': 'a'}]}}]}})
    assert K.haute_dispo(K.analyser(t).get('Dhcp4'))['role'] == 'autre'
    with pytest.raises(SystemExit):
        K.reliable(K.analyser(t).get('Dhcp4'), '4')


def test_baux_etrangers(monkeypatch):
    neuf = copy.deepcopy(exporte()['partage'])
    ident = next(s['id'] for s in neuf['subnet4'] if ipaddress.ip_address('192.168.1.120') in ipaddress.ip_network(s['subnet'], strict=False))
    e = 'address,subnet_id,expire,valid_lifetime,state\n'
    monkeypatch.setattr(K, 'lire_baux', lambda r, v: ([e + f'192.168.1.120,{ident},9999999999,60,0\n10.0.0.1,9,9999999999,60,0\n10.0.0.2,9,1,60,0\n10.0.0.3,9,9999999999,60,0\n10.0.0.3,9,9999999999,0,0\n'], ''))
    assert K.baux_etrangers(None, '4', neuf) == ['10.0.0.1']
