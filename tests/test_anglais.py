"""Interface en anglais : aucun texte de la page, du serveur ou des agents ne doit rester sans traduction."""
import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
sys.path.insert(0, str(RACINE / 'app'))
JS = (RACINE / 'app/static/app.js').read_text()
HTML = (RACINE / 'app/static/index.html').read_text()
EN, MESSAGES = (json.loads(x) for x in re.findall(r'^const \w+ = (\{\n.*?\n\});', (RACINE / 'app/static/en.js').read_text(), re.S | re.M))
TROU = re.compile(r'\{\d+\}')


def textes_js(s):
    """-> [(position, texte, vrai si c'est un argument de tr)]. Les valeurs d'un modele `${x}` deviennent {0}, {1}..."""
    r = []

    def code(i, fin):
        while i < len(s):
            c = s[i]
            if c == fin:
                return i + 1
            if s.startswith('//', i) and s[i - 1] in ' \n':
                i = s.index('\n', i)
            elif s.startswith('/*', i):
                i = s.index('*/', i) + 2
            elif c == '/' and re.search(r'[(,=:[!&|?{};]\s*$', s[max(0, i - 9):i]):        # expression reguliere
                i = re.compile(r'/(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n])+/').match(s, i).end()
            elif c in '\'"':
                m = re.compile(r'(?:\\.|[^\\%s\n])*' % c).match(s, i + 1)
                r.append((i, lire(m[0]), s[i - 3:i] == 'tr('))
                i = m.end() + 1
            elif c == '`':
                i = modele(i)
            elif c == '{':
                i = code(i + 1, '}')
            else:
                i += 1
        return i

    def modele(debut):
        i, n, t = debut + 1, 0, ''
        while s[i] != '`':
            if s.startswith('${', i):
                t, n, i = t + '{%d}' % n, n + 1, code(i + 2, '}')
            else:
                j = i + 2 if s[i] == '\\' else i + 1
                t, i = t + s[i:j], j
        r.append((debut, lire(t), s[debut - 2:debut] == 'tr'))
        return i + 1

    def lire(x):
        return re.sub(r'\\(u[0-9a-f]{4}|.)', lambda m: {'n': '\n'}.get(m[1], chr(int(m[1][1:], 16)) if len(m[1]) == 5 else m[1]), x)
    code(0, '')
    return r


TEXTES = textes_js(JS)


def test_lecture_de_la_page():
    assert textes_js("a(tr('l\\'eau'), tr`x ${b ? 'c' : `d ${e({ f: 1 })}`} y`, /['\"]/)") == [
        (5, "l'eau", True), (27, 'c', False), (33, 'd {0}', False), (18, 'x {0} y', True)]
    assert len(TEXTES) > 1500 and sum(x[2] for x in TEXTES) > 700


def test_textes_de_la_page_traduits():
    demandes = {t for _, t, ok in TEXTES if ok} | {t for t in re.findall(r'data-tr>([^<]+)<', HTML)}
    assert not demandes - set(EN), 'à ajouter dans EN (app/static/en.js)'
    assert not set(EN) - demandes, 'à retirer de EN (app/static/en.js)'


def test_aucun_texte_oublie():
    """Un texte avec un accent, une ponctuation francaise ou trois mots doit passer par tr()."""
    francais = re.compile(r'[À-ÿœ«»]|\w[  ][:;?!%]|[a-z]\'[a-z]|^\w+ [a-z]+ [a-z]+')
    permis = {'Français', 'bandeau carte barre', "Let's Encrypt"}
    oublies = [(JS.count('\n', 0, i) + 1, t) for i, t, ok in TEXTES if not ok and francais.search(t) and t not in permis]
    assert not oublies


def test_memes_valeurs_dans_les_deux_langues():
    for fr, en in [*EN.items(), *MESSAGES.items()]:
        assert set(TROU.findall(fr)) == set(TROU.findall(en)), fr
        assert not re.search(r'[à-ÿÀœ«»]| [:;?!%](\s|$)', en.replace('café', '')), en
        assert sorted(TROU.findall(fr)) == [f'{{{i}}}' for i in range(len(TROU.findall(fr)))], fr


# ---------- messages du serveur et des agents ----------
MODELES = [(re.compile('^' + '(.*?)'.join(map(re.escape, TROU.split(k))) + '$', re.S), k) for k in MESSAGES if TROU.search(k)]
VALEUR = re.compile(r'(?:\{\d+\}|[\w-]+\.conf|dhcpd|[\da-f:]+:|[\W\d])*')


def traduit(t):
    """Vrai si la page saura traduire t : message connu, ou modele dont chaque valeur est neutre ou connue."""
    return t in MESSAGES or bool(VALEUR.fullmatch(t)) or any(m and all(traduit(x) for x in m.groups()) for r, _ in MODELES if (m := r.match(t)))


def variantes(n):
    """Tous les textes que peut donner une expression Python ; ses valeurs deviennent {0}."""
    if isinstance(n, ast.Constant):
        return [n.value] if isinstance(n.value, str) else ['{0}']
    if isinstance(n, ast.JoinedStr):
        r = ['']
        for v in n.values:
            r = [a + b for a in r for b in variantes(v.value if isinstance(v, ast.FormattedValue) else v)]
        return r
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        return [a + b for a in variantes(n.left) for b in variantes(n.right)]
    if isinstance(n, ast.IfExp):
        return variantes(n.body) + variantes(n.orelse)
    if isinstance(n, ast.BoolOp):
        return [x for v in n.values for x in variantes(v)]
    return ['{0}']


def messages(fichier):
    """Textes donnes aux fonctions et aux champs que la page affiche."""
    for n in ast.walk(ast.parse((RACINE / fichier).read_text())):
        vus = []
        if isinstance(n, ast.Call):
            nom = getattr(n.func, 'id', getattr(n.func, 'attr', ''))
            if nom in ('Refus', 'Rejet', 'Injoignable', 'stop', 'modifier') or nom == 'append' and (fichier == 'app/dhcp.py' or 'alertes' in ast.unparse(n.func)):
                vus = n.args[:1]
            vus += [k.value for k in n.keywords if k.arg in ('erreur', 'avertissement', 'message')]
        elif isinstance(n, ast.Dict):
            vus = [v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant) and k.value in ('erreur', 'message', 'texte', 'avertissement', 'alerte', 'raison')]
        elif isinstance(n, ast.Assign) and any(re.search(r"\['(erreur|texte|alerte|message|conflit)'\]$|^(action|raison)$", ast.unparse(c)) for c in n.targets):
            vus = [n.value]
        for v in vus:
            for t in variantes(v):
                if re.search(r'[À-ÿ]|[A-Za-z]{2,} [A-Za-z]{2,}', t):
                    yield n.lineno, t


def test_messages_du_serveur_traduits():
    n, manque = 0, []
    for f in ('app/app.py', 'app/acces.py', 'app/dhcp.py', 'app/pays.py', 'app/racine.py', 'app/regles.py', 'app/sauvegarde.py', 'app/plan.py', 'server/keabound-gui-kea'):
        for ligne, t in messages(f):
            n += 1
            if not traduit(t):
                manque.append(f'{f}:{ligne} : {t}')
    assert not manque, 'à ajouter dans EN_MESSAGES (app/static/en.js)'
    assert n > 250


def test_messages_des_agents_traduits():
    n = 0
    for f in ('server/keabound-gui-agent', 'server/keabound-gui-dhcp-agent'):
        for t in re.findall(r'erreur "((?:\$\((?:[^()]|\([^)]*\))*\)|[^"])*)"', (RACINE / f).read_text()):
            n += 1
            t = re.sub(r'\$\{[^}]*\}|\$\(.*\)|\$\w+', '{0}', t)
            assert traduit(t), f'{f} : à ajouter dans EN_MESSAGES (app/static/en.js) : {t!r}'
    assert n > 25


def test_catalogue_traduit():
    import listes
    assert {texte for *_, texte in listes.CATALOGUE.values()} <= set(MESSAGES)


def test_fournisseurs_traduits():
    import acces
    for nom, champs, aide in acces.FOURNISSEURS.values():
        for t in (nom, aide, *(c[1] for c in champs)):
            assert t in MESSAGES or not re.search(r'[À-ÿ]|\b(de|du|la|le|avec|des)\b', t or ''), t


@pytest.mark.skipif(not shutil.which('node'), reason='node absent')
def test_traduction_des_reponses():
    """Le vrai code de la page, sur des reponses comme celles du serveur : seuls les champs prevus changent."""
    avant = {'nom': 'Aucune adresse', 'noms': [{'nom': 'a.lan', 'alertes': ['Faute de frappe pour b.lan ?']}],
             'action': "Ajout de la redirection l'atelier : zone", 'erreur': 'dns1 : Connexion SSH impossible : timed out ; dns2 : Appliqué',
             'alertes': [{'texte': 'Adresse IP invalide', 'code': 'range 1 à 2'}, 'texte inconnu'], 'message': 'constructor', 'aide': None,
             'resultats': [{'message': "Kea refuse cette modification, rien n'a été changé : a : b"}]}
    apres = {'nom': 'Aucune adresse', 'noms': [{'nom': 'a.lan', 'alertes': ['Typo for b.lan?']}],
             'action': "Added: forwarding rule l'atelier : zone", 'erreur': 'dns1: SSH connection failed: timed out; dns2: Applied',
             'alertes': [{'texte': 'Invalid IP address', 'code': 'range 1 à 2'}, 'texte inconnu'], 'message': 'constructor', 'aide': None,
             'resultats': [{'message': 'Kea rejects this change, nothing has been changed: a : b'}]}
    debut = JS[:JS.index('let D = null')].replace("'use strict';", '')
    code = f"""globalThis.document = {{ documentElement: {{ dataset: {{ langue: 'en' }} }} }};
{(RACINE / 'app/static/en.js').read_text()}{debut}
const x = {json.dumps(avant)}; traduireReponse(x);
console.log(JSON.stringify([x, tr('Enregistrer'), tr`${{2}} : ${{'{{0}}'}}`]));"""
    r = json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, check=True).stdout)
    assert r == [apres, 'Save', '2: {0}']
