"""Mises a jour d'Unbound et de Kea : lues par l'agent, seulement affichees par l'interface."""
import re
import subprocess
from pathlib import Path

import pytest
from test_securite import A, ouvrir

RACINE = Path(__file__).parent.parent / 'server'
POLITIQUE = """unbound:
  Installed: 1.22.0-2
  Candidate: 1.22.0-2+deb13u2
  Version table:
     1.22.0-2+deb13u2 500
        500 http://deb.debian.org/debian trixie-updates/main amd64 Packages
     1.22.0-2+deb13u1 500
        500 http://security.debian.org/debian-security trixie-security/main amd64 Packages
 *** 1.22.0-2 500
        500 http://deb.debian.org/debian trixie/main amd64 Packages
        100 /var/lib/dpkg/status
unbound-host:
  Installed: 1.22.0-2
  Candidate: 1.22.0-3
  Version table:
     1.22.0-3 500
        500 http://deb.debian.org/debian trixie/main amd64 Packages
 *** 1.22.0-2 100
        100 /var/lib/dpkg/status
libunbound8:
  Installed: 1.23.0-1~local
  Candidate: 1.22.0-2
  Version table:
 *** 1.23.0-1~local 100
        100 /var/lib/dpkg/status
     1.22.0-2 990
        500 http://security.debian.org/debian-security trixie-security/main amd64 Packages
"""


@pytest.mark.parametrize('agent', ['keabound-gui-agent', 'keabound-gui-dhcp-agent'])
def test_agent(agent, tmp_path):
    f = re.search(r'^paquets\(\) \{\n.*?^\}\n', (RACINE / agent).read_text(), re.M | re.S)[0]
    (tmp_path / 'p').write_text(POLITIQUE)
    p = subprocess.run(['bash', '-uc', f"""
stat() {{ printf '1700000000\\n1800000000\\n'; }}
dpkg-query() {{ printf '%s\\n' 'unbound unbound ii ' 'unbound unbound-host hi ' 'unbound libunbound8 ii ' 'unbound unbound-anchor rc ' 'bash bash ii '; }}
apt-cache() {{ [ "$*" = 'policy unbound unbound-host libunbound8' ] && cat '{tmp_path}/p'; }}
{f}
paquets unbound"""], capture_output=True, text=True)
    if not subprocess.run(['which', 'dpkg'], capture_output=True).stdout:
        pytest.skip('sans dpkg')
    assert p.stdout.splitlines() == ['apt=oui', 'listes=1800000000', 'paquet=unbound 1.22.0-2 1.22.0-2+deb13u2 securite libre', 'paquet=unbound-host 1.22.0-2 1.22.0-3 normale retenu',
                                     'paquet=libunbound8 1.23.0-1~local 1.23.0-1~local - libre'], p.stderr


def test_lecture():
    def lu(*l, age=0):
        return A.lire_paquets('\n'.join(l), 1_800_000_000 + age)
    base = ('apt=oui', 'listes=1800000000')
    assert lu(*base, 'paquet=unbound 1.0 1.0 - libre')['etat'] == 'ok' and lu(*base, 'paquet=unbound 1.0 1.0 - libre', age=8 * 86400)['etat'] == 'vieux'
    x = lu(*base, 'paquet=unbound 1.0 1.1 securite libre', 'paquet=unbound-host 1.0 1.0 - libre', age=8 * 86400)
    assert x['etat'] == 'disponible' and x['maj'] == [{'nom': 'unbound', 'avant': '1.0', 'apres': '1.1', 'securite': True, 'retenu': False}]
    assert lu('apt=non')['etat'] == lu(*base)['etat'] == lu('')['etat'] == 'inconnu'
    # un serveur ne peut rien glisser dans la commande proposee
    assert not lu(*base, 'paquet=x;reboot 1 2 normale libre', 'paquet=$(id) 1 2 normale libre', 'paquet=-oAPT::x 1 2 normale libre', 'paquet=ab 1 `id` normale libre')['maj']


def test_route(monkeypatch):
    def ssh(s, compte, commande, entree=b''):
        assert commande == 'paquets'
        if compte == 'keaboundgui-dhcp':
            raise A.Rejet('Commande refusee', 1)
        if s['hote'] == '192.0.2.2':
            raise A.Injoignable('muet')
        return b'apt=oui\nlistes=1\npaquet=unbound 1.0 1.1 normale libre\n'
    monkeypatch.setattr(A, 'ssh_vers', ssh)
    monkeypatch.setattr(A, 'SERVEURS', {'dns1': {'hote': '192.0.2.1', 'port': 22}, 'dns2': {'hote': '192.0.2.2', 'port': 22}})
    A.ecrire_json('dhcp.json', {'hote': '192.0.2.5', 'port': 22})
    try:
        x = ouvrir()[0].get('/api/paquets').json
    finally:
        (A.DATA / 'dhcp.json').unlink()
    assert 'serveurs' in x, x
    assert {n: p['etat'] for n, p in x['serveurs'].items()} == {'dns1': 'disponible', 'dns2': 'injoignable'} and x['dhcp']['etat'] == 'ancien' and x['dhcp_secours'] is None


@pytest.mark.parametrize('agent', ['keabound-gui-agent', 'keabound-gui-dhcp-agent'])
def test_agent_alpine(agent, tmp_path):
    f = re.search(r'^paquets\(\) \{\n.*?^\}\n', (RACINE / agent).read_text(), re.M | re.S)[0]
    (tmp_path / 'v').write_text('Installed:                                Available:\nunbound-1.25.2-r1                       < 1.25.2-r3\n'
                                'unbound-openrc-1.25.2-r1                = 1.25.2-r1\nunbound-libs-1.25.2-r1                  ? \n')
    p = subprocess.run(['bash', '-uc', f"""
command() {{ [ "$2" = apk ]; }}
stat() {{ printf '1700000000\\n1800000000\\n'; }}
apk() {{ if [ "$1" = info ]; then printf '%s\\n' unbound unbound-openrc unbound-libs bash; else [ "$*" = 'version unbound unbound-openrc unbound-libs' ] && cat '{tmp_path}/v'; fi; }}
{f}
paquets unbound"""], capture_output=True, text=True)
    assert p.stdout.splitlines() == ['apk=oui', 'listes=1800000000', 'paquet=unbound 1.25.2-r1 1.25.2-r3 normale libre', 'paquet=unbound-openrc 1.25.2-r1 1.25.2-r1 - libre'], p.stderr
    x = A.lire_paquets(p.stdout, 1_800_000_000)
    assert x['etat'] == 'disponible' and x['outil'] == 'apk' and [m['nom'] for m in x['maj']] == ['unbound']
