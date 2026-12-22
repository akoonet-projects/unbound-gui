import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'app'))
import regles as R

BASE = '''# Maison
   local-data-ptr: "192.168.1.9 imprimante"

   local-zone: "nas.exemple.fr" redirect
   local-data: "nas.exemple.fr A 192.168.1.20"
   local-data: "nas.exemple.fr AAAA 2001:db8::20"
   local-data-ptr: "192.168.1.20 nas"

   local-zone: "photos.exemple.fr" redirect
   local-data: "photso.exemple.fr A 192.168.1.21"
'''


def noms(t):
    return {n['nom']: n for n in R.analyser(t)['noms']}


def test_lecture_et_alertes():
    n = noms(BASE)
    assert n['nas.exemple.fr']['a'] == ['192.168.1.20'] and n['nas.exemple.fr']['inverse']
    assert 'photos.exemple.fr' in n['photso.exemple.fr']['alertes'][0]
    autre = noms('local-zone: "nas2.exemple.fr" redirect\nlocal-data: "nas2.exemple.fr A 1.1.1.2"\nlocal-data: "nas1.exemple.fr A 1.1.1.1"')
    assert autre['nas1.exemple.fr']['alertes'] == []
    assert n['photos.exemple.fr']['alertes'] == ['Aucune adresse']


def test_ajout_puis_suppression_rend_le_fichier_identique():
    t = R.definir_nom(BASE, None, 'tv.exemple.fr', ['192.168.1.30'], [], True, True)
    assert 'local-data-ptr: "192.168.1.30 tv"' in t
    assert R.supprimer_nom(t, 'tv.exemple.fr') == BASE


def test_changement_ip_suit_la_resolution_inverse():
    t = R.definir_nom(BASE, 'nas.exemple.fr', 'nas.exemple.fr', ['192.168.1.22'], [], True, True)
    assert '192.168.1.22 nas' in t and '192.168.1.20' not in t and '2001:db8' not in t
    assert '# Maison' in t and 'imprimante' in t


@pytest.mark.parametrize('nom,a', [('x y.fr', ['1.1.1.1']), ('a"b.fr', ['1.1.1.1']), ('a.fr', ['1.1.1.1"\nserver:']),
                                   ('a.fr', []), ('a.fr', ['::1']), ('seul', ['1.1.1.1']), ('NAS.exemple.fr', ['1.1.1.1'])])
def test_saisies_refusees(nom, a):
    with pytest.raises(R.Refus):
        R.definir_nom(BASE, None, nom, a, [])


@pytest.mark.parametrize('l', ['include: "/etc/shadow"', 'forward-zone:', 'local-data: "a A 1.1.1.1" include: "/x"'])
def test_fichier_limite_aux_enregistrements(l):
    with pytest.raises(R.Refus):
        R.controler_fichier(BASE + l + '\n')
    assert R.controler_fichier(BASE) == BASE


def test_ecritures_acceptees():
    t = 'server:\nlocal-zone: maison.fr. static\n'
    assert R.controler_fichier(t) == t and noms(t)['maison.fr']['type'] == 'static'
    assert R.nom_valide('café.fr') == 'xn--caf-dma.fr'


def test_formats_de_listes():
    t = '''# commentaire
0.0.0.0 hosts.example
simple.example
||adblock.example^
||partiel.example^$third-party
address=/dnsmasq.example/0.0.0.0
server=/interne.example/10.0.0.1
local-zone: "permis.example" transparent
local-zone: "unbound.example" always_nxdomain
rpz.example CNAME .
*.etoile.example
127.0.0.1 localhost
<html>
'''
    assert R.extraire(t) == {x + '.example' for x in ('hosts', 'simple', 'adblock', 'dnsmasq', 'unbound', 'rpz', 'etoile')}


def test_compacter():
    assert R.compacter({'a.fr', 'x.a.fr', 'b.fr', 'y.c.fr', 'd.fr'}, {'d.fr'}, {'c.fr'}) == {'a.fr', 'b.fr'}
