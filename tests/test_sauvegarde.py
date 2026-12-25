"""Sauvegarde chiffree de l'interface, et restauration."""
import base64
import io
import json
import lzma
import os
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import pytest
import sauvegarde as S
from test_securite import MDP, A, ouvrir

CODE = 'code-de-la-sauvegarde'


@pytest.fixture(autouse=True)
def donnees(monkeypatch):
    A.ECHECS.clear()
    monkeypatch.setattr(A, 'SERVEURS', {'dns1': {'hote': '192.0.2.1', 'port': 22}})
    A.CLE.parent.mkdir(exist_ok=True)
    avant = {n: (A.DATA / n).read_bytes() if (A.DATA / n).exists() else None for n in (*S.SIMPLES, 'secret')}
    cle = A.app.secret_key
    yield
    A.app.secret_key = cle
    for n, c in avant.items():
        (A.DATA / n).unlink(missing_ok=True) if c is None else (A.DATA / n).write_bytes(c)


def demander(c, j, url, **x):
    return c.post('/api/' + url, headers={'X-Jeton': j}, json=x)


def telecharger(c, j):
    r = demander(c, j, 'sauvegarde', actuel=MDP, code=CODE)
    assert r.status_code == 200, r.text
    return base64.b64decode(r.json['fichier'])


def archive(fichiers, version='2026.12.1'):
    b = io.BytesIO()
    with lzma.open(b, 'w') as z, tarfile.open(fileobj=z, mode='w|') as t:
        for nom, c in {S.MANIFESTE: json.dumps({'version': version, 'date': '2026-12-25T10:00:00'}).encode(), **fichiers}.items():
            i = tarfile.TarInfo(nom)
            i.size = len(c)
            t.addfile(i, io.BytesIO(c))
    return b.getvalue()


BON = {'motdepasse': b'scrypt:1:1:1$x$y', 'serveurs.json': b'{"dns9": {"hote": "192.0.2.9", "port": 22}}', 'ssh/id_ed25519': b'cle', 'ssh/id_ed25519.pub': b'publique'}


def test_aller_retour(monkeypatch):
    c, j = ouvrir()
    A.ecrire_json('utilisateurs.json', {'lea': {'mdp': 'scrypt:x', 'role': 'lecture', 'pages': ['noms']}})
    A.ecrire_json('journal.json', {'mode': 'sites', 'jours': 9, 'pays': False})
    A.ecrire_json('https.json', {'nom': 'dns.example.com', 'redirige': True})
    A.CLE.write_text('cle privee')
    A.CLE.with_suffix('.pub').write_text('cle publique')
    fichier = telecharger(c, j)
    for secret in (b'cle privee', b'lea', b'dns1', b'xz'):
        assert secret not in fichier
    assert A.lire_json('derniere-sauvegarde.json', '') and c.get('/api/interface').json['sauvegarde']
    # tout change, puis la sauvegarde est remise
    A.ecrire_json('utilisateurs.json', {})
    A.ecrire_json('dhcp.json', {'hote': '192.0.2.5', 'port': 22})
    A.CLE.write_text('autre')
    faits, relances = [], []

    class Tout_de_suite:
        def __init__(self, delai, f, args):
            self.start = lambda: faits.append((f, args))
    monkeypatch.setattr(A.threading, 'Timer', Tout_de_suite)
    monkeypatch.setattr(A, 'relancer', lambda: relances.append(1))
    r = demander(c, j, 'restauration', actuel=MDP, code=CODE, fichier=base64.b64encode(fichier).decode())
    assert r.status_code == 200 and r.json['comptes'] == ['admin', 'lea'], r.text
    assert A.CLE.read_text() == 'autre'             # rien ne bouge avant la fin de la reponse
    faits[0][0](*faits[0][1])
    assert relances == [1] and A.CLE.read_text() == 'cle privee' and 'lea' in A.comptes() and A.reglages()['jours'] == 9
    assert not (A.DATA / 'dhcp.json').exists() and A.lire_json('serveurs.json', None) == {'dns1': {'hote': '192.0.2.1', 'port': 22}}
    assert A.lire_json('https.json', {})['redirige'] is False      # pas d'enfermement sur une machine neuve
    assert (A.CLE.stat().st_mode & 0o77) == 0 and not (A.DATA / '.restauration').exists()


def test_il_faut_les_deux_mots_de_passe():
    c, j = ouvrir()
    assert demander(c, j, 'sauvegarde', actuel='faux', code=CODE).status_code == 403
    assert demander(c, j, 'sauvegarde', actuel=MDP, code='court').status_code == 409
    A.CLE.write_text('x')
    A.CLE.with_suffix('.pub').write_text('x')
    f = base64.b64encode(telecharger(c, j)).decode()
    assert demander(c, j, 'restauration', actuel='faux', code=CODE, fichier=f).status_code == 403
    r = demander(c, j, 'restauration', actuel=MDP, code='mauvais-code-ici', fichier=f)
    assert r.status_code == 409 and 'incorrect' in r.json['erreur']


def test_fichier_modifie():
    x = S.chiffrer(archive(BON), CODE)
    assert S.ouvrir(x, CODE, '2026.12.16')[1] == BON
    for i in (3, len(S.ENTETE) + 2, len(S.ENTETE) + 40, len(x) // 2, len(x) - 1):
        y = bytearray(x)
        y[i] ^= 1
        with pytest.raises(A.Refus):
            S.ouvrir(bytes(y), CODE, '2026.12.16')
    for y in (b'', x[:-1], x[:60], x + b'x', b'PK\x03\x04' * 50):
        with pytest.raises(A.Refus):
            S.ouvrir(y, CODE, '2026.12.16')


@pytest.mark.parametrize('fichiers', [{**BON, '../../etc/passwd': b'x'}, {**BON, '/etc/passwd': b'x'}, {**BON, 'app.py': b'x'}, {**BON, 'historique/../secret': b'x'}, {**BON, 'https.json': b'{abime'},
                                      {k: v for k, v in BON.items() if k != 'motdepasse'}, {k: v for k, v in BON.items() if k != 'ssh/id_ed25519'}])
def test_contenu_refuse(fichiers):
    with pytest.raises(A.Refus, match='incomplète ou illisible'):
        S.ouvrir(S.chiffrer(archive(fichiers), CODE), CODE, '2026.12.16')


@pytest.mark.parametrize('serveurs', [b'{}', b'[]', b'{"dns1": {"hote": "x; rm", "port": 22}}', b'{"dns1": {}}'])
def test_serveurs_invalides(serveurs):
    """L'interface ne redemarrerait pas : la restauration est refusee avant de toucher a quoi que ce soit."""
    c, j = ouvrir()
    x = base64.b64encode(S.chiffrer(archive({**BON, 'serveurs.json': serveurs}), CODE)).decode()
    assert demander(c, j, 'restauration', actuel=MDP, code=CODE, fichier=x).status_code == 409


def test_version_plus_recente():
    with pytest.raises(A.Refus, match="mettez d'abord l'interface à jour"):
        S.ouvrir(S.chiffrer(archive(BON, '2027.1.1'), CODE), CODE, '2026.12.16')


def test_gros_historique(tmp_path):
    """La sauvegarde tient toujours dans une demande de 2 Mo : les versions les plus anciennes sont laissees."""
    import secrets
    (tmp_path / 'historique').mkdir()
    (tmp_path / 'motdepasse').write_text('x')
    (tmp_path / 'ssh').mkdir()
    for n in ('id_ed25519', 'id_ed25519.pub'):
        (tmp_path / 'ssh' / n).write_text('x')
    for i in range(40):
        (tmp_path / f'historique/20261201-0000{i:02d}-000000.json').write_text(json.dumps(secrets.token_hex(60_000)))
    x = S.creer(tmp_path, CODE, '2026.12.16', 'd', {'dns1': {}})
    _, f = S.ouvrir(x, CODE, '2026.12.16')
    h = sorted(n for n in f if n.startswith('historique/'))
    assert len(x) < 1_450_000 and 5 < len(h) < 40 and h[-1].startswith('historique/20261201-000039')


def test_machine_neuve(tmp_path):
    """De bout en bout, avec le vrai programme : sauvegarde d'une interface, restauration dans une autre, redemarrage."""
    app = Path(A.__file__)
    programmes = []

    def lancer(nom):
        ports = []
        for _ in range(2):
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                ports.append(s.getsockname()[1])
        env = {**os.environ, 'DATA': str(tmp_path / nom), 'PORT': str(ports[0]), 'PORT_TLS': str(ports[1]), 'SERVEURS': f'{nom}=127.0.0.1@9', 'MESURE_MINUTES': '0', 'PYTHONDONTWRITEBYTECODE': '1', 'MOT_DE_PASSE': ''}
        (tmp_path / nom).mkdir()
        subprocess.run([sys.executable, app, 'motdepasse'], input=f'mot-de-passe-{nom}\n', text=True, env=env, check=True, capture_output=True)
        # sans reseau : pas de demande a GitHub
        (tmp_path / nom / 'interface.json').write_text('{"auto": false}')
        programmes.append(subprocess.Popen([sys.executable, app], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        return f'http://127.0.0.1:{ports[0]}/api/', env

    def appeler(url, corps=None, jeton='', cookie=''):
        q = urllib.request.Request(url, json.dumps(corps).encode() if corps is not None else None, {'Content-Type': 'application/json', 'X-Jeton': jeton, 'Cookie': cookie})
        with urllib.request.urlopen(q, timeout=20) as r:
            return json.load(r), '; '.join(x.split(';')[0] for x in r.headers.get_all('Set-Cookie') or [])

    def entrer(url, mdp):
        for _ in range(60):
            try:
                x, cookie = appeler(url + 'connexion', {'nom': 'admin', 'mot_de_passe': mdp})
                return x['jeton'], cookie
            except OSError as e:
                erreur = e
                time.sleep(0.5)
        raise erreur
    try:
        ancienne, env = lancer('ancienne')
        entrer(ancienne, 'mot-de-passe-ancienne')
        fichier = subprocess.run([sys.executable, app, 'sauvegarde'], input=(CODE + '\n').encode(), env=env, check=True, capture_output=True).stdout
        neuve, _ = lancer('neuve')
        jeton, cookie = entrer(neuve, 'mot-de-passe-neuve')
        pid = programmes[1].pid
        r, _ = appeler(neuve + 'restauration', {'actuel': 'mot-de-passe-neuve', 'code': CODE, 'fichier': base64.b64encode(fichier).decode()}, jeton, cookie)
        assert r['comptes'] == ['admin']
        time.sleep(2)
        jeton, cookie = entrer(neuve, 'mot-de-passe-ancienne')      # les comptes sont ceux de l'ancienne
        x, _ = appeler(neuve + 'tout', cookie=cookie)
        assert [s['nom'] for s in x['serveurs']] == ['ancienne'] and programmes[1].poll() is None and programmes[1].pid == pid
        assert (tmp_path / 'neuve/ssh/id_ed25519').read_bytes() == (tmp_path / 'ancienne/ssh/id_ed25519').read_bytes()
    finally:
        for p in programmes:
            p.terminate()
