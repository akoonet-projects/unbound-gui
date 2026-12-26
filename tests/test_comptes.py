"""Passage de l'ancien nom des comptes SSH au nouveau : sans coupure, et sans connexions refusees en serie."""
import pytest
from test_securite import A

S = {'hote': '192.0.2.1', 'port': 22}
CLE = 'keaboundgui@192.0.2.1:22'


@pytest.fixture
def serveur(monkeypatch):
    x = {'comptes': {'unboundgui'}, 'appels': [], 'refus': 0}

    def ssh(s, compte, commande, entree=b''):
        x['appels'].append((compte, commande))
        if compte not in x['comptes']:
            x['refus'] += 1
            raise A.ClefRefusee('Clé SSH refusée')
        if commande == 'nettoyer':
            assert compte == 'keaboundgui'
            x['comptes'].discard('unboundgui')
        return b'ok'

    class Fil:
        def __init__(self, target, args=(), daemon=None):
            self.lancer = lambda: target(*args)

        def start(self):
            self.lancer()
    monkeypatch.setattr(A, 'ssh_compte', ssh)
    monkeypatch.setattr(A, 'ATTENTE_COMPTES', 0)
    monkeypatch.setattr(A.threading, 'Thread', Fil)
    A.ESSAIS_COMPTES.clear()
    A.ecrire_json('comptes.json', [CLE])
    yield x
    (A.DATA / 'comptes.json').unlink(missing_ok=True)
    A.ESSAIS_COMPTES.clear()


def test_passage(serveur):
    for _ in range(3):
        A.ssh_vers(S, 'keaboundgui', 'lire')
    assert not serveur['refus'] and {c for c, _ in serveur['appels']} == {'unboundgui'}
    serveur['comptes'].add('keaboundgui')                 # la commande a ete relancee : les deux comptes marchent
    A.quitter_lancien_nom(S, 'keaboundgui')
    assert serveur['comptes'] == {'keaboundgui'} and A.lire_json('comptes.json', None) == []
    A.ssh_vers(S, 'keaboundgui', 'lire')
    assert serveur['appels'][-1] == ('keaboundgui', 'lire') and not serveur['refus']


def test_nouveau_compte_refuse(serveur):
    """AllowUsers : l'ancien continue de servir, et le nouveau n'est pas essaye sans arret."""
    for _ in range(5):
        A.quitter_lancien_nom(S, 'keaboundgui')
    assert serveur['refus'] == 1 and serveur['comptes'] == {'unboundgui'}
    assert A.ssh_vers(S, 'keaboundgui', 'lire') == b'ok' and serveur['refus'] == 1


@pytest.mark.parametrize('note, reel', [([], 'unboundgui'), ([CLE], 'keaboundgui')])
def test_mauvaise_note(serveur, note, reel):
    """Sauvegarde restauree, ou serveur relie autrement : l'autre nom est trouve au premier refus, puis retenu."""
    A.ecrire_json('comptes.json', note)
    serveur['comptes'] = {reel}
    for _ in range(3):
        assert A.ssh_vers(S, 'keaboundgui', 'lire') == b'ok'
    assert serveur['refus'] == 1


def test_serveur_pas_encore_relie(serveur):
    A.ecrire_json('comptes.json', [])
    serveur['comptes'] = set()
    for _ in range(6):
        with pytest.raises(A.ClefRefusee):
            A.ssh_vers(S, 'keaboundgui', 'lire')
    assert serveur['refus'] == 7                          # un seul essai de plus que de demandes
    serveur['comptes'] = {'keaboundgui'}
    assert A.ssh_vers(S, 'keaboundgui', 'lire') == b'ok'


def test_retrait_rate(serveur, monkeypatch):
    serveur['comptes'].add('keaboundgui')
    vrai = A.ssh_compte
    monkeypatch.setattr(A, 'ssh_compte', lambda s, c, x, e=b'': (_ for _ in ()).throw(A.Rejet('occupe', 1)) if x == 'nettoyer' else vrai(s, c, x, e))
    A.quitter_lancien_nom(S, 'keaboundgui')
    assert A.lire_json('comptes.json', None) == ['reste ' + CLE] and A.ssh_vers(S, 'keaboundgui', 'lire') == b'ok' and not serveur['refus']
    monkeypatch.setattr(A, 'ssh_compte', vrai)
    A.ESSAIS_COMPTES.clear()                              # une heure plus tard
    A.quitter_lancien_nom(S, 'keaboundgui')
    assert A.lire_json('comptes.json', None) == [] and serveur['comptes'] == {'keaboundgui'}
