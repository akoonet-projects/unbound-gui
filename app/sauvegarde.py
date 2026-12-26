"""Sauvegarde de l'interface : une archive chiffree avec un mot de passe, a garder ailleurs que sur ce serveur.

Format : ENTETE, sel (16 octets), archive tar.xz chiffree en AES-256 par openssl, puis HMAC-SHA256 du tout.
Le HMAC est verifie avant tout dechiffrement : un fichier modifie, ou un mauvais mot de passe, n'est jamais lu."""
import hashlib
import hmac
import io
import json
import lzma
import os
import re
import secrets
import subprocess
import tarfile

from regles import Refus

ENTETE = b'unbound-gui sauvegarde 1\n'
MDP_MIN = 12
TAILLE_MAX = 1_350_000                    # une fois en base64, tient dans une demande de 2 Mo
CLAIR_MAX = 200_000_000
MANIFESTE = 'sauvegarde.json'
SIMPLES = ('motdepasse', 'utilisateurs.json', 'serveurs.json', 'sources.json', 'dhcp.json', 'dhcp_secours.json', 'https.json', 'interface.json',
           'racine.json', 'journal.json', 'inventaire.json', 'comptes.json', 'ssh/id_ed25519', 'ssh/id_ed25519.pub', 'ssh/known_hosts', 'https/serveur.pem', 'https/acme.json')
VERSIONS = re.compile(r'historique/\d{8}-\d{6}-\d{6}\.json')
INDISPENSABLES = {'motdepasse', 'serveurs.json', 'ssh/id_ed25519', 'ssh/id_ed25519.pub'}


def _cles(mdp, sel):
    k = hashlib.scrypt(mdp.encode(), salt=sel, n=65536, r=8, p=1, maxmem=132 * 65536 * 8, dklen=64)
    return k[:32].hex(), k[32:]


def _openssl(sens, donnees, cle):
    """La cle passe par un tube : elle n'apparait pas dans la liste des programmes."""
    lecture, ecriture = os.pipe()
    try:
        os.write(ecriture, cle.encode())
        os.close(ecriture)
        r = subprocess.run(['openssl', 'enc', sens, '-aes-256-cbc', '-pbkdf2', '-iter', '1000', '-pass', f'fd:{lecture}'], input=donnees, capture_output=True, pass_fds=(lecture,), timeout=60)
    finally:
        os.close(lecture)
    if r.returncode:
        raise Refus('Sauvegarde impossible à chiffrer ou à déchiffrer')
    return r.stdout


def mot_de_passe(mdp):
    if len(mdp) < MDP_MIN:
        raise Refus('Mot de passe trop court : 12 caractères au minimum')
    if len(mdp) > 200:
        raise Refus('Mot de passe trop long : 200 caractères au plus')


def chiffrer(clair, mdp):
    mot_de_passe(mdp)
    sel = secrets.token_bytes(16)
    cle, sceau = _cles(mdp, sel)
    x = ENTETE + sel + _openssl('-e', clair, cle)
    return x + hmac.digest(sceau, x, 'sha256')


def dechiffrer(x, mdp):
    if not x.startswith(ENTETE) or len(x) < len(ENTETE) + 64:
        raise Refus('Ce fichier n\'est pas une sauvegarde de l\'interface')
    n = len(ENTETE)
    cle, sceau = _cles(mdp[:200], x[n:n + 16])
    if not hmac.compare_digest(hmac.digest(sceau, x[:-32], 'sha256'), x[-32:]):
        raise Refus('Mot de passe de la sauvegarde incorrect, ou fichier abîmé')
    return _openssl('-d', x[n + 16:-32], cle)


def creer(dossier, mdp, version, date, serveurs):
    """-> le contenu du fichier. Garde autant d'historique que possible, du plus recent au plus ancien."""
    mot_de_passe(mdp)
    fichiers = {n: (dossier / n).read_bytes() for n in SIMPLES if (dossier / n).is_file()}
    fichiers['serveurs.json'] = json.dumps(serveurs, ensure_ascii=False).encode()
    anciens = sorted((dossier / 'historique').glob('*.json'), reverse=True)
    while True:
        b = io.BytesIO()
        with lzma.open(b, 'w', preset=6) as z, tarfile.open(fileobj=z, mode='w|') as t:
            for nom, c in ((MANIFESTE, json.dumps({'version': version, 'date': date}).encode()), *fichiers.items(), *((f'historique/{f.name}', f.read_bytes()) for f in anciens)):
                i = tarfile.TarInfo(nom)
                i.size = len(c)
                t.addfile(i, io.BytesIO(c))
        if b.tell() <= TAILLE_MAX or not anciens:
            return chiffrer(b.getvalue(), mdp)
        anciens = anciens[:len(anciens) * 2 // 3]


def ouvrir(x, mdp, version):
    """-> (manifeste, {nom: contenu}). Refuse tout ce qui n'est pas une sauvegarde complete et lisible."""
    fichiers, total = {}, 0
    clair = dechiffrer(x, mdp)
    try:
        with lzma.open(io.BytesIO(clair)) as z, tarfile.open(fileobj=z, mode='r|') as t:
            for i in t:
                total += i.size
                if not i.isreg() or total > CLAIR_MAX or i.name != MANIFESTE and i.name not in SIMPLES and not VERSIONS.fullmatch(i.name):
                    raise ValueError(i.name)
                fichiers[i.name] = t.extractfile(i).read()
        for nom, c in fichiers.items():
            if nom.endswith('.json'):
                json.loads(c)
        m = json.loads(fichiers.pop(MANIFESTE))
        if not fichiers.keys() >= INDISPENSABLES:
            raise ValueError('incomplet')
        plus_recente = [int(n) for n in m['version'].split('.')] > [int(n) for n in version.split('.')]
    except (ValueError, KeyError, TypeError, AttributeError, EOFError, lzma.LZMAError, tarfile.TarError) as e:
        raise Refus('Sauvegarde incomplète ou illisible') from e
    if plus_recente:
        raise Refus(f"Cette sauvegarde vient de la version {m['version']}, plus récente : mettez d'abord l'interface à jour")
    return m, fichiers
