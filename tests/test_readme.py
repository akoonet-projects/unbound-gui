"""Le menu des README doit suivre leurs titres."""
import re
from pathlib import Path

import pytest


def ancre(titre):                         # meme calcul que GitHub
    return re.sub(r'[^\w\- ]', '', titre.lower()).replace(' ', '-')


@pytest.mark.parametrize('nom', ['README.md', 'README.en.md'])
def test_menu(nom):
    t = (Path(__file__).parent.parent / nom).read_text()
    titres = [x for x in re.findall(r'^## (.+)$', re.sub(r'^```.*?^```', '', t, flags=re.S | re.M), re.M) if x not in ('Sommaire', 'Contents')]
    assert re.findall(r'^- \[(.+)\]\(#(.+)\)$', t, re.M) == [(x, ancre(x)) for x in titres]
