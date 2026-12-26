"""Droits des utilisateurs : ce sont ceux du serveur qui comptent, pas les boutons masques."""
import json

import pytest
from test_securite import MDP, A, ouvrir

AUTRE = 'autre-mot-de-passe'
LIBRES = {'connexion', 'deconnexion', 'changer_mdp', 'tout', 'etat'}


@pytest.fixture(autouse=True)
def vide():
    A.ECHECS.clear()
    A.ecrire_json('utilisateurs.json', {})
    yield
    A.ecrire_json('utilisateurs.json', {})


@pytest.fixture
def muettes(monkeypatch):
    """Remplace les actions par des bouchons : seul le controle des droits est teste."""
    for ep in list(A.app.view_functions):
        if ep not in ('connexion', 'static'):
            monkeypatch.setitem(A.app.view_functions, ep, lambda **k: ('ok', 200))


def creer(nom, role, pages=(), **k):
    c, j = ouvrir()
    return c.post('/api/utilisateur', headers={'X-Jeton': j}, json={'nom': nom, 'mot_de_passe': AUTRE, 'role': role, 'pages': list(pages), **k})


def entrer(nom, mdp=AUTRE):
    c = A.app.test_client()
    r = c.post('/api/connexion', json={'nom': nom, 'mot_de_passe': mdp})
    return c, r.json.get('jeton', ''), r.status_code


def routes():
    return [(m, r.rule.replace('<i>', '1').replace('<jeton>', 'x'), r.endpoint) for r in A.app.url_map.iter_rules() if r.rule.startswith('/api/')
            for m in r.methods & {'GET', 'POST'}]


def permises(c, j):
    """-> les routes que ce compte peut appeler, d'apres les reponses du serveur"""
    ok = set()
    for m, url, ep in routes():
        if ep == 'connexion':
            continue
        r = c.open(url, method=m, json={} if m == 'POST' else None, headers={'X-Jeton': j})
        assert r.status_code in (200, 403), (url, r.status_code)
        if r.status_code == 200:
            ok.add((m, ep))
    return ok


def test_toute_route_a_sa_regle():
    assert {ep for _, _, ep in routes()} - {'connexion'} == set(A.ACCES)
    for niveau, pages in A.ACCES.values():
        assert niveau in (A.LIRE, A.ECRIRE, A.ADMIN) and set(pages) <= set(A.PAGES)
    for m, url, ep in routes():
        if ep != 'connexion' and m == 'POST' and ep not in LIBRES:
            assert A.ACCES[ep][0] != A.LIRE, f'{url} modifie, mais un compte en lecture y aurait droit'


def test_route_oubliee(muettes, monkeypatch):
    monkeypatch.delitem(A.ACCES, 'stats')
    c, j = ouvrir()
    assert c.get('/api/stats').status_code == 403


def test_administrateur(muettes):
    toutes = {(m, ep) for m, _, ep in routes() if ep != 'connexion'}
    assert permises(*ouvrir()) == toutes
    assert creer('chef', 'admin').status_code == 200


def test_lecture_ne_modifie_rien(muettes, monkeypatch):
    A.ecrire_json('utilisateurs.json', {'lea': {'mdp': A.empreinte_de(AUTRE), 'role': 'lecture', 'pages': list(A.PAGES)}})
    c, j, _ = entrer('lea')
    ok = permises(c, j)
    assert {ep for m, ep in ok if m == 'POST'} == {'changer_mdp', 'deconnexion'}
    assert {ep for m, ep in ok if m == 'GET'} == {ep for m, _, ep in routes() if m == 'GET'} - {'utilisateurs', 'agents', 'paquets', 'acces', 'acces_dns', 'interface'}


TOUJOURS = {('GET', 'tout'), ('GET', 'etat'), ('POST', 'changer_mdp'), ('POST', 'deconnexion')}
UNE_PAGE = {
    'noms': {('POST', 'nom'), ('POST', 'nom_supprimer')},
    'inverse': {('POST', 'ptr')},
    'dhcp': {('GET', 'dhcp'), ('POST', 'dhcp_reservation')},
    'plan': {('GET', 'plan'), ('POST', 'plan_fiche'), ('POST', 'plan_reseau'), ('POST', 'plan_connus'), ('POST', 'plan_ping'), ('POST', 'reveiller')},
    'blacklist': {('GET', 'catalogue'), ('POST', 'pause'), ('POST', 'blocage'), ('POST', 'source'), ('POST', 'sources_actualiser')},
    'zones': {('POST', 'zone'), ('POST', 'zone_supprimer')},
    'reseaux': {('POST', 'reseau'), ('POST', 'reseau_supprimer')},
    'tester': {('GET', 'tester')},
    'stats': {('GET', 'stats'), ('GET', 'activite')},
    'sites': {('GET', 'sites'), ('GET', 'sites_appareils'), ('GET', 'sites_domaine'), ('GET', 'sites_listes')},
    'historique': {('GET', 'historique')},
    'serveurs': {('GET', 'racine'), ('POST', 'racine_agir'), ('POST', 'redemarrer'), ('POST', 'dhcp_service')},
}


@pytest.mark.parametrize('role', ['lecture', 'ecriture'])
@pytest.mark.parametrize('page', A.PAGES)
def test_une_seule_page(muettes, page, role):
    A.ecrire_json('utilisateurs.json', {'lea': {'mdp': A.empreinte_de(AUTRE), 'role': role, 'pages': [page]}})
    c, j, _ = entrer('lea')
    assert permises(c, j) == TOUJOURS | {(m, e) for m, e in UNE_PAGE[page] if m == 'GET' or role == 'ecriture'}


def test_ecriture_partout_sans_administrer(muettes):
    A.ecrire_json('utilisateurs.json', {'lea': {'mdp': A.empreinte_de(AUTRE), 'role': 'ecriture', 'pages': list(A.PAGES)}})
    c, j, _ = entrer('lea')
    assert {(m, ep) for m, _, ep in routes() if ep != 'connexion'} - permises(c, j) == {
        ('GET', 'agents'), ('GET', 'paquets'), ('GET', 'acces'), ('GET', 'acces_dns'), ('GET', 'interface'), ('POST', 'interface_agir'), ('POST', 'sauvegarder'), ('POST', 'restaurer'), ('GET', 'utilisateurs'), ('POST', 'utilisateur'), ('POST', 'utilisateur_supprimer'), ('POST', 'serveur'), ('POST', 'serveur_supprimer'),
        ('POST', 'modele'), ('POST', 'journal'), ('POST', 'dhcp_regler'), ('POST', 'dhcp_reseau'), ('POST', 'dhcp_secours'), ('POST', 'dhcp_secours_agir'), ('POST', 'acces_agir')}


def faux_serveurs():
    def f(n):
        return {'sha': str(n), 'contenu': str(n), 'pause': False, 'a': f'server:\n  local-zone: "secretnom{n}.fr" redirect\n  local-data: "secretnom{n}.fr A 10.9.8.{n}"\n  local-data-ptr: "10.7.7.{n} secretptr{n}"\n',
                'manuel': f'server:\nlocal-zone: "secretbloque{n}.fr" always_nxdomain\n', 'listes': 'server:\n',
                'zones': f'forward-zone:\n  name: "secretzone{n}.lan"\n  forward-addr: 10.6.6.{n}\n', 'reseaux': f'server:\n  access-control: 10.5.{n}.0/24 allow  # secretreseau{n}\n'}
    return {f'dns{n}': {'ok': True, 'f': f(n), 'erreur': ''} for n in (1, 2)}


def faux_serveurs_egaux():
    x = faux_serveurs()
    return {**x, 'dns2': x['dns1']}


MARQUES = {'noms': 'secretnom', 'inverse': 'secretptr', 'blacklist': 'secretbloque', 'zones': 'secretzone', 'reseaux': 'secretreseau', 'serveurs': '192.0.2.1'}


@pytest.mark.parametrize('page', A.PAGES)
def test_tout_ne_montre_que_les_pages_permises(monkeypatch, page):
    monkeypatch.setattr(A, 'lire_tous', faux_serveurs)
    A.ecrire_json('utilisateurs.json', {'lea': {'mdp': A.empreinte_de(AUTRE), 'role': 'ecriture', 'pages': [page]}})
    c, _, _ = entrer('lea')
    r = c.get('/api/tout')
    x = r.json
    assert x['moi'] == {'nom': 'lea', 'role': 'ecriture', 'pages': [page]} and x['commande'] == '' and x['ecart'] == {'serveurs': ['dns1', 'dns2']}
    vus = {p for p, m in MARQUES.items() if m in r.text}
    if page != 'inverse':                  # une resolution inverse contient par nature le nom renvoye
        assert vus == {page} & set(MARQUES)
    else:
        assert vus == {'inverse'}


def test_tout_complet_pour_l_administrateur(monkeypatch):
    monkeypatch.setattr(A, 'lire_tous', faux_serveurs)
    r = ouvrir()[0].get('/api/tout')
    assert all(m in r.text for m in MARQUES.values()) and r.json['commande'] and r.json['ecart']['diff']


def test_connexion():
    assert creer('Léa', 'lecture', ['noms']).status_code == 409
    assert creer(' LEA ', 'lecture', ['noms']).status_code == 200      # rangé en minuscules
    assert entrer('Lea')[2] == 200
    assert [entrer(*x)[2] for x in (('lea', 'faux'), ('inconnu', AUTRE), ('lea', MDP), ('admin', AUTRE), ('', AUTRE), ('../motdepasse', AUTRE))] == [403] * 6
    A.ECHECS.clear()
    assert entrer('', MDP)[2] == 200                                   # sans nom : le compte principal, comme avant
    assert A.empreinte_mdp() not in (A.DATA / 'utilisateurs.json').read_text() and AUTRE not in (A.DATA / 'utilisateurs.json').read_text()


def test_meme_reponse_pour_un_nom_inconnu():
    creer('lea', 'lecture', ['noms'])
    un, deux = (A.app.test_client().post('/api/connexion', json={'nom': n, 'mot_de_passe': 'faux'}) for n in ('lea', 'inconnu'))
    assert un.data == deux.data and un.status_code == deux.status_code


def test_refus_a_la_creation():
    assert creer('admin', 'admin').status_code == 409
    assert creer('lea', 'dieu', ['noms']).status_code == 409
    assert creer('lea', 'lecture', []).status_code == 409
    assert creer('lea', 'lecture', ['inconnue']).status_code == 409
    assert creer('lea', 'lecture', ['noms'], mot_de_passe='court').status_code == 409
    assert creer('lea', 'lecture', ['noms'], mot_de_passe='').status_code == 409
    assert creer('lea', 'lecture', ['noms', 'inconnue', 'noms']).status_code == 200
    assert A.comptes()['lea']['pages'] == ['noms']
    assert creer('lea', 'admin').status_code == 409                    # deja pris


def test_droits_changes_aussitot():
    creer('lea', 'ecriture', ['stats'])
    c, _, _ = entrer('lea')
    assert c.get('/api/stats').status_code == 200
    creer('lea', 'lecture', ['tester'], ancien='lea', mot_de_passe='')
    assert c.get('/api/stats').status_code == 403                      # la session reste ouverte, avec les nouveaux droits
    creer('lea', 'lecture', ['stats'], ancien='lea', mot_de_passe='encore-un-autre')
    assert c.get('/api/stats').status_code == 401                      # nouveau mot de passe : session fermee
    c, _, code = entrer('lea', 'encore-un-autre')
    assert code == 200
    a, j = ouvrir()
    assert a.post('/api/utilisateur/supprimer', json={'nom': 'lea'}, headers={'X-Jeton': j}).status_code == 200
    assert c.get('/api/stats').status_code == 401
    creer('lea', 'admin')                                              # un nom repris n'herite pas des anciennes sessions
    assert c.get('/api/stats').status_code == 401


def test_son_propre_mot_de_passe():
    creer('lea', 'lecture', ['stats'])
    c, j, _ = entrer('lea')
    d, _, _ = entrer('lea')
    avant = A.empreinte_mdp()
    assert c.post('/api/motdepasse', json={'actuel': MDP, 'nouveau': 'x' * 12}, headers={'X-Jeton': j}).status_code == 403
    assert c.post('/api/motdepasse', json={'actuel': AUTRE, 'nouveau': 'x' * 12}, headers={'X-Jeton': j}).status_code == 200
    assert A.empreinte_mdp() == avant and entrer('lea', 'x' * 12)[2] == 200
    assert c.get('/api/stats').status_code == 200 and d.get('/api/stats').status_code == 401


def test_il_reste_un_administrateur():
    creer('chef', 'admin')
    c, j, _ = entrer('chef')
    p = {'headers': {'X-Jeton': j}}
    for corps in ({'nom': 'admin'}, {'nom': 'chef'}, {'nom': 'inconnu'}, {'nom': ['chef']}, {}):
        assert c.post('/api/utilisateur/supprimer', json=corps, **p).status_code == 409
    for ancien in ('chef', 'admin', ['chef']):
        assert c.post('/api/utilisateur', json={'ancien': ancien, 'nom': 'x', 'role': 'lecture', 'pages': ['noms']}, **p).status_code == 409
    assert [x['nom'] for x in c.get('/api/utilisateurs').json] == ['admin', 'chef']
    assert 'mdp' not in c.get('/api/utilisateurs').text


def test_auteur_dans_l_historique():
    creer('lea', 'ecriture', ['noms'])
    f = {**faux_serveurs()['dns1']['f'], 'sources': []}
    with A.app.test_request_context():
        A.g.moi = A.compte('lea')
        A.historiser('Essai', f, [])
        A.historiser('État initial', f, [], True)
    A.historiser('Automatique', f, [])
    l = {x['action']: x['par'] for x in ouvrir()[0].get('/api/historique').json}
    assert l['Essai'] == 'lea' and l['État initial'] == l['Automatique'] == ''
    for x in (A.DATA / 'historique').glob('*'):
        assert json.loads(x.read_text())
        x.unlink()
