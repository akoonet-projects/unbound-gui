"""Certificats importes, reglages de Let's Encrypt, et couche TLS servie pour de vrai."""
import base64
import http.client
import os
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rrset
import pytest
from waitress import create_server

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import acces as W
import app as A
from regles import Refus


def ssl_(*a, entree=None):
    return subprocess.run(['openssl', *a], input=entree, capture_output=True, check=True).stdout


@pytest.fixture(scope='module')
def pki(tmp_path_factory):
    """Une autorite racine, un intermediaire, et un certificat pour dns.example.net et *.maison.example.net"""
    d = tmp_path_factory.mktemp('pki')

    def cle(n):
        ssl_('ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', str(d / f'{n}.key'))

    def signer(n, sujet, par, ext, jours='90'):
        cle(n)
        ssl_('req', '-new', '-key', str(d / f'{n}.key'), '-subj', sujet, '-out', str(d / f'{n}.csr'))
        (d / 'ext').write_text(ext)
        ssl_('x509', '-req', '-in', str(d / f'{n}.csr'), '-CA', str(d / f'{par}.crt'), '-CAkey', str(d / f'{par}.key'), '-CAcreateserial', '-days', jours, '-extfile', str(d / 'ext'), '-out', str(d / f'{n}.crt'))
    cle('racine')
    ssl_('req', '-x509', '-new', '-key', str(d / 'racine.key'), '-subj', '/O=Essai, SARL/CN=Racine é', '-utf8', '-days', '900', '-addext', 'keyUsage=critical,keyCertSign,cRLSign', '-out', str(d / 'racine.crt'))
    signer('inter', '/O=Essai/CN=Intermediaire', 'racine', 'basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid')
    signer('hote', '/CN=dns.example.net', 'inter', 'subjectAltName=DNS:dns.example.net,DNS:*.maison.example.net\nauthorityKeyIdentifier=keyid')
    return {f.name: f.read_text() for f in d.iterdir() if f.suffix in ('.key', '.crt')} | {'d': d}


def test_import_dans_le_desordre(pki):
    for texte in (pki['hote.crt'] + pki['inter.crt'] + pki['hote.key'], pki['racine.crt'] + pki['hote.key'] + pki['inter.crt'] + pki['hote.crt'], (pki['inter.crt'] + pki['hote.crt'] + pki['hote.key']).replace('\n', '\r\n')):
        pret, x = W.assembler(texte, nom='dns.example.net')
        certs = [m[0] for m in W.BLOC.finditer(pret) if m[1] == 'CERTIFICATE']
        assert [c.strip() for c in certs] == [pki['hote.crt'].strip(), pki['inter.crt'].strip()], 'le certificat, puis son intermediaire, sans la racine'
        assert x['noms'] == ['dns.example.net', '*.maison.example.net'] and x['public'] is False and x['emetteur'] == 'Essai Intermediaire'
        assert 88 < (x['fin'] - time.time()) / 86400 < 91
    assert W.assembler(pki['hote.crt'] + pki['hote.key'], nom='a.maison.example.net')
    assert W.infos(pki['inter.crt'])['emetteur'] == 'Essai, SARL Racine é'


def test_pfx_et_cles_protegees(pki):
    d = pki['d']
    for plus in ([], ['-legacy']):
        pfx = ssl_('pkcs12', '-export', *plus, '-in', str(d / 'hote.crt'), '-inkey', str(d / 'hote.key'), '-certfile', str(d / 'inter.crt'), '-passout', 'pass:s3cret é')
        t = W.ouvrir_pfx(base64.b64encode(pfx).decode(), 's3cret é')
        assert W.assembler(t, 's3cret é', 'dns.example.net')[0].count('BEGIN CERTIFICATE') == 2
        with pytest.raises(Refus, match='mot de passe'):
            W.ouvrir_pfx(base64.b64encode(pfx).decode(), 'autre')
    protegee = ssl_('pkcs8', '-topk8', '-in', str(d / 'hote.key'), '-passout', 'pass:abc').decode()
    assert W.assembler(pki['hote.crt'] + protegee, 'abc')
    with pytest.raises(Refus, match='mot de passe'):
        W.assembler(pki['hote.crt'] + protegee, 'non')
    for x in ('', '!!', base64.b64encode(b'rien').decode()):
        with pytest.raises(Refus):
            W.ouvrir_pfx(x, '')


@pytest.mark.parametrize('texte, message', [('', 'Aucun certificat'), ('hote.crt', 'Aucune clé'), ('hote.crt inter.key', 'ne correspond pas'), ('hote.crt hote.key inter.key', 'plusieurs clés'), ('hote.key', 'Aucun certificat')])
def test_import_refuse(pki, texte, message):
    with pytest.raises(Refus, match=message):
        W.assembler(''.join(pki[x] for x in texte.split()))


def test_import_refuse_mauvais_nom_ou_perime(pki, monkeypatch):
    for nom in ('autre.example.net', 'a.b.maison.example.net', 'maison.example.net'):
        with pytest.raises(Refus, match='pas fait pour'):
            W.assembler(pki['hote.crt'] + pki['hote.key'], nom=nom)
    monkeypatch.setattr(W, 'infos', lambda c, f=W.infos: {**f(c), 'fin': 5})
    with pytest.raises(Refus, match='expiré'):
        W.assembler(pki['hote.crt'] + pki['hote.key'])


def test_nom():
    assert W.nom_hote(' DNS.Example.net. ') == 'dns.example.net'
    for x in ('dns', '192.168.1.1', '*.example.net', 'a_b.example.net', '-a.example.net', 'a b.example.net', 'a.example.net/x', 'a.example.net:80', '--server=x.example.net'):
        with pytest.raises(Refus):
            W.nom_hote(x)


def test_reglages_acme():
    assert W.reglage_acme('ovh', {'OVH_APPLICATION_KEY': 'a', 'OVH_APPLICATION_SECRET': 'b', 'OVH_CONSUMER_KEY': 'c', 'PATH': '/tmp'}, {}) == ('ovh', {'OVH_ENDPOINT': 'ovh-eu', 'OVH_APPLICATION_KEY': 'a', 'OVH_APPLICATION_SECRET': 'b', 'OVH_CONSUMER_KEY': 'c'})
    assert W.reglage_acme('cloudflare', {'CF_DNS_API_TOKEN': ''}, {'CF_DNS_API_TOKEN': 'ancien'})[1] == {'CF_DNS_API_TOKEN': 'ancien'}
    assert W.reglage_acme('autre', {'code': 'desec', 'variables': 'DESEC_TOKEN="x=y"\n\n'}, {}) == ('desec', {'DESEC_TOKEN': 'x=y'})
    for f, v in (('cloudflare', {}), ('inconnu', {}), ('autre', {'code': 'exec', 'variables': 'EXEC_PATH=/bin/sh'}), ('autre', {'code': 'manual', 'variables': 'AB=c'}), ('autre', {'code': '../x', 'variables': 'AB=c'}), ('autre', {'code': 'desec'}),
                 ('cloudflare', {'CF_DNS_API_TOKEN': 'a\nLD_PRELOAD=x'}), ('ovh', 'x')):
        with pytest.raises(Refus):
            W.reglage_acme(f, v, {})
    for n in ('LD_PRELOAD', 'PATH', 'HOME', 'LEGO_SERVER', 'LEGO_CA_CERTIFICATES', 'GODEBUG', 'SSL_CERT_FILE', 'HTTPS_PROXY', 'HTTP_PROXY', 'CF_DNS_API_TOKEN_FILE', 'EXEC_PATH', 'AWS_CONFIG_FILE', 'GCE_SERVICE_ACCOUNT_FILE', 'X_DIR', 'a', 'A B'):
        with pytest.raises(Refus):
            W.reglage_acme('autre', {'code': 'desec', 'variables': f'{n}=x'}, {})


def test_erreur_acme_sans_secret():
    t = W.erreur_acme('2026/12/25 10:00:00 [INFO] [dns.example.net] acme: Obtaining\n2026/12/25 10:00:01 Could not obtain certificates:\n\terror: one or more domains had a problem:\n[dns.example.net] ovh: jeton-tres-secret refused\n', {'A': 'jeton-tres-secret', 'B': 'x'})
    assert t == 'Certificat refusé. Détail : [dns.example.net] ovh: *** refused'
    for brut, cause in (('acme: error: 400 :: urn:ietf:params:acme:error:invalidContact :: Error validating contact(s) :: contact email has invalid domain', 'Adresse e-mail'), ('plesk: could not find zone for domain', 'ne gère pas'),
                        ('cloudflare: failed to find zone example.net.: unable to communicate with the API server: error: Get "https://api.cloudflare.com/client/v4/zones": dial tcp: lookup api.cloudflare.com: server misbehaving', 'ne répond pas'),
                        ('cloudflare: failed to find zone example.net.: [status code 403] 9109: Invalid access token', 'Identifiants'), ('ovh: Error 403: This application key is invalid', 'Identifiants'),
                        ('acme: error: 429 :: urn:ietf:params:acme:error:rateLimited', 'Trop de demandes'), ('Incorrect TXT record found at _acme', 'pas été vu')):
        assert cause in W.erreur_acme(brut, {}), brut


def rep(q, *valeurs, code='NOERROR'):
    r = dns.message.make_response(dns.message.from_wire(q))
    r.set_rcode(dns.rcode.from_text(code))
    for genre, v in valeurs:
        r.answer.append(dns.rrset.from_text(r.question[0].name, 60, 'IN', genre, v))
    return r.to_wire()


def test_dns_public(monkeypatch):
    zones = {'example.net.': ('a.ns.cloudflare.com.', 'b.ns.cloudflare.com.'), 'example.org.': ('dns1.perso.example.', 'ns2.ovh.net.')}

    def doh(q):
        x = dns.message.from_wire(q).question[0]
        return rep(q, *[('NS', s) for s in zones.get(x.name.to_text(), ())])
    monkeypatch.setattr(W, 'demander_doh', doh)
    assert W.zone_publique('a.b.example.net') == ('example.net', ['a.ns.cloudflare.com', 'b.ns.cloudflare.com'], 'cloudflare')
    assert W.zone_publique('dns.example.org')[2] == '' and W.zone_publique('dns.example.info') == (None, [], '')
    with W.PontDNS() as pont:                                                # ce que lego interroge
        port = int(pont.split(':')[1])
        assert len(dns.query.udp(dns.message.make_query('example.net', 'NS'), '127.0.0.1', 3, port).answer[0]) >= 1

        def panne(q):
            raise OSError
        monkeypatch.setattr(W, 'demander_doh', panne)
        assert dns.query.udp(dns.message.make_query('example.net', 'NS'), '127.0.0.1', 3, port).rcode() == dns.rcode.SERVFAIL
    with pytest.raises(Refus, match='ne joint pas le DNS public'):
        W.obtenir(Path('/tmp/lego-essai'), 'dns.example.net', 'a@example.net', 'ovh', {})


def test_port_53_detourne(monkeypatch):
    """Un pare-feu repond « REFUSED » a la place des serveurs du domaine : on attend, au lieu d'echouer."""
    vus = []
    monkeypatch.setattr(W, 'zone_publique', lambda n: ('example.net', ['a.ns.cloudflare.com'], 'cloudflare'))
    monkeypatch.setattr(W, 'interroger', lambda n, g: ['192.0.2.1'])
    monkeypatch.setattr(W.subprocess, 'run', lambda a, **k: vus.append(a) or subprocess.CompletedProcess(a, 1, b'x'))
    for code, aa, attend in (('REFUSED', False, True), ('NOERROR', False, True), ('NOERROR', True, False)):
        def udp(q, *a, code=code, aa=aa):
            r = dns.message.from_wire(rep(q.to_wire(), ('SOA', 'a. b. 1 2 3 4 5'), code=code))
            r.flags = r.flags | dns.flags.AA if aa else r.flags & ~dns.flags.AA
            return r
        monkeypatch.setattr(W.dns.query, 'udp', udp)
        with pytest.raises(Refus):
            W.obtenir(Path('/tmp/lego-essai'), 'dns.example.net', 'a@example.net', 'cloudflare', {})
        assert ('--dns.propagation-wait=120s' in vus[-1]) == attend and any(x.startswith('--dns.resolvers=127.0.0.1:') for x in vus[-1])



def test_domaine_interne(monkeypatch):
    """Let's Encrypt ne connait que les domaines publics ; une autorite interne (ACME_SERVEUR) delivre aussi les autres."""
    vus = []
    monkeypatch.setattr(W.subprocess, 'run', lambda a, **k: vus.append(a) or subprocess.CompletedProcess(a, 1, b'x'))

    def injoignable(n):
        raise OSError
    for vue in (lambda n: (None, [], ''), injoignable):
        monkeypatch.setattr(W, 'zone_publique', vue)
        monkeypatch.delenv('ACME_SERVEUR', raising=False)
        with pytest.raises(Refus, match='DNS public'):
            W.obtenir(Path('/tmp/lego-essai'), 'dns.maison.lan', 'a@example.net', 'rfc2136', {})
        assert not vus
        monkeypatch.setenv('ACME_SERVEUR', 'https://ca.maison.lan/acme')
        with pytest.raises(Refus, match='Détail'):
            W.obtenir(Path('/tmp/lego-essai'), 'dns.maison.lan', 'a@example.net', 'rfc2136', {})
        assert '--server=https://ca.maison.lan/acme' in vus[-1] and not any('resolvers' in x for x in vus.pop())


def test_renouvellement():
    j = 86400
    x = {'source': 'acme', 'certificat': {'debut': 0, 'fin': 90 * j}}
    assert not A.a_renouveler(x, 59 * j) and A.a_renouveler(x, 61 * j) and A.a_renouveler(x, 95 * j)
    assert not A.a_renouveler({**x, 'essai': 61 * j}, 61.5 * j) and A.a_renouveler({**x, 'essai': 61 * j}, 62 * j)
    assert A.a_renouveler({**x, 'certificat': {'debut': 0, 'fin': 6 * j}}, 4.1 * j)
    assert not A.a_renouveler({**x, 'source': 'import'}, 89 * j) and not A.a_renouveler({}, 5)


@pytest.fixture
def serveur(pki):
    """Le vrai serveur web, avec une application qui renvoie ce qu'elle recoit."""
    def application(env, repondre):
        corps = env['wsgi.input'].read()
        l = [corps or env['PATH_INFO'].encode(), b'x' * int(env['QUERY_STRING'] or 0)]
        repondre('200 OK', [('Content-Length', str(sum(map(len, l)))), ('Content-Type', 'application/octet-stream'), ('X-Schema', env['wsgi.url_scheme']), ('X-De', env['REMOTE_ADDR'])])
        return l
    carte = {}
    reglages = {'host': '127.0.0.1', 'port': 0, 'threads': 4, 'channel_timeout': 2, 'cleanup_interval': 1, 'asyncore_use_poll': True}
    a = create_server(application, map=carte, **reglages)
    s = W.chiffrer(A.limiter(create_server(application, map=carte, _dispatcher=a.task_dispatcher, url_scheme='https', **reglages), 30))
    s.contexte = W.contexte(W.assembler(pki['hote.crt'] + pki['inter.crt'] + pki['hote.key'])[0])
    threading.Thread(target=a.run, daemon=True).start()
    s.http = a
    yield s
    s.contexte = None


def client(pki, **k):
    c = ssl.create_default_context(cadata=pki['racine.crt'])
    for n, v in k.items():
        setattr(c, n, v)
    return c


def ouvrir(s, pki, **k):
    x = http.client.HTTPSConnection('dns.example.net', timeout=10, context=client(pki, **k))
    x._create_connection = lambda *a, **b: socket.create_connection(('127.0.0.1', s.effective_port), timeout=10)
    return x


def test_https_servi(pki, serveur):
    c = ouvrir(serveur, pki)
    c.connect()
    prise = c.sock
    for i in range(5):                                                     # meme connexion, chaine verifiee avec la seule racine
        c.request('GET', f'/page{i}?{i * 3_000_000}')
        r = c.getresponse()
        d = r.read()
        assert r.status == 200 and d == f'/page{i}'.encode() + b'x' * (i * 3_000_000) and (r.headers['X-Schema'], r.headers['X-De']) == ('https', '127.0.0.1') and c.sock is prise
    gros = os.urandom(900_000)
    c.request('POST', '/', gros)
    assert c.getresponse().read() == gros
    h = http.client.HTTPConnection('127.0.0.1', serveur.http.effective_port, timeout=5)
    h.request('GET', '/')
    assert h.getresponse().headers['X-Schema'] == 'http'


def test_https_en_parallele(pki, serveur):
    erreurs = []

    def un(n):
        try:
            c = ouvrir(serveur, pki)
            for k in range(6):
                corps = os.urandom(1000 * n + 40_000 * k)
                c.request('POST', f'/{n}', corps)
                assert c.getresponse().read() == (corps or f'/{n}'.encode())
        except Exception as e:
            erreurs.append(repr(e))
    fils = [threading.Thread(target=un, args=(n,)) for n in range(1, 25)]
    [f.start() for f in fils]
    [f.join(60) for f in fils]
    assert not erreurs


def test_versions_et_certificat_remplace(pki, serveur):
    s = client(pki, maximum_version=ssl.TLSVersion.TLSv1_2)
    with socket.create_connection(('127.0.0.1', serveur.effective_port)) as c, s.wrap_socket(c, server_hostname='dns.example.net') as t:
        assert t.version() == 'TLSv1.2'
    vieux = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    vieux.check_hostname, vieux.verify_mode = False, ssl.CERT_NONE
    vieux.set_ciphers('ALL:@SECLEVEL=0')
    vieux.minimum_version, vieux.maximum_version = ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1
    with pytest.raises((ssl.SSLError, OSError)), socket.create_connection(('127.0.0.1', serveur.effective_port), timeout=5) as c:
        vieux.wrap_socket(c)
    ancienne = ouvrir(serveur, pki)
    ancienne.request('GET', '/a')
    assert ancienne.getresponse().read() == b'/a'
    serveur.contexte = W.contexte(W.assembler(pki['inter.crt'] + pki['inter.key'])[0])       # une connexion ouverte continue
    ancienne.request('GET', '/b')
    assert ancienne.getresponse().read() == b'/b'
    with pytest.raises(ssl.SSLError):
        ouvrir(serveur, pki).request('GET', '/')
    serveur.contexte = None
    with pytest.raises((ssl.SSLError, OSError)):
        ouvrir(serveur, pki).request('GET', '/')


def test_connexions_hostiles(pki, serveur):
    """Muettes, bavardes en clair, coupees au milieu : les autres sont servis, et elles sont fermees."""
    p = serveur.effective_port
    muettes = [socket.create_connection(('127.0.0.1', p), timeout=8) for _ in range(20)]
    for m, d in zip(muettes, (b'GET / HTTP/1.1\r\n\r\n', b'\x16\x03\x01\x02\x00\x01', b'\x00' * 5000, b'\x80\x2e\x01', os.urandom(3000))):
        m.sendall(d)
    for m in muettes[5:9]:
        m.close()
    debut = time.monotonic()
    c = ouvrir(serveur, pki)
    c.request('GET', '/vivant')
    assert c.getresponse().read() == b'/vivant' and time.monotonic() - debut < 2
    t = client(pki).wrap_socket(socket.create_connection(('127.0.0.1', p), timeout=8), server_hostname='dns.example.net')
    t.sendall(b'POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 500000\r\n\r\nabc')
    socket.socket.close(t)                                                 # coupe sans prevenir
    for m in (*muettes[:5], *muettes[9:]):
        try:
            while m.recv(1000):
                pass
        except TimeoutError:
            pytest.fail('connexion muette gardee ouverte')
        except OSError:
            pass
    time.sleep(2.5)
    assert len(serveur.active_channels) <= 1
    c = ouvrir(serveur, pki)
    c.request('GET', '/encore')
    assert c.getresponse().read() == b'/encore'
    beaucoup = [socket.create_connection(('127.0.0.1', p), timeout=8) for _ in range(60)]
    time.sleep(0.5)
    assert len(serveur.active_channels) <= 31                              # meme limite par adresse qu'en HTTP
    [b.close() for b in beaucoup]


# ---------- dans l'application ----------

@pytest.fixture
def web(monkeypatch, tmp_path, pki):
    monkeypatch.setattr(A, 'DATA', tmp_path)
    monkeypatch.setattr(A, 'SERVEURS', {})
    monkeypatch.setattr(A, 'PORT_HTTPS', '443')
    monkeypatch.setattr(A, 'IP_DOCKER', '192.168.1.10')
    monkeypatch.setattr(A, 'SERVEUR_HTTPS', type('S', (), {'contexte': None})())
    monkeypatch.setattr(A, 'ESSAI_HTTPS', {'en_cours': False})
    A.app.secret_key = b'x' * 32
    A.ECHECS.clear()
    A.definir_mdp('mot-de-passe-long')
    return tmp_path


class Page:
    def __init__(self, base):
        self.base, self.c = base, A.app.test_client()
        r = self.c.post('/api/connexion', json={'mot_de_passe': 'mot-de-passe-long'}, base_url=base, environ_base={'REMOTE_ADDR': '192.168.1.77'})
        self.cookies, self.jeton = r.headers.getlist('Set-Cookie'), (r.json or {}).get('jeton', '')
        self.statut = r.status_code

    def get(self, u):
        return self.c.get(u, base_url=self.base, environ_base={'REMOTE_ADDR': '192.168.1.77'})

    def post(self, action, attendu=200, **c):
        r = self.c.post('/api/acces/' + action, json=c, headers={'X-Jeton': self.jeton}, base_url=self.base, environ_base={'REMOTE_ADDR': '192.168.1.77'})
        assert r.status_code == attendu, r.json
        return r.json


def test_parcours(web, pki):
    h = Page('http://192.168.1.10:8053')
    assert all('Secure' not in c for c in h.cookies)
    assert 'nom' in h.post('importer', 409, certificat='x')['erreur']
    h.post('nom', nom='DNS.example.net')
    assert 'pas fait pour' in h.post('importer', 409, certificat=W.assembler(pki['inter.crt'] + pki['inter.key'])[0])['erreur']
    assert not A.https_actif()
    h.post('importer', certificat=pki['hote.crt'] + pki['inter.crt'], cle=pki['hote.key'])
    x = h.get('/api/acces').json
    assert x['actif'] and x['adresse'] == 'https://dns.example.net' and not x['securise'] and 'PRIVATE' not in str(x)
    assert stat.S_IMODE((web / 'https/serveur.pem').stat().st_mode) == 0o600
    # Le passage automatique ne s'active que depuis l'adresse en HTTPS elle-meme : pas de porte fermee de l'exterieur
    assert 'en HTTPS' in h.post('redirection', 409, oui=True)['erreur']
    assert 'dns.example.net' in Page('https://192.168.1.10').post('redirection', 409, oui=True)['erreur']
    s = Page('https://dns.example.net')
    assert len(s.cookies) == 2 and all('Secure' in c and 'HttpOnly' in c and 'SameSite=Strict' in c for c in s.cookies) and any(c.startswith('__Host-unbound_gui=') and 'Path=/;' in c + ';' and 'Domain' not in c for c in s.cookies)
    assert s.get('/api/acces').json['securise']
    s.post('redirection', oui=True)
    r = h.get('/quelque/chose')
    assert r.status_code == 302 and r.headers['Location'] == 'https://dns.example.net/'
    assert h.get('/api/acces').status_code == 403 and Page('http://192.168.1.10:8053').statut == 403       # plus de mot de passe en clair
    assert h.get('/liaison.tar').status_code == 200 and h.get('/modele/' + 'a' * 32).status_code != 302 and h.get('/metrics').status_code == 404
    assert h.c.get('/', environ_base={'REMOTE_ADDR': '127.0.0.1'}).status_code == 200                      # controle de sante de Docker
    assert 'Désactivez' in s.post('nom', 409, nom='autre.example.net')['erreur'] and 'Désactivez' in s.post('retirer', 409)['erreur']
    A.commande_https(['--libre'])
    assert h.get('/').status_code == 200
    assert 'HTTP' in s.post('retirer', 409)['erreur']
    h.post('retirer')
    assert not A.https_actif() and not (web / 'https/serveur.pem').exists()
    s.post('inconnue', 409)


def test_cookie_http_sans_valeur_en_https(web):
    """Un cookie pose par une page HTTP pirate du meme nom n'est pas lu en HTTPS."""
    h = Page('http://dns.example.net')
    v = next(c for c in h.cookies if c.startswith('unbound_gui=')).split(';')[0]
    assert A.app.test_client().get('/api/etat', base_url='https://dns.example.net', headers={'Cookie': v}).status_code == 401


def test_acme(web, pki, monkeypatch):
    vus = []

    def obtenir(dossier, nom, email, code, valeurs):
        vus.append((nom, email, code, valeurs))
        if valeurs['CF_DNS_API_TOKEN'] == 'mauvais':
            raise Refus('Certificat refusé : jeton')
        return pki['hote.crt'] + pki['inter.crt'] + pki['hote.key']
    monkeypatch.setattr(W, 'obtenir', obtenir)
    h = Page('http://192.168.1.10:8053')
    h.post('nom', nom='dns.example.net')
    q = {'fournisseur': 'cloudflare', 'email': 'moi@example.net', 'valeurs': {'CF_DNS_API_TOKEN': 'mauvais'}, 'accord': True}
    h.post('acme', 409, **{**q, 'accord': False})
    h.post('acme', 409, **{**q, 'email': 'x@y z'})

    def attendre():
        for _ in range(100):
            x = h.get('/api/acces').json
            if not x['en_cours']:
                return x
            time.sleep(0.05)
    h.post('acme', **q)
    x = attendre()
    assert x['erreur'] == 'Certificat refusé : jeton' and not x['actif'] and 'mauvais' not in str(x)
    h.post('acme', **{**q, 'valeurs': {'CF_DNS_API_TOKEN': 'bon'}})
    x = attendre()
    assert x['actif'] and x['source'] == 'acme' and not x['erreur'] and "'bon'" not in str(x) and x['acme']['fournisseur'] == 'cloudflare'
    h.post('acme', **{**q, 'valeurs': {'CF_DNS_API_TOKEN': ''}})       # vide : garde l'ancien
    attendre()
    assert [v[3]['CF_DNS_API_TOKEN'] for v in vus] == ['mauvais', 'bon', 'bon'] and stat.S_IMODE((web / 'https/acme.json').stat().st_mode) == 0o600
    assert A.alerte_https() == ''
    c = A.lire_json('https.json', {})
    A.ecrire_json('https.json', {**c, 'erreur': 'panne', 'certificat': {**c['certificat'], 'debut': time.time() - 80 * 86400, 'fin': time.time() + 9.5 * 86400}})
    assert 'expire dans 9 jours. panne' in A.alerte_https()
    # Un renouvellement rate garde le certificat en place
    monkeypatch.setattr(W, 'obtenir', lambda *a: 'rien')
    h.post('renouveler')
    assert 'Aucun certificat' in attendre()['erreur'] and A.https_actif()
