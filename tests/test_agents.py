"""Agents plus anciens que la version installee : ils doivent etre signales."""
import hashlib

import pytest
from test_securite import A, ouvrir


def empreinte(nom):
    return hashlib.sha256((A.AGENTS / nom).read_bytes()).hexdigest()


@pytest.fixture
def reponses(monkeypatch):
    monkeypatch.setattr(A, 'SERVEURS', {f'dns{i}': {'hote': f'192.0.2.{i}', 'port': 22} for i in range(1, 6)})
    A.ecrire_json('dhcp.json', {'hote': '192.0.2.9', 'port': 22})
    r = {'192.0.2.1': empreinte('unbound-gui-agent'), '192.0.2.2': '0' * 64, '192.0.2.3': A.Rejet('Commande refusee', 1), '192.0.2.4': A.Injoignable('x'), '192.0.2.5': 'é',
         '192.0.2.9': empreinte('unbound-gui-dhcp-agent')}

    def ssh_vers(s, compte, commande, entree=b''):
        assert commande == 'version' and compte == ('unboundgui-dhcp' if s['hote'] == '192.0.2.9' else 'unboundgui')
        x = r[s['hote']]
        if isinstance(x, Exception):
            raise x
        return x.encode() + b'\n'
    monkeypatch.setattr(A, 'ssh_vers', ssh_vers)
    yield r
    (A.DATA / 'dhcp.json').unlink()


def test_etats(reponses):
    x = ouvrir()[0].get('/api/agents').json
    assert x['serveurs'] == {'dns1': 'ok', 'dns2': 'ancien', 'dns3': 'ancien', 'dns4': 'injoignable', 'dns5': 'ancien'} and x['dhcp'] == 'ok'
    reponses['192.0.2.9'] += '\n' + empreinte('unbound-gui-kea')
    assert A.etat_agents()['dhcp'] == 'ok'
    reponses['192.0.2.9'] = empreinte('unbound-gui-dhcp-agent') + '\n' + '0' * 64
    assert A.etat_agents()['dhcp'] == 'ancien'


def test_texte_de_install(reponses, capsys, monkeypatch):
    monkeypatch.setattr(A, 'lire_json', lambda nom, defaut: A.SERVEURS if nom == 'serveurs.json' else {'hote': '192.0.2.9', 'port': 22})
    A.commande_agents()
    t = capsys.readouterr().out
    assert "l'agent n'est pas à jour sur dns2, dns3, dns5." in t and 'injoignable : dns4.' in t and t.count('setup.sh "ssh-ed25519') == 1 and 'agent à jour' in t
    for i in range(1, 6):
        reponses[f'192.0.2.{i}'] = empreinte('unbound-gui-agent')
    reponses['192.0.2.9'] = A.Rejet('Commande refusee', 1)
    A.commande_agents()
    t = capsys.readouterr().out
    assert 'rien à faire sur vos serveurs Unbound' in t and 'setup.sh "' not in t.replace('setup-dhcp.sh', '') and 'setup-dhcp.sh "ssh-ed25519' in t
