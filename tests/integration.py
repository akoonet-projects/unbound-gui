"""Lance par integration.sh : pilote l'application contre un vrai Unbound."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import app as A

A.preparer()
A.app.testing = True
c = A.app.test_client()
HOTE = next(iter(A.SERVEURS.values()))['hote']


def post(chemin, attendu=200, **corps):
    r = c.post('/api/' + chemin, json=corps, headers={'X-Jeton': JETON})
    assert r.status_code == attendu, (chemin, r.status_code, r.json)
    if attendu == 200 and 'resultats' in r.json:
        assert all(x['ok'] for x in r.json['resultats']), r.json
    return r.json


def reponse(nom, type_='A', serveur=HOTE):
    r = A.dns.query.udp(A.dns.message.make_query(nom, type_), serveur, 5)
    return A.dns.rcode.to_text(r.rcode()), [x.to_text() for s in r.answer for x in s]


assert c.get('/api/tout').status_code == 401
assert c.post('/api/connexion', json={'mot_de_passe': 'faux'}).status_code == 403
JETON = ''
JETON = post('connexion', mot_de_passe=os.environ['MOT_DE_PASSE'])['jeton']
assert c.post('/api/nom', json={}, headers={'X-Jeton': 'é'.encode().decode('latin-1')}).status_code == 403

# Mot de passe : repris de .env une seule fois, garde sous forme d'empreinte
f = A.DATA / 'motdepasse'
assert os.environ['MOT_DE_PASSE'] not in f.read_text() and f.read_text().startswith('scrypt:') and f.stat().st_mode & 0o77 == 0
autre = A.app.test_client()
assert autre.post('/api/connexion', json={'mot_de_passe': os.environ['MOT_DE_PASSE']}).status_code == 200
post('motdepasse', 403, actuel='faux', nouveau='nouveau-mot-de-passe')
post('motdepasse', 409, actuel=os.environ['MOT_DE_PASSE'], nouveau='court')
post('motdepasse', actuel=os.environ['MOT_DE_PASSE'], nouveau="nouveau 'mot' $de# passe é")
assert c.get('/api/etat').status_code == 200 and autre.get('/api/etat').status_code == 401
assert autre.post('/api/connexion', json={'mot_de_passe': os.environ['MOT_DE_PASSE']}).status_code == 403
A.preparer()
assert autre.post('/api/connexion', json={'mot_de_passe': "nouveau 'mot' $de# passe é"}).status_code == 200

# Noms locaux
post('nom', nom='nas.exemple.fr', a=['192.168.1.20'], aaaa=['2001:db8::20'], sous_domaines=True, inverse=True)
assert reponse('nas.exemple.fr') == ('NOERROR', ['192.168.1.20'])
assert reponse('x.nas.exemple.fr', 'AAAA') == ('NOERROR', ['2001:db8::20'])
assert reponse('20.1.168.192.in-addr.arpa', 'PTR') == ('NOERROR', ['nas.'])
if os.environ.get('IPV6'):
    assert reponse('nas.exemple.fr', serveur='::1') == ('NOERROR', ['192.168.1.20'])
    print('IPv6 : OK')

# Une valeur invalide est refusee et rien ne change
t = c.get('/api/tout').json
assert t['version'] == A.VERSION
post('fichier', 409, texte=t['fichier'] + 'local-data: "a.fr A 1.2.3.400"\n', sha=t['fichier_sha'])
post('fichier', 409, texte=t['fichier'] + 'include: "/etc/shadow"\n', sha=t['fichier_sha'])
assert c.get('/api/tout').json['fichier_sha'] == t['fichier_sha']
assert reponse('nas.exemple.fr')[1] == ['192.168.1.20']

# Blocage, exception, retrait
post('blocage', liste='bloques', ajouter=['pub.example', 'café.example'])
assert reponse('a.pub.example')[0] == reponse('xn--caf-dma.example')[0] == 'NXDOMAIN'
assert c.get('/api/tester?nom=a.pub.example').json['origine']['genre'] == 'bloque'
post('blocage', 409, liste='bloques', ajouter=['exemple.fr'])
post('blocage', liste='bloques', retirer=['pub.example', 'xn--caf-dma.example'])
assert c.get('/api/tout').json['bloques'] == []

# Lien symbolique conserve, modification a la main visible, historique
subprocess.run('mv /etc/unbound/a-records.conf /etc/unbound/vrai.conf; ln -s vrai.conf /etc/unbound/a-records.conf', shell=True, check=True)
post('nom', nom='tv.exemple.fr', a=['192.168.1.30'], aaaa=[], sous_domaines=False)
assert Path('/etc/unbound/a-records.conf').is_symlink() and reponse('tv.exemple.fr')[1] == ['192.168.1.30']
h = c.get('/api/historique').json
premier = h[-1]['id']
assert c.get('/api/historique/' + premier).json['diff']
post('historique/' + premier)
assert c.get('/api/tout').json['noms'] == []

e = c.get('/api/etat').json[0]
assert e['actif'], e

# Import de unbound.conf : le bloc simple est repris, le bloc chiffre reste en place
t = c.get('/api/tout').json
assert [(z['nom'], z['adresses'], z['sans_dnssec']) for z in t['zones']] == [('ancienne.lan', ['192.0.2.53'], True)], t['zones']
assert {r['reseau']: r['nom'] for r in t['reseaux']} == {HOTE + '/32': 'Conteneur', '192.168.77.0/24': ''}, t['reseaux']
assert 'chiffree.example' in [z['nom'] for z in e['redirections']]

# Redirections : domaine, resolution inverse, cache vide au changement
assert reponse('srv.entreprise.lan')[1] == []
post('zone', nom='entreprise.lan', adresses=[HOTE + '@5355'], sans_dnssec=True, prive=True)
assert reponse('srv.entreprise.lan') == ('NOERROR', ['192.168.103.50'])
post('zone', nom='192.168.103.0/24', adresses=[HOTE + '@5355'], sans_dnssec=True, prive=True)
assert reponse('50.103.168.192.in-addr.arpa', 'PTR') == ('NOERROR', ['srv.entreprise.lan.'])
assert c.get('/api/tester?nom=srv.entreprise.lan').json['origine']['genre'] == 'redirige'
post('blocage', 409, liste='bloques', ajouter=['entreprise.lan'])
post('zone/supprimer', nom='entreprise.lan')
assert reponse('srv.entreprise.lan')[1] == []

# Reseaux autorises
post('nom', nom='tv.exemple.fr', a=['192.168.1.30'], aaaa=[], sous_domaines=False)
post('reseau', nom='Test', reseau='10.9.0.0/16', action='allow')
post('reseau/supprimer', 409, reseau='10.77.0.0/16')
post('reseau', ancien=HOTE + '/32', reseau=HOTE + '/32', action='refuse')
assert reponse('tv.exemple.fr')[0] == 'REFUSED'
post('reseau', ancien=HOTE + '/32', reseau=HOTE + '/32', action='allow')
assert reponse('tv.exemple.fr')[1] == ['192.168.1.30']

# Statistiques
A.mesurer()
for _ in range(20):
    reponse('tv.exemple.fr')
A.time.sleep(1.1)
A.mesurer()
s = c.get('/api/stats?periode=24h').json
assert s['serveurs'][0]['total']['requetes'] == 20 and s['mesures'] == 1, s
assert c.get('/metrics').status_code == 404
A.JETON_METRIQUES = 'jeton-de-test'
assert c.get('/metrics').status_code == 401
m = c.get('/metrics', headers={'Authorization': 'Bearer jeton-de-test'})
assert m.status_code == 200 and 'unbound_queries_total{server="dns1"} ' in m.text and 'unbound_up{server="dns1"} 1' in m.text

# Sites demandes : rien par defaut, puis sans appareils, puis avec
assert c.get('/api/sites').json['mode'] == 'non'
post('blocage', liste='bloques', ajouter=['pub.example'])
reponse('avant.exemple.fr')
A.time.sleep(1.2)
post('journal', mode='sites', jours=7)
for _ in range(3):
    reponse('tv.exemple.fr')
    reponse('www.pub.example')
A.time.sleep(1.2)
A.relever_sites()
x = c.get('/api/sites').json
assert x['etats'] == {'dns1': 'ok'}, x
assert ['tv.exemple.fr', 3, 0] in x['demandes'] and x['bloques'] == [['www.pub.example', 3]], x
assert x['appareils'] == [] and 'avant.exemple.fr' not in str(x), x
post('journal', mode='appareils', jours=7)
reponse('tv.exemple.fr')
A.time.sleep(1.2)
A.relever_sites()
A.relever_sites()                         # rien n'est compte deux fois
x = c.get('/api/sites?appareil=' + HOTE).json
assert x['demandes'] == [['tv.exemple.fr', 1, 0]] and [a[:2] for a in x['appareils']] == [[HOTE, 1]], x
# DNSSEC : compteurs presents ; reponse verifiee si le reseau le permet
s = A.ssh('dns1', 'stats').decode()
assert 'num.answer.secure=' in s and 'num.answer.bogus=' in s, s
for nom in ('internetsociety.org', 'dnssec-failed.org'):
    try:
        reponse(nom)
    except Exception as err:
        print('DNSSEC', nom, err)
print('DNSSEC reel :', [x for x in A.ssh('dns1', 'stats').decode().split() if 'secure=' in x or 'bogus=' in x])
# Echecs, domaines et efficacite des listes
A.ecrire_json('sources.json', [{'id': 'une', 'nom': 'Une', 'url': 'http://a.fr/', 'active': True}, {'id': 'deux', 'nom': 'Deux', 'url': 'http://b.fr/', 'active': True}])
A.ecrire('listes/une.txt', 'pub.example\nautre.example')
A.ecrire('listes/deux.txt', 'rien.example')
for _ in range(2):
    reponse('absent.invalid')
A.time.sleep(1.2)
A.relever_sites()
x = c.get('/api/sites?grouper=1').json
assert ['absent.invalid', 2, 0] in x['echecs'] and not x['anciens'] and 'www.pub.example' not in str(x['echecs']), x['echecs']
assert ['exemple.fr', 4, 0, 1] in x['demandes'], x['demandes']
assert c.get('/api/sites/appareils?site=absent.invalid').json == [[HOTE, 2, 0, 2]]
assert c.get('/api/sites/domaine?domaine=exemple.fr').json == {'sites': [['tv.exemple.fr', 4, 0]], 'appareils': [[HOTE, 1, 0]]}
assert c.get('/api/sites/domaine?domaine=xemple.fr').json['sites'] == []
x = c.get('/api/sites/listes').json
assert x == {'total': 3, 'autres': 0, 'listes': [{'nom': 'Une', 'demandes': 3, 'sites': 1, 'seule': 0}, {'nom': 'Domaines bloqués à la main', 'demandes': 3, 'sites': 1, 'seule': 0},
                                                 {'nom': 'Deux', 'demandes': 0, 'sites': 0, 'seule': 0}]}, x
A.ecrire_json('sources.json', [])
print('Echecs, domaines, listes : OK')
post('journal', mode='sites', jours=7)
x = c.get('/api/sites').json
assert x['appareils'] == [] and ['tv.exemple.fr', 4, 0] in x['demandes'], x

# Pays des serveurs : base simulee, questions de l'interface absentes des statistiques
import hashlib  # noqa: E402

vrai = A.recuperer
base_test = ('1.0.0.0,1.0.0.255,AU\n' + ''.join(f'2.{i // 256}.{i % 256}.0,2.{i // 256}.{i % 256}.255,FR\n' for i in range(1200))).encode()
A.recuperer = lambda u, public=False: base_test if u == A.P.URL else b'mauvaise'
post('journal', 409, mode='sites', jours=7, pays=True)
A.recuperer = lambda u, public=False: base_test if u == A.P.URL else hashlib.sha256(base_test).hexdigest().encode()
post('nom', nom='loin.exemple.fr', a=['1.0.0.7'], aaaa=[], sous_domaines=False)
post('journal', mode='sites', jours=7, pays=True)
for _ in range(2):
    reponse('loin.exemple.fr')
A.time.sleep(1.2)
A.relever_sites()
A.relever_pays()
x = c.get('/api/sites').json
assert not x['erreur_pays'] and ['AU', 2, 1, ['loin.exemple.fr']] in x['parpays'] and 'LAN' in [i[0] for i in x['parpays']], x
A.time.sleep(1.2)
A.relever_sites()
assert ['loin.exemple.fr', 2, 0] in c.get('/api/sites').json['demandes'], 'questions de l\'interface comptees'

# Serveurs racine
avant = Path('/etc/unbound/root.hints').read_text()
liste = avant.replace('199.9.14.201', '170.247.170.2').replace('October 01, 2020', 'December 22, 2026')
assert c.get('/api/etat').json[0]['racine']['date'] == 'October 01, 2020'
A.recuperer = lambda u, public=False: b'<html>erreur</html>'
post('racine', 409)
assert Path('/etc/unbound/root.hints').read_text() == avant
A.recuperer = lambda u, public=False: liste.encode()
assert post('racine')['resultats'][0]['message'] == 'Mis à jour' and '170.247.170.2' in Path('/etc/unbound/root.hints').read_text()
assert post('racine')['resultats'][0]['message'] == 'Déjà à jour'
e = c.get('/api/etat').json[0]['racine']
assert e['date'] == 'December 22, 2026' and e['empreinte'] == c.get('/api/racine').json['empreinte'], e
p = subprocess.run(['/usr/local/sbin/keabound-gui-agent', 'racine'], input=b'. 1 NS evil.fr.\n', capture_output=True)
assert p.returncode and '170.247.170.2' in Path('/etc/unbound/root.hints').read_text()
# Le compte unbound possede /var/lib/unbound : un lien pose par lui ne doit pas faire ecrire root ailleurs
conf, chemin, vital = Path('/etc/unbound/unbound.conf').read_text(), Path('/var/lib/unbound/root.hints'), Path('/root/vital')
assert '"/etc/unbound/root.hints"' in conf
Path('/etc/unbound/unbound.conf').write_text(conf.replace('"/etc/unbound/root.hints"', f'"{chemin}"'))
subprocess.run('chown unbound /var/lib/unbound; runuser -u unbound -- sh -c "cat > /var/lib/unbound/root.hints"', input=avant, text=True, shell=True, check=True)
subprocess.run(['unbound-control', 'reload'], check=True, capture_output=True)
assert post('racine')['resultats'][0]['message'] == 'Mis à jour' and '170.247.170.2' in chemin.read_text() and chemin.owner() == 'unbound'
chemin.unlink()
vital.write_text('vital')
chemin.symlink_to(vital)
assert post('racine')['resultats'][0]['message'] == A.MESSAGES_RACINE['ailleurs'] and vital.read_text() == 'vital'
chemin.unlink()
Path('/etc/unbound/unbound.conf').write_text(conf)
subprocess.run(['unbound-control', 'reload'], check=True, capture_output=True)
# Vrais telechargements : signales, sans faire echouer le test si le reseau manque
A.recuperer = vrai
for nom, f in (('root.hints', A.maj_racine), ('base des pays', A.maj_pays), ('red.flag.domains', lambda: A.telecharger({'id': 'reel', 'url': 'https://dl.red.flag.domains/pihole/red.flag.domains.txt'}))):
    try:
        print('Telechargement reel', nom, ': OK', f() or '')
    except Exception as err:
        print('Telechargement reel', nom, ': ECHEC', err)
post('journal', 409, mode='sites', jours=99)
post('journal', mode='non', jours=7)
assert c.get('/api/sites').json['demandes'] == []

# Gestion des serveurs
for faux in ({'nom': 'dns1', 'adresse': '192.0.2.1'}, {'nom': 'x', 'adresse': HOTE}, {'nom': 'x', 'adresse': '-oProxyCommand=id'}, {'nom': 'x y', 'adresse': '192.0.2.1'},
             {'nom': 'x', 'adresse': '192.0.2.1', 'port': '0'}, {'nom': '-x', 'adresse': '192.0.2.1'}):
    post('serveur', 409, **faux)
post('serveur/supprimer', 409, nom='dns1')
post('serveur', nom='dns2', adresse='127.0.0.1', port='1')
x = c.get('/api/tout').json['serveurs']
assert [(s['nom'], s['ok']) for s in x] == [('dns1', True), ('dns2', False)], x
r = c.post('/api/nom', json={'nom': 'partiel.fr', 'a': ['192.168.1.77']}, headers={'X-Jeton': JETON}).json['resultats']
assert [i['ok'] for i in r] == [True, False], r
post('serveur/supprimer', nom='dns2')
post('serveur', ancien='dns1', nom='principal', adresse=HOTE)
assert c.get('/api/stats?periode=24h').json['serveurs'][0]['total']['requetes'] >= 20
A.SERVEURS = {}
A.preparer()                              # relu au demarrage, sans tenir compte de .env
assert list(A.SERVEURS) == ['principal'] and c.get('/api/tout').json['serveurs'][0]['ok']
post('serveur', ancien='principal', nom='dns1', adresse=HOTE)

# Nouveau serveur : reprise des reglages d'un autre
import io, shlex, shutil, tarfile, threading  # noqa: E401, E402

from werkzeug.serving import make_server  # noqa: E402

A.IP_DOCKER, A.PORT_WEB = HOTE, '8099'
threading.Thread(target=make_server(HOTE, 8099, A.app, threaded=True).serve_forever, daemon=True).start()
post('nom', nom='copie.exemple.fr', a=['192.168.1.88'], aaaa=[], sous_domaines=False)
post('serveur', nom='neuf', adresse='127.0.0.1')
post('modele', 409, source='neuf', cible='dns1')
post('modele', 409, source='dns1', cible='dns1')
Path('/etc/unbound/secret.key').write_text('secret')
cmd = post('modele', source='dns1', cible='neuf')['commande']
args = shlex.split(cmd.split('/setup.sh ')[1])
assert len(args) == 5 and c.get('/modele/faux').status_code == 404
contenu = c.get('/modele/' + args[2].split('/')[-1]).data
noms = tarfile.open(fileobj=io.BytesIO(contenu)).getnames()
assert hashlib.sha256(contenu).hexdigest() == args[3] and 'unbound.conf' in noms and not [n for n in noms if n.endswith(('.key', '.pem'))], noms


def setup(*a):
    p = subprocess.run(['bash', 'server/setup.sh', *a], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


original = Path('/etc/unbound/unbound.conf').read_text()
shutil.copytree('/etc/unbound', '/tmp/original', symlinks=True)
for f in Path('/etc/unbound').rglob('*.conf'):
    f.unlink()
vierge = f'server:\n  interface: {HOTE}\n  access-control: 0.0.0.0/0 allow\nremote-control:\n  control-enable: yes\n  control-interface: /run/unbound.ctl\n'
Path('/etc/unbound/unbound.conf').write_text(vierge)
# Empreinte fausse, puis reglages refuses par Unbound : la configuration d'origine reste
code, s = setup(*args[:3], '0' * 64, args[4])
assert code and "rien n'a ete change" in s and Path('/etc/unbound/unbound.conf').read_text() == vierge, s
b = io.BytesIO()
with tarfile.open(fileobj=b, mode='w:gz') as t:
    i = tarfile.TarInfo('unbound.conf')
    i.size = 14
    t.addfile(i, io.BytesIO(b'server:\n  xx:1\n'))
A.MODELES['casse'] = (A.time.time() + 60, b.getvalue())
code, s = setup(*args[:2], args[2].rsplit('/', 1)[0] + '/casse', hashlib.sha256(b.getvalue()).hexdigest(), args[4])
assert code and "origine remise en place" in s and Path('/etc/unbound/unbound.conf').read_text() == vierge, s
subprocess.run(['unbound-control', 'status'], check=True, capture_output=True)      # socket conseillee par setup.sh
# La commande affichee, telle quelle ; puis avec des scripts modifies en chemin
faux = cmd.replace(hashlib.sha256(A.liaison()).hexdigest(), '0' * 64)
p = subprocess.run(['bash', '-c', faux], capture_output=True, text=True)
assert faux != cmd and p.returncode and 'relie' not in p.stdout and Path('/etc/unbound/unbound.conf').read_text() == vierge, p
p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, cwd='/')
code, s = p.returncode, p.stdout + p.stderr
assert code == 0 and 'Reglages copies' in s, s
assert Path('/etc/unbound/unbound.conf').read_text() == original
assert reponse('copie.exemple.fr')[1] == ['192.168.1.88'], s
A.MODELES.update({k: (0, v) for k, (_, v) in A.MODELES.items()})
assert c.get('/modele/' + args[2].split('/')[-1]).status_code == 404
post('serveur/supprimer', nom='neuf')
assert c.get('/api/tout').json['serveurs'][0]['ok']

# Serveur DHCP, en lecture seule
assert c.get('/api/dhcp').json['serveur'] is None
if Path('/usr/local/sbin/keabound-gui-dhcp-agent').exists():
    post('dhcp', 409, adresse='-oProxyCommand=id')
    post('dhcp', adresse=HOTE)
    x = c.get('/api/dhcp').json
    assert not x['erreur'] and [a['nom'] for a in x['appareils'] if a['reserve']] == ['nas', 'tablette-salon', 'cam'], x
    assert ['2001:db8:1::20'] == [i['ip'] for i in x['appareils'][0]['ip6']], x
    assert 'portable-neuf' in [a['nom'] for a in x['appareils']] and any('9.9.9.9' in str(a) for a in x['alertes']), x
    for abus in ('id', 'lire; id', 'lire x', ''):
        p = subprocess.run(['ssh', '-i', str(A.CLE), '-o', 'BatchMode=yes', '-o', f'UserKnownHostsFile={A.DATA}/ssh/known_hosts', f'keaboundgui-dhcp@{HOTE}', *([abus] if abus else [])],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert p.returncode and 'uid=' not in p.stdout, abus
    p = subprocess.run(['/usr/local/sbin/keabound-gui-dhcp-agent', 'lire'], capture_output=True, text=True).stdout
    assert 'secret masque;' in p and 'VHJlc1NlY3JldA' not in p
    post('dhcp', supprimer=True)
    assert c.get('/api/dhcp').json['serveur'] is None
    print('DHCP : OK')

# Agent a jour, ou modifie
agent = Path('/usr/local/sbin/keabound-gui-agent')
code = agent.read_text()
assert c.get('/api/agents').json['serveurs'] == {'dns1': 'ok'}, c.get('/api/agents').json
x = c.get('/api/paquets').json['serveurs']['dns1']
assert x['etat'] == 'ok' and time.time() - x['lu'] < 7200, x      # vrais depots, lus a l'instant
agent.write_text(code + '# ancien\n')
assert c.get('/api/agents').json['serveurs'] == {'dns1': 'ancien'}
agent.write_text(code)
print('Agents : OK')

# Utilisateurs : en lecture, rien ne change sur le serveur ; en ecriture, seulement les pages permises
def compte(nom, role, pages):
    post('utilisateur', nom=nom, mot_de_passe='mot-de-passe-de-' + nom, role=role, pages=pages)
    u = A.app.test_client()
    return u, {'X-Jeton': u.post('/api/connexion', json={'nom': nom, 'mot_de_passe': 'mot-de-passe-de-' + nom}).json['jeton']}


avant = A.lire('dns1')['sha']
lea, tl = compte('lea', 'lecture', ['noms', 'tester'])
hugo, th = compte('hugo', 'ecriture', ['noms'])
nouveau = {'nom': 'hugo.exemple.fr', 'a': ['192.168.1.89'], 'aaaa': [], 'sous_domaines': False, 'inverse': False}
assert lea.post('/api/nom', json=nouveau, headers=tl).status_code == 403
assert hugo.post('/api/blocage', json={'liste': 'bloques', 'ajouter': ['interdit.example']}, headers=th).status_code == 403
assert A.lire('dns1')['sha'] == avant
assert hugo.post('/api/nom', json=nouveau, headers=th).status_code == 200 and reponse('hugo.exemple.fr')[1] == ['192.168.1.89']
assert any(n['nom'] == 'hugo.exemple.fr' for n in lea.get('/api/tout').json['noms']) and lea.get('/api/tout').json['zones'] == []
assert lea.get('/api/tester?nom=hugo.exemple.fr').status_code == 200 and hugo.get('/api/tester?nom=x.fr').status_code == 403
assert c.get('/api/historique').json[0]['par'] == 'hugo'
print('Utilisateurs : OK')

# Noms automatiques : dans leur bloc, servis par le vrai Unbound ; reveil : l'agent repond par SSH
import ipaddress  # noqa: E402

d = {'type': 'kea', 'reseaux': [{'v': '4', 'reseau': '192.168.77.0/24', 'plages': []}], 'reservations': [{'ip': '192.168.77.5', 'mac': '00:11:22:33:44:55', 'nom': 'Télé'}], 'baux': [], 'droits': {}, 'erreur': ''}
A.ecrire_json('inventaire.json', {'domaines': {'192.168.77.0/24': 'auto.exemple.lan'}})
A.mettre_a_jour_noms(d)
assert reponse('tele.auto.exemple.lan')[1] == ['192.168.77.5'] and reponse('5.77.168.192.in-addr.arpa', 'PTR')[1] == ['tele.auto.exemple.lan.']
post('nom', nom='manuel.exemple.lan', a=['192.168.77.9'], aaaa=[], sous_domaines=False, inverse=False)
assert reponse('tele.auto.exemple.lan')[1] == ['192.168.77.5'] and reponse('manuel.exemple.lan')[1] == ['192.168.77.9']
A.mettre_a_jour_noms({**d, 'reservations': []})
assert reponse('tele.auto.exemple.lan')[1] == [] and reponse('manuel.exemple.lan')[1] == ['192.168.77.9']
post('nom/supprimer', nom='manuel.exemple.lan')
(A.DATA / 'inventaire.json').unlink()
x = post('plan/reveiller', mac='00:11:22:33:44:55', reseau='203.0.113.0/24')
assert x == {'par': ['dns1'], 'direct': False}, x
carte = subprocess.run("ip -4 -o addr show scope global | sed -n 's/.* inet \\([^ ]*\\) .*brd .*/\\1/p' | head -1", shell=True, capture_output=True, text=True).stdout.strip()
if carte:
    assert post('plan/reveiller', mac='00:11:22:33:44:55', reseau=str(ipaddress.ip_interface(carte).network))['direct']
print('Noms automatiques et reveil : OK')

# Pause du blocage : le vrai Unbound repond de nouveau, puis bloque encore, sans rien perdre
post('blocage', liste='bloques', ajouter=['example.com'])
fichiers = [Path('/etc/unbound') / A.FICHIERS[k] for k in ('manuel', 'listes')]
avant = [x.read_bytes() for x in fichiers]
assert reponse('www.example.com')[0] == 'NXDOMAIN'
post('pause', minutes=5)
assert reponse('www.example.com')[0] != 'NXDOMAIN' and c.get('/api/tout').json['en_pause'] == ['dns1']
post('pause', minutes=0)
assert reponse('www.example.com')[0] == 'NXDOMAIN' and [x.read_bytes() for x in fichiers] == avant and c.get('/api/tout').json['en_pause'] == []
post('blocage', liste='bloques', retirer=['example.com'])
print('Pause : OK')

# Redemarrage : nouveau processus ; refuse sans rien arreter si la configuration est invalide
pid = lambda: subprocess.run(['pidof', 'unbound'], capture_output=True, text=True).stdout.split()  # noqa: E731
avant = pid()
post('redemarrer', nom='dns1')
assert avant and pid() and pid() != avant and reponse('copie.exemple.fr')[1] == ['192.168.1.88']
post('redemarrer', 409, nom='absent')
avant, conf = pid(), Path('/etc/unbound/unbound.conf').read_text()
Path('/etc/unbound/unbound.conf').write_text(conf + 'server:\n  xx: 1\n')
r = c.post('/api/redemarrer', json={}, headers={'X-Jeton': JETON}).json['resultats']
assert not r[0]['ok'] and 'invalide' in r[0]['message'] and pid() == avant, r
Path('/etc/unbound/unbound.conf').write_text(conf)
print('Redemarrage : OK')

# Meme avec la cle, une directive cachee derriere un guillemet echappe est refusee par l'agent
f = A.lire('dns1')
for piege in ('local-data: "x.fr TXT a\\" # " identity: "PIRATE"', "local-data: 'x.fr TXT a\\' # ' identity: PIRATE"):
    try:
        A.ssh('dns1', 'appliquer ' + f['sha'], A.paquet({**f, 'a': f['a'] + piege + '\n'}))
    except A.Rejet as e:
        assert 'Ligne non autorisee' in str(e), e
    else:
        raise AssertionError(piege)
assert A.lire('dns1')['sha'] == f['sha']

# La cle ne permet rien d'autre
for abus in ('id', 'lire; id', '$(id)', '', 'appliquer x', 'journal tout -', 'journal sites - x', 'etat x y', 'modele x y', 'redemarrer x'):
    p = subprocess.run(['ssh', '-i', str(A.CLE), '-o', 'BatchMode=yes', '-o', f'UserKnownHostsFile={A.DATA}/ssh/known_hosts', f'keaboundgui@{HOTE}', *([abus] if abus else [])],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert p.returncode and 'uid=' not in p.stdout, abus
print('Integration : tout est OK')
