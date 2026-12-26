"""Du vrai ancien compte au nouveau, sans coupure. python3 tests/passage.py avant|apres dns|dhcp HOTE"""
import os
import pwd
import sys
import time
from pathlib import Path

sys.path.insert(0, 'app')
import app as A  # noqa: E402

etape, genre, hote = sys.argv[1:]
s = {'hote': hote, 'port': 22}
compte = 'keaboundgui' + ('' if genre == 'dns' else '-dhcp')
A.SERVEURS = {'dns1': s} if genre == 'dns' else {}
if genre == 'dhcp':
    A.ecrire_json('dhcp.json', s)
A.ATTENTE_COMPTES = 0


def comptes():
    return {p.pw_name for p in pwd.getpwall() if p.pw_name.startswith(('unboundgui', 'keaboundgui'))}


def etat():
    e = A.etat_agents()
    return e['serveurs']['dns1'] if genre == 'dns' else e['dhcp']


if etape == 'avant':
    A.ecrire_json('comptes.json', [A.cle_compte(s, compte)])
    assert comptes() == {A.ANCIENS_COMPTES[compte]} and A.ssh_vers(s, compte, 'lire') and etat() == 'ancien', comptes()
else:
    assert comptes() == {compte, A.ANCIENS_COMPTES[compte]}
    assert A.a_lancien_nom(A.cle_compte(s, compte)) and A.ssh_vers(s, compte, 'lire')      # rien n'est coupe, avant meme le passage
    assert A.ssh_compte(s, A.ANCIENS_COMPTES[compte], 'version') == A.ssh_compte(s, compte, 'version')
    try:
        A.ssh_compte(s, A.ANCIENS_COMPTES[compte], 'nettoyer')
        raise AssertionError('l\'ancien compte ne doit pas pouvoir le demander')
    except A.Rejet:
        pass
    assert etat() == 'ok'
    for _ in range(40):
        if comptes() == {compte}:
            break
        time.sleep(0.5)
    assert comptes() == {compte} and A.lire_json('comptes.json', None) == [], (comptes(), A.lire_json('comptes.json', None))
    assert A.ssh_vers(s, compte, 'lire') and etat() == 'ok'
    restes = [str(f) for d in ('/usr/local/sbin', '/etc/sudoers.d', '/var/lib') for f in Path(d).glob('unbound*gui*')]
    assert not restes, restes
print('Passage au nouveau nom', etape, genre, ': OK', flush=True)
os._exit(0)
