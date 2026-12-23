"""Attaques essayees contre une vraie instance, le 23 decembre 2026 : elles doivent rester sans effet."""
import collections
import json
import os
import socket
import threading
import time

import pytest
import test_utilisateurs as U
from test_securite import MDP, A, ouvrir

import dhcp as H
import regles as R

creer, entrer, vide = U.creer, U.entrer, U.vide


def essayer(mdp, adresse, c=None, nom='admin'):
    c = c or A.app.test_client()
    return c.post('/api/connexion', json={'nom': nom, 'mot_de_passe': mdp}, environ_overrides={'REMOTE_ADDR': adresse}).status_code


# ---------- sans compte ----------

@pytest.mark.parametrize('brut', ['{"nom":' + '[' * 900_000, '{"nom":' + '[' * 100_000 + ']' * 100_000 + '}', '{"nom":"\\ud800"}', '[1]'])
def test_json_piege(brut):
    assert A.app.test_client().post('/api/connexion', data=brut, content_type='application/json').status_code == 409


def test_personne_ne_bloque_un_navigateur_connu():
    connu = A.app.test_client()
    assert essayer(MDP, '192.0.2.10', connu) == 200
    for i in range(6):
        for _ in range(8):
            essayer('faux', f'192.0.2.{20 + i}')
    assert essayer(MDP, '192.0.2.99') == 429                      # un inconnu attend
    assert essayer(MDP, '192.0.2.99', connu) == 200
    for _ in range(8):                                            # mais ses propres erreurs comptent
        assert essayer('faux', '192.0.2.99', connu) == 403
    assert essayer(MDP, '192.0.2.99', connu) == 429


def test_navigateur_connu_pour_son_compte_seulement():
    creer('lea', 'lecture', ['stats'])
    c, _, _ = entrer('lea')
    for i in range(6):
        for _ in range(8):
            essayer('faux', f'192.0.2.{20 + i}')
    assert essayer(U.AUTRE, '192.0.2.99', c, 'lea') == 200
    assert essayer(MDP, '192.0.2.99', c) == 429                   # le cookie de lea n'ouvre pas d'essais pour admin
    c.set_cookie('unbound_gui_connu', 'faux', path='/api/')
    assert essayer(U.AUTRE, '192.0.2.99', c, 'lea') == 429


def test_journal_sur_une_ligne(capsys):
    essayer('faux', '192.0.2.30', nom='x\n[securite] admin connecté\x1b[2J')
    assert capsys.readouterr().out == '[securite] Mot de passe refusé pour un compte inconnu depuis 192.0.2.30\n'


def test_fichier_journal(monkeypatch):
    f = A.DATA / 'securite.log'
    f.unlink(missing_ok=True)
    essayer('faux', '192.0.2.31')
    essayer('un-mot-de-passe', '192.0.2.31', nom='un-mot-de-passe depuis 9.9.9.9')
    l = f.read_text().splitlines()
    assert len(l) == 2 and l[0].endswith(' interface-dns: Mot de passe refusé pour admin depuis 192.0.2.31')
    assert 'un-mot-de-passe' not in f.read_text() and '9.9.9.9' not in f.read_text() and f.stat().st_mode & 0o77 == 0
    monkeypatch.setattr(A, 'JOURNAL_MAX', 10)
    A.noter('essai')
    assert len(f.read_text().splitlines()) == 1 and len((A.DATA / 'securite.log.1').read_text().splitlines()) == 2
    f.unlink()
    f.mkdir()                                                     # ecriture impossible : la connexion marche quand meme
    try:
        assert essayer(MDP, '192.0.2.32') == 200
    finally:
        f.rmdir()


def test_connexions_par_adresse():
    class Faux:
        active_channels = {i: type('C', (), {'addr': ('192.0.2.1', i)}) for i in range(100)}
        suivant = None

        def accept(self):
            return self.suivant
    s, (a, b) = Faux(), socket.socketpair()
    A.limiter(s)
    with a, b:
        s.suivant = (a, ('192.0.2.2', 1))
        assert s.accept() == s.suivant
        s.suivant = (a, ('192.0.2.1', 1))
        assert s.accept() is None and a.fileno() == -1
        s.suivant = None
        assert s.accept() is None


# ---------- avec un compte limite ----------

@pytest.mark.parametrize('ip', ['127.0.0.1', '10.0.0.1', '192.168.1.1', '169.254.169.254', '172.17.0.1', '100.64.0.1', '0.0.0.0', '224.0.0.1', '::1', 'fe80::1', 'fd00::1',
                                '::ffff:192.168.1.1', '64:ff9b::c0a8:101', '2002:c0a8:101::1', '2001:0:c0a8:101::1'])
def test_adresse_interne(ip):
    assert not A.est_publique(ip)


def test_adresse_publique():
    assert all(map(A.est_publique, ['1.1.1.1', '2606:4700::1111', '::ffff:1.1.1.1', '64:ff9b::101:101']))


def test_liste_dans_le_reseau_local(monkeypatch):
    def interdit(*a, **k):
        raise AssertionError('connexion ouverte')
    monkeypatch.setattr(A, 'lire_tous', U.faux_serveurs_egaux)
    monkeypatch.setattr(socket, 'create_connection', interdit)
    creer('hugo', 'ecriture', ['blacklist'])
    c, j, _ = entrer('hugo')
    for url in ('http://127.0.0.1/x', 'http://localhost/x', 'http://192.168.1.1/x', 'https://[::1]/x', 'http://1.1.1.1:22/x', 'http://2130706433/x', 'http://0/x'):
        r = c.post('/api/sources', json={'url': url}, headers={'X-Jeton': j})
        assert r.status_code == 409 and 'administrateur' in r.json['erreur'], (url, r.text)


def test_le_dns_ne_peut_pas_mentir_entre_deux(monkeypatch):
    """L'adresse verifiee est celle a laquelle on se connecte : aucune seconde question au DNS."""
    vues, reponses = [], iter([['93.184.215.14'], ['192.168.1.1']])
    monkeypatch.setattr(socket, 'getaddrinfo', lambda h, p, **k: [(2, 1, 6, '', (ip, p)) for ip in next(reponses)])
    monkeypatch.setattr(socket, 'create_connection', lambda a, *k: vues.append(a))
    A.connecter_public(('pirate.example', 443))
    assert vues == [('93.184.215.14', 443)]
    with pytest.raises(R.Refus):
        A.connecter_public(('pirate.example', 443))


def test_demandes_simultanees(monkeypatch):
    creer('lea', 'lecture', ['stats'])
    feu, entrees = threading.Event(), collections.deque()
    monkeypatch.setitem(A.app.view_functions, 'stats', lambda: (entrees.append(1), feu.wait(10), 'ok')[2])
    c, _, _ = entrer('lea')
    cookie = c.get_cookie('unbound_gui').value

    def un():
        d = A.app.test_client()
        d.set_cookie('unbound_gui', cookie)
        codes.append(d.get('/api/stats').status_code)
    codes = []
    fils = [threading.Thread(target=un) for _ in range(A.PARALLELE)]
    [f.start() for f in fils]
    fin = time.time() + 10
    while len(entrees) < A.PARALLELE and time.time() < fin:
        time.sleep(.01)
    assert c.get('/api/stats').status_code == 429
    a, _ = ouvrir()
    assert a.get('/api/utilisateurs').status_code == 200          # les autres comptes ne sont pas genes
    feu.set()
    [f.join() for f in fils]
    assert codes == [200] * A.PARALLELE and c.get('/api/stats').status_code == 200 and not A.EN_COURS


@pytest.mark.parametrize('corps', [{'nom': ['x']}, {'nom': {'a': 1}}, {'source': []}, {'a': 'x'}, {'a': [1]}, {'pages': {}}, {'ancien': {'ip': {}}}, {'ancien': [1]}, {'nom': 1.5}])
def test_forme_des_champs(corps):
    c, j = ouvrir()
    for m, url, ep in U.routes():
        if m == 'POST' and ep not in ('connexion', 'deconnexion'):
            assert c.post(url, json=corps, headers={'X-Jeton': j}).status_code == 409, url


def test_textes_qui_font_calculer_longtemps():
    t = time.process_time()
    R.analyser('local-data: "a.fr ' + '1 ' * 900_000 + '"')
    R.controler_fichier('local-data: "' + 'a' * 1_900_000 + '"')
    H.lire_config('\\"' * 500_000)
    assert time.process_time() - t < 10


# ---------- serveur Unbound ou appareil malveillant ----------

def test_reponse_sans_fin(monkeypatch):
    monkeypatch.setattr(A, 'RECU_MAX', 1_000_000)
    with pytest.raises(A.Injoignable):
        A.executer(['cat', '/dev/zero'], b'')
    with pytest.raises(A.subprocess.TimeoutExpired):
        A.executer(['sleep', '30'], b'', .3)
    code, sortie, err = A.executer(['sh', '-c', 'cat; head -c 100000 /dev/zero >&2; exit 3'], b'a' * 900_000)
    assert (code, len(sortie), len(err)) == (3, 900_000, 20_000)


def test_adresse_du_serveur_masquee(monkeypatch):
    monkeypatch.setattr(A, 'executer', lambda *a: (255, b'', b'ssh: connect to host 192.0.2.77 port 22: Connection refused\n'))
    with pytest.raises(A.Injoignable) as e:
        A.ssh_vers({'hote': '192.0.2.77', 'port': 22}, 'x', 'lire')
    assert '192.0.2.77' not in str(e.value) and 'Connection refused' in str(e.value)


def test_noms_au_hasard_sans_fin(monkeypatch):
    monkeypatch.setattr(A, 'SITES_MAX', 500)
    A.ecrire_json('journal.json', {'mode': 'appareils', 'jours': 7, 'pays': False})
    monkeypatch.setattr(A, 'ssh', lambda *a: ('etat=ok\ncurseur=f:1:1\n40\t0\t0\t0\tutile.fr\t192.0.2.5\n'
                                              + ''.join(f'1\t0\t1\t0\t{os.urandom(8).hex()}.fr\t192.0.2.66\n' for _ in range(400))).encode())
    try:
        for _ in range(3):
            A.relever_sites()
        with A.contextlib.closing(A.base()) as b, b:
            n = b.execute('SELECT COUNT(*) FROM sites').fetchone()[0]
            utile = b.execute("SELECT SUM(n) FROM sites WHERE site = 'utile.fr'").fetchone()[0]
            b.execute('DELETE FROM sites')
            b.execute('DELETE FROM curseurs')
        assert n == 500 and utile == 240                          # deux serveurs, trois releves
    finally:
        A.ecrire_json('journal.json', {'mode': 'non', 'jours': 7, 'pays': False})
        A.ETATS.clear()
    assert json.loads((A.DATA / 'journal.json').read_text())['mode'] == 'non'
