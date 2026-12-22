"""Lecture de la configuration et des baux d'ISC dhcpd. Aucune ecriture."""
import calendar
import ipaddress
import re
import time

JETON = re.compile(r'"((?:\\.|[^"\\])*)"|([{};])|#[^\n]*|([^\s{};"#]+)', re.S)


def blocs(texte):
    """-> liste d'instructions (mots, contenu) ; contenu vaut None sans accolades."""
    pile, mots = [[]], []
    for m in JETON.finditer(texte):
        if m[1] is not None:
            mots.append(re.sub(r'\\(\d{3})', lambda x: chr(int(x[1], 8) % 256), m[1]).replace('\\"', '"').replace('\\\\', '\\'))
        elif m[2] == '{':
            contenu = []
            pile[-1].append((mots or [''], contenu))
            pile.append(contenu)
            mots = []
        elif m[2] == '}':
            if mots:
                pile[-1].append((mots, None))
            mots = []
            if len(pile) > 1:
                pile.pop()
        elif m[2] == ';':
            if mots:
                pile[-1].append((mots, None))
            mots = []
        elif m[3]:
            mots += [x for x in m[3].split(',') if x]
    return pile[0]


def ip(x):
    try:
        return str(ipaddress.IPv4Address(x))
    except ValueError:
        return ''


def propre(nom):
    """Nom d'appareil, choisi par l'appareil lui-meme : on n'en garde que des caracteres sans danger."""
    return re.sub(r'[^\w.\- ]', '', str(nom))[:63].strip(' .-')


def lire_config(texte):
    """-> reservations, plages dynamiques, et DNS annonces par sous-reseau."""
    r = {'reservations': [], 'plages': [], 'dns': []}

    def option(contenu, nom):
        for mots, _ in contenu or []:
            if mots[:2] == ['option', nom]:
                return mots[2:]
        return None

    def parcourir(contenu, dns, reseau):
        d = option(contenu, 'domain-name-servers')
        dns = dns if d is None else d
        for mots, c in contenu:
            if mots[0] == 'range':
                bornes = [x for x in map(ip, mots[1:]) if x]
                if bornes:
                    r['plages'].append([bornes[0], bornes[-1]])
            elif mots[0] == 'host' and c is not None and len(mots) > 1:
                mac = next((m[2].lower() for m, _ in c if m[0] == 'hardware' and len(m) > 2), '')
                nom = propre((option(c, 'host-name') or [mots[1]])[0])
                for m, _ in c:
                    if m[0] == 'fixed-address':
                        r['reservations'] += [{'ip': a, 'mac': mac, 'nom': nom} for a in map(ip, m[1:]) if a]
            elif mots[0] == 'subnet' and c is not None and len(mots) >= 4:
                try:
                    n = str(ipaddress.IPv4Network(f'{mots[1]}/{mots[3]}'))
                except ValueError:
                    continue
                avant = len(r['plages'])
                parcourir(c, dns, n)
                d = option(c, 'domain-name-servers')
                if len(r['plages']) > avant or d is not None:      # sinon, reseau seulement declare
                    r['dns'].append({'reseau': n, 'serveurs': dns if d is None else d})
            elif c is not None:
                parcourir(c, dns, reseau)
    parcourir(blocs(texte), [], '')
    return r


def instant(mots):
    """starts 2 2026/12/22 10:00:00 (UTC) | epoch 1700000000 | never"""
    try:
        if mots[0] == 'never':
            return None
        if mots[0] == 'epoch':
            return int(mots[1])
        return calendar.timegm(time.strptime(f'{mots[1]} {mots[2]}', '%Y/%m/%d %H:%M:%S'))
    except (IndexError, ValueError):
        return 0


def lire_baux(texte, maintenant=None):
    """Baux en cours. Le fichier est un journal : la derniere entree d'une adresse compte."""
    maintenant, baux = maintenant or time.time(), {}
    for mots, c in blocs(texte):
        if mots[0] != 'lease' or c is None or len(mots) < 2 or not ip(mots[1]):
            continue
        b = {'ip': ip(mots[1]), 'mac': '', 'nom': '', 'fin': 0, 'actif': False}
        for m, _ in c:
            if m[0] == 'ends':
                b['fin'] = instant(m[1:])
            elif m[:2] == ['binding', 'state']:
                b['actif'] = m[2:3] == ['active']
            elif m[0] == 'hardware' and len(m) > 2:
                b['mac'] = m[2].lower()
            elif m[0] == 'client-hostname' and len(m) > 1:
                b['nom'] = propre(m[1])
        baux[b['ip']] = b
    return [b for b in baux.values() if b['actif'] and (b['fin'] is None or b['fin'] > maintenant)]


def appareils(config, baux):
    """Reservations et baux reunis. Si une adresse reservee est prise par un autre, les deux
    figurent : d'abord celui qui l'utilise vraiment."""
    r = [{**x, 'reserve': True, 'fin': None} for x in config['reservations']]
    macs = {(x['ip'], x['mac']) for x in r}
    r += [{'ip': b['ip'], 'mac': b['mac'], 'nom': b['nom'], 'reserve': False, 'fin': b['fin']} for b in baux if (b['ip'], b['mac']) not in macs]
    return sorted(r, key=lambda x: (ipaddress.IPv4Address(x['ip']), x['reserve']))


def alertes(config, noms, serveurs, baux=()):
    """noms : {nom local: [adresses IPv4]} ; serveurs : {nom: adresse} des serveurs Unbound geres."""
    r = []
    reserves = {x['ip'] for x in config['reservations']}
    plages = [(int(ipaddress.IPv4Address(a)), int(ipaddress.IPv4Address(b)), a, b) for a, b in config['plages']]
    for nom, ips in noms.items():
        for i in ips:
            p = next((p for p in plages if ip(i) and p[0] <= int(ipaddress.IPv4Address(i)) <= p[1]), None)
            if p and i not in reserves:
                r.append(f'{nom} pointe vers {i}, que le DHCP peut donner à un autre appareil (plage {p[2]} à {p[3]}). Réservez une adresse hors de cette plage.')
    # ISC dhcpd peut donner une adresse reservee si elle est aussi dans une plage
    en_cours = {b['ip']: b for b in baux}
    for x in config['reservations']:
        p = next((p for p in plages if p[0] <= int(ipaddress.IPv4Address(x['ip'])) <= p[1]), None)
        b = en_cours.get(x['ip'])
        if b and b['mac'] != x['mac']:
            r.append(f"{x['ip']} est réservée à {x['nom']}, mais utilisée par {b['nom'] or b['mac']} : conflit d'adresse possible. Choisissez une adresse hors des plages dynamiques.")
        elif p:
            r.append(f"{x['ip']}, réservée à {x['nom']}, est dans une plage dynamique ({p[2]} à {p[3]}) : dhcpd peut la donner à un autre appareil.")
    connus = {a: n for n, a in serveurs.items() if ip(a)}
    for d in config['dns']:
        donnes = [ip(x) or x for x in d['serveurs']]
        if not donnes:
            r.append(f"{d['reseau']} : le DHCP n'annonce aucun serveur DNS.")
            continue
        autres = [x for x in donnes if ip(x) and x not in connus]
        if autres:
            r.append(f"{d['reseau']} : le DHCP annonce aussi {', '.join(autres)}, qui n'est pas géré ici. Les appareils peuvent y contourner la blacklist et les noms locaux.")
        absents = [n for a, n in connus.items() if a not in donnes]
        if absents and len(autres) < len(donnes):
            r.append(f"{d['reseau']} : le DHCP n'annonce pas {', '.join(absents)}.")
    return r
