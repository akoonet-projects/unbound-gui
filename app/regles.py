"""Lecture et modification des fichiers Unbound, sans toucher au reste du texte."""
import difflib
import functools
import ipaddress
import re

ZONE = re.compile(r'^\s*local-zone:\s*(?:"([^"]+)"|([A-Za-z0-9._-]+))\s+([a-z_]+)\s*(?:#.*)?$')
ENTETE = re.compile(r'^\s*server:\s*(?:#.*)?$')
DONNEE = re.compile(r'''^\s*local-data:\s*(?:"([^"]*)"|'([^']*)')\s*(?:#.*)?$''')
PTR = re.compile(r'''^\s*local-data-ptr:\s*(?:"([^"]*)"|'([^']*)')\s*(?:#.*)?$''')
BLOC = re.compile(r'^local-zone: "([^"]+)" always_(nxdomain|transparent)$')
ETIQUETTE = re.compile(r'^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$', re.I)


class Refus(ValueError):
    """Message a montrer tel quel a l'utilisateur."""


def cle(nom):
    return nom.strip().rstrip('.').lower()


def est_ip(x):
    try:
        return bool(ipaddress.ip_address(x))
    except ValueError:
        return False


def nom_valide(nom, point=True):
    nom = str(nom or '').strip().rstrip('.')
    if est_ip(nom):
        raise Refus(f'« {nom} » est une adresse IP, pas un nom')
    if not nom.isascii():                 # café.fr -> xn--caf-dma.fr
        try:
            nom = nom.lower().encode('idna').decode()
        except UnicodeError:
            raise Refus(f'Nom invalide : « {nom[:80]} »') from None
    if not nom or len(nom) > 253 or not all(ETIQUETTE.match(x) for x in nom.split('.')):
        raise Refus(f'Nom invalide : « {nom[:80]} »')
    if point and '.' not in nom:
        raise Refus(f'Nom incomplet : « {nom} » (il manque le domaine)')
    return nom


def ip_valide(ip, version=None):
    try:
        x = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        raise Refus(f'Adresse IP invalide : « {str(ip)[:60]} »') from None
    if version and x.version != version:
        raise Refus(f'« {x} » n\'est pas une adresse IPv{version}')
    return str(x)


def meme_ip(a, b):
    try:
        return ipaddress.ip_address(a) == ipaddress.ip_address(b)
    except ValueError:
        return a == b


def parents(nom):
    """nom, puis chacun de ses domaines parents."""
    x = cle(nom).split('.')
    return ['.'.join(x[i:]) for i in range(len(x))]


# ---------- a-records.conf ----------

def ligne(texte):
    """-> ('zone', nom, type) | ('donnee', nom, type, valeur) | ('ptr', ip, nom) | None"""
    if m := ZONE.match(texte):
        return ('zone', (m[1] or m[2]).rstrip('.'), m[3])
    if m := DONNEE.match(texte):
        mots = (m[1] if m[1] is not None else m[2]).split()
        if len(mots) < 3:
            return None
        nom, reste = mots[0].rstrip('.'), mots[1:]
        while len(reste) > 2 and (reste[0].isdigit() or reste[0].upper() == 'IN'):
            reste = reste[1:]
        return ('donnee', nom, reste[0].upper(), ' '.join(reste[1:]))
    if m := PTR.match(texte):
        mots = (m[1] if m[1] is not None else m[2]).split()
        if len(mots) >= 2:
            return ('ptr', mots[0], mots[-1].rstrip('.'))
    return None


def analyser(texte):
    noms, ptr, zones = {}, [], {}
    for l in texte.splitlines():
        x = ligne(l)
        if not x:
            continue
        if x[0] == 'ptr':
            ptr.append({'ip': x[1], 'nom': x[2]})
            continue
        n = noms.setdefault(cle(x[1]), {'nom': x[1], 'type': None, 'a': [], 'aaaa': [], 'autres': [], 'alertes': []})
        if x[0] == 'zone':
            n['type'] = x[2]
            zones[cle(x[1])] = x[2]
        elif x[2] in ('A', 'AAAA'):
            n[x[2].lower()].append(x[3])
        else:
            n['autres'].append(f'{x[2]} {x[3]}')
    for k, n in noms.items():
        if not any(p in zones for p in parents(k)):
            # Un nom sans local-zone est permis. On ne signale que s'il ressemble
            # a une zone a laquelle il manque justement cette adresse.
            manque = [z for z in zones if any(n[t] and not noms[z][t] for t in ('a', 'aaaa'))]
            proche = difflib.get_close_matches(k, manque, 1, 0.8)
            if proche:
                n['alertes'].append(f'Faute de frappe pour {proche[0]} ?')
        elif n['type'] and not (n['a'] or n['aaaa'] or n['autres']):
            n['alertes'].append('Aucune adresse')
    par_nom = {}
    for k, n in noms.items():
        for alias in {k, k.split('.')[0]}:
            par_nom.setdefault(alias, []).extend(n['a'] + n['aaaa'])
    for p in ptr:
        ips = par_nom.get(cle(p['nom']))
        p['alerte'] = ''
        if ips and not any(meme_ip(p['ip'], i) for i in ips):
            p['alerte'] = f"{p['nom']} pointe vers {', '.join(ips)}"
    for n in noms.values():
        n['inverse'] = any(_ptr_de(p['ip'], p['nom'], n['nom'], n['a'] + n['aaaa']) for p in ptr)
    return {'noms': sorted(noms.values(), key=lambda n: cle(n['nom'])), 'ptr': ptr}


def _ptr_de(ip, nom_ptr, nom, ips):
    return cle(nom_ptr) in (cle(nom), cle(nom).split('.')[0]) and any(meme_ip(ip, i) for i in ips)


def _finir(lignes):
    sortie = []
    for l in lignes:                      # pas plus d'une ligne vide de suite
        if l.strip() or (sortie and sortie[-1].strip()):
            sortie.append(l)
    while sortie and not sortie[-1].strip():
        sortie.pop()
    return '\n'.join(sortie) + '\n'


def definir_nom(texte, ancien, nom, a, aaaa, sous_domaines=True, inverse=False):
    nom = nom_valide(nom)
    a = list(dict.fromkeys(ip_valide(i, 4) for i in a))
    aaaa = list(dict.fromkeys(ip_valide(i, 6) for i in aaaa))
    if not a and not aaaa:
        raise Refus('Indiquez au moins une adresse IPv4 ou IPv6')
    connus = {cle(n['nom']): n for n in analyser(texte)['noms']}
    if cle(nom) in connus and (not ancien or cle(ancien) != cle(nom)):
        raise Refus(f'{nom} existe déjà : modifiez-le plutôt')
    avant = connus.get(cle(ancien)) if ancien else None
    if ancien and not avant:
        raise Refus(f'{ancien} n\'existe plus dans le fichier')
    if avant and avant['autres'] and cle(ancien) != cle(nom):
        raise Refus(f'{ancien} a aussi des données {avant["autres"][0].split()[0]} : renommez-le dans l\'onglet Fichier')
    genre = 'redirect' if sous_domaines else 'transparent'
    if avant and avant['type'] and (avant['type'] == 'redirect') == sous_domaines:
        genre = avant['type']
    bloc = [f'   local-zone: "{nom}" {genre}']
    bloc += [f'   local-data: "{nom} A {i}"' for i in a]
    bloc += [f'   local-data: "{nom} AAAA {i}"' for i in aaaa]
    sortie, place = [], None
    for l in texte.splitlines():
        x = ligne(l)
        if avant and x:
            if (x[0] == 'zone' and cle(x[1]) == cle(ancien)) or \
               (x[0] == 'donnee' and x[2] in ('A', 'AAAA') and cle(x[1]) == cle(ancien)):
                if place is None:
                    place = len(sortie)
                continue
            if x[0] == 'ptr' and _ptr_de(x[1], x[2], ancien, avant['a'] + avant['aaaa']) and \
                    not (inverse and cle(ancien) == cle(nom) and any(meme_ip(x[1], i) for i in a + aaaa)):
                continue
        sortie.append(l)
    if inverse:
        reste = [x for x in map(ligne, sortie) if x and x[0] == 'ptr']
        for i in a + aaaa:
            if not any(_ptr_de(x[1], x[2], nom, [i]) for x in reste):
                bloc.append(f'   local-data-ptr: "{i} {nom.split(".")[0]}"')
    if place is None:
        sortie += ['', *bloc]
    else:
        sortie[place:place] = bloc
    return _finir(sortie)


def supprimer_nom(texte, nom):
    n = next((n for n in analyser(texte)['noms'] if cle(n['nom']) == cle(nom)), None)
    if not n:
        raise Refus(f'{nom} n\'existe plus dans le fichier')
    sortie = []
    for l in texte.splitlines():
        x = ligne(l)
        if x and x[0] in ('zone', 'donnee') and cle(x[1]) == cle(nom):
            continue
        if x and x[0] == 'ptr' and _ptr_de(x[1], x[2], nom, n['a'] + n['aaaa']):
            continue
        sortie.append(l)
    return _finir(sortie)


def definir_ptr(texte, ancien, ip, nom):
    """ancien / nouveau : ip + nom. ip vide = suppression."""
    neuf = None
    if ip:
        ip, nom = ip_valide(ip), nom_valide(nom, point=False)
        neuf = f'   local-data-ptr: "{ip} {nom}"'
    sortie, fait = [], False
    for l in texte.splitlines():
        x = ligne(l)
        if x and x[0] == 'ptr':
            if ancien and not fait and x[1] == ancien['ip'] and cle(x[2]) == cle(ancien['nom']):
                fait = True
                if neuf:
                    sortie.append(neuf)
                continue
            if neuf and meme_ip(x[1], ip) and cle(x[2]) == cle(nom):
                raise Refus('Cette résolution inverse existe déjà')
        sortie.append(l)
    if ancien and not fait:
        raise Refus('Cette ligne n\'existe plus dans le fichier')
    if not ancien:
        derniers = [i for i, l in enumerate(sortie) if (x := ligne(l)) and x[0] == 'ptr']
        sortie.insert(derniers[-1] + 1 if derniers else len(sortie), neuf)
    return _finir(sortie)


def controler_fichier(texte):
    for i, l in enumerate(texte.splitlines(), 1):
        s = l.strip()
        if s and not s.startswith('#') and not any(r.match(l) for r in (ZONE, DONNEE, PTR, ENTETE)):
            raise Refus(f'Ligne {i} non autorisée : seuls local-zone, local-data et local-data-ptr sont acceptés')
    return texte.replace('\r', '').rstrip('\n') + '\n'


# ---------- blacklist ----------

@functools.lru_cache(maxsize=8)
def lire_blocs(texte):
    bloques, exceptions = [], []
    for l in texte.splitlines():
        if m := BLOC.match(l):
            (bloques if m[2] == 'nxdomain' else exceptions).append(m[1])
    return tuple(bloques), tuple(exceptions)


def ecrire_blocs(bloques, exceptions=()):
    l = ['# Genere par unbound-gui : ne pas modifier a la main', 'server:']
    l += [f'local-zone: "{d}" always_nxdomain' for d in sorted(set(bloques))]
    l += [f'local-zone: "{d}" always_transparent' for d in sorted(set(exceptions))]
    return '\n'.join(l) + '\n'


def compacter(domaines, exclus=(), deja=()):
    """Retire les exclus et les sous-domaines deja couverts par un parent."""
    exclus, deja = set(exclus), set(deja)
    tous = set(domaines) - exclus - deja
    return {d for d in tous if not any(p in tous or p in deja for p in parents(d)[1:])}


def extraire(texte):
    """Domaines d'une liste : hosts, domaines simples, adblock, dnsmasq, unbound, RPZ."""
    trouves = set()
    for l in texte.splitlines():
        l = l.strip()
        if not l or l[0] in '#!;[@$':
            continue
        if l.startswith('||'):
            if '^' not in l or l[l.index('^') + 1:]:
                continue
            candidats = [l[2:l.index('^')]]
        elif l.startswith('address=/'):
            candidats = l.split('/')[1:-1]
        elif l.startswith(('server=/', 'local=/')):
            if not l.endswith('/'):       # redirection vers un autre DNS, pas un blocage
                continue
            candidats = l.split('/')[1:-1]
        elif l.startswith('local-zone:'):
            m = ZONE.match(l)
            if not m or 'transparent' in m[3] or m[3] == 'nodefault':
                continue
            candidats = [m[1] or m[2]]
        else:
            mots = l.split('#')[0].split()
            if not mots:
                continue
            if mots[0] in ('0.0.0.0', '127.0.0.1', '::', '::1'):
                candidats = mots[1:]
            elif len(mots) == 1 or (len(mots) >= 3 and 'CNAME' in mots and mots[-1] == '.'):
                candidats = mots[:1]
            else:
                continue
        for c in candidats:
            c = cle(c[2:] if c.startswith('*.') else c)
            if '.' in c and len(c) <= 253 and not c.replace('.', '').isdigit() and all(ETIQUETTE.match(e) for e in c.split('.')):
                trouves.add(c)
    return trouves - {'localhost.localdomain'}
