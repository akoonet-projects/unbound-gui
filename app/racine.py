"""Liste des serveurs racine (root.hints)."""
import hashlib
import re

URL = 'https://www.internic.net/domain/named.root'
NS = re.compile(r'^\.\s+\d+\s+(IN\s+)?NS\s+[A-M]\.ROOT-SERVERS\.NET\.$', re.I)
ADRESSE = re.compile(r'^[A-M]\.ROOT-SERVERS\.NET\.\s+\d+\s+(IN\s+)?(A\s+[0-9.]+|AAAA\s+[0-9A-F:]+)$', re.I)


def verifier(texte):
    """-> {texte, date, empreinte} ; refuse tout ce qui n'est pas la liste attendue."""
    if len(texte) > 20000 or not texte.isascii():
        raise ValueError('fichier inattendu')
    lignes = [l.strip() for l in texte.replace('\r', '').splitlines()]
    utiles = [l for l in lignes if l and l[0] != ';']
    ns, a = [l for l in utiles if NS.match(l)], [l for l in utiles if ADRESSE.match(l)]
    if len(ns) + len(a) != len(utiles) or len(ns) != 13 or sum(' A ' in f" {' '.join(l.upper().split())} " for l in a) < 13:
        raise ValueError('ce n\'est pas la liste des 13 serveurs racine')
    date = re.search(r'last update:\s+([A-Z][a-z]+ \d{1,2}, \d{4})', texte)
    return {'texte': '\n'.join(lignes).strip('\n') + '\n', 'date': date[1] if date else '', 'empreinte': empreinte(utiles)}


def empreinte(utiles):
    """Ne depend que des adresses, pas des commentaires ni de la date. Meme calcul dans l'agent."""
    return hashlib.sha256(''.join(sorted(' '.join(l.upper().split()) + '\n' for l in utiles)).encode()).hexdigest()
