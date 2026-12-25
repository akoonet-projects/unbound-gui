"""Configuration et baux d'ISC dhcpd ou de Kea, IPv4 et IPv6."""
import calendar
import csv
import ipaddress
import re
import time

JETON = re.compile(r'"((?:\\.|[^"\\])*)(?:"|\\?\Z)|([{};])|#[^\n]*|([^\s{};"#]+)', re.S)


def blocs(texte):
    """-> liste d'instructions (mots, contenu) ; contenu vaut None sans accolades."""
    pile, mots = [[]], []
    for m in JETON.finditer(texte):
        if m[1] is not None:
            mots.append(re.sub(r'\\([0-7]{3}|.)', lambda x: chr(int(x[1], 8) % 256) if len(x[1]) == 3 else x[1], m[1], flags=re.S))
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
        return str(ipaddress.ip_address(x))
    except ValueError:
        return ''


def propre(nom):
    """Nom d'appareil, choisi par l'appareil lui-meme : on n'en garde que des caracteres sans danger."""
    return re.sub(r'[^\w.\- ]', '', str(nom))[:63].strip(' .-')


def cle_tri(x):
    a = ipaddress.ip_address(x)
    return a.version, int(a)


def mac_du_duid(octets):
    """Adresse MAC contenue dans un identifiant DHCPv6 (DUID-LLT ou DUID-LL sur Ethernet)."""
    if octets[:4] == b'\0\1\0\1' and len(octets) == 14:
        return octets[8:].hex(':')
    if octets[:4] == b'\0\3\0\1' and len(octets) == 10:
        return octets[4:].hex(':')
    return ''


def bornes6(mots):
    """range6 debut fin | range6 reseau/112 [temporary]"""
    if mots and '/' in mots[0]:
        try:
            n = ipaddress.IPv6Network(mots[0], strict=False)
            return [str(n[0]), str(n[-1])]
        except ValueError:
            return []
    return [x for x in map(ip, mots) if x][:2]


def lire_config(texte):
    """-> reservations, plages dynamiques, et DNS annonces par sous-reseau. IPv4 ou IPv6."""
    r = {'reservations': [], 'plages': [], 'dns': []}

    def option(contenu, nom):
        for mots, _ in contenu or []:
            if mots[:2] == ['option', nom]:
                return mots[2:]
        return None

    def serveurs_dns(c):
        d = option(c, 'domain-name-servers')
        return option(c, 'dhcp6.name-servers') if d is None else d

    def parcourir(contenu, dns):
        d = serveurs_dns(contenu)
        dns = dns if d is None else d
        for mots, c in contenu:
            if mots[0] == 'range':
                bornes = [x for x in map(ip, mots[1:]) if x]
                if bornes:
                    r['plages'].append([bornes[0], bornes[-1]])
            elif mots[0] == 'range6':
                bornes = bornes6(mots[1:])
                if bornes:
                    r['plages'].append([bornes[0], bornes[-1]])
            elif mots[0] == 'host' and c is not None and len(mots) > 1:
                mac = next((m[2].lower() for m, _ in c if m[0] == 'hardware' and len(m) > 2), '')
                if not mac:
                    duid = next((m[-1] for m, _ in c if m[0] == 'host-identifier'), '')
                    try:
                        mac = mac_du_duid(bytes(int(o, 16) for o in duid.split(':')))
                    except ValueError:
                        mac = ''
                nom = propre((option(c, 'host-name') or [mots[1]])[0])
                for m, _ in c:
                    if m[0] in ('fixed-address', 'fixed-address6'):
                        r['reservations'] += [{'ip': a, 'mac': mac, 'nom': nom} for a in map(ip, m[1:]) if a]
            elif mots[0] in ('subnet', 'subnet6') and c is not None and len(mots) >= 2:
                try:
                    n = str(ipaddress.ip_network(mots[1] if mots[0] == 'subnet6' else f'{mots[1]}/{mots[3]}'))
                except (ValueError, IndexError):
                    continue
                avant = len(r['plages'])
                parcourir(c, dns)
                d = serveurs_dns(c)
                if len(r['plages']) > avant or d is not None:      # sinon, reseau seulement declare
                    r['dns'].append({'reseau': n, 'serveurs': dns if d is None else d})
            elif c is not None:
                parcourir(c, dns)
    parcourir(blocs(texte), [])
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


def lire_baux6(texte, maintenant=None):
    """Baux IPv6 : un bloc ia-na (ou ia-ta) par appareil, avec ses adresses."""
    maintenant, baux = maintenant or time.time(), {}
    for mots, c in blocs(texte):
        if mots[0] not in ('ia-na', 'ia-ta') or c is None or len(mots) < 2:
            continue
        mac = mac_du_duid(mots[1].encode('latin-1', 'replace')[4:])       # 4 octets d'IAID, puis le DUID
        for m, a in c:
            if m[0] != 'iaaddr' or a is None or len(m) < 2 or not ip(m[1]):
                continue
            b = {'ip': ip(m[1]), 'mac': mac, 'nom': '', 'fin': 0, 'actif': False}
            for x, _ in a:
                if x[0] == 'ends':
                    b['fin'] = instant(x[1:])
                elif x[:2] == ['binding', 'state']:
                    b['actif'] = x[2:3] == ['active']
            baux[b['ip']] = b
    return [b for b in baux.values() if b['actif'] and (b['fin'] is None or b['fin'] > maintenant)]


def lire_baux_kea(fichiers, v, maintenant=None):
    """Fichiers CSV de Kea, du plus ancien au plus recent : la derniere ligne d'une adresse compte."""
    maintenant, baux = maintenant or time.time(), {}
    for texte in fichiers:
        for l in csv.DictReader(texte.splitlines()):
            a = ip(l.get('address') or '')
            if not a or (l.get('lease_type') or '0') != '0':      # prefixes delegues : pas des appareils
                continue
            try:
                duree, fin, etat = int(l['valid_lifetime']), int(l['expire']), int(l.get('state') or 0)
            except (KeyError, TypeError, ValueError):
                continue
            duid = (l.get('duid') or '').lower() if v == '6' else ''
            mac = (l.get('hwaddr') or '').lower()
            if not mac and duid:
                try:
                    mac = mac_du_duid(bytes.fromhex(duid.replace(':', '')))
                except ValueError:
                    duid = ''
            nom = re.sub(r'&#x([0-9a-fA-F]{2})', lambda m: chr(int(m[1], 16)), l.get('hostname') or '')
            baux[a] = {'ip': a, 'mac': mac, 'nom': propre(nom), 'fin': None if duree == 0xffffffff else fin, 'duid': duid, 'actif': etat == 0 and duree > 0}
    return [b for b in baux.values() if b.pop('actif') and (b['fin'] is None or b['fin'] > maintenant)]


def reseaux(c):
    """Les reseaux servis, avec leurs plages, pour les presenter."""
    r = []
    for d in c['dns']:
        n = ipaddress.ip_network(d['reseau'], False)
        dedans = [p for p in c['plages'] if ipaddress.ip_address(p[0]).version == n.version and ipaddress.ip_address(p[0]) in n]
        r.append({'v': str(n.version), 'reseau': d['reseau'], 'plages': dedans, 'dns': d['serveurs']})
    return r


def adresses_relais(x):
    """Adresses de ce serveur a indiquer dans un relais DHCP."""
    ecoute = {v: d.get('ecoute', []) for v, d in x['versions'].items()}
    r = [i.split('/')[1] for i in ecoute.get('4', []) if '/' in i]
    for c in x.get('interfaces', []):
        if not r and not c['vlan'] and ({'*', c['nom']} & set(ecoute.get('4', []))):
            r = [a.split('/')[0] for a in c['adresses'] if ':' not in a][:1]
    return r + [i.split('/')[1] for i in ecoute.get('6', []) if '/' in i]


def reseaux_kea(x):
    """Les reseaux de Kea, avec tout ce que l'interface sait y regler."""
    return [{'v': v, **s, 'reseau': str(ipaddress.ip_network(s['reseau'])), 'nom': propre(s.get('nom') or '')} for v, d in sorted(x['versions'].items()) if v in ('4', '6') for s in d['reseaux']]


def liaison(p, s):
    """Etat de la liaison entre le principal et le secours, vu des deux cotes. p et s : reponses des agents,
    ou None si le serveur ne repond pas. -> {'niveau': 'ok', 'attente', 'alerte' ou 'erreur', 'texte', 'a_jour'}"""
    if not p and not s:
        return {'niveau': 'erreur', 'texte': 'Ni le serveur principal ni le secours ne répondent à l\'interface.', 'a_jour': None}
    vp, vs = (p or {}).get('versions', {}), (s or {}).get('versions', {})
    res = []
    for v in sorted({v for x in (vp, vs) for v, d in x.items() if v in ('4', '6') and d.get('ha')}):
        a, b = ((x.get(v) or {}).get('ha') for x in (vp, vs))
        ea, eb = ((x or {}).get('etat', 'absent') for x in (a, b))
        mort_a, mort_b = ea in ('absent', 'muet'), eb in ('absent', 'muet')
        if p and s and ((v in vp and not a) or (v in vs and not b)):
            r = ('erreur', 'La liaison n\'est plus dans la configuration de Kea sur ' + ('le principal' if not a else 'le secours') + ' : retirez le secours, puis ajoutez-le à nouveau.')
        elif 'terminated' in (ea, eb):
            r = ('erreur', 'Kea a coupé la liaison : les horloges des deux serveurs diffèrent trop. Réglez l\'heure, puis redémarrez Kea sur les deux.')
        elif mort_a and mort_b:
            r = ('erreur', 'Kea ne répond sur aucun des deux serveurs.')
        elif mort_a and eb == 'partner-down':
            r = ('alerte', 'Le serveur principal ne répond plus : le secours a pris le relais.')
        elif mort_a and p:
            r = ('alerte', 'Kea est arrêté sur le serveur principal. Le secours prend le relais au bout de 30 secondes.')
        elif mort_a:
            r = ('alerte', 'L\'interface ne joint pas le serveur principal. S\'il est vraiment arrêté, le secours prend le relais au bout de 30 secondes.')
        elif mort_b:
            r = ('alerte', 'Le secours ne répond pas : le serveur principal est seul.')
        elif ea == eb == 'hot-standby':
            r = ('ok', 'Le serveur principal répond aux appareils, le secours est prêt.')
        elif ea == eb == 'partner-down':
            r = ('erreur', f"Les deux serveurs ne se voient plus et répondent chacun de leur côté. Vérifiez le réseau et le port TCP {'8067' if v == '4' else '8068'} entre eux.")
        elif eb == 'partner-down':
            r = ('alerte', 'Le secours répond aux appareils. Le serveur principal revient et reprend ses baux.')
        elif ea == 'partner-down':
            r = ('attente', 'Le serveur principal répond aux appareils. Le secours revient et reprend les baux.')
        else:
            r = ('attente', 'Les deux serveurs se synchronisent.')
        res.append((v, *r))
    if not res:
        return {'niveau': 'erreur', 'texte': 'La liaison n\'est plus dans la configuration de Kea : retirez le secours, puis ajoutez-le à nouveau.', 'a_jour': None}
    ordre = ('ok', 'attente', 'alerte', 'erreur')
    pire = max(res, key=lambda r: ordre.index(r[1]))
    texte = pire[2] if len({r[2] for r in res}) == 1 else ' '.join(f'IPv{v} : {x[0].lower() + x[1:]}' if not x.startswith(('IPv', 'Kea')) else f'IPv{v} : {x}' for v, _, x in res)
    communes = [v for v, _, _ in res if v in vp and v in vs]
    return {'niveau': pire[1], 'texte': texte, 'a_jour': all(vp[v].get('partage') == vs[v].get('partage') for v in communes) if communes else None}


def lire_kea(x, maintenant=None):
    """Reponse de l'agent pour Kea. -> config (comme lire_config), baux, remarques, droits d'ecriture"""
    c, baux, notes, droits = {'reservations': [], 'plages': [], 'dns': []}, [], [], {}
    for v, d in x['versions'].items():
        if v not in ('4', '6'):
            continue
        baux += lire_baux_kea(d['baux'], v, maintenant)
        notes += [t for t in (d['note'], d['raison']) if t]
        droits[v] = '' if d['raison'] else d['sha']
        for s in d['reseaux']:
            c['plages'] += s['plages']
            if s['plages'] or s['dns_propre']:
                c['dns'].append({'reseau': str(ipaddress.ip_network(s['reseau'])), 'serveurs': s['dns']})
        for r in d['reservations']:
            c['reservations'] += [{'ip': ip(a), 'mac': r['mac'], 'duid': r['duid'], 'nom': propre(r['nom'])} for a in r['ips'] if ip(a)]
    par_duid = {b['duid']: b['mac'] for b in baux if b['duid'] and b['mac']}
    for r in c['reservations']:
        if not r['mac'] and r['duid']:
            r['mac'] = par_duid.get(r['duid']) or mac_du_duid(bytes.fromhex(r['duid'].replace(':', '')))
    return c, baux, notes, droits


def appareils(config, baux):
    """Une ligne par adresse IPv4, avec les adresses IPv6 du meme appareil. Si une adresse reservee
    est prise par un autre, les deux figurent : d'abord celui qui l'utilise vraiment."""
    r = [{**x, 'reserve': True, 'fin': None} for x in config['reservations']]
    connus = {(x['ip'], x['mac']) for x in r}
    r += [{'ip': b['ip'], 'mac': b['mac'], 'nom': b['nom'], 'duid': b.get('duid', ''), 'reserve': False, 'fin': b['fin']} for b in baux if (b['ip'], b['mac']) not in connus]
    r.sort(key=lambda x: (*cle_tri(x['ip']), x['reserve']))
    lignes = [{**x, 'ip6': []} for x in r if ':' not in x['ip']]
    for x in r:
        if ':' not in x['ip']:
            continue
        a = {'ip': x['ip'], 'reserve': x['reserve'], 'fin': x['fin'], 'duid': x.get('duid', '')}
        meme = next((l for l in lignes if (x['mac'] and l['mac'] == x['mac']) or (x['reserve'] and l['reserve'] and x['nom'] and l['nom'] == x['nom'])), None)
        if meme:
            meme['ip6'].append(a)
            meme['nom'] = meme['nom'] or x['nom']
        else:
            lignes.append({'ip': '', 'mac': x['mac'], 'nom': x['nom'], 'reserve': x['reserve'], 'fin': x['fin'], 'ip6': [a]})
    return lignes


PLEINE = 0.85                             # au-dela, on previent


def occupation(config, baux, ignorees=()):
    """Pour chaque plage : adresses prises (baux en cours, et reservations qui s'y trouvent) sur le total.
    total est None pour une plage IPv6 immense, qui ne peut pas se remplir. ignorees : versions dont on ne connait pas les baux."""
    pris = {x['ip'] for x in [*baux, *config['reservations']]}
    r = []
    for a, b in config['plages']:
        x, y = ipaddress.ip_address(a), ipaddress.ip_address(b)
        if str(x.version) in ignorees or y < x:
            continue
        total, n = int(y) - int(x) + 1, sum(1 for i in pris if (z := ipaddress.ip_address(i)).version == x.version and x <= z <= y)
        total, texte = total if total <= 1_000_000 else None, ''
        if total and n >= total:
            texte = f"La plage {a} à {b} est pleine : les nouveaux appareils n'auront pas d'adresse. Agrandissez-la, ou raccourcissez la durée des baux."
        elif total and n / total >= PLEINE:
            texte = f"La plage {a} à {b} est presque pleine : {n} adresses prises sur {total}. Agrandissez-la, ou raccourcissez la durée des baux."
        r.append({'debut': a, 'fin': b, 'pris': n, 'total': total, 'texte': texte})
    return r


def sans_reservations(debut, fin, reservees):
    """Lignes range equivalentes, sans les adresses reservees."""
    d, f = int(ipaddress.IPv4Address(debut)), int(ipaddress.IPv4Address(fin))
    lignes = []
    for x in [*sorted({int(ipaddress.IPv4Address(i)) for i in reservees}), f + 1]:
        if x > d:
            a, b = ipaddress.IPv4Address(d), ipaddress.IPv4Address(x - 1)
            lignes.append(f'range {a};' if a == b else f'range {a} {b};')
        d = x + 1
    return lignes


def alertes(config, noms, serveurs, baux=(), kea=False):
    """noms : {nom local: [adresses]} ; serveurs : {adresse: nom} des serveurs Unbound geres."""
    r = []
    reserves = {x['ip'] for x in config['reservations']}
    # Une plage IPv6 immense (tout un /64, par exemple) n'est pas un risque : dhcpd y choisit
    # au hasard, et n'a pratiquement aucune chance de tomber sur une adresse deja utilisee.
    plages = [(cle_tri(a), cle_tri(b), a, b) for a, b in config['plages'] if cle_tri(b)[1] - cle_tri(a)[1] < 2 ** 32]

    def plage(i):
        return next((p for p in plages if ip(i) and p[0] <= cle_tri(i) <= p[1]), None)
    conseil = 'Réservez-la ci-dessous' if kea else 'Choisissez une adresse hors de cette plage'
    exposes = {}                          # une seule alerte par plage, meme pour beaucoup de noms
    for nom, ips in noms.items():
        for i in ips:
            p = plage(i)
            if p and ip(i) not in reserves:
                exposes.setdefault((p[2], p[3]), []).append(f'{nom} ({i})')
    for (a, b), l in exposes.items():
        suite = f' et {len(l) - 5} autres' if len(l) > 5 else ''
        if len(l) == 1:
            r.append(f'{l[0]} est dans une plage dynamique ({a} à {b}) : le DHCP peut donner cette adresse à un autre appareil. {conseil}.')
        else:
            r.append(f"{len(l)} noms locaux pointent vers une plage dynamique ({a} à {b}) : le DHCP peut donner leur adresse à d'autres appareils. {conseil.replace('-la', '-les').replace('une adresse', 'des adresses')}. Noms concernés : {', '.join(l[:5])}{suite}.")
    # Kea ne donne jamais a un autre une adresse reservee, meme dans une plage.
    # En IPv4, ISC dhcpd peut donner une adresse reservee si elle est aussi dans une plage.
    # En IPv6, il exclut lui-meme les fixed-address6 (dhcpd.conf(5), range6).
    dedans, en_cours = {}, {b['ip']: b for b in baux}
    for x in config['reservations']:
        p, b = plage(x['ip']), en_cours.get(x['ip'])
        if b and b['mac'] and x['mac'] and b['mac'] != x['mac']:
            r.append(f"{x['ip']} est réservée à {x['nom']}, mais utilisée par {b['nom'] or b['mac']} : conflit d'adresse possible. {'Reconnectez cet appareil au réseau : Kea lui donnera une autre adresse.' if kea else 'Choisissez une adresse hors des plages dynamiques.'}")
        if p and not kea and ':' not in x['ip']:
            dedans.setdefault((p[2], p[3]), []).append(x)
    for (a, b), l in dedans.items():
        noms_l = ', '.join(f"{x['nom']} ({x['ip']})" for x in l[:8]) + (f' et {len(l) - 8} autres' if len(l) > 8 else '')
        r.append({'texte': f'{len(l)} adresses réservées sont dans la plage dynamique {a} à {b} : {noms_l}. En IPv4, dhcpd peut les donner à un autre appareil. Dans dhcpd.conf, remplacez la ligne range de cette plage par :' if len(l) > 1 else
                  f'Une adresse réservée est dans la plage dynamique {a} à {b} : {noms_l}. En IPv4, dhcpd peut la donner à un autre appareil. Dans dhcpd.conf, remplacez la ligne range de cette plage par :',
                  'code': '\n'.join(sans_reservations(a, b, [x['ip'] for x in l]))})
    connus = {ip(a): n for a, n in serveurs.items() if ip(a)}
    for d in config['dns']:
        v = ipaddress.ip_network(d['reseau']).version
        ici = {a: n for a, n in connus.items() if ipaddress.ip_address(a).version == v}
        if not ici:                       # adresses de vos serveurs inconnues dans cette version : rien a comparer
            continue
        donnes = [ip(x) or x for x in d['serveurs']]
        if not donnes:
            if v == 4:                    # en IPv6, le routeur peut s'en charger
                r.append(f"{d['reseau']} : le DHCP n'annonce aucun serveur DNS.")
            continue
        autres = [x for x in donnes if ip(x) and x not in ici]
        if autres:
            r.append(f"{d['reseau']} : le DHCP annonce aussi {', '.join(autres)}, qui n'est pas géré ici. Les appareils peuvent y contourner la blacklist et les noms locaux.")
        absents = sorted(set(ici.values()) - {ici[a] for a in donnes if a in ici})
        if absents and len(autres) < len(donnes):
            r.append(f"{d['reseau']} : le DHCP n'annonce pas {', '.join(absents)}.")
    return r
