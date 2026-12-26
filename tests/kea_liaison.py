"""Lance par kea.sh : cette version de Kea, avec son profil AppArmor, accepte-t-elle la liaison avec un secours ?
Une seule machine ici : elle se relie comme secours d'un principal qui n'existe pas. La panne est dans kea_secours.sh."""
import json
import subprocess
import sys
from pathlib import Path


def agent(commande, donnees=None, code=0):
    r = subprocess.run(['/usr/local/sbin/keabound-gui-dhcp-agent', commande], input=json.dumps(donnees) if donnees else '', capture_output=True, text=True)
    assert r.returncode == code, (commande, r.returncode, r.stdout[-300:], r.stderr[-900:])
    return json.loads(r.stdout) if r.stdout.startswith('{') else r.stderr


conf = {v: Path(f'/etc/kea/kea-dhcp{v}.conf') for v in '46'}
p = agent('preparer')
assert p['versions'] == ['4', '6'] and p['certificat'] == agent('preparer')['certificat'], p
autre = subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-days', '2', '-subj', '/CN=autre', '-keyout', '/dev/null', '-out', '-'], capture_output=True, text=True, check=True).stdout
copie = agent('exporter')
avant = {v: agent('etat')['versions'][v]['partage'] for v in copie}
q = {'role': 'secours', 'moi': sys.argv[1], 'pair': '192.0.2.77', 'certificat': autre, 'versions': copie}
assert 'pas une adresse de ce serveur' in agent('relier', {**q, 'moi': '192.0.2.78'}, 1)
e = agent('relier', {**q, 'role': 'principal'}, 1)
assert 'ne joint pas le secours' in e, e
agent('relier', q)
e = agent('etat')['versions']
assert all(e[v]['ha']['role'] == 'secours' and e[v]['ha']['etat'] in ('waiting', 'partner-down') for v in copie), e
agent('copier', {'versions': copie})
assert {v: agent('etat')['versions'][v]['partage'] for v in copie} == avant
agent('delier', {'taire': True})
e = agent('etat')['versions']
assert all(e[v]['ha'] is None and e[v]['ecoute'] == [] and 'libdhcp_ha' not in conf[v].read_text() for v in copie), e
print('Liaison avec un secours : OK, Kea', p['kea'])
