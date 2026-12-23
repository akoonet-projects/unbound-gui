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


# ---------- redirections ----------

def test_zones_aller_retour():
    t = R.definir_zone('server:\n', None, 'Entreprise.lan', ['10.0.0.1', '10.0.0.2@5353', '10.0.0.1'], True, True, False)
    t = R.definir_zone(t, None, '192.168.103.0/24', ['10.0.0.1'], True, False, True)
    z = R.lire_zones(t)
    assert [x['nom'] for x in z] == ['103.168.192.in-addr.arpa', 'entreprise.lan']
    assert z[0]['reseau'] == '192.168.103.0/24' and z[0]['secours'] and not z[0]['prive']
    assert z[1]['adresses'] == ['10.0.0.1', '10.0.0.2@5353'] and z[1]['sans_dnssec']
    assert 'local-zone: "103.168.192.in-addr.arpa" transparent' in t
    assert R.ecrire_zones(z) == t
    assert [x['nom'] for x in R.lire_zones(R.supprimer_zone(t, 'entreprise.lan'))] == ['103.168.192.in-addr.arpa']


@pytest.mark.parametrize('nom,adr', [('.', ['1.1.1.1']), ('a b', ['1.1.1.1']), ('a.fr', []), ('a.fr', ['dns.fr']), ('a.fr', ['1.1.1.1@99999']),
                                     ('a.fr', ['1.1.1.1\nserver:']), ('10.0.0.0/20', ['1.1.1.1']), ('deja.fr', ['1.1.1.1'])])
def test_zones_refusees(nom, adr):
    t = R.definir_zone('server:\n', None, 'deja.fr', ['1.1.1.1'])
    with pytest.raises(R.Refus):
        R.definir_zone(t, None, nom, adr)


@pytest.mark.parametrize('reseau,zone', [('10.0.0.0/8', '10.in-addr.arpa'), ('172.20.0.0/16', '20.172.in-addr.arpa'), ('2001:db8::/32', '8.b.d.0.1.0.0.2.ip6.arpa')])
def test_zone_inverse(reseau, zone):
    assert R.zone_inverse(reseau) == zone and R.reseau_inverse(zone) == reseau


# ---------- reseaux ----------

RESEAUX = 'server:\n  access-control: 192.168.1.0/24 allow  # Maison\n  access-control: 0.0.0.0/0 refuse\n'


def test_reseaux_aller_retour():
    t = R.definir_reseau(RESEAUX, None, '10.1.2.3/24', 'deny', 'Invités # \n x')
    r = {x['reseau']: x for x in R.lire_reseaux(t)}
    assert r['10.1.2.0/24'] == {'reseau': '10.1.2.0/24', 'action': 'deny', 'nom': 'Invités # x', 'public': False}
    assert R.ecrire_reseaux(R.lire_reseaux(t)) == t
    assert R.acces_de(R.lire_reseaux(t), '192.168.1.9') == 'allow'
    assert R.acces_de(R.lire_reseaux(t), '10.1.2.9') == 'deny'
    assert R.acces_de(R.lire_reseaux(t), '8.8.8.8') == R.acces_de(R.lire_reseaux(t), '2001:db8::1') == 'refuse'


def test_garde_fous_reseaux():
    for f in (lambda: R.supprimer_reseau(RESEAUX, '192.168.1.0/24'), lambda: R.definir_reseau(RESEAUX, '192.168.1.0/24', '192.168.1.0/24', 'refuse'),
              lambda: R.definir_reseau(RESEAUX, None, '::/0', 'allow'), lambda: R.definir_reseau(RESEAUX, None, 'abc', 'allow'),
              lambda: R.definir_reseau(RESEAUX, None, '10.0.0.0/8', 'tout'), lambda: R.definir_reseau(RESEAUX, None, '192.168.1.7/24', 'allow')):
        with pytest.raises(R.Refus):
            f()
    assert R.lire_reseaux(R.definir_reseau(RESEAUX, None, '90.1.1.0/24', 'allow'))[0]['public']


def test_domaine_de():
    for nom, d in {'www.exemple.fr': 'exemple.fr', 'a.b.exemple.co.uk': 'exemple.co.uk', 'exemple.fr': 'exemple.fr', 'co.uk': 'co.uk', 'nas': 'nas', 'x.gouv.fr': 'x.gouv.fr', 'a.com.example': 'com.example'}.items():
        assert R.domaine_de(nom) == d
