"""Plan d'adressage, fiches des appareils et noms automatiques. Rien ici ne parle aux serveurs."""
import functools
import gzip
import ipaddress
import re
import unicodedata
from pathlib import Path

import regles as R
from regles import Refus

OUBLI = 180 * 86400                       # un appareil jamais annote, et plus vu depuis, est oublie
FICHES_MAX = 20_000
VIDE = {'reseaux': {}, 'fiches': {}, 'domaines': {}, 'depart': 0}


# ---------- adresses MAC ----------

@functools.cache
def fabricants():
    """Prefixe -> fabricant, d'apres le registre public de l'IEEE."""
    r = {}
    for l in gzip.decompress((Path(__file__).parent / 'donnees/fabricants.txt.gz').read_bytes()).decode().splitlines():
        nom, p = l.split('\t')
        r.update((p[i:i + 6], nom) for i in range(0, len(p), 6))
    return r


def mac_valide(x):
    m = re.sub(r'[-:. ]', '', str(x or '').lower())
    if not re.fullmatch(r'[0-9a-f]{12}', m):
        raise Refus('Adresse MAC invalide. Exemple : 00:11:22:33:44:55')
    return ':'.join(re.findall('..', m))


def aleatoire(mac):
    """Adresse inventee par l'appareil (telephones recents, machines virtuelles) : elle ne dit rien du fabricant."""
    return bool(mac) and int(mac[:2], 16) & 2 == 2


def fabricant(mac):
    return '' if not mac or aleatoire(mac) else fabricants().get(mac.replace(':', '')[:6], '')


# ---------- noms automatiques : un bloc a part, a la fin de a-records.conf ----------

DEBUT = '# --- Noms automatiques (reservations DHCP) : geres par unbound-gui, ne pas modifier ici ---'
FIN = '# --- Fin des noms automatiques ---'


def separer(texte):
    """-> (texte sans le bloc, {nom: [adresses]})"""
    dehors, noms, dedans = [], {}, False
    for l in texte.splitlines():
        if l.strip() == DEBUT:
            dedans = True
        elif l.strip() == FIN:
            dedans = False
        elif not dedans:
            dehors.append(l)
        elif (x := R.ligne(l)) and x[0] == 'donnee' and x[2] in ('A', 'AAAA'):
            noms.setdefault(R.cle(x[1]), []).append(x[3])
    return R._finir(dehors), noms


def assembler(texte, noms):
    """Ajoute le bloc. Un nom ou une resolution inverse ecrits a la main l'emportent."""
    if not noms:
        return texte
    a = R.analyser(texte)
    pris, inverses = {R.cle(n['nom']) for n in a['noms']}, {R.adresse(p['ip']) for p in a['ptr'] if R.est_ip(p['ip'])}
    l = []
    for nom, ips in sorted(noms.items()):
        if nom in pris:
            continue
        l.append(f'   local-zone: "{nom}" transparent')
        l += [f'   local-data: "{nom} {"AAAA" if ":" in i else "A"} {i}"' for i in ips]
        l += [f'   local-data-ptr: "{i} {nom}"' for i in ips if R.adresse(i) not in inverses]
    return texte + '\n'.join(['', DEBUT, *l, FIN]) + '\n' if l else texte


def sur_manuel(texte, f):
    """Applique f au texte ecrit a la main, sans toucher au bloc automatique."""
    manuel, noms = separer(texte)
    return assembler(f(manuel), noms)


def etiquette(nom):
    """« iPhone de Lea » -> iphone-de-lea. Meme regle que etiquette() dans app.js."""
    x = unicodedata.normalize('NFD', nom.split('.')[0])
    x = ''.join(c for c in x if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', '-', x).strip('-')[:63].strip('-')


def dans(ip, reseau):
    x, n = R.adresse(ip), ipaddress.ip_network(reseau)
    return x.version == n.version and x in n


def noms_voulus(reservations, domaines, bloques=()):
    """-> ({nom: [adresses]}, [{ip, nom, raison}] pour les reservations laissees de cote).
    L'adresse IPv6 d'un appareil suit le domaine de son adresse IPv4, si son propre reseau n'en a pas."""
    def domaine(ip):
        return next((d for r, d in domaines.items() if d and dans(ip, r)), '')
    par_mac = {x['mac']: domaine(x['ip']) for x in reservations if ':' not in x['ip'] and x['mac']}
    voulus, proprietaire, laisses = {}, {}, []
    for x in sorted(reservations, key=lambda x: (':' in x['ip'], R.adresse(x['ip']))):
        d = domaine(x['ip']) or (':' in x['ip'] and par_mac.get(x['mac'])) or ''
        if not d:
            continue
        court = etiquette(x['nom'] or '')
        nom = f'{court}.{d}'
        qui = x['mac'] or x['nom']
        raison = ('La réservation n\'a pas de nom' if not court else
                  'Ce nom est déjà pris par une autre réservation' if proprietaire.get(nom, qui) != qui else
                  'Ce domaine est bloqué' if any(p in bloques for p in R.parents(nom)) else '')
        if raison:
            laisses.append({'ip': x['ip'], 'nom': nom if court else '', 'raison': raison})
            continue
        proprietaire[nom] = qui
        voulus.setdefault(nom, []).append(x['ip'])
    return voulus, laisses


# ---------- fiches des appareils ----------

def observer(inv, reservations, baux, maintenant):
    """Note les appareils vus par le DHCP. -> vrai si quelque chose a change. La premiere fois, tous sont deja connus."""
    fiches, heure, change = inv['fiches'], int(maintenant) // 3600 * 3600, not inv['depart']
    premier, inv['depart'] = change, inv['depart'] or int(maintenant)
    reserves = {x['mac'] for x in reservations if x['mac']}
    for x in baux:
        m = x['mac']
        if not m or m not in fiches and len(fiches) >= FICHES_MAX:
            continue
        f = fiches.get(m)
        if not f:
            f = fiches[m] = {'mac': m, 'debut': int(maintenant), 'connu': premier or m in reserves}
            change = True
        vu = {'fin': heure, 'vu': x['ip'] if ':' not in x['ip'] or not f.get('vu') else f['vu'], 'nom_vu': x['nom'] or f.get('nom_vu', '')}
        vu['fin'] = max(vu['fin'], f.get('fin', 0))
        if any(f.get(k) != v for k, v in vu.items()):
            f.update(vu)
            change = True
    for m in [m for m, f in fiches.items() if f.get('fin', maintenant) < maintenant - OUBLI and not any(f.get(k) for k in ('nom', 'lieu', 'notes', 'ip', 'ip6')) and m not in reserves]:
        del fiches[m]
        change = True
    return change


def ranger(inv):
    """Avant la 2026.12.20, une fiche n'avait qu'une adresse, IPv4 ou IPv6."""
    for f in inv['fiches'].values():
        if ':' in f.get('ip', ''):
            f.update(ip='', ip6=f.get('ip6') or f['ip'])
    return inv


def texte_court(x, n, titre):
    x = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', str(x or '')).strip()
    if len(x) > n:
        raise Refus(f'{titre} : {n} caractères au plus')
    return x


def definir_fiche(inv, ident, c, neuf):
    """ident : fiche a changer, ou vide. Une fiche avec une adresse MAC porte cette adresse comme identifiant."""
    fiches, mac = inv['fiches'], mac_valide(c['mac']) if str(c.get('mac') or '').strip() else ''
    ip, ip6 = (R.ip_valide(c[k], v) if str(c.get(k) or '').strip() else '' for k, v in (('ip', 4), ('ip6', 6)))
    if not mac and not ip and not ip6:
        raise Refus('Indiquez une adresse MAC ou une adresse IP')
    f = dict(fiches.get(ident) or {})
    if ident and not f:
        raise Refus('Cette fiche n\'existe plus')
    pris = next(((k, i) for k, x in fiches.items() if k not in (ident, mac) for i in (ip, ip6) if i and any(x.get(c) and R.meme_ip(x[c], i) for c in ('ip', 'ip6'))), None)
    if pris:
        autre, i = pris
        raise Refus(f"{i} est déjà sur la fiche de {fiches[autre].get('nom') or autre}")
    cible = mac or (ident if ident and ':' not in ident else neuf)
    if cible != ident and cible in fiches:      # adresse MAC deja vue par le DHCP : les deux fiches n'en font qu'une
        f = {**fiches[cible], **{k: v for k, v in f.items() if k in ('nom', 'lieu', 'notes', 'ip', 'ip6')}}
    if cible not in fiches and len(fiches) >= FICHES_MAX:
        raise Refus('Trop de fiches : supprimez-en')
    f.update(mac=mac, ip=ip, ip6=ip6, nom=texte_court(c.get('nom'), 80, 'Nom'), lieu=texte_court(c.get('lieu'), 80, 'Emplacement'), notes=texte_court(c.get('notes'), 1000, 'Notes'), connu=True)
    if ident and ident != cible:
        del fiches[ident]
    fiches[cible] = f
    return cible


def passerelle_valide(x, reseau):
    """En IPv6, un routeur s'annonce le plus souvent par son adresse locale (fe80::...), hors du reseau."""
    if not (x := str(x or '').strip()):
        return ''
    n = ipaddress.ip_network(reseau)
    x = R.ip_valide(x, n.version)
    if not dans(x, reseau) and not (n.version == 6 and R.adresse(x).is_link_local):
        raise Refus(f'La passerelle {x} n\'est pas une adresse de {reseau}')
    return x


def definir_reseau(inv, ancien, c, du_dhcp):
    """Complete un reseau du DHCP, ou en ajoute un que le DHCP ne connait pas."""
    try:
        n = ipaddress.ip_network(str(c.get('reseau') or '').strip())
    except ValueError:
        raise Refus(f"Réseau invalide : « {str(c.get('reseau'))[:60]} ». Exemple : 192.168.1.0/24") from None
    if n.version == 4 and n.prefixlen < 16:
        raise Refus('Réseau trop grand : /16 au plus. Découpez-le en plusieurs réseaux')
    reseau, l = str(n), inv['reseaux']
    if ancien != reseau and (reseau in l or reseau in du_dhcp):
        raise Refus(f'{reseau} est déjà dans la liste : modifiez-le plutôt')
    if ancien and ancien in du_dhcp and ancien != reseau:
        raise Refus('Ce réseau vient du DHCP : son adresse se change dans « Réseaux et plages »')
    recouvre = next((x for x in {*l, *du_dhcp} - {ancien} if ipaddress.ip_network(x).overlaps(n)), None)
    if recouvre and ancien != reseau:
        raise Refus(f'{reseau} recouvre le réseau {recouvre}, déjà dans la liste')
    vlan, passerelle = str(c.get('vlan') or '').strip(), passerelle_valide(c.get('passerelle'), reseau)
    if vlan and not (vlan.isdigit() and 1 <= int(vlan) <= 4094):
        raise Refus('Numéro de VLAN : indiquez un nombre de 1 à 4094')
    l.pop(ancien, None)
    l[reseau] = {'nom': texte_court(c.get('nom'), 40, 'Nom'), 'site': texte_court(c.get('site'), 40, 'Site'), 'vlan': int(vlan) if vlan else None,
                 'passerelle': passerelle, 'notes': texte_court(c.get('notes'), 1000, 'Notes')}


def definir_lieu(inv, c, du_dhcp):
    """Un lieu : un reseau IPv4, un reseau IPv6 ou les deux, sous le meme nom. Un reseau vide est retire du plan."""
    demandes = []
    for v, s in ((4, ''), (6, '6')):
        ancien, neuf = (str(c.get(k + s) or '').strip() for k in ('ancien', 'reseau'))
        if neuf and (':' in neuf) != (v == 6):
            raise Refus(f'« {neuf[:60]} » n\'est pas un réseau IPv{v}')
        demandes.append((ancien, neuf, {**c, 'reseau': neuf, 'passerelle': c.get('passerelle' + s)}))
    if not any(neuf for _, neuf, _ in demandes):
        raise Refus('Indiquez un réseau IPv4 ou IPv6')
    if all(neuf for _, neuf, _ in demandes) and not str(c.get('nom') or '').strip() and not str(c.get('vlan') or '').strip():
        raise Refus('Donnez un nom ou un numéro de VLAN : il réunit l\'IPv4 et l\'IPv6')
    for ancien, neuf, x in demandes:
        if neuf:
            definir_reseau(inv, ancien, x, du_dhcp)
        elif ancien:
            inv['reseaux'].pop(ancien, None)


def suivre_dhcp(inv, changements, routeur6):
    """Un reseau vient de changer dans Kea. routeur6 : passerelle IPv6, que DHCPv6 ne sait pas transmettre ; seul le plan la garde."""
    l = inv['reseaux']
    for c in changements:
        neuf = (c['neuf'] or {}).get('reseau')
        x = l.pop(c['ancien'], None) if c['ancien'] else None
        if c['version'] == '6' and neuf and (routeur6 or x):
            x = {**(x or {'nom': '', 'site': '', 'vlan': None, 'notes': ''}), 'passerelle': routeur6}
        if x and (neuf or any(x.get(k) for k in ('nom', 'site', 'notes'))):
            l[neuf or c['ancien']] = x


# ---------- le plan ----------

def libre(n, pris, plages):
    """Premiere adresse libre d'un reseau, de preference hors des plages du DHCP.
    En IPv6 on part de ::10 : les toutes premieres servent souvent au routeur, que rien ne nous signale."""
    debut, fin = int(n.network_address), int(n.broadcast_address)
    if n.version == 4 and n.prefixlen < 31:
        debut, fin = debut + 1, fin - 1
    elif n.version == 6 and n.prefixlen <= 120:
        debut += 16
    for l in ([(int(R.adresse(a)), int(R.adresse(b))) for a, b in plages], []):
        i = debut
        while i <= fin:
            saut = next((b for a, b in l if a <= i <= b), None)
            if saut is None and i not in pris:
                return str(ipaddress.ip_address(i) if n.version == 4 else ipaddress.IPv6Address(i))
            i = (i if saut is None else saut) + 1
    return ''


def jumeau(r, six, quatre, votes):
    """Reseau IPv6 du meme lieu : meme nom, meme VLAN, memes appareils, ou le seul de chaque sorte."""
    for k in ('nom', 'vlan'):
        if r.get(k) and (x := next((y for y in six if y.get(k) == r[k]), None)):
            return x['reseau']
    l = [y for y in six if not any(y.get(k) and any(z.get(k) == y[k] for z in quatre) for k in ('nom', 'vlan'))]
    vu = max(l, key=lambda y: votes.get((r['reseau'], y['reseau']), 0), default=None)
    if vu and (votes.get((r['reseau'], vu['reseau'])) or len(six) == len(quatre) == 1):
        return vu['reseau']
    return ''


def libres(reseaux):
    """Une ligne par lieu : ce que l'interface propose quand on ajoute un appareil ou une reservation."""
    par, pris = {r['reseau']: r for r in reseaux}, {r['jumeau'] for r in reseaux}
    return [{'nom': r['nom'], 'vlan': r['vlan'], 'dhcp': r['dhcp'], 'reseau': r['reseau'] if r['v'] == 4 else '', 'ip': r['libre'] if r['v'] == 4 else '',
             'reseau6': r['jumeau'] or (r['reseau'] if r['v'] == 6 else ''), 'ip6': par[r['jumeau']]['libre'] if r['jumeau'] else r['libre'] if r['v'] == 6 else ''} for r in reseaux if r['reseau'] not in pris]


def noter_ping(memoire, reseau, premier, dernier, vus, quand, gardes):
    """Remplace ce qui etait connu entre premier et dernier. gardes : reseaux qui existent encore."""
    avant = [i for i in (memoire.get(reseau) or {}).get('vus', []) if not premier <= R.adresse(i) <= dernier]
    return {**{k: x for k, x in memoire.items() if k in gardes}, reseau: {'date': int(quand), 'vus': sorted([*avant, *vus], key=R.adresse)}}


def etablir(inv, dhcp, noms, dns, ping=None):
    """Reunit tout ce que l'on sait de chaque adresse.
    dhcp : {'reseaux', 'reservations', 'baux'} ; noms : {nom: [adresses]} ; dns : {adresse: nom du serveur} ; ping : {reseau: {'date', 'vus'}}
    -> {'reseaux': [...], 'adresses': [...]}"""
    reseaux = {}
    for r in dhcp['reseaux']:
        p, h = r.get('propre') or {}, r.get('herite') or {}
        reseaux[str(ipaddress.ip_network(r['reseau']))] = {'nom': r.get('nom') or '', 'vlan': r.get('vlan'), 'passerelle': next(iter(p.get('passerelle') or h.get('passerelle') or []), ''), 'plages': r['plages'], 'dhcp': True}
    for n, x in inv['reseaux'].items():
        y = reseaux.setdefault(n, {'plages': [], 'dhcp': False})
        y.update({k: x.get(k) or y.get(k) or '' for k in ('nom', 'site', 'vlan', 'passerelle', 'notes')})
    adresses = {}

    def adr(ip):
        return adresses.setdefault(R.adresse(ip), {'ip': str(R.adresse(ip)), 'nom': '', 'mac': '', 'reserve': False, 'fin': 0, 'noms': [], 'fiche': '', 'conflit': '', 'role': '', 'ping': False})
    for x in dhcp['reservations']:
        adr(x['ip']).update(nom=x['nom'], mac=x['mac'], reserve=True)
    for b in dhcp['baux']:
        a = adr(b['ip'])
        if a['reserve'] and a['mac'] and b['mac'] and a['mac'] != b['mac']:
            a['conflit'] = f"Réservée à {a['nom'] or a['mac']}, mais utilisée par {b['nom'] or b['mac']}"
        a.update(fin=b['fin'] if b['fin'] is not None else -1, nom=a['nom'] or b['nom'], mac=a['mac'] or b['mac'])
    for k, f in inv['fiches'].items():
        for i in filter(None, (f.get('ip'), f.get('ip6'))):
            a = adr(i)
            if f['mac'] and a['mac'] and f['mac'] != a['mac'] and not a['conflit']:
                a['conflit'] = f"Notée pour {f.get('nom') or f['mac']}, mais utilisée par {a['nom'] or a['mac']}"
            a.update(fiche=k, nom=f.get('nom') or a['nom'], mac=a['mac'] or f['mac'])
    for a in adresses.values():
        if not a['fiche'] and a['mac'] in inv['fiches']:
            a['fiche'] = a['mac']
            a['nom'] = inv['fiches'][a['mac']].get('nom') or a['nom']
    for n, ips in noms.items():
        for i in ips:
            if R.est_ip(i):
                adr(i)['noms'].append(n)
    for r in reseaux.values():
        if r.get('passerelle'):
            adr(r['passerelle'])['role'] = 'passerelle'
    for i in dns:
        adr(i)['role'] = 'dns'
    ping = {n: x for n, x in (ping or {}).items() if n in reseaux}
    for x in ping.values():
        for i in x['vus']:
            adr(i)['ping'] = True
    listes = [(ipaddress.ip_network(n), {'reseau': n, 'v': ipaddress.ip_network(n).version, 'site': '', 'notes': '', 'vlan': None, **x, 'pris': 0, 'ping': (ping.get(n) or {}).get('date', 0), 'jumeau': ''}) for n, x in reseaux.items()]
    listes.sort(key=lambda x: (x[0].version, x[0].network_address))
    garde = []
    for i in sorted(adresses, key=lambda i: (i.version, i)):
        r = next((r for n, r in listes if n.version == i.version and i in n), None)
        if r:
            r['pris'] += 1
            adresses[i]['reseau'] = r['reseau']
            garde.append(adresses[i])
    par_mac, votes = {}, {}
    for a in garde:
        if a['mac']:
            par_mac.setdefault(a['mac'], [set(), set()])[':' in a['ip']].add(a['reseau'])
    for q, s in par_mac.values():
        for x in q:
            for y in s:
                votes[x, y] = votes.get((x, y), 0) + 1
    quatre, six = ([r for _, r in listes if r['v'] == v] for v in (4, 6))
    for n, r in listes:
        r['libre'] = libre(n, {int(i) for i in adresses if i.version == n.version}, [p for p in r['plages'] if (':' in p[0]) == (n.version == 6)])
        r['jumeau'] = jumeau(r, six, quatre, votes) if r['v'] == 4 else ''
    return {'reseaux': [r for _, r in listes], 'adresses': garde}


def presenter(ident, f):
    m = f.get('mac', '')
    return {'id': ident, 'mac': m, 'nom': f.get('nom', ''), 'nom_vu': f.get('nom_vu', ''), 'ip': f.get('ip', ''), 'ip6': f.get('ip6', ''), 'vu': f.get('vu', ''), 'lieu': f.get('lieu', ''), 'notes': f.get('notes', ''),
            'debut': f.get('debut', 0), 'fin': f.get('fin', 0), 'connu': f.get('connu', True), 'fabricant': fabricant(m), 'aleatoire': aleatoire(m)}
