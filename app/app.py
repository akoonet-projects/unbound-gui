"""Keabound-GUI : gestion de plusieurs serveurs Unbound depuis une seule page."""
import base64
import collections
import contextlib
import copy
import datetime
import difflib
import functools
import getpass
import hashlib
import hmac
import http.client
import io
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import dns.exception
import dns.message
import dns.query
import dns.rcode
import dns.reversename
import itsdangerous
from flask import Flask, Response, g, has_request_context, jsonify, redirect, request, send_from_directory, session
from flask.sessions import SecureCookieSessionInterface
from werkzeug.exceptions import HTTPException

import acces as W
import dhcp as H
import listes as L
import pays as P
import ping
import plan as N
import racine as Z
import regles as R
import sauvegarde as S
from regles import Refus

VERSION = '2026.12.23'
DATA = Path(os.environ.get('DATA', '/data'))
HEURE = os.environ.get('HEURE_LISTES') or '4'
HEURE = int(HEURE) if HEURE.isdigit() and int(HEURE) < 24 else 4
IP_DOCKER = os.environ.get('IP_DOCKER', '').strip()
PORT_WEB = os.environ.get('PORT_WEB') or '8053'
PORT_HTTPS = os.environ.get('PORT_HTTPS') or '8443'
# Commande de mise a jour affichee, quand l'interface est installee par un autre projet (Keabound)
COMMANDE_MAJ = os.environ.get('COMMANDE_MAJ', '').strip()
AGENTS = Path(__file__).resolve().parent.parent / 'server'
PORT_DNS = int(os.environ.get('PORT_DNS') or 53)
FICHIERS = {'a': 'a-records.conf', 'manuel': 'blacklist/gestion-manuel.conf', 'listes': 'blacklist/gestion-listes.conf',
            'zones': 'gestion/zones.conf', 'reseaux': 'gestion/reseaux.conf'}
SUIVIS = ('a', 'manuel', 'zones', 'reseaux')      # gardes dans l'historique
MESURE = os.environ.get('MESURE_MINUTES') or '5'
MESURE = min(int(MESURE), 60) if MESURE.isdigit() else 5
JETON_METRIQUES = os.environ.get('JETON_METRIQUES', '').strip()
CLE = DATA / 'ssh' / 'id_ed25519'
VERROU = threading.RLock()
POOL = ThreadPoolExecutor(32)
POOL_LENT = ThreadPoolExecutor(8)         # telechargements et pays : ne doivent jamais retarder le reste
TAILLE_MAX = 200_000_000                  # d'un fichier recu d'un serveur, une fois decompresse
RECU_MAX = 100_000_000                    # d'une reponse SSH : un serveur pirate ne doit pas remplir la memoire
SITES_MAX = 1_000_000                     # lignes gardees dans « Sites demandes », environ 100 Mo


def serveur_valide(nom, hote, port=''):
    """-> {'hote', 'port'} ; refuse ce qui ne peut pas etre passe sans risque a ssh."""
    nom, hote, port = str(nom or '').strip(), str(hote or '').strip(), str(port or '22').strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,29}', nom):
        raise Refus('Nom de serveur invalide : lettres, chiffres, point et tiret, 30 caractères au plus')
    if not R.est_ip(hote) and not re.fullmatch(r'[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', hote):
        raise Refus(f'Adresse invalide : « {hote[:60]} »')
    if not port.isascii() or not port.isdigit() or not 0 < int(port) < 65536:
        raise Refus('Port SSH invalide')
    return nom, {'hote': hote, 'port': int(port)}


def serveurs_env():
    """Liste de depart, lue dans .env. Ensuite, c'est serveurs.json qui compte."""
    s = {}
    for x in os.environ.get('SERVEURS', '').split(','):
        nom, _, adresse = x.strip().partition('=')
        if nom and adresse:
            hote, _, port = adresse.partition('@')
            nom, v = serveur_valide(nom, hote, port)
            s[nom] = v
    return s


SERVEURS = {}                             # remplace en bloc, jamais modifie sur place


# ---------- stockage local ----------

def lire_json(nom, defaut):
    try:
        return json.loads((DATA / nom).read_text())
    except FileNotFoundError:
        return defaut


def ecrire(nom, contenu):
    f = DATA / nom
    f.parent.mkdir(parents=True, exist_ok=True)
    d, t = tempfile.mkstemp(dir=f.parent, prefix='.tmp-')      # lisible par nous seuls
    try:
        with os.fdopen(d, 'w') as s:
            s.write(contenu)
            s.flush()
            os.fsync(s.fileno())
        os.replace(t, f)
    except BaseException:
        Path(t).unlink(missing_ok=True)
        raise


def ecrire_json(nom, x):
    ecrire(nom, json.dumps(x, ensure_ascii=False, indent=1))


# ---------- mot de passe ----------
# Seule une empreinte scrypt est gardee, dans le volume. On ne peut pas en
# retrouver le mot de passe.

def scrypt(mdp, sel, n=32768, r=8, p=1):
    h = hashlib.scrypt(mdp.encode(), salt=sel.encode(), n=n, r=r, p=p, maxmem=132 * n * r * p)
    return f'scrypt:{n}:{r}:{p}${sel}${h.hex()}'


def bon_mdp(mdp, e=None):
    e = e or empreinte_mdp()
    if not e:
        return False
    try:
        methode, sel, _ = e.split('$')
        return hmac.compare_digest(scrypt(mdp[:200], sel, *map(int, methode.split(':')[1:])), e)
    except ValueError:                    # empreinte abimee, ou texte impossible a encoder
        return False


def empreinte_mdp():
    try:
        return (DATA / 'motdepasse').read_text().strip()
    except FileNotFoundError:
        return ''


def empreinte_de(mdp):
    if len(mdp) < 12:
        raise Refus('Mot de passe trop court : 12 caractères au minimum')
    if len(mdp) > 200:
        raise Refus('Mot de passe trop long : 200 caractères au plus')
    return scrypt(mdp, secrets.token_urlsafe(16))


def definir_mdp(mdp):
    """Mot de passe du compte principal."""
    ecrire('motdepasse', empreinte_de(mdp))


# ---------- utilisateurs ----------

PRINCIPAL = 'admin'                       # toujours administrateur ; son mot de passe se redefinit en ligne de commande
PAGES = ('noms', 'inverse', 'dhcp', 'plan', 'blacklist', 'zones', 'reseaux', 'tester', 'stats', 'sites', 'historique', 'serveurs')
CONTENU = ('noms', 'inverse', 'blacklist', 'zones', 'reseaux')      # tout ce que contient une version de l'historique
ROLES = ('lecture', 'ecriture', 'admin')
LEURRE = scrypt('', 'leurre')             # pour qu'un nom inconnu prenne autant de temps qu'un mauvais mot de passe
VERROU_COMPTES = threading.RLock()


def comptes():
    """Les autres utilisateurs : nom -> {mdp, role, pages}"""
    return lire_json('utilisateurs.json', {})


def compte(nom):
    """-> {nom, mdp, role, pages} ou None. Relu a chaque demande : un changement de droits est immediat."""
    if nom == PRINCIPAL:
        return {'nom': nom, 'mdp': empreinte_mdp(), 'role': 'admin', 'pages': list(PAGES)} if empreinte_mdp() else None
    x = comptes().get(nom)
    if not x or x.get('role') not in ROLES or not x.get('mdp'):
        return None
    return {'nom': nom, 'mdp': x['mdp'], 'role': x['role'], 'pages': list(PAGES) if x['role'] == 'admin' else [p for p in PAGES if p in x.get('pages', [])]}


def marque(x):
    """Change avec le mot de passe : les sessions ouvertes avant ne valent plus rien."""
    return hashlib.sha256(x['mdp'].encode()).hexdigest()[:24]


def nom_compte(nom):
    nom = str(nom or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,31}', nom):
        raise Refus('Nom d\'utilisateur invalide : lettres sans accent, chiffres, point et tiret, 32 caractères au plus')
    return nom


# Droit demande par chaque route : (niveau, pages), avec toutes les pages citees.
# Une route absente d'ici est refusee a tout le monde.
LIRE, ECRIRE, ADMIN = 'lire', 'ecrire', 'admin'
ACCES = {
    'tout': (LIRE, ()), 'changer_mdp': (LIRE, ()), 'deconnexion': (LIRE, ()),      # puis filtre page par page
    'etat': (LIRE, ()),
    'nom': (ECRIRE, ('noms',)), 'nom_supprimer': (ECRIRE, ('noms',)), 'ptr': (ECRIRE, ('inverse',)), 'fichier': (ECRIRE, ('noms', 'inverse')),
    'zone': (ECRIRE, ('zones',)), 'zone_supprimer': (ECRIRE, ('zones',)), 'reseau': (ECRIRE, ('reseaux',)), 'reseau_supprimer': (ECRIRE, ('reseaux',)),
    'blocage': (ECRIRE, ('blacklist',)), 'source': (ECRIRE, ('blacklist',)), 'sources_actualiser': (ECRIRE, ('blacklist',)), 'catalogue': (LIRE, ('blacklist',)), 'pause': (ECRIRE, ('blacklist',)),
    'synchroniser': (ECRIRE, CONTENU), 'tester': (LIRE, ('tester',)),
    'historique': (LIRE, ('historique',)), 'historique_diff': (LIRE, ('historique', *CONTENU)), 'historique_restaurer': (ECRIRE, ('historique', *CONTENU)),
    'racine': (LIRE, ('serveurs',)), 'racine_agir': (ECRIRE, ('serveurs',)), 'redemarrer': (ECRIRE, ('serveurs',)), 'dhcp_service': (ECRIRE, ('serveurs',)),
    'serveur': (ADMIN, ()), 'serveur_supprimer': (ADMIN, ()), 'modele': (ADMIN, ()), 'journal': (ADMIN, ()), 'dhcp_regler': (ADMIN, ()),
    'stats': (LIRE, ('stats',)), 'activite': (LIRE, ('stats',)),
    'sites': (LIRE, ('sites',)), 'sites_appareils': (LIRE, ('sites',)), 'sites_domaine': (LIRE, ('sites',)), 'sites_listes': (LIRE, ('sites',)),
    'plan': (LIRE, ('plan',)), 'plan_fiche': (ECRIRE, ('plan',)), 'plan_reseau': (ECRIRE, ('plan',)), 'plan_connus': (ECRIRE, ('plan',)), 'plan_ping': (ECRIRE, ('plan',)), 'reveiller': (ECRIRE, ('plan',)),
    'noms_auto': (LIRE, ('noms', 'dhcp')), 'noms_auto_regler': (ECRIRE, ('noms', 'dhcp')),
    'dhcp': (LIRE, ('dhcp',)), 'dhcp_reservation': (ECRIRE, ('dhcp',)), 'dhcp_reseau': (ADMIN, ()), 'dhcp_secours': (ADMIN, ()), 'dhcp_secours_agir': (ADMIN, ()),
    'agents': (ADMIN, ()), 'paquets': (ADMIN, ()), 'acces': (ADMIN, ()), 'acces_agir': (ADMIN, ()), 'acces_dns': (ADMIN, ()), 'interface': (ADMIN, ()), 'interface_agir': (ADMIN, ()), 'sauvegarder': (ADMIN, ()), 'restaurer': (ADMIN, ()),
    'utilisateurs': (ADMIN, ()), 'utilisateur': (ADMIN, ()), 'utilisateur_supprimer': (ADMIN, ()),
}


def permis(x, niveau, pages=()):
    if x['role'] == 'admin':
        return True
    return niveau != ADMIN and (niveau == LIRE or x['role'] == 'ecriture') and set(pages) <= set(x['pages'])


def commande_mdp():
    """python app.py motdepasse : saisie au clavier, ou une ligne sur l'entree standard."""
    if sys.stdin.isatty():
        mdp = getpass.getpass('Nouveau mot de passe (12 caractères minimum) : ')
        if getpass.getpass('Encore une fois : ') != mdp:
            sys.exit('Les deux saisies diffèrent')
    else:
        mdp = sys.stdin.readline().rstrip('\r\n')
    try:
        definir_mdp(mdp)
    except Refus as e:
        sys.exit(str(e))
    print('Mot de passe enregistré')


# ---------- liaison SSH ----------

class Injoignable(Exception):
    pass


class ClefRefusee(Injoignable):
    pass


class Rejet(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def ssh(nom, commande, entree=b''):
    s = SERVEURS.get(nom)
    if not s:
        raise Injoignable('Serveur retiré')
    return ssh_vers(s, 'keaboundgui', commande, entree)


def executer(args, entree, delai=120):
    """Comme subprocess.run, avec une limite a ce qui est recu. -> (code, sortie, erreurs)"""
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        def envoyer():
            with contextlib.suppress(OSError), p.stdin:
                p.stdin.write(entree)
        erreurs, trop_long = bytearray(), threading.Event()

        def ecouter():
            while x := p.stderr.read1(4096):
                erreurs.extend(x[:max(0, 20_000 - len(erreurs))])

        def arreter():
            trop_long.set()
            p.kill()
        fils = [threading.Thread(target=f, daemon=True) for f in (envoyer, ecouter)]
        minuteur = threading.Timer(delai, arreter)
        try:
            for f in (*fils, minuteur):
                f.start()
            sortie = p.stdout.read(RECU_MAX + 1)
            if len(sortie) > RECU_MAX:
                raise Injoignable('Réponse anormale de ce serveur : trop longue')
            for f in fils:
                f.join()
            code = p.wait()
        finally:
            p.kill()
            minuteur.cancel()
    if trop_long.is_set():
        raise subprocess.TimeoutExpired(args, delai)
    return code, sortie, bytes(erreurs)


# Avant la 2026.12.22, les comptes SSH portaient l'ancien nom. Un serveur le garde tant que sa commande n'est pas relancee.
# comptes.json : serveurs qui en sont encore la. On ne teste pas les deux noms a chaque fois : des connexions refusees
# en serie feraient bannir l'interface par un fail2ban.
ANCIENS_COMPTES = {'keaboundgui': 'unboundgui', 'keaboundgui-dhcp': 'unboundgui-dhcp'}
VERROU_COMPTES = threading.RLock()
ATTENTE_COMPTES = 20                      # secondes
ESSAIS_COMPTES = {}                       # serveur -> dernier essai infructueux de l'autre nom


def cle_compte(s, compte):
    return f"{compte}@{s['hote']}:{s['port']}"


def a_lancien_nom(cle):
    return cle in lire_json('comptes.json', [])


def noter_compte(cle, ancien):
    with VERROU_COMPTES:
        l = set(lire_json('comptes.json', []))
        if ancien != (cle in l):
            ecrire_json('comptes.json', sorted(l | {cle} if ancien else l - {cle}))


def ssh_vers(s, compte, commande, entree=b''):
    """Avec le compte que ce serveur connait. S'il refuse la cle, l'autre nom est essaye, une fois toutes les 10 minutes au plus."""
    cle = cle_compte(s, compte)
    avant = a_lancien_nom(cle)
    noms = {True: ANCIENS_COMPTES.get(compte), False: compte}
    try:
        return ssh_compte(s, noms[avant], commande, entree)
    except ClefRefusee:
        with VERROU_COMPTES:
            if a_lancien_nom(cle) == avant:        # personne n'a encore trouve l'autre nom
                if time.monotonic() - ESSAIS_COMPTES.get(cle, -1e9) < 600:
                    raise
                ESSAIS_COMPTES[cle] = time.monotonic()
                ssh_compte(s, noms[not avant], 'version')      # refuse aussi : l'erreur remonte
                ESSAIS_COMPTES.pop(cle)
                noter_compte(cle, not avant)
        return ssh_compte(s, noms[a_lancien_nom(cle)], commande, entree)


def quitter_lancien_nom(s, compte):
    """L'agent est a jour : si le nouveau compte repond, il sert desormais, et l'ancien est retire du serveur."""
    cle = cle_compte(s, compte)
    if a_lancien_nom(cle):
        with VERROU_COMPTES:
            if not a_lancien_nom(cle) or time.monotonic() - ESSAIS_COMPTES.get(cle, -1e9) < 3600:
                return
            try:
                ssh_compte(s, compte, 'version')
            except (Injoignable, Rejet) as e:      # AllowUsers, par exemple
                ESSAIS_COMPTES[cle] = time.monotonic()
                print(f"{s['hote']} : l'ancien compte sert encore. {e}", flush=True)
                return
            noter_compte('reste ' + cle, True)
            noter_compte(cle, False)
    if a_lancien_nom('reste ' + cle) and time.monotonic() - ESSAIS_COMPTES.get('reste ' + cle, -1e9) > 3600:
        ESSAIS_COMPTES['reste ' + cle] = time.monotonic()
        threading.Thread(target=retirer_ancien_compte, args=(s, compte, cle), daemon=True).start()


def retirer_ancien_compte(s, compte, cle):
    time.sleep(ATTENTE_COMPTES)           # les demandes deja parties par l'ancien compte finissent
    try:
        ssh_compte(s, compte, 'nettoyer')
        noter_compte('reste ' + cle, False)
        print(f"{s['hote']} : compte {compte} en service, ancien compte retiré", flush=True)
    except (Injoignable, Rejet) as e:
        print(f"{s['hote']} : ancien compte non retiré, nouvel essai dans une heure. {e}", flush=True)


def ssh_compte(s, compte, commande, entree=b''):
    try:
        code, sortie, err = executer(
            ['ssh', '-F', 'none', '-T', '-o', 'ClearAllForwardings=yes', '-i', str(CLE), '-p', str(s['port']), '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
             '-o', 'ConnectTimeout=5', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3',
             '-o', 'StrictHostKeyChecking=accept-new', '-o', f'UserKnownHostsFile={DATA}/ssh/known_hosts',
             '-o', 'LogLevel=ERROR', f"{compte}@{s['hote']}", commande], entree)
    except subprocess.TimeoutExpired:
        raise Injoignable('Pas de réponse en 2 minutes') from None
    # L'adresse du serveur ne regarde que ceux qui voient la page Serveurs
    err = re.sub(r'^ssh: (connect to host \S+ port \d+|Could not resolve hostname \S+): ', 'Connexion SSH impossible : ', err.decode(errors='replace').strip(), flags=re.M)
    if code == 255:
        if 'Permission denied' in err:
            raise ClefRefusee('Clé SSH refusée : lancez sur ce serveur la commande de la page Réglages')
        elif 'HOST KEY' in err or 'Host key verification' in err:
            err = 'La clé SSH du serveur a changé. Si c\'est normal (réinstallation), retirez ce serveur puis ajoutez-le à nouveau'
        raise Injoignable(err.splitlines()[-1] if err else 'Connexion SSH impossible')
    if code:
        raise Rejet(err or 'Erreur inconnue', code)
    return sortie


def lire(nom):
    with tarfile.open(fileobj=io.BytesIO(ssh(nom, 'lire'))) as t:
        if len(set(t.getnames()) & set(FICHIERS.values())) < len(FICHIERS):
            raise Injoignable('Agent à mettre à jour : relancez sur ce serveur la commande de la page Réglages')
        if any(not (m := t.getmember(f)).isreg() or m.size > TAILLE_MAX for f in FICHIERS.values()):
            raise Injoignable('Réponse anormale de ce serveur')
        brut = {k: t.extractfile(f).read() for k, f in FICHIERS.items()}
    f = {k: v.decode('utf-8', 'surrogateescape') for k, v in brut.items()}
    f['sha'] = f['contenu'] = hashlib.sha256(b''.join(brut.values())).hexdigest()      # 'sha' : fichiers du serveur ; 'contenu' : les memes, hors pause
    f['pause'] = any(f'\n{R.PAUSE}' in f[k] for k in ('manuel', 'listes'))
    if f['pause']:
        f.update({k: R.retablir(f[k]) for k in ('manuel', 'listes')})
        f['contenu'] = empreinte_fichiers(f)
    return f


def empreinte_fichiers(f):
    return hashlib.sha256(b''.join(f[k].encode('utf-8', 'surrogateescape') for k in FICHIERS)).hexdigest()


def pour_serveur(f):
    """Le contenu a ecrire sur les serveurs : sans les blocages pendant une pause."""
    return {**f, **{k: R.suspendre(f[k]) for k in ('manuel', 'listes')}} if pause_reste() else f


def paquet(f):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w:gz', compresslevel=6) as t:
        for k, chemin in FICHIERS.items():
            c = f[k].encode('utf-8', 'surrogateescape')
            i = tarfile.TarInfo(chemin)
            i.size = len(c)
            t.addfile(i, io.BytesIO(c))
    return b.getvalue()


def lire_tous():
    def un(nom):
        try:
            return {'ok': True, 'f': lire(nom)}
        except (Injoignable, Rejet, KeyError, ValueError, OSError, EOFError, zlib.error, tarfile.TarError) as e:
            return {'ok': False, 'erreur': str(e)}
    noms = list(SERVEURS)
    return dict(zip(noms, POOL.map(un, noms)))


def reference(tous):
    ok = {n: x['f'] for n, x in tous.items() if x['ok']}
    if not ok:
        raise Refus('Aucun serveur joignable : ' + ' ; '.join(f"{n} : {x['erreur']}" for n, x in tous.items()))
    return ok


def bases():
    tous = lire_tous()
    ok = reference(tous)
    if len({f['contenu'] for f in ok.values()}) > 1:
        raise Refus('Les serveurs sont différents : synchronisez-les d\'abord')
    return tous, next(iter(ok.values()))


def lire_version(f):
    """None si le fichier est illisible : un seul fichier abime ne doit pas tout bloquer."""
    try:
        x = json.loads(f.read_text())
        return x if {'date', 'action', 'resultat'} <= set(x) else None
    except (OSError, ValueError, TypeError):
        return None


def historiser(action, f, resultat, dehors=False):
    par = g.moi['nom'] if has_request_context() and 'moi' in g and not dehors else ''
    d = datetime.datetime.now()
    ecrire_json(f"historique/{d:%Y%m%d-%H%M%S-%f}.json",
                {'date': d.isoformat(timespec='seconds'), 'action': action, 'par': par, 'resultat': resultat, **{k: f[k] for k in SUIVIS}})
    for vieux in sorted((DATA / 'historique').glob('*.json'))[:-200]:
        vieux.unlink()


def autorise(f):
    return any(r['action'].startswith('allow') for r in R.lire_reseaux(f['reseaux']))


def pousser(tous, neuf, action, cibles=None, avant=None):
    """Applique 'neuf' a chaque serveur joignable. S'arrete au premier refus."""
    if avant:
        liste = sorted((DATA / 'historique').glob('*.json'))
        dernier = lire_version(liste[-1]) if liste else None
        if not dernier or any(dernier.get(k) != avant[k] for k in SUIVIS):
            historiser('Modifié hors de l\'interface' if dernier else 'État initial', avant, [], True)
    if not autorise(neuf) and any(x['ok'] and autorise(x['f']) for x in tous.values()):
        raise Refus('Cette version n\'autorise aucun réseau : l\'appliquer couperait le DNS à vos appareils')
    reel, res, refus = pour_serveur(neuf), [], False
    donnees, sha = paquet(reel), empreinte_fichiers(reel)
    for nom in cibles or tous:
        x = tous[nom]
        if refus:
            res.append({'serveur': nom, 'ok': False, 'message': 'Non modifié'})
        elif not x['ok']:
            res.append({'serveur': nom, 'ok': False, 'message': 'Injoignable, à synchroniser plus tard : ' + x['erreur']})
        elif x['f']['sha'] == sha:
            res.append({'serveur': nom, 'ok': True, 'message': 'Déjà à jour'})
        else:
            try:
                ssh(nom, 'appliquer ' + x['f']['sha'], donnees)
                res.append({'serveur': nom, 'ok': True, 'message': 'Appliqué'})
            except (Rejet, Injoignable) as e:
                refus = isinstance(e, Rejet)
                res.append({'serveur': nom, 'ok': False, 'message': str(e)})
    if any(r['ok'] and r['message'] == 'Appliqué' for r in res):
        historiser(action, neuf, res)
    elif not any(r['ok'] for r in res):
        raise Refus(' ; '.join(f"{r['serveur']} : {r['message']}" for r in res))
    return res


# ---------- listes ----------

def sources():
    return lire_json('sources.json', [])


def cache(s):
    f = DATA / 'listes' / (s['id'] + '.txt')
    return set(f.read_text().split()) if f.exists() else set()


def sans_cache(s):
    return not (DATA / 'listes' / (s['id'] + '.txt')).exists()


def effacer_cache(s):
    (DATA / 'listes' / (s['id'] + '.txt')).unlink(missing_ok=True)


def generer_listes(f, regenerer=False):
    """Contenu de gestion-listes.conf, coherent avec les noms locaux et la liste manuelle."""
    bloques, exceptions = R.lire_blocs(f['manuel'])
    src = sources()
    if src or regenerer:
        actives = [s for s in src if s['active']]
        d = set().union(*map(cache, actives))
        if any(sans_cache(s) for s in actives):      # apres une restauration : garder ce que les serveurs bloquent deja
            d |= set(R.lire_blocs(f['listes'])[0])
    else:
        d = set(R.lire_blocs(f['listes'])[0])
    noms = [n['nom'] for n in R.analyser(f['a'])['noms']] + [z['nom'] for z in R.lire_zones(f['zones'])]
    locaux = {p for n in noms for p in R.parents(n)}
    return R.ecrire_blocs(R.compacter(d, set(exceptions) | locaux, bloques))


class Redirection(urllib.request.HTTPRedirectHandler):
    """Une adresse https ne doit pas renvoyer vers une adresse http, modifiable en chemin."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url.lower().startswith('https:') and not newurl.lower().startswith('https:'):
            raise Refus('Ce site renvoie vers une adresse non sécurisée')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


NAT64 = ipaddress.ip_network('64:ff9b::/96')


def est_publique(ip):
    """Adresse d'Internet, y compris quand une adresse IPv4 est cachee dans une adresse IPv6."""
    x = ipaddress.ip_address(ip)
    if x.version == 6:
        cachee = x.ipv4_mapped or x.sixtofour or (ipaddress.IPv4Address(int(x) & 0xffffffff) if x in NAT64 else None)
        if cachee or x.teredo:
            return bool(cachee) and est_publique(str(cachee))
    return x.is_global and not x.is_multicast


def connecter_public(adresse, delai=30, source=None):
    """Verifie l'adresse puis s'y connecte, sans nouvelle question au DNS entre les deux."""
    if adresse[1] not in (80, 443):
        raise Refus('Seuls les ports 80 et 443 sont acceptés. Un administrateur peut ajouter cette liste')
    trouvees = [x[4] for x in socket.getaddrinfo(adresse[0], adresse[1], type=socket.SOCK_STREAM)]
    if not all(est_publique(x[0]) for x in trouvees):
        raise Refus('Cette adresse est dans votre réseau. Un administrateur peut ajouter cette liste')
    for i, x in enumerate(trouvees):
        try:
            return socket.create_connection(x[:2], delai, source)
        except OSError:
            if i == len(trouvees) - 1:
                raise
    raise OSError('adresse introuvable')


class HTTPPublic(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = connecter_public


class HTTPSPublic(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = connecter_public


class GestionHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(HTTPPublic, req)


class GestionHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(HTTPSPublic, req)


def ouvreur(public=False):
    """http et https seulement : ni file:, ni ftp:, ni data:, meme apres une redirection.
    public : refuse aussi les adresses du reseau local, pour une liste ajoutee par un compte non administrateur."""
    o = urllib.request.OpenerDirector()
    for gestion in (urllib.request.ProxyHandler, GestionHTTP if public else urllib.request.HTTPHandler, GestionHTTPS if public else urllib.request.HTTPSHandler, Redirection,
                    urllib.request.HTTPDefaultErrorHandler, urllib.request.HTTPErrorProcessor, urllib.request.UnknownHandler):
        o.add_handler(gestion())
    return o


def recuperer(url, public=False):
    req = urllib.request.Request(url, headers={'User-Agent': 'keabound-gui'})
    brut, limite = bytearray(), time.monotonic() + 120
    with ouvreur(public).open(req, timeout=30) as r:
        while morceau := r.read(1 << 20):
            brut += morceau
            if len(brut) > 50_000_000:
                raise Refus('Fichier de plus de 50 Mo')
            if time.monotonic() > limite:
                raise Refus('Téléchargement trop long')
    return bytes(brut)


def telecharger(s):
    d = R.extraire(recuperer(s['url'], bool(s.get('public'))).decode('utf-8', 'replace'))
    avant = len(cache(s))
    if not d:
        raise Refus('Aucun domaine trouvé dans ce fichier')
    if avant > 1000 and len(d) < avant / 2:
        raise Refus(f'Liste anormalement courte ({len(d)} au lieu de {avant}), ancienne version gardée')
    ecrire(f"listes/{s['id']}.txt", '\n'.join(sorted(d)))
    return len(d)


def actualiser():
    """Telecharge les listes actives, sans bloquer les autres modifications."""
    def un(s):
        try:
            return s['id'], {'nombre': telecharger(s), 'erreur': '', 'date': datetime.datetime.now().isoformat(timespec='seconds')}
        except Exception as e:
            return s['id'], {'erreur': str(e)[:200]}
    maj = dict(POOL_LENT.map(un, [s for s in sources() if s['active']]))
    with VERROU:
        src = [{**s, **maj.get(s['id'], {})} for s in sources()]
        ecrire_json('sources.json', src)
    return src


def appliquer_listes(action):
    tous, f = bases()
    neuf = {**f, 'listes': generer_listes(f, True)}
    return pousser(tous, neuf, action, avant=f)


# ---------- pause du blocage ----------
DUREES = (5, 15, 30, 60)                  # minutes
REVEIL_PAUSE = threading.Event()


def pause_reste():
    """Secondes avant la fin de la pause, ou 0."""
    return max(0, lire_json('pause.json', {'fin': 0})['fin'] - time.time())


def regler_pause():
    """Met chaque serveur joignable en pause, ou l'en sort, a partir de son propre contenu : ils peuvent etre differents."""
    res, change = [], None
    for nom, x in lire_tous().items():
        if not x['ok']:
            res.append({'serveur': nom, 'ok': False, 'message': 'Injoignable : ' + x['erreur']})
            continue
        reel = pour_serveur(x['f'])
        try:
            if empreinte_fichiers(reel) != x['f']['sha']:
                ssh(nom, 'appliquer ' + x['f']['sha'], paquet(reel))
                change = change or x['f']
            res.append({'serveur': nom, 'ok': True, 'message': 'Appliqué'})
        except (Rejet, Injoignable) as e:
            res.append({'serveur': nom, 'ok': False, 'message': str(e)})
    return res, change


def terminer_pause():
    """-> resultats. Tant qu'un serveur ne l'a pas confirme, pause.json reste et le gardien recommence."""
    res, change = regler_pause()
    if change:
        historiser('Fin de la pause du blocage', change, res)
    if all(x['ok'] for x in res):
        (DATA / 'pause.json').unlink(missing_ok=True)
    return res


def gardien_pause():
    """Remet le blocage a l'heure dite, y compris apres un redemarrage de l'interface ou d'un serveur."""
    attente = 30
    while True:
        REVEIL_PAUSE.clear()
        reste = pause_reste()
        if reste or not (DATA / 'pause.json').exists():
            attente = 30
            REVEIL_PAUSE.wait(reste or None)
            continue
        try:
            with VERROU:
                if not pause_reste():
                    terminer_pause()
        except Exception as e:
            print('Fin de la pause :', e, flush=True)
        if (DATA / 'pause.json').exists():
            REVEIL_PAUSE.wait(attente)
            attente = min(attente * 2, 900)


# ---------- serveurs racine ----------

def reglage_racine():
    return {'auto': False, 'verifie': '', 'date': '', 'empreinte': '', **lire_json('racine.json', {})}


MESSAGES_RACINE = {'ecrit': 'Mis à jour', 'inchange': 'Déjà à jour', 'integre': 'Utilise la liste intégrée à Unbound : rien à faire',
                   'paquet': 'Liste gérée par un paquet du système : rien à faire', 'ailleurs': 'Fichier root.hints hors de /etc/unbound : non modifié'}


def maj_racine():
    try:
        z = Z.verifier(recuperer(Z.URL).decode('ascii', 'replace'))
    except Refus:
        raise
    except Exception as e:
        raise Refus(f'Liste des serveurs racine non récupérée : {e}') from e

    def un(nom):
        try:
            r = ssh(nom, 'racine', z['texte'].encode()).decode(errors='replace').strip()
            return {'serveur': nom, 'ok': True, 'message': MESSAGES_RACINE.get(r, r)}
        except (Injoignable, Rejet) as e:
            return {'serveur': nom, 'ok': False, 'message': 'agent à mettre à jour avec la commande de la page Réglages' if 'Commande refusee' in str(e) else str(e)}
    with VERROU:
        res = list(POOL.map(un, list(SERVEURS)))
        ecrire_json('racine.json', {**reglage_racine(), 'verifie': datetime.datetime.now().isoformat(timespec='seconds'), 'date': z['date'], 'empreinte': z['empreinte']})
    return res


# ---------- interface : langue et nouvelles versions ----------
URL_VERSION = 'https://api.github.com/repos/akoonet-projects/keabound-gui/releases/latest'
VERSION_VALIDE = re.compile(r'20\d\d\.\d{1,2}\.\d{1,3}')


def reglage_interface():
    return {'langue': '', 'auto': True, 'verifie': '', 'publiee': '', **lire_json('interface.json', {})}


def nouvelle_version():
    """Derniere version publiee, seulement si elle est plus recente que celle-ci."""
    v = reglage_interface()['publiee']
    return v if VERSION_VALIDE.fullmatch(v) and [int(x) for x in v.split('.')] > [int(x) for x in VERSION.split('.')] else ''


def chercher_version():
    """Demande a GitHub le numero de la derniere release. Rien de l'installation n'est envoye."""
    try:
        v = json.loads(recuperer(URL_VERSION))['tag_name']
        if not VERSION_VALIDE.fullmatch(v):
            raise ValueError('numéro de version inattendu')
    except Exception as e:
        raise Refus(f'GitHub ne donne pas la dernière version : {e}') from e
    with VERROU:
        ecrire_json('interface.json', {**reglage_interface(), 'publiee': v, 'verifie': datetime.datetime.now().isoformat(timespec='seconds')})


def verifier_version():
    """Une fois par jour, sauf si un administrateur l'a refuse."""
    x = reglage_interface()
    if x['auto'] and (not x['verifie'] or datetime.datetime.fromisoformat(x['verifie']) < datetime.datetime.now() - datetime.timedelta(hours=20)):
        try:
            chercher_version()
        except Refus as e:
            print('Nouvelle version :', e, flush=True)


def entretien():
    """Chaque nuit : ce qui ne change qu'environ une fois par mois."""
    mois = datetime.datetime.now() - datetime.timedelta(days=30)
    z = reglage_racine()
    if z['auto'] and (not z['verifie'] or datetime.datetime.fromisoformat(z['verifie']) < mois):
        maj_racine()
    f = DATA / 'pays.csv'
    if reglages()['pays'] and (not f.exists() or f.stat().st_mtime < mois.timestamp()):
        maj_pays()


def mise_a_jour_listes():
    try:
        actualiser()
        with VERROU:
            appliquer_listes('Mise à jour quotidienne des listes')
    except Exception as e:
        print('Mise à jour des listes :', e, flush=True)


def planificateur():
    if any(s['active'] and sans_cache(s) for s in sources()):      # interface restauree
        mise_a_jour_listes()
    verifier_version()
    while True:
        m = datetime.datetime.now()
        p = m.replace(hour=HEURE, minute=7, second=0, microsecond=0)
        if p <= m:
            p += datetime.timedelta(days=1)
        time.sleep(max(1, (p - m).total_seconds()))
        if any(s['active'] for s in sources()):
            mise_a_jour_listes()
        try:
            entretien()
        except Exception as e:
            print('Entretien :', e, flush=True)
        verifier_version()


# ---------- web ----------

app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=2_000_000, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                  SESSION_COOKIE_NAME='unbound_gui', SESSION_COOKIE_SECURE=os.environ.get('HTTPS', '').lower() == 'oui',
                  PERMANENT_SESSION_LIFETIME=datetime.timedelta(hours=12))


class Sessions(SecureCookieSessionInterface):
    """En HTTPS, le cookie a son propre nom : le navigateur ne l'envoie jamais en HTTP, et la page HTTP ne peut pas l'ecraser."""
    def get_cookie_name(self, app):
        return '__Host-unbound_gui' if has_request_context() and request.is_secure else super().get_cookie_name(app)

    def get_cookie_secure(self, app):
        return request.is_secure or super().get_cookie_secure(app)


app.session_interface = Sessions()
ECHECS = []                               # (heure, origine) des mots de passe refuses
EN_COURS = collections.Counter()          # demandes en cours de traitement, par compte
PARALLELE = 6                             # au plus, par compte : un navigateur n'en envoie pas davantage
VERROU_MDP = threading.Lock()
VERROU_COURS = threading.Lock()
VERROU_JOURNAL = threading.Lock()
JOURNAL_MAX = 1_000_000
CONNU_MAX = 180 * 86400                   # un navigateur deja connecte garde ses propres essais
SESSION_MAX = 7 * 86400                   # au-dela, il faut se reconnecter, meme sans interruption


def fermees():
    """Sessions fermees par « Se deconnecter » : une copie du cookie ne vaut plus rien."""
    t = time.time()
    return {k: fin for k, fin in lire_json('sessions-fermees.json', {}).items() if fin > t}


def session_ouverte():
    """-> le compte connecte, ou None"""
    x = compte(session.get('nom', PRINCIPAL)) if session.get('ok') and session.get('jeton') else None
    if (x and hmac.compare_digest(str(session.get('marque')), marque(x)) and time.time() - session.get('debut', 0) < SESSION_MAX
            and hashlib.sha256(session['jeton'].encode()).hexdigest() not in fermees()):
        return x
    return None


def noter(texte):
    """Qui se connecte, et ce que l'historique ne garde pas : dans le journal du conteneur, et dans securite.log pour
    fail2ban ou Wazuh (« interface-dns », car Wazuh attribue a Unbound ce qui commence par « unbound »). Une ligne par evenement ; l'ancien fichier est garde une fois, au-dela de 1 Mo."""
    texte = json.dumps(texte, ensure_ascii=False)[1:-1].replace('\x7f', '')
    print('[securite]', texte, flush=True)
    f = DATA / 'securite.log'
    with VERROU_JOURNAL, contextlib.suppress(OSError):    # disque plein : la connexion doit rester possible
        if f.exists() and f.stat().st_size > JOURNAL_MAX:
            os.replace(f, DATA / 'securite.log.1')
        with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), 'a', encoding='utf-8') as s:
            s.write(f"{datetime.datetime.now().astimezone().isoformat(timespec='seconds')} interface-dns: {texte}\n")


def signataire():
    return itsdangerous.URLSafeTimedSerializer(app.secret_key, salt='navigateur-connu')


def cookie_connu():
    return 'unbound_gui_connu' + ('_s' if request.is_secure else '')


def navigateur_connu(nom):
    """Identifiant du navigateur s'il a deja ouvert une session avec ce compte, sinon None."""
    try:
        x = signataire().loads(request.cookies.get(cookie_connu(), ''), max_age=CONNU_MAX)
        return x[1] if x[0] == nom else None
    except (itsdangerous.BadData, TypeError, IndexError, KeyError):
        return None


def essai_mdp(nom, mdp):
    """-> None si le mot de passe est bon, sinon la reponse a renvoyer. Un essai a la fois : sans
    ce verrou, des essais simultanes passeraient tous avant d'etre comptes. Un navigateur connu, ou une
    session ouverte, a son propre compte d'essais : les erreurs des autres ne le bloquent pas."""
    with VERROU_MDP:
        t, connu = time.time(), 'session ' + nom if 'moi' in g else navigateur_connu(nom)
        qui = ('connu', connu) if connu else ('adresse', request.remote_addr)
        ECHECS[:] = [x for x in ECHECS if t - x[0] < 300]
        if sum(x[1] == qui for x in ECHECS) >= 8 or not connu and sum(x[1][0] == 'adresse' for x in ECHECS) >= 40:
            return jsonify(erreur='Trop d\'essais, réessayez dans 5 minutes'), 429
        x = compte(nom)
        if bon_mdp(mdp, x['mdp'] if x else LEURRE) and x:
            return None
        ECHECS.append((t, qui))
        # Un nom inconnu n'est pas ecrit : c'est parfois un mot de passe tape dans la mauvaise case
        noter(f'Mot de passe refusé pour {nom if x else "un compte inconnu"} depuis {request.remote_addr}')
        return jsonify(erreur='Nom ou mot de passe incorrect'), 403


@app.before_request
def vers_https():
    """Si l'administrateur l'a choisi, la page ne s'ouvre plus qu'en HTTPS. Les serveurs gardent l'acces HTTP a leurs scripts,
    dont ils verifient l'empreinte : ils n'ont pas besoin de connaitre le nom, ni l'autorite du certificat."""
    if request.is_secure or request.path == '/metrics' or request.path == '/liaison.tar' or request.path.startswith('/modele/') or request.remote_addr == '127.0.0.1':
        return None
    x = lire_json('https.json', {})
    if not x.get('redirige') or not x.get('nom') or not https_actif():
        return None
    if request.path.startswith('/api/') or request.method not in ('GET', 'HEAD'):
        return jsonify(erreur=f"Ouvrez l'interface en HTTPS : {adresse_https(x['nom'])}"), 403
    return redirect(adresse_https(x['nom']) + '/')


@app.before_request
def controle():
    if not request.path.startswith('/api/') or request.path == '/api/connexion':
        return
    g.moi = session_ouverte()
    if not g.moi:
        session.clear()                   # sinon la reponse prolongerait le cookie refuse
        return jsonify(erreur='Connexion nécessaire'), 401
    if request.method != 'GET' and not hmac.compare_digest(request.headers.get('X-Jeton', '').encode(), session['jeton'].encode()):
        return jsonify(erreur='Session expirée, rechargez la page'), 403
    if request.url_rule and not (request.endpoint in ACCES and permis(g.moi, *ACCES[request.endpoint])):
        return jsonify(erreur='Votre compte n\'a pas ce droit'), 403
    with VERROU_COURS:
        if EN_COURS[g.moi['nom']] >= PARALLELE:
            return jsonify(erreur='Trop de demandes en même temps, réessayez dans un instant'), 429
        EN_COURS[g.moi['nom']] += 1
        g.compte_en_cours = g.moi['nom']


@app.teardown_request
def terminer(_):
    if nom := g.pop('compte_en_cours', None):
        with VERROU_COURS:
            EN_COURS[nom] -= 1
            if EN_COURS[nom] <= 0:
                del EN_COURS[nom]


@app.after_request
def entetes(r):
    r.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['Referrer-Policy'] = 'no-referrer'
    r.headers['Cross-Origin-Opener-Policy'] = r.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
    r.headers['Permissions-Policy'] = 'camera=(), geolocation=(), microphone=()'
    r.headers['Cache-Control'] = 'no-store' if request.path.startswith('/api/') else 'no-cache'
    return r


@app.errorhandler(Refus)
def refus(e):
    return jsonify(erreur=str(e)), 409


@app.errorhandler(HTTPException)
def erreur_http(e):
    return jsonify(erreur=f'Demande refusée ({e.code})'), e.code


@app.get('/')
def page():
    langue = reglage_interface()['langue']
    t = (Path(__file__).parent / 'static/index.html').read_text()
    return Response(t.replace('<html lang="fr">', f'<html lang="fr" data-langue="{langue}">') if langue in ('fr', 'en') else t, mimetype='text/html')


@app.get('/<nom>')
def statique(nom):
    return page() if nom == 'index.html' else send_from_directory('static', nom)


LISTES = {'ips', 'a', 'aaaa', 'adresses', 'ajouter', 'retirer', 'pages'}      # champs qui contiennent une liste de textes
OBJETS = {'valeurs', 'ancien', 'neuf', 'droits', 'domaines'}                                  # texte, ou objet simple


def simple(v):
    return v is None or isinstance(v, (str, bool, int))


def textes(v):
    return v is None or isinstance(v, list) and all(isinstance(x, str) for x in v)


def corps():
    """Le JSON recu, dont chaque champ a la forme attendue."""
    try:
        x = request.get_json()
        if not isinstance(x, dict) or not all(
                textes(v) if k in LISTES else simple(v) or k in OBJETS and isinstance(v, dict) and all(simple(y) or textes(y) for y in v.values())
                for k, v in x.items()):
            raise Refus('Demande invalide')
        json.dumps(x, ensure_ascii=False).encode()
    except (UnicodeError, RecursionError):
        raise Refus('Demande invalide') from None
    return x


@app.post('/api/connexion')
def connexion():
    if not empreinte_mdp():
        return jsonify(erreur='Aucun mot de passe défini. Sur le serveur Docker : docker compose exec unbound-gui python app.py motdepasse'), 403
    c = corps()
    nom = str(c.get('nom') or PRINCIPAL).strip().lower()[:64]
    if non := essai_mdp(nom, str(c.get('mot_de_passe', ''))):
        return non
    session.clear()
    session.permanent = True
    session['debut'] = int(time.time())
    session['ok'], session['nom'], session['jeton'], session['marque'] = True, nom, secrets.token_hex(16), marque(compte(nom))
    noter(f'{nom} connecté depuis {request.remote_addr}')
    r = jsonify(jeton=session['jeton'])
    r.set_cookie(cookie_connu(), signataire().dumps([nom, navigateur_connu(nom) or secrets.token_hex(8)]), max_age=CONNU_MAX, httponly=True,
                 samesite='Strict', secure=request.is_secure or app.config['SESSION_COOKIE_SECURE'], path='/api/')
    return r


@app.post('/api/motdepasse')
def changer_mdp():
    c = corps()
    nom = g.moi['nom']
    if non := essai_mdp(nom, str(c.get('actuel', ''))):
        return non
    neuf = empreinte_de(str(c.get('nouveau', '')))
    with VERROU_COMPTES:
        if nom == PRINCIPAL:
            ecrire('motdepasse', neuf)
        else:
            l = comptes()
            if nom not in l:
                raise Refus('Ce compte n\'existe plus')
            l[nom]['mdp'] = neuf
            ecrire_json('utilisateurs.json', l)
    session['marque'] = marque({'mdp': neuf})     # cette session reste ouverte, les autres se ferment
    return jsonify(ok=True)


@app.get('/api/utilisateurs')
def utilisateurs():
    l = [compte(PRINCIPAL), *(compte(n) for n in sorted(comptes()))]
    return jsonify([{'nom': x['nom'], 'role': x['role'], 'pages': x['pages'], 'principal': x['nom'] == PRINCIPAL} for x in l if x])


@app.post('/api/utilisateur')
def utilisateur():
    """Cree ou modifie un compte. Personne ne change ses propres droits : il reste toujours un administrateur."""
    c = corps()
    nom, ancien, role = nom_compte(c.get('nom')), str(c.get('ancien') or ''), c.get('role')
    pages = c.get('pages')
    if role not in ROLES or not isinstance(pages, list):
        raise Refus('Choisissez les droits de cet utilisateur')
    pages = [p for p in PAGES if p in pages]
    if role != 'admin' and not pages:
        raise Refus('Choisissez au moins une page')
    mdp = empreinte_de(str(c['mot_de_passe'])) if c.get('mot_de_passe') else ''
    with VERROU_COMPTES:
        l = comptes()
        if ancien and (ancien == PRINCIPAL or ancien not in l):
            raise Refus('Ce compte n\'existe plus, ou ne se modifie pas ici')
        if ancien and ancien == g.moi['nom']:
            raise Refus('Vous ne pouvez pas changer vos propres droits')
        if nom == PRINCIPAL or nom in l and nom != ancien:
            raise Refus(f'Le nom {nom} est déjà pris')
        if not ancien and len(l) >= 100:
            raise Refus('100 utilisateurs au plus')
        mdp = mdp or (l[ancien]['mdp'] if ancien else '')
        if not mdp:
            raise Refus('Indiquez un mot de passe')
        if ancien:
            del l[ancien]
        l[nom] = {'mdp': mdp, 'role': role, 'pages': list(PAGES) if role == 'admin' else pages}
        ecrire_json('utilisateurs.json', l)
    noter(f"{g.moi['nom']} a {'modifié' if ancien else 'créé'} l'utilisateur {nom} ({role})")
    return jsonify(ok=True)


@app.post('/api/utilisateur/supprimer')
def utilisateur_supprimer():
    nom = corps().get('nom')
    with VERROU_COMPTES:
        l = comptes()
        if nom == g.moi['nom'] or nom == PRINCIPAL:
            raise Refus('Ce compte ne peut pas être supprimé')
        if not isinstance(nom, str) or l.pop(nom, None) is None:
            raise Refus('Ce compte n\'existe plus')
        ecrire_json('utilisateurs.json', l)
    noter(f"{g.moi['nom']} a supprimé l'utilisateur {nom}")
    return jsonify(ok=True)


@app.post('/api/deconnexion')
def deconnexion():
    with VERROU_MDP:
        ecrire_json('sessions-fermees.json', {**fermees(), hashlib.sha256(session['jeton'].encode()).hexdigest(): int(time.time()) + SESSION_MAX})
    session.clear()
    return jsonify(ok=True)


def filtrer(r, moi):
    """Retire de /api/tout ce que ce compte n'a pas le droit de voir."""
    voit = set(moi['pages'])
    if moi['role'] != 'admin':
        r.update(commande='', mdp_env=False)
    if 'serveurs' not in voit:
        r['serveurs'] = [{**s, 'adresse': '', 'port': 0, 'erreur': 'injoignable' if s['erreur'] else ''} for s in r['serveurs']]
    if 'noms' not in voit:
        r['noms'] = []
    if 'inverse' not in voit:
        r['ptr'] = []
    if not {'noms', 'inverse'} <= voit:
        r.update(fichier='', fichier_sha='')
    if 'blacklist' not in voit:
        r.update(bloques=[], exceptions=[], nb_listes=0, sources=[], pause=0, en_pause=[])
    if 'plan' not in voit:
        r['nouveaux'] = 0
    if 'zones' not in voit:
        r['zones'] = []
    if 'reseaux' not in voit:
        r.update(reseaux=[], docker='')
    if r['ecart'] and not set(CONTENU) <= voit:
        r['ecart'] = {'serveurs': r['ecart']['serveurs']}
    r['moi'] = {k: moi[k] for k in ('nom', 'role', 'pages')}
    return jsonify(r)


@app.get('/api/tout')
def tout():
    tous = lire_tous()
    ok = {n: x['f'] for n, x in tous.items() if x['ok']}
    r = {'jeton': session['jeton'], 'sources': sources(), 'heure': HEURE, 'version': VERSION, 'mdp_env': bool(os.environ.get('MOT_DE_PASSE')), 'commande': commande(),
         'serveurs': [{'nom': n, 'adresse': s['hote'], 'port': s['port'], 'ok': x['ok'], 'erreur': x.get('erreur', '')} for n, x in tous.items() if (s := SERVEURS.get(n))],
         'ecart': None, 'zones': [], 'reseaux': [], 'docker': '', 'noms': [], 'ptr': [], 'fichier': '', 'bloques': [], 'exceptions': [], 'nb_listes': 0,
         'nouveaux': sum(not x.get('connu', True) for x in inventaire()['fiches'].values()), 'pause': round(pause_reste()), 'en_pause': [n for n, f in ok.items() if f.get('pause')]}
    if r['en_pause'] and not r['pause'] and not (DATA / 'pause.json').exists():      # serveur copie ou revenu avec d'anciens fichiers
        ecrire_json('pause.json', {'fin': 0})
        REVEIL_PAUSE.set()
    if not ok:
        return filtrer(r, g.moi)
    n0, f = next(iter(ok.items()))
    r.update(R.analyser(f['a']))
    auto = N.separer(f['a'])[1]
    for n in r['noms']:
        n['auto'] = R.cle(n['nom']) in auto
    r['ptr'] = [{**p, 'auto': any(R.meme_ip(p['ip'], i) for i in auto.get(R.cle(p['nom']), ()))} for p in r['ptr']]
    r['fichier'] = f['a'].encode('utf-8', 'surrogateescape').decode('utf-8', 'replace')
    r['fichier_sha'] = hashlib.sha256(f['a'].encode('utf-8', 'surrogateescape')).hexdigest()
    r['bloques'], r['exceptions'] = R.lire_blocs(f['manuel'])
    r['nb_listes'] = len(R.lire_blocs(f['listes'])[0])
    r['zones'], r['reseaux'] = R.lire_zones(f['zones']), R.lire_reseaux(f['reseaux'])
    if r['reseaux'] and R.est_ip(IP_DOCKER) and not R.acces_de(r['reseaux'], IP_DOCKER).startswith('allow'):
        r['docker'] = IP_DOCKER
    autres = [(n, v) for n, v in ok.items() if v['contenu'] != f['contenu']]
    if autres:
        n1, v = autres[0]
        lignes = []
        for k in SUIVIS:
            lignes += list(difflib.unified_diff(f[k].splitlines(), v[k].splitlines(), f'{n0} : {FICHIERS[k]}', f'{n1} : {FICHIERS[k]}', lineterm='', n=1))
        if f['listes'] != v['listes']:
            lignes.append(f"Listes : {len(R.lire_blocs(f['listes'])[0])} domaines sur {n0}, {len(R.lire_blocs(v['listes'])[0])} sur {n1}")
        def resume(f):
            return [len(R.analyser(f['a'])['noms']), len(R.lire_blocs(f['manuel'])[0]), len(R.lire_zones(f['zones'])), len(R.lire_reseaux(f['reseaux']))]
        r['ecart'] = {'contenu': [resume(f), resume(v)], 'serveurs': [n0, n1], 'diff': [l.encode('utf-8', 'replace').decode() for l in lignes[:400]]}
    return filtrer(r, g.moi)


@app.get('/api/etat')
def etat():
    def un(nom):
        try:
            return lire_etat(nom, ssh(nom, 'etat').decode(errors='replace').splitlines())
        except (Injoignable, Rejet) as e:
            return {'nom': nom, 'erreur': str(e)}
        except (ValueError, OverflowError):   # un serveur qui repond mal ne masque pas les autres
            return {'nom': nom, 'erreur': 'Réponse illisible de l\'agent'}

    def lire_etat(nom, l):
        v = dict(x.split('=', 1) for x in l if '=' in x and not x.startswith(('Version', 'acl=', 'forward=')))
        acl = {(R.reseau_valide(m[0]), m[1]) for x in l if x.startswith('acl=') and len(m := x[4:].split()) == 2}
        red = [x[8:].split() for x in l if x.startswith('forward=')]
        rac = (v.get('racine') or '').split('|')
        q, h = float(v.get('total.num.queries', 0)), float(v.get('total.num.cachehits', 0))
        return {'nom': nom, 'version': l[0].replace('Version ', '') if l else '?', 'actif': v.get('actif') == 'oui',
                'requetes': int(q), 'cache': round(100 * h / q, 1) if q else None, 'duree': int(float(v.get('time.up', 0))),
                'racine': dict(zip(('etat', 'date', 'empreinte'), rac)) if len(rac) == 3 else None, 'acl': sorted(acl), 'redirections': [{'nom': R.cle(m[0]), 'adresses': [a for a in m[1:] if R.ADRESSE.match(a.split('#')[0])]} for m in red if m]}
    voit = set(g.moi['pages'])
    if not voit & {'serveurs', 'zones', 'reseaux'}:
        return jsonify(erreur='Votre compte n\'a pas ce droit'), 403
    champs = {'nom', *(('version', 'actif', 'requetes', 'cache', 'duree', 'racine', 'erreur') if 'serveurs' in voit else ()),
              *(['acl'] if 'reseaux' in voit else ()), *(['redirections'] if 'zones' in voit else ())}
    return jsonify([{k: v for k, v in x.items() if k in champs} for x in POOL.map(un, list(SERVEURS))])


def modifier(action, fonction):
    with VERROU:
        tous, f = bases()
        neuf = {**f, **fonction(f)}
        neuf['listes'] = generer_listes(neuf)
        return jsonify(resultats=pousser(tous, neuf, action, avant=f))


def verifier_conflit(f):
    """Un nom local ou une zone redirigee ne doit pas etre aussi dans la blacklist manuelle."""
    b, e = R.lire_blocs(f['manuel'])
    b, e = set(b), set(e)
    for z in R.lire_zones(f['zones']):
        for p in R.parents(z['nom']):
            if p in b:
                raise Refus(f"{p} est bloqué à la main, alors que la zone {z['nom']} est redirigée")
    for n in R.analyser(f['a'])['noms']:
        for p in R.parents(n['nom']):
            if p in b:
                raise Refus(f"{p} est bloqué à la main, alors que {n['nom']} est un nom local")
        if R.cle(n['nom']) in e:
            raise Refus(f"{n['nom']} est un nom local : l'exception est inutile, retirez-la")


@app.post('/api/nom')
def nom():
    c = corps()

    def f(x):
        y = {**x, 'a': N.sur_manuel(x['a'], lambda t: R.definir_nom(t, c.get('ancien'), c.get('nom'), c.get('a') or [], c.get('aaaa') or [], bool(c.get('sous_domaines')), bool(c.get('inverse'))))}
        verifier_conflit(y)
        return y
    return modifier(('Modification de ' if c.get('ancien') else 'Ajout de ') + str(c.get('nom')), f)


@app.post('/api/nom/supprimer')
def nom_supprimer():
    n = str(corps().get('nom'))
    return modifier(f'Suppression de {n}', lambda x: {'a': N.sur_manuel(x['a'], lambda t: R.supprimer_nom(t, n))})


@app.post('/api/ptr')
def ptr():
    """ips : toutes les adresses du nom, IPv4 et IPv6 ; ancien : {nom, ips} qu'elles remplacent. Sans ips : suppression."""
    c = corps()
    ancien, ips = c.get('ancien') or {}, c.get('ips') or []
    if not isinstance(ancien, dict) or ancien and not (isinstance(ancien.get('nom'), str) and isinstance(ancien.get('ips'), list)):
        raise Refus('Demande invalide')
    retires = ancien.get('ips') or []
    if not ips and not retires:
        raise Refus('Adresse IP manquante')
    if len(ips) + len(retires) > 100:
        raise Refus('Demande invalide')
    action = f"Résolution inverse {', '.join(ips)} → {c.get('nom')}" if ips else f"Suppression de la résolution inverse {', '.join(retires)}"
    return modifier(action, lambda x: {'a': N.sur_manuel(x['a'], lambda t: R.definir_inverse(t, [{'ip': i, 'nom': ancien['nom']} for i in retires], c.get('nom'), ips))})


@app.post('/api/zone')
def zone():
    c = corps()

    def f(x):
        y = {**x, 'zones': R.definir_zone(x['zones'], c.get('ancien'), c.get('nom'), c.get('adresses') or [],
                                          bool(c.get('sans_dnssec')), bool(c.get('prive')), bool(c.get('secours')))}
        verifier_conflit(y)
        return y
    return modifier(('Modification' if c.get('ancien') else 'Ajout') + f" de la redirection {c.get('nom')}", f)


@app.post('/api/zone/supprimer')
def zone_supprimer():
    n = str(corps().get('nom'))
    return modifier(f'Suppression de la redirection {n}', lambda x: {'zones': R.supprimer_zone(x['zones'], n)})


@app.post('/api/reseau')
def reseau():
    c = corps()
    return modifier(('Modification' if c.get('ancien') else 'Ajout') + f" du réseau {c.get('reseau')}", lambda x: {
        'reseaux': R.definir_reseau(x['reseaux'], c.get('ancien'), c.get('reseau'), str(c.get('action')), c.get('nom') or '')})


@app.post('/api/reseau/supprimer')
def reseau_supprimer():
    n = str(corps().get('reseau'))
    return modifier(f'Suppression du réseau {n}', lambda x: {'reseaux': R.supprimer_reseau(x['reseaux'], n)})


@app.post('/api/fichier')
def fichier():
    c = corps()

    def f(x):
        if hashlib.sha256(x['a'].encode('utf-8', 'surrogateescape')).hexdigest() != c.get('sha'):
            raise Refus('Le fichier a changé depuis son ouverture : rechargez la page')
        y = {**x, 'a': R.controler_fichier(str(c.get('texte', '')))}
        verifier_conflit(y)
        return y
    return modifier('Édition directe de a-records.conf', f)


@app.post('/api/blocage')
def blocage():
    """liste : 'bloques' ou 'exceptions' ; ajouter / retirer : domaines."""
    c = corps()
    if c.get('liste') not in ('bloques', 'exceptions'):
        raise Refus('Demande invalide')
    plus = [R.cle(R.nom_valide(re.sub(r'^(https?://)?(\*\.)?', '', str(d).strip(), flags=re.I).split('/')[0])) for d in c.get('ajouter') or []]
    moins = {R.cle(str(d)) for d in c.get('retirer') or []}
    if not plus and not moins:
        raise Refus('Indiquez au moins un domaine')

    def f(x):
        l = dict(zip(('bloques', 'exceptions'), map(set, R.lire_blocs(x['manuel']))))
        autre = 'exceptions' if c['liste'] == 'bloques' else 'bloques'
        l[autre] -= set(plus)
        l[c['liste']] = (l[c['liste']] | set(plus)) - moins
        y = {**x, 'manuel': R.ecrire_blocs(l['bloques'], l['exceptions'])}
        verifier_conflit(y)
        return y
    noms, bloque = plus or sorted(moins), c['liste'] == 'bloques'
    debut = ('Blocage : ' if bloque else 'Exception : ') if plus else ('Blocage retiré : ' if bloque else 'Exception retirée : ')
    return modifier(debut + ', '.join(noms[:3]) + (f' et {len(noms) - 3} autres' if len(noms) > 3 else ''), f)


@app.get('/api/catalogue')
def catalogue():
    deja = {s['url'] for s in sources()}
    return jsonify([{'id': k, 'groupe': g_, 'nom': nom, 'url': url, 'nombre': n, 'texte': texte, 'deja': url in deja} for k, (g_, nom, url, n, texte) in L.CATALOGUE.items()])


@app.post('/api/pause')
def pause():
    """minutes : duree de la pause, ou 0 pour bloquer a nouveau tout de suite."""
    m = corps().get('minutes')
    if isinstance(m, bool) or m not in (0, *DUREES):
        raise Refus('Demande invalide')
    with VERROU:
        ecrire_json('pause.json', {'fin': time.time() + 60 * m if m else 0})
        if not m:
            res = terminer_pause()
        else:
            res, change = regler_pause()
            ok = any(x['ok'] for x in res)
            ecrire_json('pause.json', {'fin': time.time() + 60 * m if ok else 0})
            if change:
                historiser(f'Blocage en pause pour {m} minutes', change, res)
        REVEIL_PAUSE.set()
        if not any(x['ok'] for x in res):
            raise Refus(' ; '.join(f"{x['serveur']} : {x['message']}" for x in res))
        return jsonify(resultats=res)


def nouvelle_source(url, nom):
    if any(s['url'] == url for s in sources()):
        raise Refus('Cette liste est déjà présente')
    s = {'id': secrets.token_hex(6), 'nom': nom, 'url': url, 'active': True, 'nombre': 0, 'date': '', 'erreur': '', 'public': g.moi['role'] != 'admin'}
    return s


def telecharger_neuve(s):
    """-> '' ou la cause de l'echec."""
    try:
        s['nombre'] = telecharger(s)
        s['date'] = datetime.datetime.now().isoformat(timespec='seconds')
        return ''
    except Refus as e:
        return str(e)
    except Exception as e:
        return 'Téléchargement impossible' + ('' if s['public'] else f' : {e}')


@app.post('/api/sources')
def source():
    """url et nom : s'abonner ; ajouter : listes du catalogue ; id, avec active ou supprimer : changer un abonnement."""
    c = corps()
    bases()                               # inutile de telecharger si rien ne peut etre applique
    neuves = []
    if c.get('url'):
        url = str(c['url']).strip()
        if not re.fullmatch(r'https?://[^\s"\']{3,500}', url):
            raise Refus('Adresse invalide : elle doit commencer par https://')
        neuves = [nouvelle_source(url, str(c.get('nom') or '').strip()[:60] or url.split('/')[2])]
    elif c.get('ajouter'):
        if not set(c['ajouter']) <= set(L.CATALOGUE):
            raise Refus('Liste introuvable')
        neuves = [nouvelle_source(L.CATALOGUE[k][2], L.CATALOGUE[k][1]) for k in dict.fromkeys(c['ajouter'])]
    rates = [(s, e) for s, e in zip(neuves, POOL_LENT.map(telecharger_neuve, neuves)) if e]
    if rates:                             # tout ou rien
        for s in neuves:
            effacer_cache(s)
        raise Refus(rates[0][1] if len(neuves) == 1 else ' ; '.join(f"{s['nom']} : {e}" for s, e in rates))
    with VERROU:
        avant = sources()
        src = [dict(s) for s in avant]
        s = None if neuves else next((s for s in src if s['id'] == c.get('id')), None)
        if not neuves and not s:
            raise Refus('Liste introuvable')
        if neuves:
            src += neuves
            action = f"Ajout de la liste {neuves[0]['nom']}" if len(neuves) == 1 else f"Ajout des listes {', '.join(x['nom'] for x in neuves)}"
        elif c.get('supprimer'):
            src.remove(s)
            action = f"Suppression de la liste {s['nom']}"
        else:
            s['active'] = bool(c.get('active'))
            action = f"Liste {s['nom']} {'activée' if s['active'] else 'désactivée'}"
        ecrire_json('sources.json', src)
        try:
            res = appliquer_listes(action)
        except Refus:
            ecrire_json('sources.json', avant)
            for x in neuves:
                effacer_cache(x)
            raise
        if c.get('supprimer') and not neuves:
            effacer_cache(s)
        return jsonify(resultats=res)


@app.post('/api/sources/actualiser')
def sources_actualiser():
    bases()
    src = actualiser()
    with VERROU:
        res = appliquer_listes('Mise à jour des listes')
        res += [{'serveur': s['nom'], 'ok': False, 'message': s['erreur']} for s in src if s['active'] and s['erreur']]
        return jsonify(resultats=res)


@app.post('/api/synchroniser')
def synchroniser():
    n = corps().get('source')
    with VERROU:
        tous = lire_tous()
        if n not in tous or not tous[n]['ok']:
            raise Refus('Serveur source injoignable')
        for m, x in tous.items():
            if m != n and x['ok'] and x['f']['contenu'] != tous[n]['f']['contenu']:
                historiser(f'Version de {m} avant synchronisation', x['f'], [])
        return jsonify(resultats=pousser(tous, tous[n]['f'], f'Synchronisation depuis {n}', [m for m in tous if m != n]))


@app.get('/api/tester')
def tester():
    q = request.args.get('nom', '').strip()
    try:
        ip = R.ip_valide(q)
        demandes = [(dns.reversename.from_address(ip), 'PTR')]
        q = ip
    except Refus:
        ip = None
        q = R.nom_valide(q, point=False)
        demandes = [(q, 'A'), (q, 'AAAA')]
    srv = SERVEURS

    def un(a):
        nom, (d, t) = a
        try:
            hote = srv[nom]['hote']
            if not R.est_ip(hote):
                hote = socket.getaddrinfo(hote, None)[0][4][0]
            r = dns.query.udp_with_fallback(dns.message.make_query(d, t, use_edns=0, payload=1232), hote, 4, PORT_DNS)[0]
            return {'type': t, 'code': dns.rcode.to_text(r.rcode()), 'valeurs': [x.to_text() for s in r.answer for x in s]}
        except (dns.exception.DNSException, OSError) as e:
            return {'type': t, 'code': 'PAS DE RÉPONSE', 'valeurs': [], 'erreur': type(e).__name__}
    paires = [(n, d) for n in srv for d in demandes]
    rep = list(POOL.map(un, paires))
    origine = {'genre': 'public', 'texte': 'Résolu normalement (ni local, ni bloqué)'}
    ok = [x['f'] for x in lire_tous().values() if x['ok']]
    zones = {z['nom']: z for z in R.lire_zones(ok[0]['zones'])} if ok else {}
    if ok and not ip:
        f = ok[0]
        locaux = {R.cle(n['nom']): n for n in R.analyser(f['a'])['noms']}
        b, e = map(set, R.lire_blocs(f['manuel']))
        l = set(R.lire_blocs(f['listes'])[0])
        pause = f.get('pause')
        for p in R.parents(q):          # la zone la plus precise l'emporte
            if p in locaux and (p == R.cle(q) or locaux[p]['type'] == 'redirect'):
                origine = {'genre': 'local', 'texte': f'Nom local ({p})'}
            elif p in e:
                origine = {'genre': 'exception', 'texte': f'Jamais bloqué, grâce à l\'exception {p}'}
            elif p in b:
                origine = {'genre': 'bloque', 'texte': f'Bloqué à la main ({p})'}
            elif p in l:
                src = [s['nom'] for s in sources() if s['active'] and set(R.parents(p)) & cache(s)]
                origine = {'genre': 'bloque', 'texte': f"Bloqué par la liste {', '.join(src) or 'automatique'} ({p})"}
            elif p in zones:
                origine = {'genre': 'redirige', 'texte': f"Demandé à {', '.join(zones[p]['adresses'])} (zone {p})"}
            else:
                continue
            break
        if pause and origine['genre'] == 'bloque':
            origine = {'genre': 'public', 'texte': 'Blocage en pause : ce nom sera de nouveau bloqué ensuite'}
    elif ip:
        z = next((zones[p] for p in R.parents(demandes[0][0].to_text()) if p in zones), None)
        origine = {'genre': 'inverse', 'texte': 'Résolution inverse' + (f", demandée à {', '.join(z['adresses'])}" if z else '')}
    return jsonify(nom=q, origine=origine, serveurs=[{'nom': n, 'reponses': [r for (m, _), r in zip(paires, rep) if m == n]} for n in srv])


@app.get('/api/historique')
def historique():
    r = []
    for f in sorted((DATA / 'historique').glob('*.json'), reverse=True)[:100]:
        x = lire_version(f)
        if x:
            r.append({'id': f.stem, 'date': x['date'], 'action': x['action'], 'par': x.get('par', ''), 'resultat': x['resultat']})
    return jsonify(r)


def version(i):
    v = lire_version(DATA / 'historique' / f'{i}.json') if re.fullmatch(r'\d{8}-\d{6}-\d{6}', str(i)) else None
    if not v:
        raise Refus('Version introuvable')
    return v


@app.get('/api/historique/<i>')
def historique_diff(i):
    v = version(i)
    f = next(iter(reference(lire_tous()).values()))
    d = []
    for k in SUIVIS:
        d += list(difflib.unified_diff(f[k].splitlines(), v.get(k, f[k]).splitlines(), f'actuel : {FICHIERS[k]}', f'version choisie : {FICHIERS[k]}', lineterm='', n=1))
    return jsonify(diff=[l.encode('utf-8', 'replace').decode() for l in d])


@app.post('/api/historique/<i>')
def historique_restaurer(i):
    v = version(i)
    return modifier(f"Retour à la version du {v['date'].replace('T', ' à ')}", lambda x: {k: v[k] for k in SUIVIS if k in v})


MODELES = {}                              # jeton -> (expiration, contenu)


@app.post('/api/modele')
def modele():
    """Prepare la commande qui relie un serveur en lui donnant les reglages d'un autre."""
    c = corps()
    source, cible = c.get('source'), SERVEURS.get(c.get('cible'))
    if not cible or source not in SERVEURS or source == c.get('cible'):
        raise Refus('Serveur inconnu')
    try:
        contenu = ssh(source, 'modele')
    except Rejet as e:
        raise Refus(f'Mettez d\'abord à jour l\'agent de {source} : relancez-y la commande de la page Réglages' if 'Commande refusee' in str(e) else f'{source} : {e}') from e
    except Injoignable as e:
        raise Refus(f'{source} est injoignable : {e}') from e
    if not 0 < len(contenu) < 20_000_000:
        raise Refus(f'Réglages de {source} illisibles')
    t = time.time()
    for k in [k for k, (fin, _) in list(MODELES.items()) if fin < t] + list(MODELES)[:-9]:
        MODELES.pop(k, None)
    jeton = secrets.token_urlsafe(24)
    MODELES[jeton] = (t + 1800, contenu)
    cible = cible['hote'] if R.est_ip(cible['hote']) else '-'
    return jsonify(commande=f'{commande() if IP_DOCKER else commande() + " " + chr(34) * 2} http://{adresse_web()}/modele/{jeton} {hashlib.sha256(contenu).hexdigest()} {cible}')


@app.get('/modele/<jeton>')
def modele_telecharger(jeton):
    """Sans session : lu par setup.sh. Jeton de 192 bits, valable 30 minutes ; setup.sh verifie l'empreinte."""
    fin, contenu = MODELES.get(jeton, (0, b''))
    if fin < time.time():
        return Response('Lien expiré\n', 404, mimetype='text/plain')
    return Response(contenu, mimetype='application/gzip')


@functools.cache
def liaison():
    """Archive des scripts a lancer sur les serveurs : ceux de cette version, et toujours la meme
    au bit pres, pour que l'empreinte de la commande affichee reste valable."""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w', format=tarfile.USTAR_FORMAT) as t:
        for nom in ('importer.awk', 'keabound-gui-agent', 'keabound-gui-dhcp-agent', 'keabound-gui-kea', 'setup-dhcp.sh', 'setup.sh'):
            c = (AGENTS / nom).read_bytes()
            i = tarfile.TarInfo(nom)
            i.size = len(c)
            t.addfile(i, io.BytesIO(c))
    return b.getvalue()


@app.get('/liaison.tar')
def liaison_telecharger():
    """Sans session : scripts publics, lus par la commande affichee, qui en verifie l'empreinte."""
    return Response(liaison(), mimetype='application/x-tar')


def adresse_web():
    """Adresse de l'interface, vue des serveurs. Elle finit dans une commande : rien d'autre qu'un hote et un port."""
    if IP_DOCKER:
        return f"{f'[{IP_DOCKER}]' if ':' in IP_DOCKER else IP_DOCKER}:{PORT_WEB}"
    if has_request_context() and re.fullmatch(r'[A-Za-z0-9.-]+(:\d+)?|\[[0-9A-Fa-f:.]+\](:\d+)?', request.host):
        return request.host
    return f'ADRESSE_DU_SERVEUR_DOCKER:{PORT_WEB}'


def commande(script='setup.sh'):
    """Commande a coller, en root, sur chaque serveur Unbound (ou sur le serveur DHCP)."""
    cle = CLE.with_suffix('.pub').read_text().strip()
    return (f'd=$(mktemp -d) && curl -fsSo $d/l.tar http://{adresse_web()}/liaison.tar && echo "{hashlib.sha256(liaison()).hexdigest()}  $d/l.tar" | sha256sum -c --quiet '
            f'&& tar -xf $d/l.tar -C $d && bash $d/{script} "{cle}" {IP_DOCKER}').strip()


def etat_agents():
    """-> {'serveurs': {nom: etat}, 'dhcp': etat ou None, 'dhcp_secours': etat ou None} ; etat : 'ok', 'ancien' ou 'injoignable'.
    Chaque agent donne son empreinte, comparee a celle du script fourni avec cette version."""
    def attendue(*noms):
        return [hashlib.sha256((AGENTS / n).read_bytes()).hexdigest() for n in noms]

    def un(s, compte, *possibles):
        try:
            if ssh_vers(s, compte, 'version').decode('ascii', 'replace').split() not in possibles:
                return 'ancien'
            quitter_lancien_nom(s, compte)
            return 'ok'
        except Rejet as e:
            return 'ancien' if 'Commande refusee' in str(e) else 'injoignable'
        except Injoignable:
            return 'injoignable'
    srv = SERVEURS
    dhcp = {k: POOL.submit(un, d, 'keaboundgui-dhcp', attendue('keabound-gui-dhcp-agent'), attendue('keabound-gui-dhcp-agent', 'keabound-gui-kea')) if d else None
            for k, d in (('dhcp', lire_json('dhcp.json', None)), ('dhcp_secours', lire_json('dhcp_secours.json', None)))}
    r = dict(zip(srv, POOL.map(lambda s: un(s, 'keaboundgui', attendue('keabound-gui-agent')), srv.values())))
    return {'serveurs': r, **{k: d.result() if d else None for k, d in dhcp.items()}}


@app.get('/api/agents')
def agents():
    return jsonify(**etat_agents(), commande_dhcp=commande('setup-dhcp.sh'), https=alerte_https(), version=nouvelle_version(), commande_maj=COMMANDE_MAJ)


PAQUET = re.compile(r'paquet=([a-z0-9][a-z0-9.+-]{1,80}) ([\w.+:~-]{1,80}) ([\w.+:~-]{1,80}) (securite|normale|-) (libre|retenu)', re.A)
LISTES_VIEILLES = 7 * 86400


def lire_paquets(texte, maintenant):
    """Reponse d'un agent -> etat : ok, disponible, vieux (listes trop anciennes pour conclure) ou inconnu (ni apt, ni apk)."""
    outil = next((o for o in ('apt', 'apk') if f'{o}=oui' in texte.splitlines()), '')
    if not outil:
        return {'etat': 'inconnu', 'maj': [], 'lu': 0}
    paquets = [m.groups() for l in texte.splitlines() if (m := PAQUET.fullmatch(l))]
    m = re.search(r'^listes=(\d{1,12})$', texte, re.M | re.A)
    lu = int(m[1]) if m else 0
    maj = [{'nom': n, 'avant': a, 'apres': b, 'securite': g == 'securite', 'retenu': r == 'retenu'} for n, a, b, g, r in paquets if g != '-']
    return {'etat': 'inconnu' if not paquets else 'disponible' if maj else 'vieux' if maintenant - lu > LISTES_VIEILLES else 'ok', 'maj': maj, 'lu': lu, 'outil': outil}


@app.get('/api/paquets')
def paquets():
    """Mises a jour d'Unbound et du DHCP proposees par les depots de chaque serveur. L'interface previent, elle n'installe rien."""
    def un(x):
        s, compte = x
        try:
            return lire_paquets(ssh_vers(s, compte, 'paquets').decode('ascii', 'replace'), time.time())
        except Rejet as e:
            return {'etat': 'ancien' if 'Commande refusee' in str(e) else 'inconnu', 'maj': [], 'lu': 0}
        except Injoignable:
            return {'etat': 'injoignable', 'maj': [], 'lu': 0}
    tous = {('serveurs', n): (s, 'keaboundgui') for n, s in SERVEURS.items()}
    tous.update({('dhcp', k): (s, 'keaboundgui-dhcp') for k in ('dhcp', 'dhcp_secours') if (s := lire_json(f'{k}.json', None))})
    r = {'serveurs': {}, 'dhcp': None, 'dhcp_secours': None}
    for (genre, n), e in zip(tous, POOL.map(un, tous.values())):
        if genre == 'serveurs':
            r['serveurs'][n] = e
        else:
            r[n] = e
    return jsonify(r)


def commande_agents():
    """python app.py agents : ce qu'il reste a lancer sur les serveurs, affiche a la fin de install.sh."""
    global SERVEURS
    SERVEURS = lire_json('serveurs.json', None) or serveurs_env()
    e = etat_agents()
    anciens, absents = ([n for n, x in e['serveurs'].items() if x == quoi] for quoi in ('ancien', 'injoignable'))
    if anciens:
        print(f"ATTENTION : l'agent n'est pas à jour sur {', '.join(anciens)}.")
    if absents:
        print(f"Pas encore relié, ou injoignable : {', '.join(absents)}.")
    if anciens or absents:
        print(f"\nLancez cette commande en root sur {'ce serveur' if len(anciens + absents) == 1 else 'chacun de ces serveurs'} :\n\n{commande()}")
    else:
        print('Agents à jour : rien à faire sur vos serveurs Unbound.')
    noms = {'dhcp': 'serveur DHCP', 'dhcp_secours': 'serveur DHCP de secours'}
    vieux = [n for k, n in noms.items() if e[k] == 'ancien']
    if vieux:
        print(f"\nATTENTION : l'agent du {' et du '.join(vieux)} n'est pas à jour. Lancez-y cette commande en root :\n\n{commande('setup-dhcp.sh')}")
    for k, n in noms.items():
        if e[k] and e[k] != 'ancien':
            print(f'{n[0].upper()}{n[1:]} : ' + ('agent à jour.' if e[k] == 'ok' else 'injoignable, agent non vérifié.'))


# ---------- statistiques ----------

COMPTEURS = {'requetes': 'total.num.queries', 'cache': 'total.num.cachehits', 'expirees': 'total.num.expired', 'prechargees': 'total.num.prefetch',
             'nxdomain': 'num.answer.rcode.NXDOMAIN', 'servfail': 'num.answer.rcode.SERVFAIL', 'refusees': 'num.answer.rcode.REFUSED'}
DERNIERES = {}                            # derniere lecture de chaque serveur : (heure, valeurs)


VERROU_BASE = threading.Lock()


def base():
    b = sqlite3.connect(DATA / 'stats.db', timeout=10)
    b.execute('CREATE TABLE IF NOT EXISTS mesures (serveur TEXT, ts INTEGER, valeurs TEXT, PRIMARY KEY (serveur, ts)) WITHOUT ROWID')
    b.execute('PRAGMA secure_delete = ON')
    b.execute('CREATE TABLE IF NOT EXISTS sites (heure INTEGER, site TEXT, appareil TEXT, n INTEGER, bloques INTEGER, PRIMARY KEY (heure, site, appareil)) WITHOUT ROWID')
    if len(b.execute('PRAGMA table_info(sites)').fetchall()) == 5:      # avant 2026.12.9
        with VERROU_BASE:
            for c in {'inexistants', 'pannes'} - {x[1] for x in b.execute('PRAGMA table_info(sites)')}:
                b.execute(f'ALTER TABLE sites ADD COLUMN {c} INTEGER NOT NULL DEFAULT 0')
    b.execute('CREATE TABLE IF NOT EXISTS curseurs (serveur TEXT PRIMARY KEY, curseur TEXT)')
    b.execute('CREATE TABLE IF NOT EXISTS pays (site TEXT PRIMARY KEY, pays TEXT, ts INTEGER) WITHOUT ROWID')
    return b


def difference(avant, v):
    """Ce qui s'est ajoute depuis 'avant'. Les compteurs repartent de zero quand Unbound redemarre ou se recharge."""
    if any(v.get(c, 0) < avant.get(c, 0) for c in ('total.num.queries', 'total.num.cachehits', 'total.num.cachemiss')):
        avant = {}
    d = {k: max(0, v.get(c, 0) - avant.get(c, 0)) for k, c in COMPTEURS.items()}
    d['manquees'] = max(0, v.get('total.num.cachemiss', 0) - avant.get('total.num.cachemiss', 0))
    d['duree'] = v.get('total.recursion.time.avg', 0)
    if 'num.answer.secure' in v:          # absent sans extended-statistics, ou avec un ancien agent
        d['dnssec'] = [max(0, v.get(c, 0) - avant.get(c, 0)) for c in ('num.answer.secure', 'num.answer.bogus')]
    d['types'] = {c[15:]: n - avant.get(c, 0) for c, n in v.items() if c.startswith('num.query.type.') and n > avant.get(c, 0)}
    return d


def mesurer():
    def un(nom):
        try:
            l = ssh(nom, 'stats').decode(errors='replace').splitlines()
            return {k: float(x) for k, _, x in (i.partition('=') for i in l) if re.fullmatch(r'[\w.-]+', k) and math.isfinite(float(x))}
        except (Injoignable, Rejet, ValueError):
            return {}
    ts, lignes, noms = int(time.time()), [], list(SERVEURS)
    for nom, v in zip(noms, POOL.map(un, noms)):
        if 'total.num.queries' not in v:
            DERNIERES.pop(nom, None)
            continue
        t, avant = DERNIERES.get(nom, (0, None))
        if avant is not None and ts - t < 3 * max(MESURE, 1) * 60 + 60:
            lignes.append((nom, ts, json.dumps({**difference(avant, v), 'secondes': ts - t})))
        DERNIERES[nom] = (ts, v)
    with contextlib.closing(base()) as b, b:
        b.executemany('INSERT OR REPLACE INTO mesures VALUES (?, ?, ?)', lignes)
        b.execute('DELETE FROM mesures WHERE ts < ?', (ts - 90 * 86400,))


# ---------- sites demandes (journal d'Unbound) ----------

MODES = ('non', 'sites', 'appareils')
ANCIENS = set()                           # serveurs dont l'agent ne releve pas encore les echecs
ETATS = {}                                # serveur -> 'ok' ou la raison de l'absence
VERROU_SITES = threading.Lock()


def reglages():
    return {'mode': 'non', 'jours': 7, 'pays': False, **lire_json('journal.json', {})}


AJOUT = '''INSERT INTO sites (heure, site, appareil, n, bloques, inexistants, pannes) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET
    n = n + excluded.n, bloques = bloques + excluded.bloques, inexistants = inexistants + excluded.inexistants, pannes = pannes + excluded.pannes'''


def relever_sites():
    """Ajoute les demandes faites depuis le dernier releve. Rien n'est lu si le mode est « non »."""
    with VERROU_SITES:
        r = reglages()
        if r['mode'] == 'non':
            return
        with contextlib.closing(base()) as b:
            curseurs = dict(b.execute('SELECT serveur, curseur FROM curseurs'))

        def un(nom):
            try:
                return ssh(nom, f"journal {r['mode']} {curseurs.get(nom, '-')}").decode('ascii', 'replace').splitlines()
            except (Injoignable, Rejet) as e:
                return ['etat=' + ('ancien' if 'Commande refusee' in str(e) else 'injoignable')]
        heure, noms = int(time.time()) // 3600 * 3600, list(SERVEURS)
        with contextlib.closing(base()) as b, b:
            for nom, l in zip(noms, POOL.map(un, noms)):
                v = dict(x.split('=', 1) for x in l[:2] if '=' in x and '\t' not in x)
                ETATS[nom] = v.get('etat', 'injoignable')
                if ETATS[nom] != 'ok' or not v.get('curseur'):
                    continue
                lignes = [x.split('\t') for x in l[2:]]
                if any(len(x) == 4 for x in lignes):       # agent d'avant 2026.12.9
                    ANCIENS.add(nom)
                    lignes = [[*x[:2], '0', '0', *x[2:]] for x in lignes if len(x) == 4]
                elif lignes:
                    ANCIENS.discard(nom)
                b.executemany(AJOUT, [(heure, x[4][:253], x[5] if r['mode'] == 'appareils' and R.est_ip(x[5]) else '', *map(int, x[:4]))
                                      for x in lignes if len(x) == 6 and all(re.fullmatch(r'[0-9]{1,15}', i) for i in x[:4])])
                b.execute('INSERT OR REPLACE INTO curseurs VALUES (?, ?)', (nom, v['curseur']))
            b.execute('DELETE FROM sites WHERE heure < ?', (heure - r['jours'] * 86400,))
            # Un appareil peut demander sans fin des noms au hasard : les moins demandes partent en premier
            if (trop := b.execute('SELECT COUNT(*) FROM sites').fetchone()[0] - SITES_MAX) > 0:
                b.execute('DELETE FROM sites WHERE (heure, site, appareil) IN (SELECT heure, site, appareil FROM sites ORDER BY n, heure LIMIT ?)', (trop,))


BASE_PAYS = {'date': 0, 'base': None}
ERREUR_PAYS = {'texte': ''}


def maj_pays():
    brut = recuperer(P.URL)
    if hashlib.sha256(brut).hexdigest() not in recuperer(P.EMPREINTE).decode('ascii', 'replace'):
        raise Refus('Base des pays altérée ou en cours de mise à jour : réessayez plus tard')
    texte = brut.decode('ascii', 'replace')
    P.Base(texte)                         # refuse une base illisible avant de remplacer l'ancienne
    ecrire('pays.csv', texte)


def base_pays():
    f = DATA / 'pays.csv'
    if BASE_PAYS['date'] != f.stat().st_mtime:
        BASE_PAYS.update(base=P.Base(f.read_text()), date=f.stat().st_mtime)
    return BASE_PAYS['base']


def relever_pays():
    """Cherche le pays des sites pas encore connus, les plus demandes d'abord. L'adresse est
    demandee a vos serveurs Unbound, en majuscules : l'agent ignore ces questions."""
    if not reglages()['pays'] or reglages()['mode'] == 'non':
        return
    t = int(time.time())
    with contextlib.closing(base()) as b:
        sites = [s for s, _ in b.execute("""SELECT s.site, SUM(s.n - s.bloques) v FROM sites s LEFT JOIN pays p ON p.site = s.site
            WHERE p.ts IS NULL OR p.ts < ? GROUP BY s.site HAVING v > 0 ORDER BY v DESC LIMIT 500""", (t - 30 * 86400,))]
    sites = [s for s in sites if re.search('[a-z]', s)]
    if not sites:
        return
    b_pays, hotes = base_pays(), [s['hote'] for s in SERVEURS.values() if R.est_ip(s['hote'])]

    def demander(site):
        """-> (code, reussi) ; code vide si aucun serveur ne repond"""
        for h in hotes:
            try:
                r = dns.query.udp(dns.message.make_query(site.upper(), 'A'), h, 3, PORT_DNS)
            except (dns.exception.DNSException, OSError, UnicodeError, ValueError):
                continue
            if r.rcode() == dns.rcode.REFUSED:
                continue
            ips = [x.address for s in r.answer for x in s if x.rdtype == dns.rdatatype.A]
            return (b_pays.pays(ips[0]), True) if ips else ('ZZ', False)
        return '', False
    ERREUR_PAYS['texte'] = ''
    if not any(demander(s)[0] for s in sites[:3]):
        ERREUR_PAYS['texte'] = 'Vos serveurs DNS ne répondent pas à l\'interface : autorisez l\'adresse du serveur Docker dans Réglages, page Accès.'
        return
    # Sans reponse ou sans adresse : nouvel essai le lendemain
    lignes = [(s, c or 'ZZ', t if ok else t - 29 * 86400) for s, (c, ok) in zip(sites, POOL_LENT.map(demander, sites))]
    with VERROU_SITES, contextlib.closing(base()) as b, b:
        if reglages()['pays']:
            b.executemany('INSERT OR REPLACE INTO pays VALUES (?, ?, ?)', lignes)
            b.execute('DELETE FROM pays WHERE site NOT IN (SELECT site FROM sites)')


@app.get('/api/interface')
def interface():
    x = reglage_interface()
    return jsonify(langue=x['langue'], auto=x['auto'], verifie=x['verifie'], version=VERSION, nouvelle=nouvelle_version(), commande_maj=COMMANDE_MAJ, sauvegarde=lire_json('derniere-sauvegarde.json', ''))


@app.post('/api/interface')
def interface_agir():
    c = corps()
    if c.get('verifier'):
        chercher_version()
        return interface()
    if 'langue' in c and c['langue'] not in ('', 'fr', 'en'):
        raise Refus('Demande invalide')
    with VERROU:
        x = reglage_interface()
        ecrire_json('interface.json', {**x, 'langue': c.get('langue', x['langue']), 'auto': bool(c.get('auto', x['auto']))})
    return interface()


# ---------- sauvegarde et restauration ----------

def sauvegarder_vers(mdp):
    d = datetime.datetime.now().isoformat(timespec='seconds')
    with VERROU, VERROU_COMPTES:
        x = S.creer(DATA, mdp, VERSION, d, SERVEURS)
    ecrire_json('derniere-sauvegarde.json', d)
    return x


@app.post('/api/sauvegarde')
def sauvegarder():
    """actuel : mot de passe du compte ; code : celui qui protegera le fichier."""
    c = corps()
    if non := essai_mdp(g.moi['nom'], str(c.get('actuel', ''))):
        return non
    x = sauvegarder_vers(str(c.get('code', '')))
    noter(f"{g.moi['nom']} a téléchargé une sauvegarde depuis {request.remote_addr}")
    return jsonify(nom=f'keabound-gui-{datetime.date.today()}.sauvegarde', fichier=base64.b64encode(x).decode())


@app.post('/api/restauration')
def restaurer():
    """Remplace comptes, reglages, historique et cles par ceux de la sauvegarde, puis relance l'interface."""
    c = corps()
    if non := essai_mdp(g.moi['nom'], str(c.get('actuel', ''))):
        return non
    try:
        brut = base64.b64decode(str(c.get('fichier', '')), validate=True)
    except ValueError:
        raise Refus('Ce fichier n\'est pas une sauvegarde de l\'interface') from None
    m, fichiers = S.ouvrir(brut, str(c.get('code', '')), VERSION)
    try:
        serveurs = dict(serveur_valide(n, s['hote'], s['port']) for n, s in json.loads(fichiers['serveurs.json']).items())
        if not serveurs or not fichiers['motdepasse'].startswith(b'scrypt:'):
            raise ValueError
    except (Refus, ValueError, KeyError, TypeError, AttributeError):
        raise Refus('Sauvegarde incomplète ou illisible') from None
    if 'https.json' in fichiers and not request.is_secure:      # autre machine : ne pas envoyer tout le monde vers une adresse qui n'y repond peut-etre pas
        fichiers['https.json'] = json.dumps({**json.loads(fichiers['https.json']), 'redirige': False}, ensure_ascii=False).encode()
    noter(f"{g.moi['nom']} a restauré la sauvegarde du {m['date']} depuis {request.remote_addr}")
    threading.Timer(1, remplacer_donnees, (fichiers,)).start()      # laisse partir la reponse
    return jsonify(date=m['date'], comptes=[PRINCIPAL, *sorted(json.loads(fichiers.get('utilisateurs.json', b'{}')))])


def remplacer_donnees(fichiers):
    with VERROU, VERROU_COMPTES:
        prets = DATA / '.restauration'
        shutil.rmtree(prets, ignore_errors=True)
        for nom, c in fichiers.items():
            f = prets / nom
            f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(os.open(f, os.O_WRONLY | os.O_CREAT, 0o600), 'wb') as s:
                s.write(c)
                s.flush()
                os.fsync(s.fileno())
        for f in [DATA / n for n in S.SIMPLES] + list((DATA / 'historique').glob('*.json')) + list((DATA / 'listes').glob('*.txt')):
            if str(f.relative_to(DATA)) not in fichiers:
                f.unlink(missing_ok=True)
        for nom in fichiers:
            (DATA / nom).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.replace(prets / nom, DATA / nom)
        shutil.rmtree(prets, ignore_errors=True)
        ecrire('secret', secrets.token_hex(32))      # ferme toutes les sessions
        relancer()


def relancer():
    print('Sauvegarde restaurée : redémarrage', flush=True)
    os.execv(sys.executable, [sys.executable, *sys.argv])


@app.get('/api/racine')
def racine():
    return jsonify(reglage_racine())


@app.post('/api/racine')
def racine_agir():
    c = corps()
    if 'auto' in c:
        with VERROU:
            ecrire_json('racine.json', {**reglage_racine(), 'auto': bool(c['auto'])})
        return jsonify(ok=True)
    return jsonify(resultats=maj_racine())


@app.post('/api/journal')
def journal():
    c = corps()
    mode, jours = c.get('mode'), c.get('jours')
    if mode not in MODES or not isinstance(jours, int) or not 1 <= jours <= 30:
        raise Refus('Choisissez une durée entre 1 et 30 jours')
    if mode != 'non' and not MESURE:
        raise Refus('Les relevés sont désactivés : mettez MESURE_MINUTES à 5 dans .env')
    pays = bool(c.get('pays')) and mode != 'non'
    if pays and not (DATA / 'pays.csv').exists():
        try:
            maj_pays()
        except Refus:
            raise
        except Exception as e:
            raise Refus(f'Base des pays non téléchargée : {e}') from e
    with VERROU_SITES:
        avant = reglages()
        ecrire_json('journal.json', {'mode': mode, 'jours': jours, 'pays': pays})
        with contextlib.closing(base()) as b, b:
            if not pays:
                b.execute('DELETE FROM pays')
            if mode == 'non':             # desactiver efface tout
                b.execute('DELETE FROM sites')
            elif mode == 'sites':         # oublie les appareils deja enregistres
                l = b.execute("SELECT heure, site, '', SUM(n), SUM(bloques), SUM(inexistants), SUM(pannes) FROM sites GROUP BY heure, site").fetchall()
                b.execute('DELETE FROM sites')
                b.executemany(AJOUT, l)
            if mode == 'non' or avant['mode'] == 'non':
                b.execute('DELETE FROM curseurs')   # on ne lit jamais ce qui precede l'activation
        ETATS.clear()
    relever_sites()
    if pays:
        POOL.submit(relever_pays)
    return jsonify(ok=True)


@app.get('/api/sites')
def sites():
    r = reglages()
    duree = PERIODES.get(request.args.get('periode'), PERIODES['24h'])[0]
    appareil = request.args.get('appareil', '')
    filtre, p = 'heure > ?', [int(time.time()) - duree - 3600]
    if appareil:
        filtre, p = filtre + ' AND appareil = ?', [*p, appareil]
    with contextlib.closing(base()) as b:
        if request.args.get('grouper'):
            domaines = {}
            for site, n, q in b.execute(f'SELECT site, SUM(n), SUM(bloques) FROM sites WHERE {filtre} GROUP BY site', p):
                d = domaines.setdefault(R.domaine_de(site), [0, 0, 0])
                d[0] += n
                d[1] += q
                d[2] += 1
            haut = sorted(([k, *v] for k, v in domaines.items()), key=lambda x: (-x[1], x[0]))[:20]
        else:
            haut = b.execute(f'SELECT site, SUM(n) t, SUM(bloques) FROM sites WHERE {filtre} GROUP BY site ORDER BY t DESC, site LIMIT 20', p).fetchall()
        echecs = b.execute(f'SELECT site, SUM(inexistants) i, SUM(pannes) e FROM sites WHERE {filtre} GROUP BY site HAVING i + e > 0 ORDER BY i + e DESC, site LIMIT 20', p).fetchall()
        noirs = b.execute(f'SELECT site, SUM(bloques) t FROM sites WHERE {filtre} AND bloques > 0 GROUP BY site ORDER BY t DESC, site LIMIT 20', p).fetchall()
        gens = b.execute("SELECT appareil, SUM(n) t, SUM(bloques) FROM sites WHERE heure > ? AND appareil != '' GROUP BY appareil ORDER BY t DESC LIMIT 100", p[:1]).fetchall()
    pays = {}
    if r['pays']:
        with contextlib.closing(base()) as b:
            for site, code, n in b.execute(f"""SELECT s.site, COALESCE(p.pays, '?'), SUM(s.n - s.bloques) v FROM sites s LEFT JOIN pays p ON p.site = s.site
                    WHERE {filtre} GROUP BY s.site HAVING v > 0 ORDER BY v DESC""", p):
                x = pays.setdefault(code, [code, 0, 0, []])
                x[1] += n
                x[2] += 1
                if len(x[3]) < 4:
                    x[3].append(site)
    parpays = sorted(pays.values(), key=lambda x: (x[0] in ('?', 'ZZ'), -x[1]))
    return jsonify(**{**r, 'pays': r['pays']}, parpays=parpays, erreur_pays=ERREUR_PAYS['texte'], etats=ETATS, demandes=haut, bloques=noirs, echecs=echecs, anciens=sorted(ANCIENS & set(SERVEURS)), appareils=gens, minutes=MESURE)


@app.get('/api/sites/appareils')
def sites_appareils():
    """Qui a demande ce site, et combien de fois."""
    debut = int(time.time()) - PERIODES.get(request.args.get('periode'), PERIODES['24h'])[0] - 3600
    with contextlib.closing(base()) as b:
        l = b.execute('SELECT appareil, SUM(n) t, SUM(bloques), SUM(inexistants + pannes) FROM sites WHERE heure > ? AND site = ? GROUP BY appareil ORDER BY t DESC, appareil LIMIT 100',
                      (debut, request.args.get('site', ''))).fetchall()
    return jsonify(l)


@app.get('/api/sites/domaine')
def sites_domaine():
    """Les sites d'un domaine, et les appareils qui les demandent."""
    d, appareil = request.args.get('domaine', '')[:253], request.args.get('appareil', '')
    filtre = 'heure > ? AND (site = ? OR substr(site, ?) = ?)'
    p = [int(time.time()) - PERIODES.get(request.args.get('periode'), PERIODES['24h'])[0] - 3600, d, -len(d) - 1, '.' + d]
    if appareil:
        filtre, p = filtre + ' AND appareil = ?', [*p, appareil]
    with contextlib.closing(base()) as b:
        l = b.execute(f'SELECT site, SUM(n) t, SUM(bloques) FROM sites WHERE {filtre} GROUP BY site ORDER BY t DESC, site LIMIT 20', p).fetchall()
        gens = b.execute(f"SELECT appareil, SUM(n) t, SUM(bloques) FROM sites WHERE {filtre} AND appareil != '' GROUP BY appareil ORDER BY t DESC, appareil LIMIT 100", p).fetchall()
    return jsonify(sites=l, appareils=gens)


@app.get('/api/sites/listes')
def sites_listes():
    """Ce que chaque liste a bloque, d'apres son contenu actuel."""
    debut = int(time.time()) - PERIODES.get(request.args.get('periode'), PERIODES['24h'])[0] - 3600
    with contextlib.closing(base()) as b:
        bloques = dict(b.execute('SELECT site, SUM(bloques) t FROM sites WHERE heure > ? GROUP BY site HAVING t > 0 ORDER BY t DESC LIMIT 20000', (debut,)))
    parents = {s: set(R.parents(s)) for s in bloques}
    cherches = set().union(*parents.values())
    qui = {s: set() for s in bloques}
    listes = [{'id': s['id'], 'nom': s['nom']} for s in sources() if s['active']]
    for x in listes:                      # lecture ligne a ligne : les listes peuvent etre tres longues
        f = DATA / 'listes' / (x['id'] + '.txt')
        trouves = set()
        if f.exists():
            with open(f) as t:
                trouves = {l for l in map(str.strip, t) if l in cherches}
        for s, p in parents.items():
            if p & trouves:
                qui[s].add(x['id'])
    ok = [x['f'] for x in lire_tous().values() if x['ok']]
    manuel = set(R.lire_blocs(ok[0]['manuel'])[0]) if ok else set()
    for s, p in parents.items():
        if p & manuel:
            qui[s].add('')
    for x in [*listes, *([{'id': '', 'nom': 'Domaines bloqués à la main'}] if manuel else [])]:
        siens = [s for s in bloques if x['id'] in qui[s]]
        x.update(demandes=sum(bloques[s] for s in siens), sites=len(siens), seule=sum(bloques[s] for s in siens if len(qui[s]) == 1))
        if x['id'] == '':
            listes.append(x)
    return jsonify(listes=[{k: v for k, v in x.items() if k != 'id'} for x in sorted(listes, key=lambda x: -x['demandes'])],
                   total=sum(bloques.values()), autres=sum(n for s, n in bloques.items() if not qui[s]))


def releveur():
    while True:
        try:
            mesurer()
            relever_sites()
            relever_pays()
        except Exception as e:
            print('Statistiques :', e, flush=True)
        time.sleep(MESURE * 60)


PERIODES = {'24h': (86400, 1800), '7j': (7 * 86400, 3 * 3600), '30j': (30 * 86400, 12 * 3600)}


@app.get('/api/stats')
def stats():
    duree, pas = PERIODES.get(request.args.get('periode'), PERIODES['24h'])
    fin = (int(time.time()) // pas + 1) * pas
    debut, n = fin - duree, duree // pas
    with contextlib.closing(base()) as b:
        lignes = b.execute('SELECT serveur, ts, valeurs FROM mesures WHERE ts >= ?', (debut,)).fetchall()
    r, types = {}, {}
    for nom in SERVEURS:
        r[nom] = {'nom': nom, 'courbe': [None] * n, 'total': dict.fromkeys([*COMPTEURS, 'manquees'], 0), 'duree': None}
    sommes, durees, dnssec = {}, {}, {}
    for nom, ts, v in lignes:
        if nom not in r:
            continue
        v = json.loads(v)
        for k in r[nom]['total']:
            r[nom]['total'][k] += int(v.get(k, 0))
        if 'dnssec' in v:                 # [requetes mesurees, verifiees, rejetees]
            y = dnssec.setdefault(nom, [0, 0, 0])
            y[:] = [y[0] + int(v['requetes']), y[1] + int(v['dnssec'][0]), y[2] + int(v['dnssec'][1])]
        for t, x in v['types'].items():
            types[t] = types.get(t, 0) + int(x)
        s = sommes.setdefault((nom, (ts - 1 - debut) // pas), [0, 0])
        s[0] += v['requetes']
        s[1] += v['secondes']
        d = durees.setdefault(nom, [0, 0])       # moyenne ponderee par les requetes resolues
        d[0] += v['duree'] * v['manquees']
        d[1] += v['manquees']
    for (nom, i), (q, s) in sommes.items():
        if 0 <= i < n and s:
            r[nom]['courbe'][i] = round(60 * q / s, 2)
    for nom, (d, q) in durees.items():
        r[nom]['duree'] = round(1000 * d / q, 1) if q else None
    for nom in r:
        r[nom]['dnssec'] = dnssec.get(nom)
    tries = sorted(types.items(), key=lambda x: -x[1])
    haut = tries[:7] + ([('Autres', sum(x for _, x in tries[7:]))] if len(tries) > 7 else [])
    return jsonify(debut=debut, pas=pas, serveurs=list(r.values()), types=haut, mesures=len(lignes), minutes=MESURE)


@app.get('/api/stats/activite')
def activite():
    """Requetes par heure sur 28 jours : [debut de l'heure, requetes, secondes mesurees]. Le navigateur
    en fait une moyenne par jour de la semaine, dans son fuseau horaire."""
    heures = {}
    with contextlib.closing(base()) as b:
        for nom, ts, v in b.execute('SELECT serveur, ts, valeurs FROM mesures WHERE ts > ?', (int(time.time()) - 28 * 86400,)):
            if nom not in SERVEURS:
                continue
            v = json.loads(v)
            x = heures.setdefault(int(ts - v['secondes'] / 2) // 3600 * 3600, [0, {}])
            x[0] += v['requetes']
            x[1][nom] = x[1].get(nom, 0) + v['secondes']
    return jsonify([[h, int(n), int(max(s.values()))] for h, (n, s) in sorted(heures.items())])


@app.get('/metrics')
def metriques():
    """Format Prometheus. Actif seulement si JETON_METRIQUES est defini."""
    donne = request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
    if not JETON_METRIQUES or not hmac.compare_digest(donne.encode(), JETON_METRIQUES.encode()):
        return Response('Jeton absent ou incorrect\n', 401 if JETON_METRIQUES else 404, mimetype='text/plain')
    l = ['# TYPE unbound_up gauge'] + [f'unbound_up{{server="{n}"}} {int(n in DERNIERES)}' for n in SERVEURS]
    der = {n: x for n, x in list(DERNIERES.items()) if n in SERVEURS}
    for nom, aide, c in (('queries', 'Requetes recues', 'total.num.queries'), ('cache_hits', 'Reponses du cache', 'total.num.cachehits'),
                         ('cache_misses', 'Requetes a resoudre', 'total.num.cachemiss')):
        l += [f'# HELP unbound_{nom}_total {aide}', f'# TYPE unbound_{nom}_total counter']
        l += [f'unbound_{nom}_total{{server="{n}"}} {v.get(c, 0):.0f}' for n, (_, v) in der.items()]
    l += ['# TYPE unbound_recursion_time_avg_seconds gauge']
    l += [f'unbound_recursion_time_avg_seconds{{server="{n}"}} {v.get("total.recursion.time.avg", 0)}' for n, (_, v) in der.items()]
    for nom, etiquette, p in (('answers', 'rcode', 'num.answer.rcode.'), ('query_types', 'type', 'num.query.type.')):
        l += [f'# TYPE unbound_{nom}_total counter']
        l += [f'unbound_{nom}_total{{server="{n}",{etiquette}="{c[len(p):]}"}} {x:.0f}' for n, (_, v) in der.items() for c, x in v.items() if c.startswith(p)]
    return Response('\n'.join(l) + '\n', mimetype='text/plain')


# ---------- gestion des serveurs ----------

def oublier_cle(s):
    """Retire l'empreinte SSH memorisee, pour un serveur retire, deplace ou reinstalle."""
    f = DATA / 'ssh' / 'known_hosts'
    if f.exists():
        subprocess.run(['ssh-keygen', '-R', s['hote'] if s['port'] == 22 else f"[{s['hote']}]:{s['port']}", '-f', str(f)], capture_output=True)


def changer_serveurs(neufs):
    global SERVEURS
    ecrire_json('serveurs.json', neufs)
    SERVEURS = neufs


@app.post('/api/serveur')
def serveur():
    c = corps()
    nom, v = serveur_valide(c.get('nom'), c.get('adresse'), c.get('port'))
    ancien = c.get('ancien')
    with VERROU, VERROU_SITES:
        if ancien and ancien not in SERVEURS:
            raise Refus(f'{ancien} n\'est plus dans la liste')
        if any(n.lower() == nom.lower() for n in SERVEURS if n != ancien):
            raise Refus(f'Le nom {nom} est déjà pris')
        if any(s['hote'].lower() == v['hote'].lower() and s['port'] == v['port'] for n, s in SERVEURS.items() if n != ancien):
            raise Refus('Un serveur a déjà cette adresse')
        if ancien:
            avant = SERVEURS[ancien]
            if avant != v:
                oublier_cle(avant)
                DERNIERES.pop(ancien, None)
            if ancien != nom:             # les statistiques suivent le nouveau nom
                with contextlib.closing(base()) as b, b:
                    b.execute('DELETE FROM mesures WHERE serveur = ?', (nom,))
                    b.execute('UPDATE mesures SET serveur = ? WHERE serveur = ?', (nom, ancien))
                DERNIERES.pop(ancien, None)
                ETATS.pop(ancien, None)
            if ancien != nom or avant != v:
                with contextlib.closing(base()) as b, b:
                    b.execute('DELETE FROM curseurs WHERE serveur IN (?, ?)', (ancien, nom))
            changer_serveurs({(nom if n == ancien else n): (v if n == ancien else s) for n, s in SERVEURS.items()})
        else:
            oublier_cle(v)
            changer_serveurs({**SERVEURS, nom: v})
    return jsonify(ok=True)


@app.post('/api/serveur/supprimer')
def serveur_supprimer():
    nom = corps().get('nom')
    with VERROU, VERROU_SITES:
        if nom not in SERVEURS:
            raise Refus(f'{nom} n\'est plus dans la liste')
        if len(SERVEURS) == 1:
            raise Refus('Il faut garder au moins un serveur')
        oublier_cle(SERVEURS[nom])
        changer_serveurs({n: s for n, s in SERVEURS.items() if n != nom})
        DERNIERES.pop(nom, None)
        ETATS.pop(nom, None)
        with contextlib.closing(base()) as b, b:
            b.execute('DELETE FROM mesures WHERE serveur = ?', (nom,))
            b.execute('DELETE FROM curseurs WHERE serveur = ?', (nom,))
    return jsonify(ok=True)


@app.post('/api/redemarrer')
def redemarrer():
    """Un serveur, ou tous : l'un apres l'autre, en s'arretant au premier echec, pour ne pas couper tout le DNS."""
    nom = corps().get('nom')
    if nom is not None and nom not in SERVEURS:
        raise Refus(f'{nom} n\'est plus dans la liste')
    res, echec = [], False
    with VERROU:
        for n in list(SERVEURS) if nom is None else [nom]:
            if echec:
                res.append({'serveur': n, 'ok': False, 'message': 'non redémarré, par précaution'})
                continue
            try:
                ssh(n, 'redemarrer')
                res.append({'serveur': n, 'ok': True, 'message': 'Unbound redémarré'})
            except (Injoignable, Rejet) as e:
                echec = True
                res.append({'serveur': n, 'ok': False, 'message': 'agent à mettre à jour avec la commande ci-dessous' if 'Commande refusee' in str(e) else str(e)})
    return jsonify(resultats=res)


# ---------- serveur DHCP : ISC dhcpd en lecture seule, ou Kea ----------

def adresses_dns():
    """{adresse: serveur} : adresses d'ecoute des serveurs Unbound, IPv4 et IPv6."""
    def un(nom):
        try:
            l = ssh(nom, 'ecoute').decode(errors='replace').split()
        except (Injoignable, Rejet):
            l = []
        return [a for a in (x.split('@')[0] for x in l) if R.est_ip(a)]
    srv = SERVEURS
    r = {v['hote']: n for n, v in srv.items() if R.est_ip(v['hote'])}
    for nom, l in zip(srv, POOL.map(un, list(srv))):
        for a in l:
            if not a.startswith('127.') and a not in ('::1', '0.0.0.0', '::'):
                r.setdefault(a, nom)
    return r


def lire_les_deux(s, s2, r):
    """Lit le serveur principal, et l'etat du secours. Si le principal ne repond pas, lit le secours a sa place.
    -> reponse a presenter, etat du secours ; remplit r['secours']"""
    def essayer(serveur, commande_agent):
        try:
            return ssh_vers(serveur, 'keaboundgui-dhcp', commande_agent).decode('utf-8', 'replace'), ''
        except Rejet as e:
            return '', 'Agent à mettre à jour avec la commande ci-dessous' if 'Commande refusee' in str(e) else str(e)
        except Injoignable as e:
            return '', str(e)
    second = POOL.submit(essayer, s2, 'etat') if s2 else None
    texte, erreur = essayer(s, 'lire')
    if not s2:
        if erreur:
            raise Injoignable(erreur)
        return texte, None
    etat, erreur2 = second.result()
    x = r['secours'] = {**s2, 'erreur': erreur2, 'niveau': 'attente', 'texte': '', 'a_jour': None, 'lu_ici': False, 'erreur_principal': erreur}
    autre = json.loads(etat) if etat else None
    x['kea'] = version_kea(autre)
    if s2['lie']:
        x.update(H.liaison(json.loads(texte) if texte.startswith('{') else None, autre))
        if erreur and autre:
            texte, _ = essayer(s2, 'lire')
            x['lu_ici'] = bool(texte)
    if not texte:
        raise Injoignable(erreur)
    return texte, autre


def version_kea(x):
    """Vide si l'agent, plus ancien, ne la donne pas."""
    v = (x or {}).get('kea')
    return v if isinstance(v, str) and re.fullmatch(r'[0-9.]{1,20}', v) else ''


def interpreter_dhcp(texte):
    """Reponse de l'agent -> (type, reponse brute de Kea, configuration, baux, remarques, droits d'ecriture)"""
    if texte.startswith('{'):
        brut = json.loads(texte)
        return ('kea', brut, *H.lire_kea(brut))
    x = re.split(r'^#=(\w+)=#$', texte, flags=re.M)
    x = dict(zip(x[1::2], x[2::2]))
    if not {'conf4', 'baux4', 'conf6', 'baux6', 'fin'} <= set(x):
        raise ValueError('réponse incomplète, relancez la commande ci-dessous')
    c4, c6 = H.lire_config(x['conf4']), H.lire_config(x['conf6'])
    return 'dhcpd', None, {k: c4[k] + c6[k] for k in c4}, H.lire_baux(x['baux4']) + H.lire_baux6(x['baux6']), [], {}


@app.get('/api/dhcp')
def dhcp():
    """Lu a chaque demande : ni les baux ni la configuration ne sont enregistres ici."""
    s, s2 = lire_json('dhcp.json', None), lire_json('dhcp_secours.json', None)
    r = {'serveur': s, 'kea': '', 'commande': commande('setup-dhcp.sh') if g.moi['role'] == 'admin' else '', 'erreur': '', 'appareils': [], 'alertes': [], 'type': '', 'notes': [], 'droits': {}, 'reseaux': [], 'interfaces': [], 'reglable': False, 'dns_geres': [], 'relais': [], 'secours': None, 'occupation': [], 'libres': []}
    if not s:
        return jsonify(r)
    try:
        texte, autre = lire_les_deux(s, s2, r)
        r['type'], brut, c, baux, r['notes'], r['droits'] = interpreter_dhcp(texte)
        if g.moi['role'] == 'lecture':
            r['droits'] = {}
        r['appareils'] = H.appareils(c, baux)
        r['occupation'] = H.occupation(c, baux, [v for v, d in brut['versions'].items() if d.get('note')] if r['type'] == 'kea' else ())
        if r['type'] == 'kea':
            r['kea'] = '' if r['secours'] and r['secours']['lu_ici'] else version_kea(brut)
            r['reseaux'], r['interfaces'] = H.reseaux_kea(brut), brut.get('interfaces', [])
            notes = inventaire()['reseaux']
            for x in r['reseaux']:
                x['routeur'] = (notes.get(x['reseau']) or {}).get('passerelle', '') if x['v'] == '6' else ''
            r['relais'] = H.adresses_relais(brut)
            if autre:                     # un relais doit transmettre aux deux serveurs
                r['relais'] += [a for a in H.adresses_relais(autre) if a not in r['relais']]
            if r['secours'] and r['secours']['lu_ici']:
                r['droits'] = {}          # le secours recopie le principal : on ne modifie que lui
            r['reglable'] = 'interfaces' in brut and g.moi['role'] == 'admin' and any(r['droits'].values())      # sinon, agent plus ancien
        else:
            r['reseaux'] = H.reseaux(c)
        ok = [x['f'] for x in lire_tous().values() if x['ok']]
        noms = {n['nom']: n['a'] + n['aaaa'] for n in R.analyser(ok[0]['a'])['noms']} if ok and 'noms' in g.moi['pages'] else {}
        geres = adresses_dns()
        r['alertes'], r['dns_geres'] = [p['texte'] for p in r['occupation'] if p['texte']] + H.alertes(c, noms, geres, baux, r['type'] == 'kea'), list(geres)
        if any(r['droits'].values()):
            d = {'reseaux': r['reseaux'], 'reservations': c['reservations'], 'baux': baux}
            r['libres'] = [x for x in N.libres(N.etablir(inventaire(), d, noms, geres, lire_json('ping.json', {}))['reseaux']) if x['dhcp']]
        x = r['secours']
        if x and x['lie']:
            r['alertes'][:0] = [x['texte']] * (x['niveau'] in ('alerte', 'erreur')) + ['Le serveur DHCP de secours n\'a pas les derniers changements.' + (' Ouvrez Réglages, puis « Recopier maintenant ».' if g.moi['role'] == 'admin' else ' Prévenez un administrateur.')] * (x['a_jour'] is False)
    except (Injoignable, Rejet) as e:
        r['erreur'] = str(e)
    except (ValueError, RecursionError, IndexError, KeyError, TypeError, AttributeError) as e:
        r['erreur'] = f'Configuration DHCP illisible : {e}'
    return jsonify(r)


@app.post('/api/dhcp')
def dhcp_regler():
    c = corps()
    with VERROU:
        ancien = lire_json('dhcp.json', None)
        if c.get('supprimer'):
            neuf = None
        else:
            neuf = serveur_valide('dhcp', c.get('adresse'), c.get('port'))[1]
        if ancien != neuf and lire_json('dhcp_secours.json', None):
            raise Refus('Retirez d\'abord le serveur de secours')
        if ancien and ancien != neuf and ancien not in SERVEURS.values():
            oublier_cle(ancien)
        ecrire_json('dhcp.json', neuf)
    return jsonify(ok=True)


def reservation_demandee(x):
    """Controle la saisie, puis la traduit en changements pour l'agent, qui la controle a son tour."""
    def texte(d, cle):
        return str(d.get(cle) or '').strip()

    ancien, neuf = x.get('ancien') or {}, x.get('neuf') or {}
    if not isinstance(ancien, dict) or not isinstance(neuf, dict):
        raise Refus('Demande invalide')
    mac = re.sub(r'[-:. ]', '', texte(neuf, 'mac').lower())
    if mac and not re.fullmatch(r'[0-9a-f]{12}', mac):
        raise Refus('Adresse MAC invalide. Exemple : 00:11:22:33:44:55')
    duid = re.sub(r'[-:. ]', '', texte(neuf, 'duid').lower())
    if duid and not re.fullmatch(r'(?:[0-9a-f]{2}){3,128}', duid):
        raise Refus('Identifiant IPv6 (DUID) invalide')
    nom = texte(neuf, 'nom').rstrip('.')
    if nom and not re.fullmatch(r'[A-Za-z0-9_](?:[A-Za-z0-9_.-]{0,251}[A-Za-z0-9_])?', nom):
        raise Refus('Nom invalide : lettres sans accent, chiffres, tirets et points seulement')
    if neuf and not texte(neuf, 'ip') and not texte(neuf, 'ip6'):
        raise Refus('Indiquez une adresse IPv4 ou IPv6')
    r = []
    for v, cle in (('4', 'ip'), ('6', 'ip6')):
        avant = ancien.get(cle) or []
        avant = [R.ip_valide(i, int(v)) for i in ([avant] if isinstance(avant, str) else avant)][:16]
        apres = R.ip_valide(texte(neuf, cle), int(v)) if texte(neuf, cle) else None
        if apres:
            r.append({'version': v, 'ancien': avant.pop(0) if avant else None,
                      'neuf': {'ip': apres, 'nom': nom, 'mac': ':'.join(re.findall('..', mac)), 'duid': ':'.join(re.findall('..', duid)) if v == '6' else ''}})
        r += [{'version': v, 'ancien': i, 'neuf': None} for i in avant]
    if not r:
        raise Refus('Rien à modifier')
    return r


def reseau_demande(x):
    """Traduit la saisie d'un reseau, en IPv4, en IPv6 ou les deux, en changements pour l'agent."""
    ancien, neuf = x.get('ancien') or {}, x.get('neuf') or {}
    if not isinstance(ancien, dict) or not isinstance(neuf, dict):
        raise Refus('Demande invalide')

    def texte(d, cle):
        return str(d.get(cle) or '').strip()

    def cidr(t, v):
        try:
            r = ipaddress.ip_network(t, strict=False)
            if r.version != int(v) or '/' not in t:
                raise ValueError
        except ValueError:
            raise Refus(f"Réseau IPv{v} invalide : « {t} ». Exemple : {'192.168.20.0/24' if v == '4' else '2001:db8:20::/64'}") from None
        if str(r.network_address) != str(ipaddress.ip_address(t.split('/')[0])):
            raise Refus(f'« {t} » est une adresse dans un réseau. Vouliez-vous dire {r} ?')
        return str(r)

    def liste(t, v):
        return [R.ip_valide(a, int(v)) for a in re.split(r'[\s,;]+', t) if a]

    def plages(t, v):
        r = []
        for l in filter(None, map(str.strip, re.split(r'[\n,;]+', t))):
            m = re.fullmatch(r'(\S+?)\s*(?:-|–|\bà\b|\s)\s*(\S+)', l)
            if not m:
                raise Refus(f'Plage invalide : « {l} ». Écrivez une adresse de début et une de fin, par exemple 192.168.20.100 - 192.168.20.199')
            r.append([R.ip_valide(m[1], int(v)), R.ip_valide(m[2], int(v))])
        return r

    def entier(t, quoi, mini, maxi):
        if not t:
            return None
        if not re.fullmatch(r'\d{1,9}', t, re.A) or not mini <= int(t) <= maxi:
            raise Refus(f'{quoi} : indiquez un nombre de {mini} à {maxi}')
        return int(t)

    nom, vlan = texte(neuf, 'nom'), entier(texte(neuf, 'vlan'), 'Numéro de VLAN', 1, 4094)
    if len(nom) > 40 or not nom.isprintable():
        raise Refus('Nom du réseau : 40 caractères au plus')
    relais = re.split(r'[\s,;]+', texte(neuf, 'relais')) if texte(neuf, 'relais') and neuf.get('par_relais') and not texte(neuf, 'carte') else []
    if mauvais := [a for a in relais if not R.est_ip(a)]:
        raise Refus(f'Adresse du relais invalide : « {mauvais[0]} »')
    r = []
    for v in '46':
        avant = cidr(texte(ancien, v), v) if texte(ancien, v) else None
        apres = cidr(texte(neuf, 'reseau' + v), v) if texte(neuf, 'reseau' + v) else None
        if not avant and not apres:
            continue
        domaine = texte(neuf, 'domaine' + v).rstrip('.').lower()
        if domaine and not re.fullmatch(r'[a-z0-9_](?:[a-z0-9_.-]{0,251}[a-z0-9_])?', domaine):
            raise Refus(f'Domaine invalide : « {domaine} »')
        r.append({'version': v, 'ancien': avant, 'neuf': apres and {
            'reseau': apres, 'plages': plages(texte(neuf, 'plages' + v), v), 'passerelle': (liste(texte(neuf, 'passerelle4'), v) or [''])[0] if v == '4' else '',
            'dns': liste(texte(neuf, 'dns' + v), v), 'domaine': domaine, 'duree': entier(texte(neuf, 'duree' + v), 'Durée des baux, en secondes', 60, 31536000),
            'nom': nom, 'vlan': vlan, 'carte': texte(neuf, 'carte'), 'par_relais': bool(neuf.get('par_relais')) and not texte(neuf, 'carte'), 'relais': [str(ipaddress.ip_address(a)) for a in relais if ipaddress.ip_address(a).version == int(v)]}})
    if not r:
        raise Refus('Indiquez un réseau IPv4 ou IPv6')
    return r


@app.post('/api/dhcp/reseau')
def dhcp_reseau():
    """La passerelle IPv6 ne va pas dans Kea : elle est notee dans le plan."""
    changements, routeur = [], []

    def demande(x):
        changements.extend(reseau_demande(x))
        six = next((c['neuf'] for c in changements if c['version'] == '6' and c['neuf']), None)
        r = N.passerelle_valide((x.get('neuf') or {}).get('passerelle6'), six['reseau']) if six else ''
        if r and any(R.adresse(a) <= R.adresse(r) <= R.adresse(b) for a, b in six['plages']):
            raise Refus(f'La passerelle {r} est dans une plage à distribuer')
        routeur.append(r)
        return changements
    reponse = changer_dhcp('reseaux', demande)
    with VERROU_PLAN:
        inv = inventaire()
        N.suivre_dhcp(inv, changements, routeur[0])
        ecrire_json('inventaire.json', inv)
    return reponse


def changer_dhcp(commande_agent, demande):
    x = corps()
    changements, sha = demande(x), x.get('droits')
    if not isinstance(sha, dict) or not all(re.fullmatch(r'[0-9a-f]{64}', str(sha.get(c['version']))) for c in changements):
        absent = next(c['version'] for c in changements if not isinstance(sha, dict) or not re.fullmatch(r'[0-9a-f]{64}', str(sha.get(c['version']))))
        raise Refus(f"Kea n'est pas modifiable d'ici en IPv{absent} : il n'est pas en marche pour cette version, ou sa configuration inclut d'autres fichiers")
    s = lire_json('dhcp.json', None)
    if not s:
        raise Refus('Serveur DHCP retiré')
    agent_dhcp(s, commande_agent, {'sha': sha, 'changements': changements})
    if commande_agent == 'reseaux':
        noter(f"{g.moi['nom']} a changé les réseaux du DHCP : " + ', '.join(f"{c['ancien'] or 'ajout'} -> {(c['neuf'] or {}).get('reseau', 'supprimé')}" for c in changements))
    avertissement = ''
    if (lire_json('dhcp_secours.json', None) or {}).get('lie'):
        try:
            recopier()
        except Refus as e:
            avertissement = f'Enregistré sur le serveur principal, mais pas sur le secours. {e}'
    return jsonify(ok=True, avertissement=avertissement)


def agent_dhcp(s, commande_agent, donnees=None, qui=''):
    """Demande a l'agent d'un serveur DHCP. qui : pour nommer ce serveur dans une erreur, quand il y en a deux."""
    try:
        return ssh_vers(s, 'keaboundgui-dhcp', commande_agent, b'' if donnees is None else json.dumps(donnees).encode())
    except (Injoignable, Rejet) as e:
        texte = 'Agent du serveur DHCP à mettre à jour avec la commande de la page Réglages' if 'Commande refusee' in str(e) else str(e)
        raise Refus(f'{qui} : {texte}' if qui else texte) from None


@app.post('/api/dhcp/reservation')
def dhcp_reservation():
    r = changer_dhcp('modifier', reservation_demandee)
    REVEIL_AUTO.set()                     # noms automatiques
    return r


# ---------- plan d'adressage, fiches des appareils et noms automatiques ----------
VERROU_PLAN = threading.RLock()
VERROU_PING = threading.Lock()            # une detection a la fois
AUTO = {'erreur': '', 'laisses': []}      # dernier passage
REVEIL_AUTO = threading.Event()


def inventaire():
    return N.ranger({**copy.deepcopy(N.VIDE), **lire_json('inventaire.json', {})})


def lire_plan_dhcp():
    """-> {'type', 'reseaux', 'reservations', 'baux', 'droits', 'erreur'} ; vide sans serveur DHCP ou s'il ne repond pas."""
    s, s2 = lire_json('dhcp.json', None), lire_json('dhcp_secours.json', None)
    r = {'type': '', 'reseaux': [], 'reservations': [], 'baux': [], 'droits': {}, 'erreur': '', 'lu_ici': False}
    if not s:
        return r
    etat = {}
    try:
        r['type'], brut, c, r['baux'], _, r['droits'] = interpreter_dhcp(lire_les_deux(s, s2, etat)[0])
        r['reseaux'], r['reservations'] = H.reseaux_kea(brut) if brut else H.reseaux(c), c['reservations']
        if (etat.get('secours') or {}).get('lu_ici'):
            r['droits'] = {}
    except (Injoignable, Rejet) as e:
        r['erreur'] = str(e)
    except (ValueError, RecursionError, IndexError, KeyError, TypeError, AttributeError) as e:
        r['erreur'] = f'Configuration DHCP illisible : {e}'
    return r


def noter_appareils(d):
    if d['erreur'] or not d['type']:
        return
    with VERROU_PLAN:
        inv = inventaire()
        if N.observer(inv, d['reservations'], d['baux'], time.time()):
            ecrire_json('inventaire.json', inv)


def mettre_a_jour_noms(d):
    """Recalcule la liste des noms automatiques. Si le DHCP ne repond pas, ou ne sert plus un reseau, ses noms restent."""
    domaines = {r: x for r, x in inventaire()['domaines'].items() if x}
    if d['erreur']:
        AUTO['erreur'] = d['erreur']
        return
    lus = {str(ipaddress.ip_network(r['reseau'])) for r in d['reseaux']}
    with VERROU:
        tous, f = bases()
        manuel, avant = N.separer(f['a'])
        if not domaines and not avant:
            AUTO.update(erreur='', laisses=[])
            return
        voulus, laisses = N.noms_voulus(d['reservations'], {r: x for r, x in domaines.items() if r in lus}, set(R.lire_blocs(f['manuel'])[0]))
        for nom, ips in avant.items():      # reseaux que Kea ne presente pas en ce moment
            if nom not in voulus and all(any(N.dans(i, r) for r in domaines if r not in lus) for i in ips):
                voulus[nom] = ips
        a = N.assembler(manuel, voulus)
        apres = N.separer(a)[1]
        laisses += [{'ip': ', '.join(ips), 'nom': n, 'raison': 'Ce nom existe déjà dans les noms locaux'} for n, ips in voulus.items() if n not in apres]
        if a != f['a']:
            plus, moins, autres = len(set(apres) - set(avant)), len(set(avant) - set(apres)), sum(avant[n] != apres[n] for n in set(avant) & set(apres))
            neuf = {**f, 'a': a}
            verifier_conflit(neuf)
            neuf['listes'] = generer_listes(neuf)
            pousser(tous, neuf, f'Noms automatiques : {plus} ajoutés, {moins} retirés, {autres} changés', avant=f)
        AUTO.update(erreur='', laisses=laisses)


def suivre_reseau():
    """Toutes les 5 minutes, et apres chaque changement de reservation : appareils vus, puis noms automatiques."""
    while True:
        REVEIL_AUTO.clear()
        try:
            if lire_json('dhcp.json', None):
                d = lire_plan_dhcp()
                noter_appareils(d)
                try:
                    mettre_a_jour_noms(d)
                except Refus as e:
                    AUTO['erreur'] = str(e)
        except Exception as e:
            print('Plan du réseau :', e, flush=True)
        try:                                  # sans attendre qu'un administrateur ouvre la page
            if lire_json('comptes.json', []):
                etat_agents()
        except Exception as e:
            print('Agents :', e, flush=True)
        REVEIL_AUTO.wait(300)


@app.get('/api/plan')
def plan():
    d = lire_plan_dhcp()
    noter_appareils(d)
    inv, ok = inventaire(), [x['f'] for x in lire_tous().values() if x['ok']]
    noms = {n['nom']: n['a'] + n['aaaa'] for n in R.analyser(ok[0]['a'])['noms']} if ok and 'noms' in g.moi['pages'] else {}
    r = N.etablir(inv, d, noms, adresses_dns(), lire_json('ping.json', {}))
    reserver = permis(g.moi, ECRIRE, ('dhcp',))
    return jsonify(**r, libres=N.libres(r['reseaux']), fiches=[N.presenter(k, f) for k, f in inv['fiches'].items()], erreur=d['erreur'], type=d['type'], droits=d['droits'] if reserver else {},
                   domaines={k: x for k, x in inv['domaines'].items() if x})


@app.post('/api/plan/fiche')
def plan_fiche():
    c = corps()
    with VERROU_PLAN:
        inv, ident = inventaire(), str(c.get('id') or '')
        if c.get('supprimer'):
            if not inv['fiches'].pop(ident, None):
                raise Refus('Cette fiche n\'existe plus')
        else:
            ident = N.definir_fiche(inv, ident, c, secrets.token_hex(5))
        ecrire_json('inventaire.json', inv)
    return jsonify(id=ident)


@app.post('/api/plan/connus')
def plan_connus():
    """ajouter : adresses MAC reconnues."""
    l = set(corps().get('ajouter') or [])
    with VERROU_PLAN:
        inv = inventaire()
        for k in l & set(inv['fiches']):
            inv['fiches'][k]['connu'] = True
        ecrire_json('inventaire.json', inv)
    return jsonify(ok=True)


@app.post('/api/plan/reseau')
def plan_reseau():
    c = corps()
    ancien = str(c.get('ancien') or '')
    d = None if c.get('supprimer') else lire_plan_dhcp()
    with VERROU_PLAN:
        inv = inventaire()
        if c.get('supprimer'):
            if not inv['reseaux'].pop(ancien, None):
                raise Refus(f'{ancien} n\'existe plus')
        else:
            N.definir_lieu(inv, c, {str(ipaddress.ip_network(r['reseau'])) for r in d['reseaux']})
        ecrire_json('inventaire.json', inv)
    return jsonify(ok=True)


@app.post('/api/plan/ping')
def plan_ping():
    """Un reseau du plan, en entier jusqu'a 1024 adresses ; au-dela, les 256 affichees, a partir de « debut »."""
    c, d = corps(), lire_plan_dhcp()
    connus = {*inventaire()['reseaux'], *(str(ipaddress.ip_network(r['reseau'])) for r in d['reseaux'])}
    if str(c.get('reseau')) not in connus or ':' in c['reseau']:
        raise Refus('Choisissez un réseau IPv4 du plan')
    n = ipaddress.IPv4Network(c['reseau'])
    premier, dernier = n[0], n[-1]
    if n.num_addresses > 1024:
        premier = R.adresse(R.ip_valide(c.get('debut'), 4))
        if premier not in n or int(premier) % 256:
            raise Refus('Demande invalide')
        dernier = premier + 255
    if not VERROU_PING.acquire(blocking=False):
        raise Refus('Une détection est déjà en cours')
    try:
        ips = [str(ipaddress.IPv4Address(i)) for i in range(int(premier), int(dernier) + 1) if n.prefixlen > 30 or i not in (int(n[0]), int(n[-1]))]
        vus = ping.detecter(ips)
    except PermissionError:
        raise Refus('Votre serveur Docker n\'autorise pas le ping. Ajoutez au service, dans docker-compose.yml : sysctls: { net.ipv4.ping_group_range: "0 2147483647" }') from None
    except OSError as e:
        raise Refus(f'Ping impossible : {e.strerror}') from None
    finally:
        VERROU_PING.release()
    with VERROU_PLAN:
        ecrire_json('ping.json', N.noter_ping(lire_json('ping.json', {}), str(n), premier, dernier, vus, time.time(), connus | set(() if not d['erreur'] else lire_json('ping.json', {}))))
    return jsonify(vus=len(vus))


@app.post('/api/plan/reveiller')
def reveiller():
    """Le signal ne traverse pas les routeurs : il part de celui de vos serveurs qui a une carte dans le reseau de l'appareil."""
    c = corps()
    mac = N.mac_valide(c.get('mac'))
    try:
        reseau = ipaddress.IPv4Network(str(c.get('reseau') or ''))
    except ValueError:
        raise Refus('Indiquez le réseau IPv4 de l\'appareil') from None
    tous = {(s['hote'], 'keaboundgui'): (n, s) for n, s in SERVEURS.items()}
    for k, n in (('dhcp.json', 'DHCP'), ('dhcp_secours.json', 'DHCP')):
        if s := lire_json(k, None):
            tous[s['hote'], 'keaboundgui-dhcp'] = (n, s)

    def demander(x, suite=''):
        (_, compte_ssh), (nom, s) = x
        try:
            return nom, ssh_vers(s, compte_ssh, f'reveiller {mac} {reseau}{suite}').decode('ascii', 'replace').split()
        except Rejet as e:
            return nom, ['ancien' if 'Commande refusee' in str(e) else 'erreur']
        except Injoignable:
            return nom, ['muet']
    res = list(POOL.map(demander, tous.items()))
    par = [n for n, x in res if x[:1] == ['direct']]
    if par:
        return jsonify(par=par, direct=True)
    if any(x == ['ancien'] for _, x in res):
        raise Refus('Agent à mettre à jour : relancez sur ce serveur la commande de la page Réglages')
    absent = next((t for t, (_, x) in zip(tous.items(), res) if x == ['absent']), None)
    if not absent:
        raise Refus('Aucun serveur n\'a pu envoyer le signal')
    nom, x = demander(absent, ' route')
    if x != ['route']:
        raise Refus('Aucun serveur n\'a pu envoyer le signal')
    return jsonify(par=[nom], direct=False)


@app.get('/api/noms-auto')
def noms_auto():
    inv, d = inventaire(), lire_plan_dhcp()
    vus = {str(ipaddress.ip_network(r['reseau'])): r.get('nom') or '' for r in d['reseaux']}
    return jsonify(reseaux=[{'reseau': n, 'nom': vus.get(n, '') or inv['reseaux'].get(n, {}).get('nom', ''), 'domaine': inv['domaines'].get(n, '')} for n in dict.fromkeys([*vus, *inv['domaines']])],
                   erreur=d['erreur'] or AUTO['erreur'], laisses=AUTO['laisses'], dhcp=bool(lire_json('dhcp.json', None)))


@app.post('/api/noms-auto')
def noms_auto_regler():
    """domaines : {reseau: domaine, ou vide pour ne creer aucun nom}"""
    propres = {}
    for n, x in (corps().get('domaines') or {}).items():
        try:
            n = str(ipaddress.ip_network(n))
        except ValueError:
            raise Refus('Demande invalide') from None
        if str(x or '').strip():
            propres[n] = R.cle(R.nom_valide(x, point=False))
    d = lire_plan_dhcp()
    if d['erreur']:
        raise Refus(d['erreur'])
    with VERROU_PLAN:
        inv = inventaire()
        avant, inv['domaines'] = inv['domaines'], propres
        ecrire_json('inventaire.json', inv)
    try:
        mettre_a_jour_noms(d)
    except Refus:
        with VERROU_PLAN:
            ecrire_json('inventaire.json', {**inventaire(), 'domaines': avant})
        raise
    return jsonify(ok=True)


# ---------- serveur DHCP de secours : haute disponibilite de Kea, le secours recopie toujours le principal ----------

VERROU_SECOURS = threading.Lock()
PRINCIPAL_DHCP, SECOURS_DHCP = 'Serveur principal', 'Serveur de secours'


@contextlib.contextmanager
def seul_secours():
    if not VERROU_SECOURS.acquire(timeout=60):
        raise Refus('Une opération sur le serveur de secours est déjà en cours')
    try:
        yield lire_json('dhcp.json', None), lire_json('dhcp_secours.json', None)
    finally:
        VERROU_SECOURS.release()


def recopier():
    """Le secours recoit tout ce que les deux serveurs doivent avoir en commun : cela rattrape aussi un changement manque."""
    with seul_secours() as (p, s):
        if not p or not s or not s['lie']:
            raise Refus('Aucun serveur de secours actif')
        copie = json.loads(agent_dhcp(p, 'exporter', qui=PRINCIPAL_DHCP))
        agent_dhcp(s, 'copier', {'versions': copie}, SECOURS_DHCP)


def adresse_ip(s, qui):
    try:
        return str(ipaddress.ip_address(s['hote'] if R.est_ip(s['hote']) else socket.getaddrinfo(s['hote'], None, type=socket.SOCK_STREAM)[0][4][0]))
    except (OSError, ValueError):
        raise Refus(f"{qui} : adresse IP de {s['hote']} introuvable") from None


def activer_secours():
    with seul_secours() as (p, s):
        if not p or not s:
            raise Refus('Ajoutez d\'abord le serveur de secours')
        a, b = POOL.map(lambda x: json.loads(agent_dhcp(x[0], 'preparer', qui=x[1])), ((p, PRINCIPAL_DHCP), (s, SECOURS_DHCP)))
        if abs(a['heure'] - b['heure']) > 20:
            raise Refus(f"Les horloges des deux serveurs ont {abs(a['heure'] - b['heure']):.0f} secondes d'écart. Kea demande la même heure : installez NTP sur les deux (apt install systemd-timesyncd)")
        ip_p, ip_s = adresse_ip(p, PRINCIPAL_DHCP), adresse_ip(s, SECOURS_DHCP)
        copie = json.loads(agent_dhcp(p, 'exporter', qui=PRINCIPAL_DHCP))
        if manque := sorted(set(copie) - set(b['versions'])):
            raise Refus(f"{SECOURS_DHCP} : Kea n'y est pas en marche en IPv{' ni en IPv'.join(manque)}. Installez-le : apt install {' '.join(f'kea-dhcp{v}-server' for v in manque)}")
        # Le secours d'abord : il attend le principal, sans repondre aux appareils
        agent_dhcp(s, 'relier', {'role': 'secours', 'moi': ip_s, 'pair': ip_p, 'certificat': a['certificat'], 'versions': copie}, SECOURS_DHCP)
        try:
            agent_dhcp(p, 'relier', {'role': 'principal', 'moi': ip_p, 'pair': ip_s, 'certificat': b['certificat'], 'versions': {v: {'sha': x['sha']} for v, x in copie.items()}}, PRINCIPAL_DHCP)
            fin, x = time.monotonic() + 45, {}
            while x.get('niveau') != 'ok':
                if time.monotonic() > fin:
                    raise Refus('Les deux serveurs ne se synchronisent pas : ouvrez les ports TCP 8067 (IPv4) et 8068 (IPv6) entre eux, dans les deux sens. Rien n\'a été changé sur le serveur principal')
                time.sleep(1)
                x = H.liaison(*POOL.map(lambda q: json.loads(agent_dhcp(q[0], 'etat', qui=q[1])), ((p, PRINCIPAL_DHCP), (s, SECOURS_DHCP))))
        except Refus:
            for serveur, taire in ((s, True), (p, False)):      # le secours se tait avant que le principal reste seul
                with contextlib.suppress(Refus):
                    agent_dhcp(serveur, 'delier', {'taire': taire})
            raise
        ecrire_json('dhcp_secours.json', {**s, 'lie': True})
        modules = sorted({m for x in copie.values() for m in x['modules']})
        return f"Le serveur principal utilise aussi {', '.join(modules)}, que le secours n'a pas : ajoutez-les à la main dans sa configuration si vos réseaux en dépendent." if modules else ''


def retirer_secours(forcer):
    with seul_secours() as (p, s):
        if not s:
            return
        if s['lie']:
            try:
                agent_dhcp(s, 'delier', {'taire': True}, SECOURS_DHCP)
            except Refus as e:
                if not forcer:
                    raise Refus(f'{e}. S\'il ne doit plus jamais servir, retirez-le quand même') from None
            agent_dhcp(p, 'delier', {'taire': False}, PRINCIPAL_DHCP)
        ecrire_json('dhcp_secours.json', None)
        if s not in SERVEURS.values():
            oublier_cle(s)


def promouvoir_secours():
    """Le principal est perdu : le secours prend sa place, seul."""
    with seul_secours() as (p, s):
        if not s or not s['lie']:
            raise Refus('Aucun serveur de secours actif')
        try:
            agent_dhcp(p, 'etat')
        except Refus:
            pass
        else:
            raise Refus('Le serveur principal répond : il reste le principal')
        agent_dhcp(s, 'delier', {'taire': False}, SECOURS_DHCP)
        ecrire_json('dhcp.json', {'hote': s['hote'], 'port': s['port']})
        ecrire_json('dhcp_secours.json', None)
        if p not in SERVEURS.values():
            oublier_cle(p)


@app.post('/api/dhcp/service/<action>')
def dhcp_service(action):
    """Pour les changements faits a la main : ceux de l'interface sont deja pris en compte."""
    secours, avertissement = corps().get('secours') is True, ''
    if action not in ('relire', 'redemarrer'):
        raise Refus('Action inconnue')
    with seul_secours() as (p, s):
        cible, qui = (s, SECOURS_DHCP) if secours else (p, PRINCIPAL_DHCP)
        if not cible:
            raise Refus('Ce serveur DHCP n\'est plus dans la liste')
        agent_dhcp(cible, action, qui=qui if s else '')
        noter(f"{g.moi['nom']} a {'redémarré le DHCP' if action == 'redemarrer' else 'fait relire la configuration du DHCP'} sur {cible['hote']}")
    if s and s['lie'] and not secours:
        try:
            recopier()                # un changement fait a la main sur le principal va aussi sur le secours
        except Refus as e:
            avertissement = f'C\'est fait sur le serveur principal, mais le secours n\'est pas à jour. {e}'
    return jsonify(ok=True, avertissement=avertissement)


@app.post('/api/dhcp/secours')
def dhcp_secours():
    """Ajoute le serveur de secours, sans encore le mettre en service."""
    c = corps()
    neuf = serveur_valide('dhcp', c.get('adresse'), c.get('port'))[1]
    with seul_secours() as (p, s):
        if not p:
            raise Refus('Reliez d\'abord votre serveur DHCP principal')
        if s and s['lie']:
            raise Refus('Retirez d\'abord le serveur de secours actuel')
        if neuf['hote'] == p['hote']:
            raise Refus('C\'est déjà le serveur principal')
        if s and {**neuf, 'lie': False} != s and s not in SERVEURS.values():
            oublier_cle(s)
        ecrire_json('dhcp_secours.json', {**neuf, 'lie': False})
    return jsonify(ok=True)


@app.post('/api/dhcp/secours/<action>')
def dhcp_secours_agir(action):
    c, message = corps(), ''
    if action == 'activer':
        message = activer_secours()
    elif action == 'recopier':
        recopier()
    elif action == 'retirer':
        retirer_secours(c.get('forcer') is True)
    elif action == 'promouvoir':
        promouvoir_secours()
    else:
        raise Refus('Action inconnue')
    noter(f"{g.moi['nom']} : serveur DHCP de secours, {action}")
    return jsonify(ok=True, avertissement=message)


def preparer():
    global SERVEURS
    try:
        SERVEURS = lire_json('serveurs.json', None) or serveurs_env()
    except Refus as e:
        sys.exit(f'SERVEURS dans .env : {e}')
    if not SERVEURS:
        sys.exit('SERVEURS absent dans .env')
    if IP_DOCKER and not R.est_ip(IP_DOCKER) or not PORT_WEB.isdigit() or not PORT_HTTPS.isdigit():
        sys.exit('IP_DOCKER, PORT_WEB ou PORT_HTTPS invalide dans .env')
    with contextlib.suppress(OSError):    # mot de passe, cle SSH et sites demandes : a nous seuls
        DATA.chmod(0o700)
    CLE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if CLE.exists() and not (DATA / 'comptes.json').exists():      # installation d'avant la 2026.12.22
        dhcp = [s for f in ('dhcp.json', 'dhcp_secours.json') if (s := lire_json(f, None))]
        ecrire_json('comptes.json', sorted({cle_compte(s, 'keaboundgui') for s in SERVEURS.values()} | {cle_compte(s, 'keaboundgui-dhcp') for s in dhcp}))
    if not CLE.exists():
        ecrire_json('comptes.json', [])
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'keabound-gui', '-f', str(CLE)], check=True)
    s = DATA / 'secret'
    if not s.exists() or len(s.read_bytes()) < 64:      # vide apres une coupure : la cle serait devinable
        ecrire('secret', secrets.token_hex(32))
    app.secret_key = hashlib.sha256(s.read_bytes()).digest()
    # Versions precedentes : mot de passe en clair dans .env. Il est repris une fois, puis ignore.
    if os.environ.get('MOT_DE_PASSE'):
        if not empreinte_mdp():
            try:
                definir_mdp(os.environ['MOT_DE_PASSE'])
            except Refus as e:
                sys.exit(f'MOT_DE_PASSE dans .env : {e}')
        print('MOT_DE_PASSE ne sert plus : retirez cette ligne de .env, puis lancez docker compose up -d', flush=True)
    if not empreinte_mdp():
        print('Aucun mot de passe défini : docker compose exec unbound-gui python app.py motdepasse', flush=True)


# ---------- acces en HTTPS ----------

VERROU_HTTPS = threading.Lock()           # un seul certificat demande a la fois
SERVEUR_HTTPS = None                      # celui de waitress, une fois demarre
ESSAI_HTTPS = {'en_cours': False}


def https_actif():
    return bool(SERVEUR_HTTPS and SERVEUR_HTTPS.contexte)


def adresse_https(nom):
    return f"https://{nom}{'' if PORT_HTTPS == '443' else ':' + PORT_HTTPS}"


def installer_certificat(texte, mdp='', nom='', **suite):
    """Verifie un certificat, l'enregistre et l'utilise aussitot, sans couper les connexions en cours."""
    pret, x = W.assembler(texte, mdp, nom)
    ecrire('https/serveur.pem', pret)     # cle et certificat dans un seul fichier : jamais l'un sans l'autre
    ecrire_json('https.json', {**lire_json('https.json', {}), 'certificat': x, 'erreur': '', **suite})
    if SERVEUR_HTTPS:
        SERVEUR_HTTPS.contexte = W.contexte(pret)
    return x


def charger_certificat():
    with contextlib.suppress(FileNotFoundError):
        try:
            SERVEUR_HTTPS.contexte = W.contexte((DATA / 'https/serveur.pem').read_text())
        except Refus as e:
            print('HTTPS :', e, flush=True)


def demander_acme():
    """Demande ou renouvelle le certificat de Let's Encrypt. Dure souvent une a deux minutes."""
    if not VERROU_HTTPS.acquire(blocking=False):
        raise Refus('Une demande est déjà en cours')
    try:
        ESSAI_HTTPS.update(en_cours=True)
        x = lire_json('https.json', {})
        ecrire_json('https.json', {**x, 'essai': int(time.time())})
        a = lire_json('https/acme.json', None)
        if not a or not x.get('nom'):
            raise Refus('Aucun réglage de Let\'s Encrypt')
        installer_certificat(W.obtenir(DATA / 'https/lego', x['nom'], a['email'], a['code'], a['valeurs']), nom=x['nom'], source='acme')
        noter(f"Certificat de Let's Encrypt obtenu pour {x['nom']}")
    except Exception as e:
        texte = str(e) if isinstance(e, Refus) else f'Erreur inattendue ({type(e).__name__})'
        ecrire_json('https.json', {**lire_json('https.json', {}), 'erreur': texte})
        print('HTTPS :', texte, flush=True)
    finally:
        ESSAI_HTTPS.update(en_cours=False)
        VERROU_HTTPS.release()


def a_renouveler(x, maintenant):
    """Au dernier tiers de sa vie, quelle que soit sa duree ; apres un echec, un essai par jour."""
    c = x.get('certificat')
    return bool(x.get('source') == 'acme' and c and c['fin'] - maintenant < (c['fin'] - c['debut']) / 3 and maintenant - x.get('essai', 0) > 20 * 3600)


def gardien_https():
    while True:
        try:
            if a_renouveler(lire_json('https.json', {}), time.time()):
                demander_acme()
        except Exception as e:
            print('Renouvellement du certificat :', e, flush=True)
        time.sleep(3600)


def alerte_https():
    """Ce qu'un administrateur doit savoir de son certificat, '' si tout va bien."""
    x = lire_json('https.json', {})
    c = x.get('certificat')
    if not c or not (DATA / 'https/serveur.pem').exists():
        return ''
    jours = int((c['fin'] - time.time()) // 86400)
    if c['fin'] < time.time():
        return 'Le certificat HTTPS de l\'interface a expiré.' + (f" {x['erreur']}" if x.get('erreur') else '')
    if x.get('source') == 'acme' and x.get('erreur') and jours < (c['fin'] - c['debut']) / 86400 / 3:
        return f"Le certificat HTTPS n'a pas pu être renouvelé, il expire dans {jours} jours. {x['erreur']}"
    if x.get('source') == 'import' and jours < 30:
        return f'Le certificat HTTPS importé expire dans {jours} jours. Importez le nouveau.'
    return ''


@app.get('/api/acces')
def acces():
    nom, dns_vus = lire_json('https.json', {}).get('nom', ''), {}
    if nom:
        def un(n):
            try:
                hote = SERVEURS[n]['hote']
                hote = hote if R.est_ip(hote) else socket.getaddrinfo(hote, None)[0][4][0]
                return n, [v.to_text() for t in ('A', 'AAAA') for s in dns.query.udp_with_fallback(dns.message.make_query(nom, t, use_edns=0, payload=1232), hote, 3, PORT_DNS)[0].answer for v in s
                           if v.rdtype in (1, 28)]
            except (dns.exception.DNSException, OSError, KeyError):
                return n, None
        dns_vus = dict(POOL.map(un, list(SERVEURS)))
    en_cours = ESSAI_HTTPS['en_cours']    # avant de lire le resultat : une demande peut finir entre les deux
    x, a = lire_json('https.json', {}), lire_json('https/acme.json', None) or {}
    return jsonify(nom=nom, adresse=adresse_https(nom) if nom else '', actif=https_actif(), certificat=x.get('certificat'), source=x.get('source'), redirige=bool(x.get('redirige')), securise=request.is_secure,
                   proxy=app.config['SESSION_COOKIE_SECURE'], erreur=x.get('erreur', ''), essai=x.get('essai'), en_cours=en_cours, dns=dns_vus, ip=IP_DOCKER if R.est_ip(IP_DOCKER) else '',
                   local=nom.rpartition('.')[2] in W.LOCAUX, acme={'email': a.get('email', ''), 'fournisseur': a.get('fournisseur', ''), 'code': a.get('code', ''),
                                                                 'valeurs': {k: v for k, v in a.get('valeurs', {}).items() if (k, False) in ((c[0], c[2]) for c in W.FOURNISSEURS.get(a.get('fournisseur'), ('', []))[1])}},
                   fournisseurs=[{'code': k, 'nom': n, 'champs': [{'id': i, 'texte': t, 'secret': s} for i, t, s in c], 'aide': aide} for k, (n, c, aide) in W.FOURNISSEURS.items()])


@app.get('/api/acces/dns')
def acces_dns():
    """Qui gere le DNS public du domaine, pour proposer le bon fournisseur."""
    nom = lire_json('https.json', {}).get('nom', '')
    zone, serveurs, code = None, [], ''
    if nom and nom.rpartition('.')[2] not in W.LOCAUX:
        with contextlib.suppress(OSError, dns.exception.DNSException):
            zone, serveurs, code = W.zone_publique(nom)
    return jsonify(zone=zone, serveurs=serveurs, code=code)


@app.post('/api/acces/<action>')
def acces_agir(action):
    c, x, message = corps(), lire_json('https.json', {}), ''
    if ESSAI_HTTPS['en_cours']:
        raise Refus('Une demande de certificat est en cours, réessayez quand elle sera finie')
    if action == 'nom':
        nom = W.nom_hote(c['nom']) if str(c.get('nom') or '').strip() else ''
        if x.get('redirige') and nom != x.get('nom'):
            raise Refus('Désactivez d\'abord le passage automatique en HTTPS : l\'ancienne adresse ne marcherait plus')
        ecrire_json('https.json', {**x, 'nom': nom, 'erreur': ''})
        message = f"nom de l'interface : {nom or 'aucun'}"
    elif action == 'importer':
        if not x.get('nom'):
            raise Refus('Donnez d\'abord un nom à l\'interface')
        mdp = str(c.get('mot_de_passe') or '')
        texte = W.ouvrir_pfx(str(c['pfx']), mdp) if c.get('pfx') else f"{c.get('certificat') or ''}\n{c.get('cle') or ''}"
        installer_certificat(texte, mdp, x['nom'], source='import')
        message = f"certificat importé pour {x['nom']}"
    elif action == 'acme':
        if not x.get('nom'):
            raise Refus('Donnez d\'abord un nom à l\'interface')
        if c.get('accord') is not True:
            raise Refus('Acceptez les conditions de Let\'s Encrypt')
        email = str(c.get('email') or '').strip()
        if not re.fullmatch(r'[^\s@<>"\']{1,64}@[A-Za-z0-9.-]{3,190}', email):
            raise Refus('Adresse e-mail invalide')
        avant = lire_json('https/acme.json', None) or {}
        f = str(c.get('fournisseur') or '')
        code, valeurs = W.reglage_acme(f, c.get('valeurs'), avant.get('valeurs', {}) if avant.get('fournisseur') == f else {})
        ecrire_json('https/acme.json', {'fournisseur': f, 'code': code, 'email': email, 'valeurs': valeurs})
        ESSAI_HTTPS.update(en_cours=True)
        threading.Thread(target=demander_acme, daemon=True).start()
        message = f"demande d'un certificat Let's Encrypt pour {x['nom']}"
    elif action == 'renouveler':
        if x.get('source') != 'acme':
            raise Refus('Ce certificat ne vient pas de Let\'s Encrypt')
        ESSAI_HTTPS.update(en_cours=True)
        threading.Thread(target=demander_acme, daemon=True).start()
        message = 'renouvellement du certificat'
    elif action == 'redirection':
        oui = c.get('oui') is True
        if oui and not request.is_secure:      # la preuve que cette adresse marche depuis ce navigateur
            raise Refus('Ouvrez d\'abord l\'interface en HTTPS, puis activez cette option depuis cette page')
        if oui and request.host.partition(':')[0].lower() != x.get('nom'):
            raise Refus(f"Ouvrez d'abord {adresse_https(x.get('nom', ''))} : c'est vers ce nom que tout le monde sera envoyé")
        ecrire_json('https.json', {**x, 'redirige': oui})
        message = f"passage automatique en HTTPS {'activé' if oui else 'désactivé'}"
    elif action == 'retirer':
        if x.get('redirige'):
            raise Refus('Désactivez d\'abord le passage automatique en HTTPS')
        if request.is_secure:
            raise Refus(f'Ouvrez l\'interface en HTTP pour retirer le certificat (port {PORT_WEB})')
        for f in ('https/serveur.pem', 'https/acme.json'):
            (DATA / f).unlink(missing_ok=True)
        ecrire_json('https.json', {'nom': x.get('nom', '')})
        if SERVEUR_HTTPS:
            SERVEUR_HTTPS.contexte = None
        message = 'certificat retiré'
    else:
        raise Refus('Action inconnue')
    noter(f"{g.moi['nom']} : {message}")
    return jsonify(ok=True)


def commande_https(args):
    """python app.py https : adresse a ouvrir. python app.py https --libre : rouvre la page en HTTP, si le certificat pose probleme."""
    x = lire_json('https.json', {})
    if args == ['--libre']:
        ecrire_json('https.json', {**x, 'redirige': False})
        print('La page s\'ouvre de nouveau en HTTP.')
    elif x.get('nom') and (DATA / 'https/serveur.pem').exists():
        print(adresse_https(x['nom']))


def limiter(serveur, maximum=100):
    """Refuse plus de 100 connexions ouvertes a la fois depuis une meme adresse, pour qu'une machine ne bloque pas l'interface."""
    accepter = serveur.accept

    def accept():
        r = accepter()
        if r and sum(c.addr[0] == r[1][0] for c in list(serveur.active_channels.values()) if c.addr) >= maximum:
            r[0].close()
            return None
        return r
    serveur.accept = accept
    return serveur


def servir():
    """HTTP et HTTPS dans la meme boucle, avec les memes fils et les memes limites."""
    global SERVEUR_HTTPS
    from waitress import create_server
    # Sans max_request_body_size, waitress garde jusqu'a 1 Go par demande, meme sans connexion
    carte, limites = {}, {'host': '0.0.0.0', 'threads': 16, 'ident': None, 'max_request_body_size': 2_000_000,
                          'connection_limit': 800, 'channel_timeout': 30, 'cleanup_interval': 10, 'asyncore_use_poll': True}
    clair = limiter(create_server(app, map=carte, port=int(os.environ.get('PORT', 8080)), **limites))
    SERVEUR_HTTPS = W.chiffrer(limiter(create_server(app, map=carte, _dispatcher=clair.task_dispatcher, port=int(os.environ.get('PORT_TLS', 8443)), url_scheme='https', **limites)))
    charger_certificat()
    threading.Thread(target=gardien_https, daemon=True).start()
    clair.run()


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] == ['motdepasse']:
        commande_mdp()
        sys.exit()
    if sys.argv[1:] == ['motdepasse', '--present']:
        sys.exit(0 if empreinte_mdp() else 1)
    if sys.argv[1:] == ['agents']:
        commande_agents()
        sys.exit()
    if sys.argv[1:] == ['commande']:
        print(commande())
        sys.exit()
    if sys.argv[1:] == ['sauvegarde']:
        SERVEURS = lire_json('serveurs.json', None) or serveurs_env()
        try:
            sys.stdout.buffer.write(sauvegarder_vers(sys.stdin.readline().rstrip('\n')))
        except Refus as e:
            sys.exit(str(e))
        sys.exit()
    if sys.argv[1:2] == ['https']:
        commande_https(sys.argv[2:])
        sys.exit()
    preparer()
    threading.Thread(target=planificateur, daemon=True).start()
    threading.Thread(target=gardien_pause, daemon=True).start()
    threading.Thread(target=suivre_reseau, daemon=True).start()
    if MESURE:
        threading.Thread(target=releveur, daemon=True).start()
    print('À lancer en root sur chaque serveur Unbound :\n' + commande(), flush=True)
    servir()
