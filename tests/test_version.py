"""Annonce des nouvelles versions, et langue choisie par un administrateur."""
import datetime
import json

import pytest
from test_securite import A, ouvrir


@pytest.fixture(autouse=True)
def github(monkeypatch):
    r = {'reponse': '2026.12.17', 'demandes': 0}

    def recuperer(url, public=False):
        assert url == 'https://api.github.com/repos/akoonet-projects/keabound-gui/releases/latest'
        r['demandes'] += 1
        if isinstance(r['reponse'], Exception):
            raise r['reponse']
        return json.dumps({'tag_name': r['reponse']}).encode()
    monkeypatch.setattr(A, 'recuperer', recuperer)
    monkeypatch.setattr(A, 'VERSION', '2026.12.16')
    monkeypatch.setattr(A, 'SERVEURS', {})
    (A.DATA / 'interface.json').unlink(missing_ok=True)
    yield r
    (A.DATA / 'interface.json').unlink(missing_ok=True)


@pytest.mark.parametrize('publiee, annoncee', [('2026.12.17', True), ('2026.12.16', False), ('2026.12.9', False), ('2026.11.30', False), ('2027.1.1', True), ('2026.12.100', True)])
def test_comparaison(github, publiee, annoncee):
    github['reponse'] = publiee
    A.verifier_version()
    c, _ = ouvrir()
    assert c.get('/api/agents').json['version'] == (publiee if annoncee else '') == c.get('/api/interface').json['nouvelle']


@pytest.mark.parametrize('reponse', ['v9', '2026.12.17"><script>', '2026.12.17\n', None, 12, OSError('coupure')])
def test_reponse_anormale(github, reponse, capsys):
    """Rien n'est garde, rien ne s'arrete, et la demande faite a la main dit pourquoi."""
    github['reponse'] = reponse
    A.verifier_version()
    assert 'Nouvelle version : GitHub ne donne pas' in capsys.readouterr().out and A.nouvelle_version() == ''
    c, j = ouvrir()
    r = c.post('/api/interface', headers={'X-Jeton': j}, json={'verifier': True})
    assert r.status_code == 409 and 'GitHub ne donne pas la dernière version' in r.json['erreur']


def test_une_fois_par_jour_sauf_refus(github):
    A.verifier_version()
    A.verifier_version()
    assert github['demandes'] == 1
    hier = (datetime.datetime.now() - datetime.timedelta(hours=23)).isoformat(timespec='seconds')
    A.ecrire_json('interface.json', {**A.reglage_interface(), 'verifie': hier})
    A.verifier_version()
    assert github['demandes'] == 2
    c, j = ouvrir()
    assert c.post('/api/interface', headers={'X-Jeton': j}, json={'auto': False}).json['auto'] is False
    A.ecrire_json('interface.json', {**A.reglage_interface(), 'verifie': hier})
    A.verifier_version()
    assert github['demandes'] == 2


def test_langue(github):
    c, j = ouvrir()
    anonyme = A.app.test_client()
    assert '<html lang="fr">' in anonyme.get('/').text
    for langue in ('en', 'fr'):
        assert c.post('/api/interface', headers={'X-Jeton': j}, json={'langue': langue}).json['langue'] == langue
        for url in ('/', '/index.html'):
            assert f'<html lang="fr" data-langue="{langue}">' in anonyme.get(url).text
    for mauvaise in ('de', '"><script>', 1, None):
        assert c.post('/api/interface', headers={'X-Jeton': j}, json={'langue': mauvaise}).status_code in (400, 409)
    c.post('/api/interface', headers={'X-Jeton': j}, json={'auto': False})
    assert A.reglage_interface()['langue'] == 'fr'
    c.post('/api/interface', headers={'X-Jeton': j}, json={'langue': ''})
    assert '<html lang="fr">' in anonyme.get('/').text and A.reglage_interface()['auto'] is False


def test_commande_d_une_autre_installation(github, monkeypatch):
    c, _ = ouvrir()
    assert c.get('/api/interface').json['commande_maj'] == c.get('/api/agents').json['commande_maj'] == ''
    monkeypatch.setattr(A, 'COMMANDE_MAJ', 'keabound update')
    assert c.get('/api/interface').json['commande_maj'] == c.get('/api/agents').json['commande_maj'] == 'keabound update'
