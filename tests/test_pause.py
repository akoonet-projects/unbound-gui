"""Pause du blocage et catalogue de listes, avec de faux serveurs qui gardent vraiment leurs fichiers."""
import hashlib
import io
import tarfile
import time

import pytest
import regles as R
from test_securite import A, ouvrir

DEPART = {'a': 'server:\n  local-zone: "nas.lan" redirect\n  local-data: "nas.lan A 192.0.2.20"\n', 'manuel': R.ecrire_blocs(['pub.example'], ['utile.example']),
          'listes': R.ecrire_blocs([f'x{i}.example' for i in range(50)]), 'zones': 'server:\n', 'reseaux': 'server:\n  access-control: 192.0.2.0/24 allow\n'}


@pytest.fixture
def serveurs(monkeypatch):
    s = {n: dict(DEPART) for n in ('dns1', 'dns2')}
    muets = set()

    def ssh(nom, commande, entree=b''):
        if nom in muets:
            raise A.Injoignable('muet')
        if commande == 'lire':
            return A.paquet(s[nom])
        if commande == 'ecoute':
            return b''
        mot, sha = commande.split()
        assert mot == 'appliquer'
        if sha != hashlib.sha256(b''.join(s[nom][k].encode() for k in A.FICHIERS)).hexdigest():
            raise A.Rejet('Les fichiers du serveur ont change depuis leur lecture', 4)
        with tarfile.open(fileobj=io.BytesIO(entree)) as t:
            s[nom] = {k: t.extractfile(f).read().decode() for k, f in A.FICHIERS.items()}
        return b''
    monkeypatch.setattr(A, 'ssh', ssh)
    monkeypatch.setattr(A, 'SERVEURS', {n: {'hote': '192.0.2.1', 'port': 22} for n in s})
    for f in ('pause.json', 'sources.json'):
        (A.DATA / f).unlink(missing_ok=True)
    avant = set((A.DATA / 'historique').glob('*.json'))
    yield s, muets
    for f in set((A.DATA / 'historique').glob('*.json')) - avant:
        f.unlink()
    for f in ('pause.json', 'sources.json'):
        (A.DATA / f).unlink(missing_ok=True)


def bloques(f):
    return len(R.lire_blocs(f['manuel'])[0]) + len(R.lire_blocs(f['listes'])[0])


def post(c, j, url, **x):
    return c.post('/api/' + url, headers={'X-Jeton': j}, json=x)


def test_pause_et_reprise(serveurs):
    s, _ = serveurs
    c, j = ouvrir()
    assert post(c, j, 'pause', minutes=15).status_code == 200
    assert all(bloques(f) == 0 and R.lire_blocs(f['manuel'])[1] == ('utile.example',) for f in s.values())      # les exceptions restent
    x = c.get('/api/tout').json
    assert 880 < x['pause'] <= 900 and x['en_pause'] == ['dns1', 'dns2'] and x['ecart'] is None and x['bloques'] == ['pub.example'] and x['nb_listes'] == 50
    # un changement pendant la pause ne la termine pas, et n'est pas perdu
    assert post(c, j, 'blocage', liste='bloques', ajouter=['neuf.example']).status_code == 200
    assert all(bloques(f) == 0 for f in s.values())
    assert post(c, j, 'pause', minutes=0).status_code == 200
    assert all(bloques(f) == 52 and f['listes'] == DEPART['listes'] for f in s.values()) and not (A.DATA / 'pause.json').exists()
    assert [v['action'] for v in c.get('/api/historique').json[:3]] == ['Fin de la pause du blocage', 'Blocage : neuf.example', 'Blocage en pause pour 15 minutes']


def test_fin_automatique_et_serveur_absent(serveurs, monkeypatch):
    s, muets = serveurs
    c, j = ouvrir()
    post(c, j, 'pause', minutes=5)
    muets.add('dns2')
    monkeypatch.setattr(A.time, 'time', lambda vrai=time.time: vrai() + 301)
    assert A.pause_reste() == 0
    A.terminer_pause()
    assert bloques(s['dns1']) == 51 and bloques(s['dns2']) == 0 and (A.DATA / 'pause.json').exists()      # le gardien reessaiera
    muets.clear()
    assert c.get('/api/tout').json['en_pause'] == ['dns2']
    A.terminer_pause()
    assert bloques(s['dns2']) == 51 and not (A.DATA / 'pause.json').exists()


def test_pause_oubliee(serveurs):
    """L'interface a perdu ses donnees pendant une pause : ouvrir la page suffit a relancer la reprise."""
    s, _ = serveurs
    for f in s.values():
        f.update({k: R.suspendre(f[k]) for k in ('manuel', 'listes')})
    x = ouvrir()[0].get('/api/tout').json
    assert x['pause'] == 0 and x['en_pause'] == ['dns1', 'dns2'] and (A.DATA / 'pause.json').exists()
    A.terminer_pause()
    assert all(bloques(f) == 51 for f in s.values())


def test_pause_refusee(serveurs):
    s, muets = serveurs
    c, j = ouvrir()
    for m in (7, -5, '15', True, None, 100000):
        assert post(c, j, 'pause', minutes=m).status_code == 409, m
    muets.update(s)
    assert post(c, j, 'pause', minutes=15).status_code == 409 and A.pause_reste() == 0


def test_suspendre_ne_perd_rien():
    t = 'server:\nlocal-zone: "a.fr" always_nxdomain\n# note\nlocal-zone: "b.fr" always_transparent\nlocal-zone: "c.fr" always_nxdomain\n'
    assert R.retablir(R.suspendre(t)) == t == R.retablir(t) and R.lire_blocs(R.suspendre(t)) == ((), ('b.fr',))
    assert R.suspendre(R.suspendre(t)) == R.suspendre(t)


def test_catalogue(serveurs, monkeypatch):
    s, _ = serveurs
    c, j = ouvrir()
    l = c.get('/api/catalogue').json
    assert len(l) == len({x['url'] for x in l}) > 10 and all(x['url'].startswith('https://') and not x['deja'] for x in l)
    contenus = {x['url']: f"0.0.0.0 {x['id']}.example\n".encode() for x in l}
    monkeypatch.setattr(A, 'recuperer', lambda url, public=False: contenus[url])
    r = post(c, j, 'sources', ajouter=['hagezi-pro', 'red-flag'])
    assert r.status_code == 200 and {n['nom'] for n in A.sources()} == {'HaGeZi Pro', 'red.flag.domains'}
    assert all(R.lire_blocs(f['listes'])[0] == ('hagezi-pro.example', 'red-flag.example') for f in s.values())
    assert {x['id'] for x in c.get('/api/catalogue').json if x['deja']} == {'hagezi-pro', 'red-flag'}
    assert post(c, j, 'sources', ajouter=['hagezi-pro']).status_code == 409
    # tout ou rien : une adresse en panne n'ajoute aucune des deux, et ne laisse pas de fichier
    contenus[A.L.CATALOGUE['oisd-big'][2]] = b'<html>panne</html>'
    r = post(c, j, 'sources', ajouter=['stevenblack', 'oisd-big'])
    assert r.status_code == 409 and r.json['erreur'] == 'OISD big : Aucun domaine trouvé dans ce fichier' and len(A.sources()) == 2
    assert {f.stem for f in (A.DATA / 'listes').glob('*.txt')} >= {x['id'] for x in A.sources()}
    assert post(c, j, 'sources', ajouter=['inconnue']).status_code == 409


def test_listes_perdues(serveurs):
    """Apres une restauration, les listes ne sont pas encore retelechargees : un changement ne doit pas vider le blocage."""
    s, _ = serveurs
    A.ecrire_json('sources.json', [{'id': 'abcdef', 'nom': 'x', 'url': 'https://exemple.example/l', 'active': True, 'nombre': 50, 'date': '', 'erreur': ''}])
    c, j = ouvrir()
    assert post(c, j, 'blocage', liste='bloques', ajouter=['neuf.example']).status_code == 200
    assert all(bloques(f) == 52 for f in s.values())
