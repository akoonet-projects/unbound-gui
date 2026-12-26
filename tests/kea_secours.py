"""Lance par kea_secours.sh."""
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import app as A

T, VERSIONS = Path(os.environ['T']), ('4',) if os.environ.get('SANS_IPV6') else ('4', '6')
A.preparer()
c = A.app.test_client()
JETON = c.post('/api/connexion', json={'mot_de_passe': os.environ['MOT_DE_PASSE']}).json['jeton']
IPS, machines = {'pri': '192.168.1.5', 'sec': '192.168.1.6'}, {}


def allumer(s, cle=''):
    (T / f'{s}.pret').unlink(missing_ok=True)
    machines[s] = subprocess.Popen(['ip', 'netns', 'exec', s, 'unshare', '-m', '-p', '-f', '--kill-child', '--mount-proc', 'bash', str(T / 'allumer.sh'), s], env={**os.environ, 'CLE': cle}, start_new_session=True)
    for _ in range(60):
        if (T / f'{s}.pret').exists():
            assert not (T / 'echec').exists()
            return
        time.sleep(0.5)
    raise AssertionError(s)


def couper(s):
    os.killpg(machines[s].pid, signal.SIGKILL)
    machines[s].wait()


def post(chemin, attendu=200, **corps):
    r = c.post('/api/' + chemin, json=corps, headers={'X-Jeton': JETON})
    assert r.status_code == attendu, (chemin, r.status_code, r.json)
    return r.json


def lire():
    x = c.get('/api/dhcp').json
    assert not x['erreur'], x['erreur']
    return x


def attendre(niveau, texte='', secondes=70):
    debut = time.monotonic()
    while True:
        x = lire()
        if x['secours']['niveau'] == niveau and texte in x['secours']['texte']:
            return round(time.monotonic() - debut)
        assert time.monotonic() - debut < secondes, x['secours']
        time.sleep(1)


def demander(ns, v='4', carte='e0', secondes=15):
    f = T / f'bail-{ns}-{v}'
    f.write_text('')
    subprocess.run(['ip', 'netns', 'exec', ns, 'timeout', str(secondes), 'dhclient', f'-{v}', *(['-D', 'LL'] if v == '6' else []), '-1', '-lf', str(f), '-pf', f'{f}.pid', '-sf', '/bin/true', carte], capture_output=True)
    if Path(f'{f}.pid').exists():
        subprocess.run(['kill', Path(f'{f}.pid').read_text().strip()], capture_output=True)
    e = f.read_text()
    a = re.search(r'fixed-address (\S+);' if v == '4' else r'iaaddr (\S+) ', e)
    s = re.search(r'dhcp-server-identifier (\S+);', e)
    return (a[1], s[1] if s and v == '4' else '') if a else None


def insister(ns, v='4', carte='e0', secondes=90):
    debut = time.monotonic()
    while time.monotonic() - debut < secondes:
        r = demander(ns, v, carte)
        if r:
            return r, round(time.monotonic() - debut)
    raise AssertionError(f'{ns} : aucune adresse en IPv{v}')


def conf(s, v='4'):
    return (T / s / 'etc' / f'kea-dhcp{v}.conf').read_text()


def baux(s, v='4'):
    return (T / s / 'lib' / f'kea-leases{v}.csv').read_text()


cle = (A.DATA / 'ssh' / 'id_ed25519.pub').read_text().strip()
allumer('pri', cle)
allumer('sec', cle)
post('dhcp', adresse=IPS['pri'])
avant = {v: demander('c1', v)[0] for v in VERSIONS}

# Pare-feu entre les deux serveurs : l'activation echoue et remet tout comme avant
post('dhcp/secours', adresse=IPS['sec'])
assert lire()['secours']['erreur'] == ''
regle = ['ip', 'netns', 'exec', 'sec', 'iptables', '-I', 'OUTPUT', '-d', '192.168.1.5', '-p', 'tcp', '--dport', '8067', '-j', 'REJECT']
if subprocess.run(regle, capture_output=True).returncode == 0:
    e = post('dhcp/secours/activer', 409)
    assert 'ouvrez les ports TCP 8067' in e['erreur'], e
    assert 'libdhcp' not in conf('pri') + conf('sec') and '"interfaces": [ ]' in conf('sec').replace('[]', '[ ]') and not lire()['secours']['lie']
    regle[5] = '-D'
    subprocess.run(regle, check=True)
    assert insister('c1')[0] == (avant['4'], IPS['pri'])
    print('Ports fermes : refuse, configurations remises')
else:
    print('(iptables absent : essai des ports fermes saute)')

debut = time.monotonic()
post('dhcp/secours/activer')
print(f'Secours actif en {time.monotonic() - debut:.0f} s')
x = lire()
assert x['kea'] == x['secours']['kea'] and x['kea'].startswith(('2.', '3.')), x
assert x['secours']['niveau'] == 'ok' and x['secours']['a_jour'] and x['secours']['lie'] and x['reglable'], x['secours']
assert '// Configuration ecrite a la main' in conf('pri') and '"lan0"' in conf('sec') and '192.168.1.50' in conf('sec') and '// Kea tout juste installe' in conf('sec')
for v in VERSIONS:
    assert avant[v] in baux('pri', v) and avant[v] in baux('sec', v), f'bail IPv{v} non transmis'
assert insister('c1')[0] == (avant['4'], IPS['pri'])

# La liaison refuse toute autre machine
for ns, extra in (('c2', []), ('sec', ['--cert', str(T / 'sec/etc/unbound-gui/serveur.crt'), '--key', str(T / 'sec/etc/unbound-gui/serveur.key')])):
    r = subprocess.run(['ip', 'netns', 'exec', 'sec', 'curl', '-sk', '-m', '5', *extra, '-H', 'Content-Type: application/json', '-d', '{"command":"lease4-get-all"}', 'https://192.168.1.5:8067/'], capture_output=True, text=True)
    assert (avant['4'] in r.stdout) == bool(extra), (ns, r.stdout[:200])
    assert oct((T / 'sec/etc/unbound-gui/serveur.key').stat().st_mode)[-3:] == '640'
print('Liaison : fermee aux autres machines')

# Un reseau et une reservation vont sur les deux serveurs, avec la carte de chacun
r = post('dhcp/reseau', droits=x['droits'], neuf={'nom': 'Invités', 'vlan': '30', 'carte': 'eth0.30', 'reseau4': '10.30.0.0/24', 'plages4': '10.30.0.100 - 10.30.0.199', 'passerelle4': '10.30.0.1', 'dns4': '192.168.1.2'})
assert not r['avertissement'], r
r, s = insister('c3', carte='v30')
assert r[0].startswith('10.30.0.1') and '"eth0.30"' in conf('pri') and '"lan0.30"' in conf('sec') and 'eth0' not in conf('sec'), r
print(f'Reseau ajoute sur les deux : un appareil est servi {s} s apres')
r = post('dhcp/reseau', 409, droits=lire()['droits'], neuf={'reseau4': '192.168.1.0/28', 'plages4': '192.168.1.3 - 192.168.1.7'})
mac = re.search(r'link/ether (\S+)', subprocess.run(['ip', '-n', 'c2', 'link', 'show', 'e0'], capture_output=True, text=True).stdout)[1]
assert not post('dhcp/reservation', droits=lire()['droits'], neuf={'nom': 'borne', 'mac': mac, 'ip': '192.168.1.60'})['avertissement']
assert '192.168.1.60' in conf('sec')
attendre('ok')

# Changement a la main sur le principal, puis « Recharger » : le secours le recoit aussi
f = T / 'pri/etc/kea-dhcp4.conf'
f.write_text(f.read_text().replace('"maison.lan"', '"bureau.lan"'))
assert lire()['secours']['a_jour'] is False
assert not post('dhcp/service/relire')['avertissement'] and 'bureau.lan' in conf('sec')
attendre('ok')
assert lire()['secours']['a_jour']
post('dhcp/service/relire', secours=True)
post('dhcp/service/arreter', 409)
attendre('ok')
print('Recharge apres un changement a la main : OK')

# Panne du principal
couper('pri')
debut = time.monotonic()
r, _ = insister('c2')
delai = time.monotonic() - debut
assert r == ('192.168.1.60', IPS['sec']), r
assert demander('c1') == (avant['4'], IPS['sec']), 'le secours doit rendre la meme adresse'
if '6' in VERSIONS:
    r6 = insister('c1', '6')[0][0]
    assert r6 == avant['6'], (r6, avant)
    neuf6 = insister('c2', '6')[0][0]
print(f'Principal coupe : le secours repond apres {delai:.0f} s, avec les memes adresses')
attendre('alerte', 'a pris le relais')
x = lire()
assert x['secours']['lu_ici'] and not x['reglable'] and not any(x['droits'].values()) and 'le secours a pris le relais' in x['alertes'][0] and any(a['ip'] == avant['4'] for a in x['appareils']), x['secours']
post('dhcp/reservation', 409, droits={'4': '0' * 64}, neuf={'nom': 'x', 'mac': mac, 'ip': '192.168.1.61'})       # jamais ecrit sur le secours seul

# Son retour
allumer('pri')
print(f"Principal revenu : tout est en ordre apres {attendre('ok')} s")
if '6' in VERSIONS:
    assert neuf6 in baux('pri', '6')
assert re.search(r'^192\.168\.1\.60,', baux('pri'), re.M) and insister('c2')[0] == ('192.168.1.60', IPS['pri'])

# Panne du secours, changement pendant son absence, puis rattrapage
couper('sec')
attendre('alerte', 'Le secours ne répond pas')
assert insister('c1')[0] == (avant['4'], IPS['pri'])
r = post('dhcp/reservation', droits=lire()['droits'], neuf={'nom': 'tele', 'mac': '02:00:00:00:00:77', 'ip': '192.168.1.61'})
assert 'pas sur le secours' in r['avertissement'], r
allumer('sec')
attendre('ok')
x = lire()
assert x['secours']['a_jour'] is False and 'derniers changements' in x['alertes'][0]
post('dhcp/secours/recopier')
attendre('ok')
assert lire()['secours']['a_jour'] and '192.168.1.61' in conf('sec')
print('Secours coupe puis revenu : changement manque, puis recopie')

# Retrait : le principal redevient seul, le secours se tait
post('dhcp/secours/retirer')
assert lire()['secours'] is None and '"interfaces": []' in conf('sec')
sans = [re.sub(r'\s+', ' ', re.sub(r'"id": 1,', '', x)) for x in (conf('pri'), (T / 'origine4.conf').read_text())]
assert 'libdhcp' not in sans[0] and 'multi-threading' not in sans[0] and '// Configuration ecrite a la main' in sans[0], sans[0]
assert insister('c1')[0] == (avant['4'], IPS['pri'])
couper('pri')
assert not demander('c1', secondes=20), 'un secours retire ne doit plus repondre'
allumer('pri')
print('Secours retire : il ne repond plus')

# Principal perdu pour de bon : le secours prend sa place
post('dhcp/secours', adresse=IPS['sec'])
post('dhcp/secours/activer')
post('dhcp/secours/promouvoir', 409)
couper('pri')
attendre('alerte', 'a pris le relais')
post('dhcp/secours/promouvoir')
x = lire()
assert x['serveur']['hote'] == IPS['sec'] and x['secours'] is None and x['reglable'] and 'libdhcp' not in conf('sec')
assert insister('c1')[0] == (avant['4'], IPS['sec'])
print('Secours devenu principal : OK')
