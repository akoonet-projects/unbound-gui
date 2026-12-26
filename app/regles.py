"""Lecture et modification des fichiers Unbound, sans toucher au reste du texte."""
import difflib
import functools
import ipaddress
import re

# Entre guillemets, Unbound lit \" comme un caractere ordinaire : il faut faire pareil ici, sinon une
# directive interdite peut se cacher derriere un faux commentaire.
ZONE = re.compile(r'^\s*local-zone:\s*(?:"([^"\\]+)"|([A-Za-z0-9._-]+))\s+([a-z_]+)\s*(?:#.*)?$')
ENTETE = re.compile(r'^\s*server:\s*(?:#.*)?$')
DONNEE = re.compile(r'''^\s*local-data:\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')\s*(?:#.*)?$''')
PTR = re.compile(r'''^\s*local-data-ptr:\s*(?:"([^"\\]*)"|'([^'\\]*)')\s*(?:#.*)?$''')
BLOC = re.compile(r'^local-zone: "([^"]+)" always_(nxdomain|transparent)$')
ETIQUETTE = re.compile(r'^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$', re.I)


class Refus(ValueError):
    """Message a montrer tel quel a l'utilisateur."""


def cle(nom):
    return nom.strip().rstrip('.').lower()


def adresse(x):
    """ipaddress accepte n'importe quel texte apres un « % » (fe80::1%eth0) : refuse ici."""
    x = str(x).strip()
    if '%' in x:
        raise ValueError(x)
    return ipaddress.ip_address(x)


def est_ip(x):
    try:
        return bool(adresse(x))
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
    if not nom or len(nom) > 253 or not all(ETIQUETTE.fullmatch(x) for x in nom.split('.')):
        raise Refus(f'Nom invalide : « {nom[:80]} »')
    if point and '.' not in nom:
        raise Refus(f'Nom incomplet : « {nom} » (il manque le domaine)')
    return nom


def ip_valide(ip, version=None):
    try:
        x = adresse(ip)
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
        i = 1                             # apres le nom : duree et classe, facultatives
        while len(mots) - i > 2 and (mots[i].isdigit() or mots[i].upper() == 'IN'):
            i += 1
        return ('donnee', mots[0].rstrip('.'), mots[i].upper(), ' '.join(mots[i + 1:]))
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
        raise Refus(f'{ancien} a aussi des données {avant["autres"][0].split()[0]} : renommez-le avec « Éditer le fichier »')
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


def definir_inverse(texte, anciens, nom, ips):
    """Toutes les adresses d'un nom, IPv4 et IPv6, en une fois. anciens : lignes {ip, nom} a remplacer. Sans ips : suppression."""
    neufs = {adresse(i): i for i in map(ip_valide, ips)}
    nom = nom_valide(nom, point=False) if neufs else ''
    for a in anciens:
        i = neufs.pop(adresse(a['ip']), None) if est_ip(a['ip']) else None
        if i is None or cle(nom) != cle(a['nom']):
            texte = definir_ptr(texte, a, i, nom)
    for i in neufs.values():
        texte = definir_ptr(texte, None, i, nom)
    return texte


def controler_fichier(texte):
    texte = texte.replace('\r', '')
    if m := re.search(r'[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]', texte):     # Unbound et Python n'y coupent pas les lignes pareil
        raise Refus(f"Ligne {texte.count(chr(10), 0, m.start()) + 1} : caractère invisible non autorisé")
    for i, l in enumerate(texte.splitlines(), 1):
        s = l.strip()
        if s and not s.startswith('#') and not any(r.match(l) for r in (ZONE, DONNEE, PTR, ENTETE)):
            raise Refus(f'Ligne {i} non autorisée : seuls local-zone, local-data et local-data-ptr sont acceptés')
    return texte.rstrip('\n') + '\n'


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


# Pendant une pause, chaque blocage est mis en commentaire dans les fichiers des serveurs : rien n'est perdu,
# meme si l'interface disparait. L'agent accepte les commentaires.
PAUSE = '#pause# '
A_SUSPENDRE = re.compile(r'^(?=local-zone: "[^"\n]+" always_nxdomain$)', re.M)


def suspendre(texte):
    return A_SUSPENDRE.sub(PAUSE, texte)


def retablir(texte):
    return re.sub('^' + re.escape(PAUSE), '', texte, flags=re.M)


def compacter(domaines, exclus=(), deja=()):
    """Retire les exclus et les sous-domaines deja couverts par un parent."""
    exclus, deja = set(exclus), set(deja)
    tous = set(domaines) - exclus - deja
    return {d for d in tous if not any(p in tous or p in deja for p in parents(d)[1:])}


DOUBLES = {'co', 'com', 'net', 'org', 'gov', 'gouv', 'asso', 'ac', 'edu'}


def domaine_de(nom):
    """www.exemple.co.uk -> exemple.co.uk. Meme regle que domaineDe dans app.js."""
    x = nom.split('.')
    return '.'.join(x[-3:] if len(x) > 2 and x[-2] in DOUBLES and len(x[-1]) == 2 else x[-2:])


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
            if '.' in c and len(c) <= 253 and not c.replace('.', '').isdigit() and all(ETIQUETTE.fullmatch(e) for e in c.split('.')):
                trouves.add(c)
    return trouves - {'localhost.localdomain'}


# ---------- redirections de zones ----------

ADRESSE = re.compile(r'^([0-9A-Fa-f.:]+)(?:@(\d{1,5}))?$')


def zone_inverse(reseau):
    """192.168.103.0/24 -> 103.168.192.in-addr.arpa"""
    r = ipaddress.ip_network(reseau, strict=False)
    pas = 8 if r.version == 4 else 4
    if r.prefixlen % pas or not r.prefixlen:
        raise Refus(f'Pour la résolution inverse, le masque doit être un multiple de {pas} (exemple : /{24 if pas == 8 else 64})')
    garde = r.prefixlen // pas
    return '.'.join(r.network_address.reverse_pointer.split('.')[(4 if pas == 8 else 32) - garde:])


def reseau_inverse(zone):
    """103.168.192.in-addr.arpa -> 192.168.103.0/24 ('' si ce n'est pas une zone inverse)"""
    x = cle(zone).split('.')
    try:
        if x[-2:] == ['in-addr', 'arpa'] and 1 <= len(x) - 2 <= 4:
            o = x[-3::-1]
            return str(ipaddress.ip_network('.'.join(o + ['0'] * (4 - len(o))) + f'/{8 * len(o)}'))
        if x[-2:] == ['ip6', 'arpa'] and 1 <= len(x) - 2 <= 32 and all(len(c) == 1 for c in x[:-2]):
            c = ''.join(x[-3::-1])
            return str(ipaddress.ip_network((int(c.ljust(32, '0'), 16), 4 * len(c))))
    except ValueError:
        pass
    return ''


def nom_zone(saisie):
    saisie = str(saisie or '').strip()
    if '/' in saisie:
        return zone_inverse(reseau_valide(saisie))
    return cle(nom_valide(saisie, point=False))


def lire_zones(texte):
    zones, sans_dnssec, prives, z = [], set(), set(), None
    for l in texte.splitlines():
        mot, _, reste = l.split('#')[0].strip().partition(':')
        v = reste.strip().strip('"')
        if mot == 'server':
            z = None
        elif mot == 'forward-zone':
            z = {'nom': '', 'adresses': [], 'secours': False}
            zones.append(z)
        elif mot == 'domain-insecure':
            sans_dnssec.add(cle(v))
        elif mot == 'private-domain':
            prives.add(cle(v))
        elif z is not None and mot == 'name':
            z['nom'] = cle(v)
        elif z is not None and mot == 'forward-addr':
            z['adresses'].append(v)
        elif z is not None and mot == 'forward-first':
            z['secours'] = v == 'yes'
    for z in zones:
        z.update(sans_dnssec=z['nom'] in sans_dnssec, prive=z['nom'] in prives, reseau=reseau_inverse(z['nom']))
    return sorted(zones, key=lambda z: z['nom'])


def ecrire_zones(zones):
    l = ['# Genere par unbound-gui : ne pas modifier a la main', 'server:']
    zones = sorted(zones, key=lambda z: z['nom'])
    for z in zones:
        if z['sans_dnssec']:
            l.append(f'  domain-insecure: "{z["nom"]}"')
        if z['prive']:
            l.append(f'  private-domain: "{z["nom"]}"')
        if reseau_inverse(z['nom']):      # sinon Unbound repond lui-meme « inexistant »
            l.append(f'  local-zone: "{z["nom"]}" transparent')
    for z in zones:
        l += ['forward-zone:', f'  name: "{z["nom"]}"'] + [f'  forward-addr: {a}' for a in z['adresses']]
        if z['secours']:
            l.append('  forward-first: yes')
    return '\n'.join(l) + '\n'


def definir_zone(texte, ancien, nom, adresses, sans_dnssec=True, prive=True, secours=False):
    zones = lire_zones(texte)
    nom = nom_zone(nom)
    propres = []
    for a in adresses:
        m = ADRESSE.fullmatch(str(a).strip())
        if not m or (m[2] and not 0 < int(m[2]) < 65536):
            raise Refus(f'Adresse de serveur DNS invalide : « {str(a)[:60]} »')
        propres.append(ip_valide(m[1]) + (f'@{int(m[2])}' if m[2] else ''))
    if not propres:
        raise Refus('Indiquez au moins un serveur DNS')
    if ancien:
        reste = [z for z in zones if z['nom'] != cle(ancien)]
        if len(reste) == len(zones):
            raise Refus(f'{ancien} n\'existe plus')
        zones = reste
    if any(z['nom'] == nom for z in zones):
        raise Refus(f'{nom} est déjà redirigé : modifiez-le plutôt')
    zones.append({'nom': nom, 'adresses': list(dict.fromkeys(propres)), 'sans_dnssec': sans_dnssec, 'prive': prive, 'secours': secours})
    return ecrire_zones(zones)


def supprimer_zone(texte, nom):
    zones = lire_zones(texte)
    reste = [z for z in zones if z['nom'] != cle(nom)]
    if len(reste) == len(zones):
        raise Refus(f'{nom} n\'existe plus')
    return ecrire_zones(reste)


# ---------- reseaux autorises ----------

ACCES = re.compile(r'^\s*access-control:\s*([0-9A-Fa-f.:]+(?:/\d+)?)\s+([a-z_]+)\s*(?:#\s*(.*))?$')
ACTIONS = ('allow', 'refuse', 'deny')
BOUCLES = [ipaddress.ip_network('127.0.0.0/8'), ipaddress.ip_network('::1/128')]


def reseau_valide(x):
    try:
        if '%' in str(x):
            raise ValueError(x)
        return str(ipaddress.ip_network(str(x or '').strip(), strict=False))
    except ValueError:
        raise Refus(f'Réseau invalide : « {str(x)[:60]} ». Exemple : 192.168.1.0/24') from None


def lire_reseaux(texte):
    r = []
    for l in texte.splitlines():
        if m := ACCES.match(l):
            n = ipaddress.ip_network(m[1], strict=False)
            r.append({'reseau': str(n), 'action': m[2], 'nom': (m[3] or '').strip(),
                      'public': n.version == 4 and m[2].startswith('allow') and not (n.is_private or n.is_loopback)})
    return r


def ecrire_reseaux(reseaux):
    def ordre(r):
        n = ipaddress.ip_network(r['reseau'])
        return n.version, n.prefixlen == 0, int(n.network_address), n.prefixlen
    l = ['# Genere par unbound-gui : ne pas modifier a la main', 'server:']
    l += [f"  access-control: {r['reseau']} {r['action']}" + (f"  # {r['nom']}" if r['nom'] else '') for r in sorted(reseaux, key=ordre)]
    return '\n'.join(l) + '\n'


def _controler_reseaux(reseaux):
    """Garde-fou : ne pas couper le DNS a tout le monde."""
    if not any(r['action'].startswith('allow') and not any(
            b.version == ipaddress.ip_network(r['reseau']).version and ipaddress.ip_network(r['reseau']).subnet_of(b) for b in BOUCLES) for r in reseaux):
        raise Refus('Il ne resterait aucun réseau autorisé : plus aucun appareil n\'aurait de DNS')


def definir_reseau(texte, ancien, reseau, action, nom=''):
    reseau = reseau_valide(reseau)
    reseaux = lire_reseaux(texte)
    avant = next((r for r in reseaux if ancien and r['reseau'] == ancien), None)
    if ancien and not avant:
        raise Refus(f'{ancien} n\'est plus dans la liste')
    if action not in ACTIONS and not (avant and avant['action'] == action):
        raise Refus('Action inconnue')
    if action.startswith('allow') and ipaddress.ip_network(reseau).prefixlen == 0:
        raise Refus('Autoriser tout Internet ferait de vos serveurs des résolveurs ouverts, utilisables pour des attaques')
    reseaux = [r for r in reseaux if r is not avant]
    if any(r['reseau'] == reseau for r in reseaux):
        raise Refus(f'{reseau} est déjà dans la liste : modifiez-le plutôt')
    nom = ' '.join(''.join(c for c in str(nom) if c.isprintable()).split())[:60]
    reseaux.append({'reseau': reseau, 'action': action, 'nom': nom})
    _controler_reseaux(reseaux)
    return ecrire_reseaux(reseaux)


def supprimer_reseau(texte, reseau):
    reseaux = lire_reseaux(texte)
    reste = [r for r in reseaux if r['reseau'] != reseau]
    if len(reste) == len(reseaux):
        raise Refus(f'{reseau} n\'est plus dans la liste')
    _controler_reseaux(reste)
    return ecrire_reseaux(reste)


def acces_de(reseaux, ip):
    """Action qui s'applique a cette adresse : le reseau le plus precis l'emporte."""
    ip = ipaddress.ip_address(ip)
    if any(ip.version == b.version and ip in b for b in BOUCLES) and not reseaux:
        return 'allow'
    c = [(n.prefixlen, r['action']) for r in reseaux if (n := ipaddress.ip_network(r['reseau'])).version == ip.version and ip in n]
    return max(c, key=lambda x: x[0])[1] if c else 'refuse'
