"""Acces a l'interface en HTTPS : nom, certificat importe ou de Let's Encrypt, et couche TLS du serveur web."""
import base64
import binascii
import contextlib
import datetime
import os
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import dns.exception
import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rdatatype
import regles as R
from regles import Refus
from waitress.channel import HTTPChannel

BLOC = re.compile(r'-----BEGIN ((?:[A-Z0-9]+ )*(?:CERTIFICATE|PRIVATE KEY))-----\r?\n.{1,20000}?-----END \1-----', re.S)
AUTORITES = '/etc/ssl/certs/ca-certificates.crt'
# Fournisseurs DNS proposes : code de lego -> nom, champs (variable, texte, secret), aide
FOURNISSEURS = {
    'ovh': ('OVHcloud', [('OVH_APPLICATION_KEY', 'Application key', False), ('OVH_APPLICATION_SECRET', 'Application secret', True), ('OVH_CONSUMER_KEY', 'Consumer key', True)],
            'À créer sur https://eu.api.ovh.com/createToken/ avec les droits GET, POST, PUT et DELETE sur /domain/zone/*'),
    'cloudflare': ('Cloudflare', [('CF_DNS_API_TOKEN', 'Jeton d\'API', True)], 'Jeton limité à votre domaine, avec les droits Zone:Read et DNS:Edit.'),
    'gandiv5': ('Gandi', [('GANDIV5_PERSONAL_ACCESS_TOKEN', 'Jeton d\'accès personnel', True)], 'Jeton avec le droit de gérer la configuration technique du domaine.'),
    'infomaniak': ('Infomaniak', [('INFOMANIAK_ACCESS_TOKEN', 'Jeton d\'API', True)], 'Jeton avec le droit « domain ».'),
    'ionos': ('IONOS', [('IONOS_API_KEY', 'Clé d\'API (préfixe.secret)', True)], ''),
    'scaleway': ('Scaleway', [('SCW_SECRET_KEY', 'Secret key', True), ('SCW_PROJECT_ID', 'Identifiant du projet', False)], ''),
    'hetzner': ('Hetzner', [('HETZNER_API_TOKEN', 'Jeton d\'API Cloud', True)], ''),
    'digitalocean': ('DigitalOcean', [('DO_AUTH_TOKEN', 'Jeton d\'API', True)], ''),
    'plesk': ('Plesk', [('PLESK_SERVER_BASE_URL', 'Adresse du serveur, port compris', False), ('PLESK_USERNAME', 'Utilisateur', False), ('PLESK_PASSWORD', 'Mot de passe', True)],
              'Exemple d\'adresse : https://plesk.example.com:8443. Plesk doit héberger lui-même la zone DNS du domaine.'),
    'rfc2136': ('Serveur DNS avec mises à jour dynamiques (RFC 2136)', [('DNSUPDATE_NAMESERVER', 'Serveur DNS', False), ('DNSUPDATE_TSIG_ALGORITHM', 'Algorithme TSIG', False), ('DNSUPDATE_TSIG_KEY', 'Nom de la clé TSIG', False), ('DNSUPDATE_TSIG_SECRET', 'Clé TSIG', True)],
                'Pour BIND, PowerDNS ou Knot. Algorithme : hmac-sha256. en général.'),
    'autre': ('Autre fournisseur', [], ''),
}
FIXES = {'ovh': {'OVH_ENDPOINT': 'ovh-eu'}}
INTERDITS = ('exec', 'manual')            # « exec » lance un programme : rien de tel depuis une page web
VARIABLE = re.compile(r'[A-Z][A-Z0-9_]{2,60}')
RESERVEES = re.compile(r'(LD|LEGO|SSL|GO|HTTPS?_PROXY|NO_PROXY|ALL_PROXY|PATH|HOME|EXEC|AWS_CONFIG|AWS_SHARED)(_.*|DEBUG|TRACEBACK)?|.*_(FILE|PATH|DIR|PROXY)')
LOCAUX = ('local', 'lan', 'home', 'internal', 'intranet', 'corp', 'arpa', 'localdomain', 'private', 'prive', 'test', 'invalid', 'example', 'localhost')


def nom_hote(nom):
    nom = R.nom_valide(nom).lower()
    if not all(re.fullmatch(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?', x) for x in nom.split('.')):
        raise Refus(f'Nom invalide : « {nom[:80]} ». Lettres, chiffres et tirets seulement')
    return nom


# ---------- certificats ----------

def openssl(*args, entree='', mdp=None, texte=True):
    """-> sortie, ou None. Le mot de passe passe par l'environnement : une ligne de commande est visible des autres programmes."""
    p = subprocess.run(['openssl', *args], input=entree.encode() if isinstance(entree, str) else entree, capture_output=True, timeout=30,
                       env={'PATH': '/usr/bin:/bin:/usr/local/bin', 'MDP': mdp or '', 'LC_ALL': 'C'})
    return None if p.returncode else p.stdout.decode('utf-8', 'replace') if texte else p.stdout


def ouvrir_pfx(contenu, mdp):
    try:
        brut = base64.b64decode(contenu, validate=True)
    except (binascii.Error, ValueError):
        raise Refus('Fichier PFX illisible') from None
    for ancien in ([], ['-legacy']):      # anciens algorithmes de Windows, refuses par defaut par OpenSSL 3
        t = openssl('pkcs12', '-nodes', '-passin', 'env:MDP', *ancien, entree=brut, mdp=mdp)
        if t:
            return t
    raise Refus('Fichier PFX illisible : vérifiez son mot de passe')


def infos(cert):
    """Ce que dit un certificat (PEM)."""
    t = openssl('x509', '-noout', '-subject', '-issuer', '-startdate', '-enddate', '-ext', 'subjectAltName', '-nameopt', 'RFC2253,utf8,-esc_msb', entree=cert) or \
        openssl('x509', '-noout', '-subject', '-issuer', '-startdate', '-enddate', '-nameopt', 'RFC2253,utf8,-esc_msb', entree=cert)
    if not t:
        raise Refus('Certificat illisible')

    def lire(cle):
        m = re.search(rf'^{cle}=\s*(.*)$', t, re.M)
        return m[1].strip() if m else ''

    def quand(cle):
        return int(datetime.datetime.strptime(lire(cle), '%b %d %H:%M:%S %Y GMT').replace(tzinfo=datetime.UTC).timestamp())
    sujet, emetteur = lire('subject'), lire('issuer')
    court = [re.search(rf'(?:^|,){c}=((?:\\.|[^,\\])+)', emetteur) for c in ('O', 'CN')]
    return {'sujet': sujet, 'autorite': emetteur, 'emetteur': re.sub(r'\\(.)', r'\1', ' '.join(m[1] for m in court if m))[:120], 'noms': [x.lower() for x in re.findall(r'DNS:([^,\s]+)', t)],
            'debut': quand('notBefore'), 'fin': quand('notAfter')}


def couvre(noms, nom):
    return any(n == nom or n.startswith('*.') and nom.partition('.')[2] == n[2:] for n in noms)


def reconnu(chaine):
    """Une autorite connue de tous a-t-elle signe ce certificat ? Sinon : autorite interne, ou certificat intermediaire oublie."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / 'c').write_text(chaine[0])
        (Path(d) / 'i').write_text('\n'.join(chaine[1:]))
        return openssl('verify', '-CAfile', AUTORITES, *(['-untrusted', f'{d}/i'] if chaine[1:] else []), f'{d}/c') is not None


def assembler(texte, mdp='', nom=''):
    """Texte PEM, dans n'importe quel ordre -> (cle et chaine pretes a servir, ce que dit le certificat)."""
    blocs = [(m[1], m[0].replace('\r', '') + '\n') for m in BLOC.finditer(texte)]
    certs, cles = [b for t, b in blocs if t.endswith('CERTIFICATE')], [b for t, b in blocs if t.endswith('PRIVATE KEY')]
    if not certs:
        raise Refus('Aucun certificat trouvé : il doit commencer par -----BEGIN CERTIFICATE-----')
    if not cles:
        raise Refus('Aucune clé privée trouvée : elle doit commencer par -----BEGIN PRIVATE KEY-----')
    if len(certs) > 20 or len(cles) > 1:
        raise Refus('Trop de certificats, ou plusieurs clés privées : donnez seulement ceux de l\'interface')
    cle = openssl('pkey', '-passin', 'env:MDP', entree=cles[0], mdp=mdp)
    if not cle:
        raise Refus('Clé privée illisible : ' + ('vérifiez son mot de passe' if 'ENCRYPTED' in cles[0] else 'le fichier est abîmé'))
    publique = openssl('pkey', '-pubout', entree=cle)
    feuille = next((c for c in certs if openssl('x509', '-noout', '-pubkey', entree=c) == publique), None)
    if not feuille:
        raise Refus('La clé privée ne correspond pas à ce certificat')
    x, chaine, reste = infos(feuille), [feuille], [(c, infos(c)) for c in certs if c != feuille]
    parent = x['autorite']
    while suivant := next((r for r in reste if r[1]['sujet'] == parent), None):
        reste.remove(suivant)
        if suivant[1]['autorite'] == parent:       # l'autorite racine : les navigateurs ont la leur
            break
        chaine.append(suivant[0])
        parent = suivant[1]['autorite']
    maintenant = datetime.datetime.now(datetime.UTC).timestamp()
    if x['fin'] < maintenant:
        raise Refus(f"Ce certificat a expiré le {datetime.datetime.fromtimestamp(x['fin']):%d/%m/%Y}")
    if x['debut'] > maintenant + 300:
        raise Refus('Ce certificat n\'est pas encore valable : vérifiez l\'heure de ce serveur')
    if nom and not couvre(x['noms'], nom):
        raise Refus(f"Ce certificat n'est pas fait pour {nom}. Il est valable pour : {', '.join(x['noms'][:8]) or 'aucun nom (les navigateurs le refuseraient)'}")
    pret = cle.rstrip() + '\n' + ''.join(chaine)
    contexte(pret)                        # OpenSSL l'accepte-t-il ?
    del x['sujet'], x['autorite']
    return pret, {**x, 'public': reconnu(chaine)}


def contexte(pret):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.options |= ssl.OP_NO_RENEGOTIATION | ssl.OP_NO_COMPRESSION
    c.num_tickets = 0
    c.set_alpn_protocols(['http/1.1'])
    d, f = tempfile.mkstemp()             # lisible par nous seuls ; ssl ne sait lire qu'un fichier
    try:
        with os.fdopen(d, 'w') as s:
            s.write(pret)
        c.load_cert_chain(f)
    except (ssl.SSLError, OSError) as e:
        raise Refus('Certificat refusé : ' + ('clé trop courte, 2048 bits au minimum' if 'TOO_SMALL' in str(e) else 'signature trop ancienne' if 'MD_TOO_WEAK' in str(e) else str(e)[:120])) from None
    finally:
        os.unlink(f)
    return c


# ---------- DNS public ----------

# DNS chiffre (DoH), par adresse IP : beaucoup de reseaux bloquent ou detournent le port 53 vers leur propre DNS,
# qui ne connait pas la version publique du domaine. Le HTTPS sortant, lui, est de toute facon necessaire.
DOH = ('https://1.1.1.1/dns-query', 'https://8.8.8.8/dns-query', 'https://9.9.9.9/dns-query')
# Serveurs DNS du domaine -> code du fournisseur
SERVEURS_DE = (('cloudflare', r'\.ns\.cloudflare\.com$'), ('ovh', r'\.(ovh\.(net|ca)|anycast\.me)$'), ('gandiv5', r'\.gandi\.net$'), ('infomaniak', r'\.infomaniak\.(ch|com)$'), ('ionos', r'\.ui-dns\.(com|de|org|biz)$'),
               ('scaleway', r'\.scw\.cloud$'), ('hetzner', r'\.(ns\.hetzner\.(com|de)|first-ns\.de|second-ns\.(de|com))$'), ('digitalocean', r'\.digitalocean\.com$'))


def demander_doh(question):
    """Question DNS brute -> reponse brute. Essaie chaque service, dans l'ordre."""
    erreur = OSError('aucun service')
    for url in DOH:
        try:
            q = urllib.request.Request(url, question, {'Content-Type': 'application/dns-message', 'Accept': 'application/dns-message'})
            with urllib.request.urlopen(q, timeout=5) as r:
                return r.read(65535)
        except (OSError, ValueError) as e:
            erreur = e
    raise OSError(str(erreur))


def interroger(nom, genre):
    """-> valeurs de la reponse, en texte"""
    r = dns.message.from_wire(demander_doh(dns.message.make_query(nom, genre).to_wire()))
    return [v.to_text().rstrip('.').lower() for s in r.answer for v in s if dns.rdatatype.to_text(s.rdtype) == genre]


def zone_publique(nom):
    """-> (domaine, ses serveurs DNS, code du fournisseur reconnu), d'apres le DNS public. (None, [], '') s'il n'existe pas."""
    parties = nom.split('.')
    for i in range(len(parties) - 1):
        zone = '.'.join(parties[i:])
        if l := interroger(zone, 'NS'):
            return zone, sorted(l), next((code for code, motif in SERVEURS_DE if all(re.search(motif, s) for s in l)), '')
    return None, [], ''


def autorite_joignable(zone, serveurs):
    """Peut-on interroger directement les serveurs du domaine ? Non si le port 53 est ferme, ou detourne."""
    for s in serveurs[:2]:
        try:
            ip = interroger(s, 'A')[0]
            r = dns.query.udp(dns.message.make_query(zone, 'SOA'), ip, 3)
            if r.rcode() == dns.rcode.NOERROR and r.flags & dns.flags.AA and r.answer:
                return True
        except (dns.exception.DNSException, OSError, IndexError):
            continue
    return False


class PontDNS:
    """Petit serveur DNS, sur cette machine seulement, qui passe les questions de lego au DNS chiffre."""

    def __enter__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(('127.0.0.1', 0))
        threading.Thread(target=self.servir, daemon=True).start()
        return f"127.0.0.1:{self.s.getsockname()[1]}"

    def servir(self):
        while True:
            try:
                q, de = self.s.recvfrom(4096)
            except OSError:               # ferme
                return
            threading.Thread(target=self.repondre, args=(q, de), daemon=True).start()

    def repondre(self, q, de):
        with contextlib.suppress(OSError, dns.exception.DNSException):
            try:
                r = demander_doh(q)
            except OSError:
                r = dns.message.make_response(dns.message.from_wire(q))
                r.set_rcode(dns.rcode.SERVFAIL)
                r = r.to_wire()
            self.s.sendto(r, de)

    def __exit__(self, *_):
        self.s.close()


# ---------- Let's Encrypt ----------

def reglage_acme(fournisseur, valeurs, anciennes):
    """Verifie ce que l'utilisateur a saisi. -> (code de lego, {variable: valeur}). Un secret laisse vide garde l'ancienne valeur."""
    if fournisseur not in FOURNISSEURS or not isinstance(valeurs, dict):
        raise Refus('Fournisseur DNS inconnu')
    if fournisseur == 'autre':
        code = str(valeurs.get('code', '')).strip().lower()
        if not re.fullmatch(r'[a-z0-9-]{2,40}', code) or code in INTERDITS:
            raise Refus('Code du fournisseur invalide : prenez celui de la liste https://go-acme.github.io/lego/dns/')
        r = {}
        for ligne in str(valeurs.get('variables', '')).splitlines():
            if ligne := ligne.strip():
                n, egal, v = ligne.partition('=')
                n, v = n.strip(), v.strip().strip('"\'')
                if not egal or not VARIABLE.fullmatch(n) or RESERVEES.fullmatch(n):
                    raise Refus(f'Variable refusée : « {n[:60]} ». Une par ligne, sous la forme NOM=valeur')
                r[n] = v
        r = r or anciennes
    else:
        code, r = fournisseur, dict(FIXES.get(fournisseur, {}))
        for variable, texte, _ in FOURNISSEURS[fournisseur][1]:
            r[variable] = str(valeurs.get(variable) or '').strip() or anciennes.get(variable, '')
            if not r[variable]:
                raise Refus(f'{texte} : à remplir')
    if not r:
        raise Refus('Donnez les identifiants de votre fournisseur DNS')
    if len(r) > 20 or any(len(v) > 4000 or re.search(r'[\x00-\x1f\x7f]', v) for v in r.values()):
        raise Refus('Identifiants invalides')
    return code, r


def obtenir(dossier, nom, email, code, valeurs):
    """Demande un certificat, valide par un enregistrement DNS temporaire. -> texte PEM (certificat et cle)."""
    dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
    options = [f'--server={s}'] if (s := os.environ.get('ACME_SERVEUR', '').strip()) else []
    zone, serveurs, interne = None, [], bool(options)      # une autorite interne delivre aussi des noms internes
    try:
        zone, serveurs, _ = zone_publique(nom)
    except (OSError, dns.exception.DNSException):
        if not interne:
            raise Refus('Ce serveur Docker ne joint pas le DNS public. Il doit pouvoir ouvrir en HTTPS 1.1.1.1, 8.8.8.8 ou 9.9.9.9') from None
    if not zone and not interne:
        raise Refus(f"Le domaine de {nom} n'existe pas dans le DNS public : Let's Encrypt ne peut pas le vérifier")
    attente = os.environ.get('ACME_ATTENTE', '').strip()
    if not attente.isdigit() and zone and not autorite_joignable(zone, serveurs):
        attente = '120'                   # on ne peut pas verifier que l'enregistrement est en place : on lui laisse le temps
    if attente.isdigit():
        options.append(f'--dns.propagation-wait={int(attente)}s')
    env = {'PATH': '/usr/bin:/bin:/usr/local/bin', 'HOME': '/tmp', **valeurs}
    if ca := os.environ.get('ACME_CA', '').strip():
        env['LEGO_CA_CERTIFICATES'] = ca
    try:
        with PontDNS() as pont:
            p = subprocess.run(['lego', '--accept-tos', f'--email={email}', f'--domains={nom}', f'--path={dossier}', f'--dns={code}', *([f'--dns.resolvers={pont}'] if zone else []), *options, 'run'],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500, env=env)
    except subprocess.TimeoutExpired:
        raise Refus('Let\'s Encrypt n\'a pas répondu à temps') from None
    except FileNotFoundError:
        raise Refus('Programme lego absent : reconstruisez l\'image avec ./install.sh') from None
    if p.returncode:
        raise Refus(erreur_acme(p.stdout.decode('utf-8', 'replace'), valeurs))
    try:
        return ''.join((dossier / 'certificates' / f'{nom}.{x}').read_text() for x in ('key', 'crt'))
    except OSError:
        raise Refus('Let\'s Encrypt n\'a renvoyé aucun certificat') from None


# Erreurs courantes, de la plus precise a la plus generale
CAUSES = ((r'invalidContact|invalid contact|contact email', 'Adresse e-mail refusée : vérifiez ce qui suit le @'),
          (r'rateLimited|too many', 'Trop de demandes : Let\'s Encrypt impose d\'attendre avant de recommencer'),
          (r'CAA', 'Votre domaine interdit Let\'s Encrypt : corrigez son enregistrement CAA'),
          (r'unable to communicate with the API server|context deadline exceeded|connection refused|no such host', 'Le fournisseur DNS ne répond pas : vérifiez son adresse et le pare-feu'),
          (r'\b(401|403)\b|unauthori[sz]ed|forbidden|authenticat|invalid (api )?(key|token|credential)|not (valid|granted)|access denied|permission', 'Identifiants refusés par le fournisseur DNS : vérifiez le jeton et ses droits'),
          (r'could not find (the )?(start of authority|zone)|zone .*not found|no zone|failed to find zone', 'Ce fournisseur DNS ne gère pas votre domaine, ou le jeton n\'y donne pas accès'),
          (r'Incorrect TXT|No TXT record|propagation|time limit exceeded', 'L\'enregistrement DNS temporaire n\'a pas été vu à temps. Recommencez dans quelques minutes'),
          (r'no such host|connection refused|timeout|unreachable|x509|certificate', 'Le fournisseur DNS ne répond pas : vérifiez son adresse et le pare-feu'))


def erreur_acme(t, valeurs):
    """Garde la cause, sans les secrets ni le deroulement."""
    for v in sorted(valeurs.values(), key=len, reverse=True):
        if len(v) > 3:
            t = t.replace(v, '***')
    l = [re.sub(r'^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d ', '', x).strip() for x in t.splitlines()]
    l = [x for x in l if x and not x.startswith(('[INFO]', '[WARN]'))]
    t = re.sub(r'\s+', ' ', ' '.join(l[-6:]))
    t = re.sub(r'^.*?Could not obtain certificates:? *|^error: *|(error: )?one or more domains had a problem: *', '', t)
    cause = next((c for motif, c in CAUSES if re.search(motif, t, re.I)), 'Certificat refusé')
    return f"{cause}. Détail : {t[:500] or 'aucun'}"


# ---------- couche TLS de waitress ----------

class CanalTLS(HTTPChannel):
    """Une connexion HTTPS. Rien n'attend : une connexion muette ou trop lente ne bloque pas les autres."""

    def __init__(self, serveur, sock, *a, **k):
        sock.setblocking(False)
        self.verrou = threading.RLock()   # lecture et envoi viennent de fils differents
        self.pret = self.envoyer = False  # poignee de main finie ; elle attend de pouvoir envoyer
        super().__init__(serveur, serveur.contexte.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), *a, **k)

    def poignee(self):
        try:
            with self.verrou:
                self.socket.do_handshake()
            self.pret, self.envoyer = True, False
        except ssl.SSLWantReadError:
            self.envoyer = False
        except ssl.SSLWantWriteError:
            self.envoyer = True
        except (OSError, ValueError):     # pas du HTTPS, navigateur trop ancien, connexion coupee
            self.handle_close()
        return self.pret

    def readable(self):
        return super().readable() if self.pret else not self.will_close

    def writable(self):
        return super().writable() if self.pret else self.envoyer or self.will_close

    def handle_write(self):
        if self.pret or self.will_close or self.poignee():
            super().handle_write()

    def handle_read(self):
        if not self.pret and not self.poignee():
            return
        while self.connected:             # vide ce que TLS a deja dechiffre : le systeme ne le signalerait plus
            try:
                with self.verrou:
                    data = self.socket.recv(self.adj.recv_bytes)
                    reste = self.socket.pending()
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                return
            except (OSError, ValueError):
                data = b''
            if not data:
                self.handle_close()
                return
            self.last_activity = time.time()
            self.received(data)
            if not reste:
                return

    def send(self, data, do_close=True):
        try:
            with self.verrou:
                return self.socket.send(data)
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return 0
        except (OSError, ValueError):
            if do_close:
                self.handle_close()
            else:
                self.will_close = True    # ferme ensuite par le fil principal
            return 0

    def handle_close(self):
        if self.pret and self.connected:
            with self.verrou, contextlib.suppress(OSError, ValueError):
                self.socket.unwrap()      # dit au navigateur que la fin est voulue
        super().handle_close()


def chiffrer(serveur):
    """Fait parler HTTPS a un serveur waitress. Sans certificat, il ferme les connexions."""
    serveur.contexte, accepter = None, serveur.accept

    def accept():
        r = accepter()
        if r and not serveur.contexte:
            r[0].close()
            return None
        return r

    def canal(*a, **k):
        try:
            CanalTLS(*a, **k)
        except (OSError, ValueError):     # deja repartie
            with contextlib.suppress(OSError):
                a[1].close()
    serveur.accept, serveur.channel_class = accept, canal
    return serveur
