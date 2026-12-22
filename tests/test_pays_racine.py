import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import pays as P
import racine as Z

HINTS = (Path(__file__).parent / 'root.hints').read_text()


def test_pays():
    b = P.Base('1.0.0.0,1.0.0.255,AU\n' + ''.join(f'2.{i // 256}.{i % 256}.0,2.{i // 256}.{i % 256}.255,FR\n' for i in range(1200)) + '9.0.0.0,9.255.255.255,US\n')
    assert [b.pays(i) for i in ('1.0.0.7', '1.0.1.0', '2.1.0.9', '9.9.9.9', '192.168.1.1', '0.0.0.1', '200.1.1.1')] == ['AU', 'ZZ', 'FR', 'US', 'LAN', 'LAN', 'ZZ']
    for mauvais in ('', '<html>', '2.0.0.0,2.0.0.9,FR\n1.0.0.0,1.0.0.9,FR\n'):
        with pytest.raises(ValueError):
            P.Base(mauvais)


def test_racine():
    z = Z.verifier(HINTS)
    assert z['date'] == 'October 01, 2020'
    assert Z.verifier(HINTS.replace('2020', '2021').replace('\n', '\r\n'))['empreinte'] == z['empreinte']     # la date ne compte pas
    for mauvais in ('', '<html>', HINTS + '\nevil.fr. 3600000 A 1.2.3.4\n', HINTS.replace('M.ROOT', 'N.ROOT'), HINTS + '\ninclude: "/etc/shadow"\n', HINTS * 9):
        with pytest.raises(ValueError):
            Z.verifier(mauvais)
