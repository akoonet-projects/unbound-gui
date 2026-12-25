"""Plan d'adressage, fiches, nouveaux appareils, noms automatiques et reveil."""
import ipaddress
import json
import subprocess
from pathlib import Path

import plan as N
import pytest
import regles as R
from test_pause import DEPART, post, serveurs  # noqa: F401
from test_securite import A, ouvrir

MACS = ['00:11:22:33:44:%02x' % i for i in range(9)]
RESERVES = [{'ip': '192.168.1.20', 'mac': MACS[0], 'nom': 'Serveur Photos'}, {'ip': '2001:db8:1::20', 'mac': MACS[0], 'nom': 'photos'}, {'ip': '192.168.1.21', 'mac': MACS[1], 'nom': 'nas'},
            {'ip': '192.168.1.22', 'mac': MACS[2], 'nom': ''}, {'ip': '192.168.9.5', 'mac': MACS[3], 'nom': 'ailleurs'}]


@pytest.fixture
def reseau(serveurs, monkeypatch):  # noqa: F811
    d = {'type': 'kea', 'reseaux': [{'v': '4', 'reseau': '192.168.1.0/24', 'nom': 'Maison', 'plages': [['192.168.1.100', '192.168.1.199']], 'propre': {'passerelle': ['192.168.1.1']}},
                                    {'v': '6', 'reseau': '2001:db8:1::/64', 'nom': '', 'plages': []}],
         'reservations': [dict(x) for x in RESERVES], 'baux': [{'ip': '192.168.1.100', 'mac': MACS[4], 'nom': 'tel', 'fin': 9e9, 'duid': ''}], 'droits': {'4': 'x'}, 'erreur': '', 'lu_ici': False}
    monkeypatch.setattr(A, 'lire_plan_dhcp', lambda: d)
    A.ecrire_json('dhcp.json', {'hote': '192.0.2.5', 'port': 22})
    (A.DATA / 'inventaire.json').unlink(missing_ok=True)
    A.AUTO.update(erreur='', laisses=[])
    yield d, serveurs[0]
    for f in ('dhcp.json', 'inventaire.json'):
        (A.DATA / f).unlink(missing_ok=True)


# ---------- noms automatiques ----------

def test_bloc_a_part():
    manuel = 'server:\n   local-zone: "nas.lan" redirect\n   local-data: "nas.lan A 192.168.1.9"\n   local-data-ptr: "192.168.1.21 nas"\n'
    t = N.assembler(manuel, {'nas.lan': ['192.168.1.20'], 'tv.lan': ['192.168.1.21', '2001:db8::21']})
    assert N.separer(t) == (manuel, {'tv.lan': ['192.168.1.21', '2001:db8::21']})      # le nom ecrit a la main l'emporte
    assert 'local-data-ptr: "192.168.1.21 tv.lan"' not in t and 'local-data-ptr: "2001:db8::21 tv.lan"' in t
    t2 = N.sur_manuel(t, lambda x: R.definir_nom(x, None, 'a.lan', ['192.168.1.3'], [], False, True))
    assert N.separer(t2)[1] == N.separer(t)[1] and 'a.lan' in N.separer(t2)[0] and t2.count(N.DEBUT) == 1
    assert N.assembler(manuel, {}) == manuel == N.separer(manuel)[0]
    R.controler_fichier(t)


def test_noms_suivent_les_reservations(reseau):
    d, s = reseau
    c, j = ouvrir()
    r = post(c, j, 'noms-auto', domaines={'192.168.1.0/24': 'Maison.lan', '2001:db8:1::/64': ''})
    assert r.status_code == 200, r.text
    x = c.get('/api/tout').json
    auto = {n['nom']: n['a'] + n['aaaa'] for n in x['noms'] if n['auto']}
    assert auto == {'serveur-photos.maison.lan': ['192.168.1.20'], 'photos.maison.lan': ['2001:db8:1::20'], 'nas.maison.lan': ['192.168.1.21']}
    assert [n['nom'] for n in x['noms'] if not n['auto']] == ['nas.lan'] and sum(p['auto'] for p in x['ptr']) == 3 and x['ecart'] is None
    assert [l['raison'] for l in c.get('/api/noms-auto').json['laisses']] == ["La réservation n'a pas de nom"]
    # changement d'adresse, suppression, puis nom ajoute a la main : la liste suit
    d['reservations'][2]['ip'] = '192.168.1.30'
    del d['reservations'][:2]
    A.mettre_a_jour_noms(d)
    assert N.separer(s['dns1']['a'])[1] == {'nas.maison.lan': ['192.168.1.30']} == N.separer(s['dns2']['a'])[1]
    assert post(c, j, 'nom', nom='nas.maison.lan', a=['192.168.1.99'], aaaa=[], sous_domaines=False, inverse=True).status_code == 200
    assert N.separer(s['dns1']['a'])[1] == {}
    A.mettre_a_jour_noms(d)
    assert A.AUTO['laisses'][-1]['raison'] == 'Ce nom existe déjà dans les noms locaux'
    # plus aucun domaine : le fichier redevient celui d'avant, sans bloc
    post(c, j, 'nom/supprimer', nom='nas.maison.lan')
    A.mettre_a_jour_noms(d)
    assert post(c, j, 'noms-auto', domaines={}).status_code == 200 and R._finir(s['dns1']['a'].splitlines()) == R._finir(DEPART['a'].splitlines())


def test_dhcp_muet_ne_supprime_rien(reseau):
    d, s = reseau
    c, j = ouvrir()
    post(c, j, 'noms-auto', domaines={'192.168.1.0/24': 'maison.lan', '2001:db8:1::/64': 'maison.lan'})
    avant = s['dns1']['a']
    A.mettre_a_jour_noms({**d, 'erreur': 'muet', 'reservations': [], 'reseaux': []})
    assert s['dns1']['a'] == avant and A.AUTO['erreur'] == 'muet'
    A.mettre_a_jour_noms({**d, 'reservations': [], 'reseaux': d['reseaux'][1:]})      # Kea IPv4 arrete : ses noms restent
    assert set(N.separer(s['dns1']['a'])[1]) == {'serveur-photos.maison.lan', 'nas.maison.lan'}


def test_noms_refuses(reseau):
    c, j = ouvrir()
    for x in ({'192.168.1.0/24': 'pas valide !'}, {'zzz': 'lan'}, {'192.168.1.0/24': 'a"\nserver:'}):
        assert post(c, j, 'noms-auto', domaines=x).status_code == 409
    voulus, laisses = N.noms_voulus([{'ip': '10.0.0.1', 'mac': MACS[0], 'nom': 'x"\nlocal-zone: "a" static'}, {'ip': '10.0.0.2', 'mac': MACS[1], 'nom': 'Télé'}, {'ip': '10.0.0.3', 'mac': MACS[2], 'nom': 'tele'}, {'ip': '10.0.0.4', 'mac': MACS[3], 'nom': '-'}],
                                    {'10.0.0.0/24': 'lan'})
    assert voulus == {'x-local-zone-a-static.lan': ['10.0.0.1'], 'tele.lan': ['10.0.0.2']} and len(laisses) == 2
    assert N.noms_voulus([{'ip': '10.0.0.1', 'mac': '', 'nom': 'a'}], {'10.0.0.0/24': 'pub.example'}, {'pub.example'})[0] == {}


# ---------- fiches et nouveaux appareils ----------

def test_nouveaux_appareils(reseau):
    d, _ = reseau
    c, j = ouvrir()
    assert all(f['connu'] for f in c.get('/api/plan').json['fiches'])      # la premiere fois, rien n'est nouveau
    d['baux'] += [{'ip': '192.168.1.101', 'mac': MACS[5], 'nom': 'inconnu', 'fin': 9e9, 'duid': ''}, {'ip': '192.168.1.21', 'mac': MACS[1], 'nom': 'nas', 'fin': 9e9, 'duid': ''}]
    x = {f['id']: f for f in c.get('/api/plan').json['fiches']}
    assert [k for k, f in x.items() if not f['connu']] == [MACS[5]] and x[MACS[5]]['nom_vu'] == 'inconnu' and c.get('/api/tout').json['nouveaux'] == 1
    post(c, j, 'plan/connus', ajouter=[MACS[5], 'absent'])
    assert c.get('/api/tout').json['nouveaux'] == 0


def test_oubli_et_ecritures():
    inv = {'reseaux': {}, 'fiches': {}, 'domaines': {}, 'depart': 0}
    baux = [{'ip': '10.0.0.1', 'mac': MACS[0], 'nom': 'a'}, {'ip': '10.0.0.2', 'mac': MACS[1], 'nom': 'b'}, {'ip': '10.0.0.3', 'mac': '', 'nom': 'sans'}]
    assert N.observer(inv, [], baux, 7200) and not N.observer(inv, [], baux, 7300)      # pas d'ecriture a chaque passage
    assert N.observer(inv, [], baux, 11000)
    inv['fiches'][MACS[1]]['notes'] = 'garder'
    assert N.observer(inv, [], [], 11000 + N.OUBLI + 1) and list(inv['fiches']) == [MACS[1]]


def test_fiches(reseau):
    c, j = ouvrir()
    c.get('/api/plan')
    r = post(c, j, 'plan/fiche', nom='Imprimante', ip='192.168.1.50', lieu='Bureau')
    ident = r.json['id']
    assert r.status_code == 200 and ':' not in ident
    assert post(c, j, 'plan/fiche', nom='x', ip='192.168.1.50').status_code == 409      # deja sur une autre fiche
    # l'adresse MAC donnee ensuite est celle d'un appareil deja vu : une seule fiche reste
    r = post(c, j, 'plan/fiche', id=ident, nom='Imprimante', ip='192.168.1.50', lieu='Bureau', mac=MACS[4].replace(':', '-').upper())
    x = {f['id']: f for f in c.get('/api/plan').json['fiches']}
    assert r.json['id'] == MACS[4] and ident not in x and x[MACS[4]]['lieu'] == 'Bureau' and x[MACS[4]]['vu'] == '192.168.1.100'
    for mauvais in ({'nom': 'x'}, {'mac': 'zz', 'nom': 'x'}, {'ip': '1.2.3', 'nom': 'x'}, {'mac': MACS[7], 'nom': 'x' * 81}, {'id': 'absent', 'mac': MACS[7]}):
        assert post(c, j, 'plan/fiche', **mauvais).status_code == 409, mauvais
    assert post(c, j, 'plan/fiche', id=MACS[4], supprimer=True).status_code == 200


# ---------- plan ----------

def test_plan(reseau):
    d, _ = reseau
    c, j = ouvrir()
    for x in ({'reseau': '10.20.0.0/22', 'nom': 'Atelier', 'site': 'Lyon', 'vlan': '20', 'passerelle': '10.20.0.1'}, {'reseau': '192.168.1.0/24', 'ancien': '192.168.1.0/24', 'site': 'Siège'}):
        assert post(c, j, 'plan/reseau', **x).status_code == 200
    d['baux'].append({'ip': '192.168.1.21', 'mac': MACS[8], 'nom': 'intrus', 'fin': None, 'duid': ''})
    post(c, j, 'plan/fiche', nom='Automate', ip='10.20.1.7', notes='panneau')
    p = c.get('/api/plan').json
    r = {x['reseau']: x for x in p['reseaux']}
    assert list(r) == ['10.20.0.0/22', '192.168.1.0/24', '2001:db8:1::/64']
    assert r['10.20.0.0/22']['pris'] == 2 and not r['10.20.0.0/22']['dhcp'] and r['192.168.1.0/24']['site'] == 'Siège' and r['192.168.1.0/24']['nom'] == 'Maison' and r['192.168.1.0/24']['passerelle'] == '192.168.1.1'
    a = {x['ip']: x for x in p['adresses']}
    assert a['192.168.1.21']['conflit'] == 'Réservée à nas, mais utilisée par intrus' and a['192.168.1.1']['role'] == 'passerelle' and a['10.20.1.7']['nom'] == 'Automate' and '192.168.9.5' not in a


@pytest.mark.parametrize('x', [{'reseau': '10.0.0.0/8'}, {'reseau': '192.168.1.0/25'}, {'reseau': '192.168.0.0/16'}, {'reseau': 'x'}, {'reseau': '10.1.0.0/24', 'vlan': '5000'}, {'reseau': '10.1.0.0/24', 'passerelle': '10.2.0.1'},
                               {'reseau': '10.1.0.1/24'}, {'reseau': '10.1.0.0/24', 'ancien': '192.168.1.0/24'}])
def test_reseaux_refuses(reseau, x):
    c, j = ouvrir()
    assert post(c, j, 'plan/reseau', **x).status_code == 409


def test_fabricants():
    assert 'Raspberry Pi' in N.fabricant('b8:27:eb:00:00:01') and N.fabricant('02:11:22:33:44:55') == '' and N.aleatoire('da:a1:19:00:00:01') and not N.aleatoire('00:11:22:33:44:55')
    assert len(N.fabricants()) > 30000


# ---------- reveil ----------

def test_reveil(reseau, monkeypatch):
    vus, reponses = [], {'unboundgui': b'absent\n', 'unboundgui-dhcp': b'direct eth0\n'}

    def ssh_vers(s, compte, commande, entree=b''):
        vus.append(commande)
        r = reponses[compte]
        if isinstance(r, Exception):
            raise r
        return b'route\n' if commande.endswith(' route') else r
    monkeypatch.setattr(A, 'ssh_vers', ssh_vers)
    c, j = ouvrir()
    x = {'mac': '00-11-22-33-44-55', 'reseau': '192.168.1.0/24'}
    assert post(c, j, 'plan/reveiller', **x).json == {'par': ['DHCP'], 'direct': True} and set(vus) == {'reveiller 00:11:22:33:44:55 192.168.1.0/24'}
    reponses['unboundgui-dhcp'] = b'absent\n'
    assert post(c, j, 'plan/reveiller', **x).json['direct'] is False
    reponses['unboundgui-dhcp'] = A.Rejet('Commande refusee', 1)
    assert 'mettre à jour' in post(c, j, 'plan/reveiller', **x).json['erreur']
    for y in ({'mac': 'x', 'reseau': '192.168.1.0/24'}, {'mac': MACS[0], 'reseau': '; id'}, {'mac': MACS[0], 'reseau': '2001:db8::/64'}):
        assert post(c, j, 'plan/reveiller', **y).status_code == 409


@pytest.mark.parametrize('agent', ['unbound-gui-agent', 'unbound-gui-dhcp-agent'])
def test_agent_reveil(agent):
    code = (Path(A.AGENTS) / agent).read_text()
    assert code.split('reveiller() {')[1].split('\n}\n')[0] == (Path(A.AGENTS) / 'unbound-gui-agent').read_text().split('reveiller() {')[1].split('\n}\n')[0]
    def lancer(x):
        return subprocess.run(['bash', A.AGENTS / agent, x], capture_output=True, text=True)
    for abus in ('reveiller', 'reveiller 00:11:22:33:44:55 $(id)', 'reveiller 00:11:22:33:44:55 10.0.0.0/24 route x', "reveiller 00:11:22:33:44:5' 10.0.0.0/24", 'reveiller 00:11:22:33:44:55 10.0.0.0/24;id', 'reveiller 00:11:22:33:44:55 10.0.0.0/24 autre'):
        assert lancer(abus).returncode and 'uid=' not in lancer(abus).stdout, abus
    cartes = [ipaddress.ip_interface(x['local'] + '/' + str(x['prefixlen'])) for i in json.loads(subprocess.run(['ip', '-j', '-4', 'addr'], capture_output=True, text=True).stdout or '[]') for x in i.get('addr_info', []) if x.get('broadcast') and x.get('scope') == 'global' and x['prefixlen'] <= 30]
    if cartes:
        assert lancer(f'reveiller 00:11:22:33:44:55 {cartes[0].network}').stdout.startswith('direct ')
    assert lancer('reveiller 00:11:22:33:44:55 203.0.113.0/24').stdout.strip() == 'absent'
