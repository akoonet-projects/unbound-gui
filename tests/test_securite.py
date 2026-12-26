"""Attaques deja trouvees lors d'une relecture : elles doivent rester impossibles."""
import http.server
import io
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

DEPOT = Path(__file__).parent.parent
sys.path.insert(0, str(DEPOT / 'app'))
DOSSIER = tempfile.mkdtemp()
os.environ.update(DATA=DOSSIER, SERVEURS='dns1=192.0.2.1,dns2=192.0.2.2', IP_DOCKER='192.0.2.9')
os.environ.pop('MOT_DE_PASSE', None)

import app as A  # noqa: E402
import regles as R  # noqa: E402

MDP = 'mot-de-passe-de-test'
A.preparer()
A.definir_mdp(MDP)


@pytest.fixture(autouse=True)
def neuf():
    A.ECHECS.clear()


def ouvrir():
    c = A.app.test_client()
    jeton = c.post('/api/connexion', json={'mot_de_passe': MDP}).json['jeton']
    return c, jeton


# ---------- directives cachees dans a-records.conf ----------

PIEGES = [
    'local-data: "x.fr A 1.1.1.1\\" # " identity: "PIRATE"',
    "local-data: 'x.fr TXT a\\' # ' identity: PIRATE",
    'local-data-ptr: "1.1.1.1 x\\" # " identity: "PIRATE"',
    'local-zone: "x.fr\\" static # " identity: "PIRATE"',
    'identity: "PIRATE"',
    'include: "/etc/shadow"',
]
CORRECTES = [
    '  local-data: "x.fr A 1.1.1.1"  # note "entre guillemets"',
    'local-data: \'x.fr TXT "v=spf1 -all"\'',
    'local-data: "x.fr TXT \\"v=spf1 -all\\""',
    'local-data-ptr: "1.1.1.1 x.fr"',
    'local-zone: x.fr redirect',
    'server: # debut',
]


def agent(tmp_path, texte):
    """Passe le texte au vrai controle de l'agent. -> True s'il l'accepte"""
    code = (DEPOT / 'server/keabound-gui-agent').read_text()
    code = re.search(r'^controler\(\) \{.*?^\}', code, re.S | re.M)[0]
    for f in ('blacklist/gestion-manuel.conf', 'blacklist/gestion-listes.conf', 'gestion/zones.conf', 'gestion/reseaux.conf'):
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text('server:\n')
    (tmp_path / 'a-records.conf').write_bytes(texte.encode())
    p = subprocess.run(['bash', '-c', 'export LC_ALL=C; erreur() { echo "$1"; exit 3; }\n' + code + '\ncontroler "$1"', '-', str(tmp_path)], capture_output=True)
    assert p.returncode in (0, 3), p.stderr
    return p.returncode == 0


@pytest.mark.parametrize('ligne', PIEGES)
def test_directive_cachee(ligne, tmp_path):
    with pytest.raises(R.Refus):
        R.controler_fichier(ligne + '\n')
    assert not agent(tmp_path, ligne + '\n')


@pytest.mark.parametrize('ligne', CORRECTES)
def test_lignes_correctes(ligne, tmp_path):
    assert R.controler_fichier(ligne + '\n') == ligne + '\n'
    assert agent(tmp_path, ligne + '\n')


def test_octet_nul(tmp_path):
    assert not agent(tmp_path, 'include: "/etc/x"\0\n')


@pytest.mark.parametrize('c', ['\0', '\x0b', '\x0c', '\x85', '\u2028'])
def test_caracteres_invisibles(c):
    with pytest.raises(R.Refus):
        R.controler_fichier(f'# a{c}b\n')


def test_fichier_windows():
    assert R.controler_fichier('server:\r\n# a\r\n') == 'server:\n# a\n'


# ---------- saisies ----------

@pytest.mark.parametrize('ip', ['::1%$(id)', 'fe80::1%" identity: "x', 'fe80::1%eth0'])
def test_ip_avec_suffixe(ip):
    assert not R.est_ip(ip)
    with pytest.raises(R.Refus):
        R.definir_nom('', None, 'x.fr', [], [ip])
    with pytest.raises(R.Refus):
        A.serveur_valide('x', ip)
    with pytest.raises(R.Refus):
        R.reseau_valide(ip + '/64')


def test_saut_de_ligne_dans_un_nom():
    with pytest.raises(R.Refus):
        R.nom_valide('a\n.fr')


def test_texte_impossible_a_encoder():
    r = A.app.test_client().post('/api/connexion', data='{"mot_de_passe": "\\ud800"}', content_type='application/json')
    assert r.status_code == 409


# ---------- mot de passe et sessions ----------

def test_essais_simultanes():
    with ThreadPoolExecutor(20) as p:
        codes = list(p.map(lambda _: A.app.test_client().post('/api/connexion', json={'mot_de_passe': 'faux'}).status_code, range(20)))
    assert codes.count(403) == 8 and codes.count(429) == 12


def test_blocage_par_adresse():
    for _ in range(9):
        r = A.app.test_client().post('/api/connexion', json={'mot_de_passe': 'faux'}, environ_base={'REMOTE_ADDR': '192.0.2.66'})
    assert r.status_code == 429
    assert ouvrir()[1]                    # une autre adresse peut encore se connecter


def test_cookie_copie_apres_deconnexion():
    c, jeton = ouvrir()
    copie = c.get_cookie('unbound_gui').value
    voleur = A.app.test_client()
    voleur.set_cookie('unbound_gui', copie)
    assert voleur.get('/api/historique').status_code == 200
    assert c.post('/api/deconnexion', headers={'X-Jeton': jeton}, json={}).status_code == 200
    voleur.set_cookie('unbound_gui', copie)
    r = voleur.get('/api/historique')
    assert r.status_code == 401
    assert voleur.get_cookie('unbound_gui') is None      # et non prolonge
    assert ouvrir()[0].get('/api/historique').status_code == 200


def test_session_trop_ancienne(monkeypatch):
    c, _ = ouvrir()
    monkeypatch.setattr(A, 'SESSION_MAX', -1)
    assert c.get('/api/historique').status_code == 401


def test_jeton_obligatoire():
    c, _ = ouvrir()
    assert c.post('/api/blocage', json={'liste': 'bloques', 'ajouter': ['x.fr']}).status_code == 403


def test_sans_session():
    for regle in A.app.url_map.iter_rules():
        if not regle.rule.startswith('/api/') or regle.rule == '/api/connexion':
            continue
        for methode in regle.methods & {'GET', 'POST'}:
            assert A.app.test_client().open(regle.rule.replace('<i>', 'x'), method=methode, json={}).status_code == 401, regle.rule


def test_empreinte_abimee():
    f = Path(DOSSIER, 'motdepasse')
    avant = f.read_text()
    try:
        f.write_text('abime')
        assert A.bon_mdp('abime') is False
    finally:
        f.write_text(avant)


def test_droits_des_fichiers():
    assert stat.S_IMODE(os.stat(DOSSIER).st_mode) == 0o700
    for f in ('motdepasse', 'secret'):
        assert stat.S_IMODE(Path(DOSSIER, f).stat().st_mode) == 0o600
    assert not list(Path(DOSSIER).glob('.tmp-*'))


def test_secret_vide():
    Path(DOSSIER, 'secret').write_text('')
    A.preparer()
    assert len(Path(DOSSIER, 'secret').read_text()) == 64


# ---------- serveur compromis ----------

def archive(genre=tarfile.REGTYPE, taille=0):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w') as t:
        for f in A.FICHIERS.values():
            i = tarfile.TarInfo(f)
            i.type, i.linkname = genre, '/etc/passwd' if genre == tarfile.SYMTYPE else ''
            t.addfile(i)
    return b.getvalue()


@pytest.mark.parametrize('contenu', [archive(tarfile.DIRTYPE), archive(tarfile.SYMTYPE), b'', b'\x1f\x8b\x08' + b'x' * 50, b'n\'importe quoi'])
def test_archive_piegee(monkeypatch, contenu):
    bonne = archive()
    monkeypatch.setattr(A, 'ssh', lambda nom, *a: contenu if nom == 'dns1' else bonne)
    r = A.lire_tous()
    assert not r['dns1']['ok'] and r['dns2']['ok']


def test_etat_illisible(monkeypatch):
    c, _ = ouvrir()
    monkeypatch.setattr(A, 'ssh', lambda nom, *a: b'Version 1.22\nacl=nimporte allow\n' if nom == 'dns1' else b'Version 1.22\nactif=oui\n')
    r = c.get('/api/etat')
    assert r.status_code == 200 and 'erreur' in r.json[0] and r.json[1]['actif']


def test_historique_abime():
    c, _ = ouvrir()
    f = Path(DOSSIER, 'historique/20260101-000000-000000.json')
    f.parent.mkdir(exist_ok=True)
    f.write_text('{"date"')
    try:
        assert c.get('/api/historique').json == []
        assert c.get('/api/historique/20260101-000000-000000').status_code == 409
    finally:
        f.unlink()


# ---------- telechargements ----------

def test_adresses_non_web():
    for url in ('file:///etc/passwd', 'ftp://127.0.0.1/x', 'data:text/plain,x'):
        with pytest.raises(OSError):
            A.recuperer(url)


def test_redirections(monkeypatch):
    for v in ('http_proxy', 'HTTP_PROXY', 'https_proxy', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY'):
        monkeypatch.delenv(v, raising=False)

    class S(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/ok':
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'contenu')
            else:
                self.send_response(302)
                self.send_header('Location', '/ok' if self.path == '/vers-ok' else 'ftp://127.0.0.1/x' if self.path == '/ftp' else 'file:///etc/passwd')
                self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(('127.0.0.1', 0), S)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        base = f'http://127.0.0.1:{s.server_port}'
        assert A.recuperer(base + '/vers-ok') == b'contenu'
        for x in ('/ftp', '/file'):
            with pytest.raises(OSError):
                A.recuperer(base + x)
    finally:
        s.shutdown()
        s.server_close()
    with pytest.raises(R.Refus):
        A.Redirection().redirect_request(A.urllib.request.Request('https://a.fr/'), None, 302, '', {}, 'http://a.fr/')


# ---------- commande affichee ----------

def test_commande():
    r = A.app.test_client().get('/liaison.tar')
    assert r.status_code == 200 and A.hashlib.sha256(r.data).hexdigest() in A.commande()
    A.liaison.cache_clear()
    assert A.liaison() == r.data          # la meme apres un redemarrage
    with tarfile.open(fileobj=io.BytesIO(r.data)) as t:
        assert {'setup.sh', 'keabound-gui-agent', 'importer.awk', 'setup-dhcp.sh', 'keabound-gui-dhcp-agent', 'keabound-gui-kea'} == set(t.getnames())


def test_hote_falsifie(monkeypatch):
    monkeypatch.setattr(A, 'IP_DOCKER', '')
    c, _ = ouvrir()
    monkeypatch.setattr(A, 'ssh', lambda *a: archive())
    for hote in ('x$(id)', 'a;id', 'a b'):
        r = c.get('/api/tout', headers={'Host': hote})
        assert r.status_code >= 400 or hote not in r.json['commande']


# ---------- redemarrage ----------

def test_redemarrage_un_par_un(monkeypatch):
    c, jeton = ouvrir()
    vus = []

    def ssh(nom, commande, *a):
        vus.append((nom, commande))
        if nom == 'dns1':
            raise A.Rejet('configuration invalide', 3)
    monkeypatch.setattr(A, 'ssh', ssh)
    r = c.post('/api/redemarrer', json={}, headers={'X-Jeton': jeton}).json['resultats']
    assert vus == [('dns1', 'redemarrer')] and [x['ok'] for x in r] == [False, False]      # dns2 continue de repondre
    r = c.post('/api/redemarrer', json={'nom': 'dns2'}, headers={'X-Jeton': jeton}).json['resultats']
    assert r == [{'serveur': 'dns2', 'ok': True, 'message': 'Unbound redémarré'}]


# ---------- sites demandes ----------

def test_appareils_d_un_site():
    c, _ = ouvrir()
    h = int(A.time.time()) // 3600 * 3600
    with A.contextlib.closing(A.base()) as b, b:
        b.executemany('INSERT INTO sites (heure, site, appareil, n, bloques) VALUES (?, ?, ?, ?, ?)', [
            (h, 'a.fr', '192.0.2.1', 3, 0), (h - 3600, 'a.fr', '192.0.2.1', 4, 1), (h, 'a.fr', '192.0.2.2', 5, 0), (h, 'b.fr', '192.0.2.3', 9, 0), (h - 9 * 86400, 'a.fr', '192.0.2.4', 9, 0)])
    try:
        assert c.get('/api/sites/appareils?site=a.fr').json == [['192.0.2.1', 7, 1, 0], ['192.0.2.2', 5, 0, 0]]
        assert [x[0] for x in c.get('/api/sites/appareils?site=a.fr&periode=30j').json] == ['192.0.2.4', '192.0.2.1', '192.0.2.2']
        assert c.get("/api/sites/appareils?site=' OR 1=1 --").json == []
    finally:
        with A.contextlib.closing(A.base()) as b, b:
            b.execute('DELETE FROM sites')


def test_carte_du_monde():
    r = A.app.test_client().get('/monde.json')
    m = r.get_json(force=True)
    assert r.status_code == 200 and len(r.data) < 200_000 and {'FR', 'US', 'DE', 'JP', 'BR', 'AU'} <= set(m['pays']) and {'SG', 'MT', 'RE'} <= set(m['points'])
    assert all(re.fullmatch(r'[A-Z]{2}', k) for k in [*m['pays'], *m['points']])


def test_ancienne_base_et_ancien_agent(monkeypatch):
    """Une base d'avant 2026.12.9 est completee, et un agent pas encore mis a jour reste compris."""
    f = Path(DOSSIER, 'stats.db')
    f.unlink(missing_ok=True)
    with A.contextlib.closing(A.sqlite3.connect(f)) as b, b:
        b.execute('CREATE TABLE sites (heure INTEGER, site TEXT, appareil TEXT, n INTEGER, bloques INTEGER, PRIMARY KEY (heure, site, appareil)) WITHOUT ROWID')
        b.execute("INSERT INTO sites VALUES (?, 'vieux.fr', '192.0.2.1', 2, 0)", (int(A.time.time()) // 3600 * 3600,))
    A.ecrire_json('journal.json', {'mode': 'appareils', 'jours': 7, 'pays': False})
    r = {'dns1': '3\t1\ta.fr\t192.0.2.1', 'dns2': '5\t1\t2\t1\tb.fr\t192.0.2.2\n9\t9\tx\t1\tfaux.fr\t192.0.2.2'}
    monkeypatch.setattr(A, 'ssh', lambda nom, *a: f'etat=ok\ncurseur=f:1:1\n{r[nom]}\n'.encode())
    try:
        A.relever_sites()
        x = ouvrir()[0].get('/api/sites').json
        assert x['demandes'] == [['b.fr', 5, 1], ['a.fr', 3, 1], ['vieux.fr', 2, 0]] and x['echecs'] == [['b.fr', 2, 1]] and x['anciens'] == ['dns1']
    finally:
        A.ANCIENS.clear()
        A.ecrire_json('journal.json', {})
        f.unlink()


def test_activite_et_dnssec():
    c, _ = ouvrir()
    t = int(A.time.time())
    v = {**dict.fromkeys([*A.COMPTEURS, 'manquees', 'duree'], 0), 'types': {}, 'requetes': 60, 'secondes': 300}
    with A.contextlib.closing(A.base()) as b, b:
        b.executemany('INSERT INTO mesures VALUES (?, ?, ?)', [('dns1', t, A.json.dumps({**v, 'dnssec': [30, 2]})), ('dns2', t, A.json.dumps(v))])
    try:
        l = c.get('/api/stats/activite').json
        assert [x[1:] for x in l] == [[120, 300]]
        assert [s['dnssec'] for s in c.get('/api/stats').json['serveurs']] == [[60, 30, 2], None]
    finally:
        Path(DOSSIER, 'stats.db').unlink()
