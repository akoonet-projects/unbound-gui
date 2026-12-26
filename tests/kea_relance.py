"""Lance par kea.sh : recharger et redemarrer Kea apres une modification a la main."""
import os
import subprocess
import time
from pathlib import Path

CONF = Path('/etc/kea/kea-dhcp4.conf')


def pid(v):
    return subprocess.run(['pgrep', '-o', '-x', f'kea-dhcp{v}'], capture_output=True, text=True).stdout.strip()


def agent(commande, code=0):
    r = subprocess.run(['/usr/local/sbin/keabound-gui-dhcp-agent', commande], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == code and 'Traceback' not in r.stderr, (commande, r)
    return r.stdout + r.stderr


def journal():
    if os.environ.get('SYSTEMD'):
        return subprocess.run(['journalctl', '-u', 'kea-dhcp4-server', '-o', 'cat', '--no-pager'], capture_output=True, text=True).stdout
    return Path('/tmp/kea4.log').read_text()


bon, avant, vus = CONF.read_text(), (pid(4), pid(6)), journal().count('DYNAMIC_RECONFIGURATION')
CONF.write_text(bon.replace('"valid-lifetime": 86400', '"valid-lifetime": 7200', 1))
assert agent('relire').split() == ['IPv4', 'IPv6'] and (pid(4), pid(6)) == avant       # sans arret
time.sleep(1)
assert journal().count('DYNAMIC_RECONFIGURATION') > vus
CONF.write_text(bon.replace('"Dhcp4": {', '"Dhcp4": { "faute-de-frappe": 1,', 1))
assert 'faute-de-frappe' in agent('relire', 3) and (pid(4), pid(6)) == avant
if os.environ.get('SYSTEMD'):
    assert "n'a pas été redémarré" in agent('redemarrer', 3) and (pid(4), pid(6)) == avant
    subprocess.run(['systemctl', 'stop', 'kea-dhcp4-server'], check=True)
    assert 'IPv4 ne démarre pas' in agent('redemarrer', 5)          # arrete, avec une faute : l'erreur de Kea est montree
    CONF.write_text(bon)
    assert agent('redemarrer').split() == ['IPv4', 'IPv6']
    assert pid(4) and pid(6) and pid(4) != avant[0] and pid(6) != avant[1]
    subprocess.run(['systemctl', 'stop', 'kea-dhcp4-server', 'kea-dhcp6-server'], check=True)
    assert 'arrêté' in agent('relire', 1)
    assert agent('redemarrer').split() == ['IPv4', 'IPv6'] and pid(4) and pid(6)
    # L'erreur voulue ci-dessus ne doit pas faire echouer la lecture du journal qui suit
    subprocess.run(['journalctl', '--rotate'], check=True)
    subprocess.run(['journalctl', '--vacuum-time=1s'], check=True, capture_output=True)
else:
    CONF.write_text(bon)
    assert 'systemd' in agent('redemarrer', 1)
agent('relire')
print('Recharger et redemarrer Kea : OK')
