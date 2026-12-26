'use strict';
const $ = s => document.querySelector(s);

/* ---------- langues : le francais est ecrit dans le code, l'anglais est dans en.js ---------- */
const LANGUE = document.documentElement.dataset.langue || (/^fr/i.test(navigator.language) ? 'fr' : 'en');      // choix de l'administrateur, sinon langue du navigateur
const ANGLAIS = LANGUE === 'en', LOCALE = !ANGLAIS ? 'fr-FR' : /^en/i.test(navigator.language) ? navigator.language : 'en-GB';
const remplir = (modele, v) => modele.replace(/\{(\d+)\}/g, (_, i) => v[i]);
/* Un texte de la page : tr('texte') ou tr`texte ${valeur}`, dont la cle est « texte {0} ». */
function tr(texte, ...v) {
  const cle = typeof texte === 'string' ? texte : texte.reduce((a, b, i) => `${a}{${i - 1}}${b}`);
  return remplir(ANGLAIS && EN[cle] || cle, v);
}
/* Un message du serveur ou d'un agent. Ils arrivent en francais, avec leurs valeurs : on retrouve le modele. */
let modeles = null;
Object.setPrototypeOf(EN, null); Object.setPrototypeOf(EN_MESSAGES, null);
const vus = new Map();
function traduire(t, niveau = 0) {
  if (typeof t !== 'string' || !t || t.length > 5000 || niveau > 4) return t;
  if (EN_MESSAGES[t]) return EN_MESSAGES[t];
  if (vus.has(t)) return vus.get(t);
  modeles ||= Object.keys(EN_MESSAGES).filter(k => k.includes('{')).sort((a, b) => b.replace(/\{\d\}/g, '').length - a.replace(/\{\d\}/g, '').length)
    .map(k => [new RegExp('^' + k.split(/\{\d\}/).map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('([^]*?)') + '$'), EN_MESSAGES[k]]);
  const parts = t.split(' ; '), serveur = /^([\w.-]+) : ([^]+)$/;      // « serveur : message ; serveur : message »
  let r = t;
  if (parts.length > 1 && parts.every(x => serveur.test(x))) r = parts.map(x => traduire(x, niveau + 1)).join('; ');
  else for (const [motif, en] of modeles) {
    const m = motif.exec(t);
    if (m) { r = remplir(en, m.slice(1).map(x => traduire(x, niveau + 1))); break; }
  }
  const m = r === t && serveur.exec(t);
  if (m) { const x = traduire(m[2], niveau + 1); if (x !== m[2]) r = `${m[1]}: ${x}`; }
  if (vus.size > 5000) vus.clear();
  vus.set(t, r);
  return r;
}
const tm = t => ANGLAIS && EN_MESSAGES[t] || t;      // un mot fixe du serveur
const CLES = new Set(['erreur', 'message', 'avertissement', 'erreur_pays', 'erreur_principal', 'action', 'aide', 'alerte', 'alertes', 'notes', 'texte', 'conflit', 'raison']);
function traduireReponse(x) {
  if (!x || typeof x !== 'object') return;
  for (const [k, v] of Object.entries(x)) {
    if (CLES.has(k)) x[k] = Array.isArray(v) ? v.map(y => traduire(y)) : traduire(v);
    if (typeof v === 'object') traduireReponse(x[k]);
  }
}

let D = null, jeton = '', onglet = 'accueil', filtre = '', brouillon = null, essai = '', periode = '24h', appareil = '';
/* Six rubriques, trois pages chacune au plus. Les cles des pages sont aussi celles des droits et des adresses (#noms). */
const MENU = [
  ['accueil', tr('Accueil'), [['accueil', tr('Vue d\'ensemble')], ['tester', tr('Tester un nom')]]],
  ['reseau', tr('Réseau'), [['dhcp', tr('Appareils')], ['plan', tr('Adresses')], ['plages', tr('Réseaux et plages')], ['reseaux', tr('Accès au DNS')]]],
  ['noms', tr('Noms'), [['noms', tr('Noms locaux')], ['inverse', tr('Résolution inverse')], ['zones', tr('Redirections')]]],
  ['blocage', tr('Blocage'), [['blacklist', tr('Listes')], ['domaines', tr('Mes domaines')], ['essai', tr('Tester un nom')]]],
  ['activite', tr('Activité'), [['stats', tr('Statistiques')], ['sites', tr('Sites demandés')], ['historique', tr('Historique')]]],
  ['reglages', tr('Réglages'), [['serveurs', tr('Serveurs')], ['utilisateurs', tr('Utilisateurs')], ['interface', tr('Interface')]]]];
const parent = k => ({ fichier: 'noms', acces: 'interface' })[k] || k;      // page a allumer dans le menu
const ANCIENNES = { droits: () => admin() ? 'utilisateurs' : 'reseaux' };      // adresses d'avant le rangement
const rubriqueDe = k => MENU.find(m => m[2].some(p => p[0] === parent(k)));
/* Droits du compte connecte. Le serveur les verifie a chaque demande ; ici, on masque seulement ce qui serait refuse. */
const admin = () => D.moi.role === 'admin';
const voit = p => D.moi.pages.includes(p);
const peut = (...p) => admin() || (D.moi.role === 'ecriture' && p.every(voit));
const CONTENU = ['noms', 'inverse', 'blacklist', 'zones', 'reseaux'];
const ouverte = k => ({ accueil: true, domaines: voit('blacklist'), essai: voit('blacklist') && voit('tester'), dhcp: voit('dhcp') || voit('plan'), plages: voit('dhcp'), utilisateurs: admin(), interface: admin(), acces: admin(), fichier: peut('noms', 'inverse') })[k] ?? voit(k);

function h(tag, attrs = {}, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (['value', 'checked', 'disabled', 'hidden', 'selected'].includes(k)) e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of enfants.flat(9)) if (c != null && c !== false) e.append(c);
  return e;
}
const nb = n => Number(n).toLocaleString(LOCALE);
const pl = (n, un, des) => `${nb(n)} ${(ANGLAIS ? n !== 1 : n > 1) ? des : un}`;
const quand = d => d ? new Date(d).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' }) : tr('jamais');

async function api(chemin, corps) {
  const o = corps === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jeton': jeton }, body: JSON.stringify(corps) };
  let r;
  try { r = await fetch('api/' + chemin, o); } catch { throw new Error(tr('L\'interface ne répond pas')); }
  const x = await r.json().catch(() => ({ erreur: tr('Erreur interne : voir les journaux du conteneur') }));
  if (r.status === 401) { montrerConnexion(); throw Object.assign(new Error(tr('Reconnectez-vous')), { reconnexion: true }); }
  if (ANGLAIS) traduireReponse(x);
  if (!r.ok) throw new Error(x.erreur || tr('Erreur ') + r.status);
  return x;
}
function avis(texte, ko) {
  const e = h('div', { class: ko ? 'ko' : '' }, texte);
  $('#avis').replaceChildren(e);
  setTimeout(() => e.remove(), ko ? 12000 : 5000);
}
async function agir(bouton, chemin, corps, ok) {
  const t = bouton && bouton.textContent;
  if (bouton) { bouton.disabled = true; bouton.textContent = tr('En cours…'); }
  try {
    const x = await api(chemin, corps);
    const ko = x.resultats.filter(r => !r.ok);
    avis(ko.length ? tr('Appliqué en partie. ') + ko.map(r => tr`${r.serveur} : ${r.message}`).join(tr(' ; ')) : tr`${ok}, appliqué sur ${x.resultats.map(r => r.serveur).join(tr(' et '))}`, ko.length);
    await charger();
    return true;
  } catch (e) { e.affiche = true; throw e; }
  finally { if (bouton) { bouton.disabled = false; bouton.textContent = t; } }
}
const direct = (...a) => agir(...a).catch(e => avis(e.message, true));

/* ---------- boite de dialogue ---------- */
function boite(titre, contenu, valider, action, danger) {
  const err = h('p', { class: 'erreur', role: 'alert' });
  const b = h('button', { class: danger ? 'danger' : 'principal' }, valider);
  const d = $('#boite');
  d.className = '';
  d.replaceChildren(h('form', {
    onsubmit: async e => { e.preventDefault(); err.textContent = ''; try { await action(b); d.close(); } catch (x) { err.textContent = x.message; } }
  }, h('h2', {}, titre), contenu, err, h('div', { class: 'pied' }, h('button', { type: 'button', onclick: () => d.close() }, tr('Annuler')), b)));
  d.showModal();
  const premier = d.querySelector('input');
  if (premier && premier.value[0] === '.') premier.setSelectionRange(0, 0);   // nom a completer devant le domaine
}
const champ = (id, texte, valeur, aide, mono) => [h('label', { for: id }, texte), h('input', { type: 'text', id, value: valeur || '', class: mono ? 'mono' : '', autocomplete: 'off', spellcheck: 'false' }), aide && h('div', { class: 'aide' }, aide)];
const caseC = (id, texte, coche, aide) => h('label', { class: 'case' }, h('input', { type: 'checkbox', id, checked: coche }), h('span', {}, texte, aide && h('span', { class: 'aide' }, h('br'), aide)));
/* ---------- tri des listes ----------
   Le tri se fait sur la page, et se refait seul quand la liste change (recherche, relecture). Il dure jusqu'au rechargement. */
const TRIS = new Map(), SUIVIS = new WeakSet();
const instant = d => +new Date(d) || '';
function valeurTri(v) {
  const t = String(v ?? '').trim(), ip = t.split('/')[0];
  if (!t || t === '-') return null;
  if (/^(\d{1,3}\.){3}\d{1,3}$/.test(ip)) return [0, BigInt(versNb(ip))];
  if (/^[\da-f:]*::?[\da-f:]*$/i.test(ip) && !/^([\da-f]{2}:){5}[\da-f]{2}$/i.test(ip)) return [1, versGrand(ip)];
  return /^-?\d+(\.\d+)?$/.test(t) ? [2, Number(t)] : [3, t];
}
function comparer(a, b, sens) {
  if (!a || !b) return a ? -1 : b ? 1 : 0;      // les cases vides restent en bas
  return sens * (a[0] !== b[0] ? a[0] - b[0] : a[0] === 3 ? a[1].localeCompare(b[1], LOCALE, { numeric: true, sensitivity: 'base' }) : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0);
}
function ranger(table, id) {
  const { col, sens } = TRIS.get(id) || {};
  [...table.tHead.rows[0].cells].forEach((c, i) => { if (c.querySelector('.tri')) c.setAttribute('aria-sort', i !== col ? 'none' : sens > 0 ? 'ascending' : 'descending'); });
  if (col === undefined) return;
  const cle = l => { const c = l.cells[col]; return valeurTri(!c ? '' : c.dataset.tri ?? (c.querySelector('.mono') || c).textContent); };
  const trier = l => l.map(x => [cle(x), x]).sort((a, b) => comparer(a[0], b[0], sens)).map(x => x[1]);
  for (const corps of table.tBodies) {
    const l = [...corps.rows], tete = l.filter(x => x.classList.contains('groupe')), pied = l.filter(x => x.classList.contains('fixe') || x.querySelector('.vide'));
    const neuf = [...tete, ...trier(l.filter(x => !tete.includes(x) && !pied.includes(x))), ...pied];
    if (neuf.some((x, i) => x !== l[i])) corps.replaceChildren(...neuf);
  }
  const groupes = [...table.tBodies].filter(x => x.rows[0] && x.rows[0].classList.contains('groupe'));      // les domaines suivent le tri par nom
  if (groupes.length > 1) { const nom = x => x.querySelector('.pli').textContent, neuf = [...groupes].sort((a, b) => (col ? 1 : sens) * nom(a).localeCompare(nom(b))); if (neuf.some((x, i) => x !== groupes[i])) table.append(...neuf); }
}
/* En-tete d'une liste. Une colonne sans titre ne se trie pas. avant : a refaire quand la liste n'affiche qu'une partie des lignes */
function tete(id, colonnes, { nombres = [], avant } = {}) {
  const t = h('thead', {}, h('tr', {}, colonnes.map((c, col) => h('th', { scope: 'col', class: nombres.includes(col) ? 'nombre' : '' }, c && h('button', { type: 'button', class: 'tri', title: tr('Trier'), onclick: () => {
    const x = TRIS.get(id); TRIS.set(id, { col, sens: x && x.col === col ? -x.sens : 1 }); if (avant) avant(); ranger(t.parentElement, id);
  } }, c)))));
  queueMicrotask(() => {
    const table = t.parentElement; if (!table) return;
    ranger(table, id);
    for (const corps of table.tBodies) if (!SUIVIS.has(corps)) { SUIVIS.add(corps); const o = new MutationObserver(() => { if (corps.parentElement === table) ranger(table, id); o.takeRecords(); }); o.observe(corps, { childList: true }); }
  });
  return t;
}
/* Actions secondaires, rangees derriere un seul bouton */
const plus = (nom, ...actions) => { const l = actions.flat(9).filter(Boolean); return l.length ? h('details', { class: 'plus', onkeydown: e => { if (e.key === 'Escape') { e.currentTarget.open = false; e.currentTarget.firstChild.focus(); } } }, h('summary', { 'aria-label': tr('Plus d\'actions pour ') + nom }, tr('Plus')), h('div', { onclick: e => { if (e.target.closest('button')) e.currentTarget.parentElement.open = false; } }, l)) : ''; };
document.addEventListener('click', e => { for (const d of document.querySelectorAll('.plus[open]')) if (!d.contains(e.target)) d.open = false; });
const mots = s => s.split(/[\s,;]+/).filter(Boolean);

/* Domaine principal d'un nom : nas.maison.exemple.fr -> exemple.fr, www.exemple.co.uk -> exemple.co.uk */
function domaineDe(nom) {
  const x = nom.toLowerCase().split('.'), double = /^(co|com|net|org|gov|gouv|asso|ac|edu)$/.test(x[x.length - 2]) && x[x.length - 1].length === 2;
  return x.slice(double ? -3 : -2).join('.');
}
const replies = new Set((() => { try { return JSON.parse(localStorage.getItem('replies')) || []; } catch { return []; } })());
const garderReplies = () => { try { localStorage.setItem('replies', JSON.stringify([...replies])); } catch { /* sans stockage : oublie au rechargement */ } };

function editerNom(n, domaine, appareil) {
  const v = n || { nom: (appareil ? appareil.etiquette : '') + (domaine ? '.' + domaine : ''), a: appareil && appareil.ip ? [appareil.ip] : [], aaaa: appareil ? appareil.ip6.filter(x => x.reserve || !appareil.reserve).map(x => x.ip) : [], type: 'redirect', inverse: true };
  boite(n ? tr('Modifier ') + n.nom : tr('Ajouter un nom'), [
    champ('f-nom', tr('Nom complet'), v.nom, tr('Exemple : nas.exemple.fr'), true),
    champ('f-a', tr('Adresse IPv4'), v.a.join(' '), null, true),
    champ('f-aaaa', tr('Adresse IPv6'), v.aaaa.join(' '), tr('Pour plusieurs adresses, séparez-les par un espace.'), true),
    caseC('f-sous', tr('Répondre aussi pour les sous-domaines'), !v.type || v.type === 'redirect', tr('Type redirect. Décochez pour ne répondre qu\'au nom exact.')),
    caseC('f-inv', tr('Créer la résolution inverse'), v.inverse, tr('Retrouver le nom court à partir de l\'adresse IP.')),
    appareil && !appareil.reserve && h('p', { class: 'note espace' }, tr('Cette adresse n\'est pas réservée dans le DHCP : elle peut passer à un autre appareil. ') + (baux && baux.type === 'kea' ? tr('Réservez-la d\'abord.') : tr('Réservez-la d\'abord, hors de la plage dynamique.')))
  ], tr('Enregistrer'), b => agir(b, 'nom', { ancien: n && n.nom, nom: $('#f-nom').value.trim(), a: mots($('#f-a').value), aaaa: mots($('#f-aaaa').value), sous_domaines: $('#f-sous').checked, inverse: $('#f-inv').checked }, tr('Nom enregistré')));
}
function confirmer(titre, texte, valider, chemin, corps, ok) {
  boite(titre, h('p', {}, texte), valider, b => agir(b, chemin, corps, ok), true);
}
/* p : { nom, ips } ; les adresses IPv4 et IPv6 d'un nom se saisissent ensemble */
function editerPtr(p) {
  const de = v => p ? p.ips.filter(i => i.includes(':') === (v === 6)).join(' ') : '';
  boite(p ? tr('Modifier la résolution inverse') : tr('Ajouter une résolution inverse'), [champ('p-nom', tr('Nom renvoyé'), p && p.nom, tr('Exemple : nas'), true), champ('p-ip', tr('Adresse IPv4'), de(4), null, true), champ('p-ip6', tr('Adresse IPv6'), de(6), tr('Pour plusieurs adresses, séparez-les par un espace.'), true)],
    tr('Enregistrer'), b => {
      const ips = [...mots($('#p-ip').value), ...mots($('#p-ip6').value)];
      if (!ips.length) throw new Error(tr('Indiquez une adresse IP'));
      return agir(b, 'ptr', { ancien: p && { nom: p.nom, ips: p.ips }, ips, nom: $('#p-nom').value.trim() }, tr('Résolution inverse enregistrée'));
    });
}

function editerZone(z) {
  const v = z || { nom: '', reseau: '', adresses: [], sans_dnssec: true, prive: true, secours: false };
  boite(z ? tr('Modifier ') + (z.reseau || z.nom) : tr('Ajouter une redirection'), [
    champ('z-nom', tr('Domaine ou réseau'), v.reseau || v.nom, tr('Un domaine (entreprise.lan), ou un réseau (192.168.10.0/24) pour retrouver les noms à partir des adresses IP.'), true),
    champ('z-ip', tr('Serveurs DNS à interroger'), v.adresses.join(' '), tr('Adresses IP séparées par un espace. Port différent de 53 : 192.168.1.5@5353'), true),
    caseC('z-sec', tr('Ne pas exiger DNSSEC'), v.sans_dnssec, tr('À cocher pour un domaine interne non signé, sinon Unbound peut refuser ses réponses.')),
    caseC('z-priv', tr('Accepter les adresses privées'), v.prive, tr('À cocher si ces serveurs renvoient des adresses en 192.168.x.x ou 10.x.x.x.')),
    caseC('z-sup', tr('En cas de panne, essayer le DNS public'), v.secours, tr('À laisser décoché pour un domaine interne : son nom partirait sur Internet.'))
  ], tr('Enregistrer'), b => agir(b, 'zone', { ancien: z && z.nom, nom: $('#z-nom').value.trim(), adresses: mots($('#z-ip').value), sans_dnssec: $('#z-sec').checked, prive: $('#z-priv').checked, secours: $('#z-sup').checked }, tr('Redirection enregistrée')));
}
const ACTIONS = { allow: tr('Autorisé'), refuse: tr('Refusé'), deny: tr('Ignoré') };
/* r : regle a modifier ; sans elle, nouvelle regle, avec les valeurs proposees */
function editerAcces(r, propose) {
  const v = r || propose || { reseau: '', action: 'allow', nom: '' };
  const choix = { ...ACTIONS, ...(ACTIONS[v.action] ? {} : { [v.action]: v.action }) };
  boite(r ? tr('Modifier ') + r.reseau : tr('Ajouter une règle d\'accès'), [
    champ('r-net', tr('Réseau ou adresse'), v.reseau, tr('Exemples : 192.168.1.0/24, 2001:db8::/64, 192.168.1.50'), true), champ('r-nom', tr('Nom (facultatif)'), v.nom, tr('Exemple : Invités')),
    h('label', { for: 'r-act' }, tr('Accès')), h('select', { id: 'r-act' }, Object.entries(choix).map(([k, t]) => h('option', { value: k, selected: k === v.action }, t))),
    h('div', { class: 'aide' }, tr('Refusé : l\'appareil reçoit une réponse de refus. Ignoré : il n\'en reçoit aucune.'))
  ], tr('Enregistrer'), b => agir(b, 'reseau', { ancien: r && r.reseau, reseau: $('#r-net').value.trim(), action: $('#r-act').value, nom: $('#r-nom').value.trim() }, tr('Réseau enregistré')));
}

const JOURNAL = { non: [tr('Désactivé'), tr('Rien n\'est enregistré. Choisir ce mode efface ce qui l\'a été.')], sites: [tr('Sites seulement'), tr('Les sites demandés, sans savoir par qui.')], appareils: [tr('Sites et appareils'), tr('Les sites demandés par chaque adresse IP.')] };
function reglerJournal(r) {
  boite(tr('Sites demandés'), [h('fieldset', {}, h('legend', {}, tr('Que faut-il enregistrer ?')), Object.entries(JOURNAL).map(([k, [t, aide]]) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'j-mode', value: k, checked: k === r.mode }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide))))),
    caseC('j-pays', tr('Indiquer le pays des serveurs'), r.pays, tr('L\'interface demande à vos DNS l\'adresse de chaque site, puis cherche son pays dans une base téléchargée chaque mois. Aucun site n\'est transmis à un service de géolocalisation.')),
    h('label', { for: 'j-jours' }, tr('Conservation, en jours')), h('input', { type: 'number', id: 'j-jours', min: 1, max: 30, value: r.jours, required: true }),
    h('p', { class: 'aide espace' }, tr('Ces données montrent la navigation des utilisateurs. Informez-les et, au travail, vérifiez vos obligations (RGPD).'))
  ], tr('Enregistrer'), async b => {
    b.disabled = true;
    try { await api('journal', { mode: $('input[name=j-mode]:checked').value, jours: Number($('#j-jours').value), pays: $('#j-pays').checked }); appareil = ''; avis(tr('Réglage enregistré')); dessiner(); } finally { b.disabled = false; }
  });
}
/* ---------- carte du monde ---------- */
let fondMonde = null, vueMonde = 'monde';
const PALIERS = [[0, '#9dc8f7', tr('moins de 1 %')], [1, '#519ced', tr('1 à 5 %')], [5, '#2370cd', tr('5 à 20 %')], [20, '#0e3d7e', tr('20 % et plus')]];
function carteMonde(parpays, region) {
  const zone = h('div', { class: 'graphe monde' }), total = parpays.reduce((n, p) => n + p[1], 0), de = new Map(parpays.map(p => [p[0], p]));
  const part = c => 100 * de.get(c)[1] / total, couleur = c => de.has(c) ? PALIERS.filter(([min]) => part(c) >= min).pop()[1] : '#e3eaec';
  (fondMonde || (fondMonde = fetch('monde.json').then(r => { if (!r.ok) throw new Error(); return r.json(); }))).then(m => {
    const bulle = h('div', { class: 'bulle', hidden: true }), svg = s('svg', { viewBox: `0 0 ${m.largeur} ${m.hauteur}`, role: 'img', 'aria-label': tr('Carte du monde : part des demandes par pays. Les mêmes chiffres sont dans la liste qui suit.') });
    svg.append(s('path', { d: m.autres, fill: '#e3eaec' }));
    for (const [c, d] of Object.entries(m.pays)) svg.append(s('path', { d, fill: couleur(c), 'data-pays': c }));
    for (const [c, [x, y]] of Object.entries(m.points)) if (de.has(c)) svg.append(s('circle', { cx: x, cy: y, r: 5, fill: couleur(c), 'data-pays': c }));
    const cadrer = () => {
      const europe = vueMonde === 'europe', v = europe ? m.europe : [0, 0, m.largeur, m.hauteur];
      svg.setAttribute('viewBox', v.join(' '));
      for (const p of svg.querySelectorAll('circle')) p.setAttribute('r', 5 * v[2] / m.largeur);
      for (const b of choix.children) b.setAttribute('aria-pressed', b.value === vueMonde);
    };
    const choix = h('div', { class: 'choix' }, [['monde', tr('Monde')], ['europe', tr('Europe')]].map(([k, t]) => h('button', { value: k, onclick: () => { vueMonde = k; cadrer(); } }, t)));
    const survol = e => {
      const c = e.target.dataset && e.target.dataset.pays, p = c && de.get(c), r = zone.getBoundingClientRect();
      bulle.hidden = !c; if (!c) return;
      bulle.replaceChildren(h('b', {}, region(c)), h('div', {}, p ? tr`${pl(p[1], tr('demande'), tr('demandes'))} (${part(c).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} %), ${pl(p[2], tr('site'), tr('sites'))}` : tr('Aucune demande')));
      const x = e.clientX - r.left, y = e.clientY - r.top;
      bulle.style.left = Math.max(0, Math.min(r.width - bulle.offsetWidth, x + (x > r.width / 2 ? -bulle.offsetWidth - 14 : 14))) + 'px';
      bulle.style.top = Math.max(0, Math.min(r.height - bulle.offsetHeight, y + 14)) + 'px';
    };
    svg.addEventListener('pointermove', survol); svg.addEventListener('pointerdown', survol); svg.addEventListener('pointerleave', () => { bulle.hidden = true; });
    zone.append(svg, bulle);
    zone.before(choix); zone.after(h('div', { class: 'legende' }, PALIERS.map(([, f, t]) => { const i = h('i', { class: 'pastille' }); i.style.background = f; return h('span', {}, i, t); })));
    cadrer();
  }).catch(() => { fondMonde = null; zone.replaceChildren(h('p', { class: 'aide' }, tr('Carte non chargée. Actualisez la page.'))); });
  return zone;
}
/* ---------- activite par heure ---------- */
const TEINTES = ['#e8f1fb', '#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#1b64be', '#0e3d7e'];
function vueActivite() {
  const z = h('section', { class: 'carte' }, h('h2', {}, tr('Activité par heure')), h('p', { class: 'aide' }, tr('Lecture…')));
  api('stats/activite').then(l => {
    const jours = [tr('lundi'), tr('mardi'), tr('mercredi'), tr('jeudi'), tr('vendredi'), tr('samedi'), tr('dimanche')], cases = jours.map(() => Array.from({ length: 24 }, () => [0, 0])), dates = new Set();
    for (const [t, n, sec] of l) { const d = new Date(t * 1000), c = cases[(d.getDay() + 6) % 7][d.getHours()]; c[0] += n; c[1] += sec; dates.add(d.toDateString()); }
    const v = cases.map(j => j.map(([n, sec]) => sec >= 600 ? 3600 * n / sec : null)), max = Math.max(1, ...v.flat().map(x => x || 0));
    const teinte = x => x == null ? '' : TEINTES[Math.min(TEINTES.length - 1, Math.floor(x / max * TEINTES.length))];
    if (!v.flat().some(x => x != null)) return z.replaceChildren(h('h2', {}, tr('Activité par heure')), h('p', { class: 'aide' }, tr('Pas encore assez de relevés.')));
    const info = h('p', { class: 'aide', 'aria-live': 'polite' }), repos = dates.size < 14 ? tr`${pl(dates.size, tr('jour mesuré'), tr('jours mesurés'))} : la grille devient fiable après deux semaines.` : tr('Survolez ou touchez une case pour voir sa valeur.');
    info.textContent = repos;
    const dire = (j, i) => tr`${jours[j]}, ${i} h à ${i + 1} h : ${v[j][i] == null ? tr('pas de mesure') : nb(Math.round(v[j][i])) + tr(' requêtes par heure en moyenne')}`;
    const table = h('table', { class: 'chaleur' }, h('thead', {}, h('tr', {}, h('th'), Array.from({ length: 24 }, (_, i) => h('th', { scope: 'col' }, i % 3 ? h('span', { class: 'cache' }, i + tr(' h')) : i + tr(' h'))))),
      h('tbody', {}, jours.map((j, k) => h('tr', {}, h('th', { scope: 'row' }, j.slice(0, 3) + '.'), v[k].map((x, i) => { const c = h('td', { 'aria-label': dire(k, i), 'data-case': k + '-' + i }); c.style.background = teinte(x); return c; })))));
    const montrer = e => { const c = e.target.dataset && e.target.dataset.case; info.textContent = c ? dire(...c.split('-').map(Number)) : repos; };
    table.addEventListener('pointerover', montrer); table.addEventListener('pointerdown', montrer); table.addEventListener('pointerleave', () => { info.textContent = repos; });
    z.replaceChildren(h('div', { class: 'barre serre' }, h('div', {}, h('h2', {}, tr('Activité par heure')), h('span', { class: 'aide' }, tr('Requêtes de tous les serveurs, moyenne sur 28 jours au plus.'))), h('div', { class: 'legende fin' }, h('span', {}, tr('Moins')), h('span', { class: 'rampe' }, TEINTES.map(t => { const i = h('i'); i.style.background = t; return i; })), h('span', {}, tr`Plus (${nb(Math.round(max))} par heure)`))),
      h('div', { class: 'table' }, table), info);
  }).catch(e => z.replaceChildren(h('h2', {}, tr('Activité par heure')), h('p', { class: 'erreur' }, e.message)));
  return z;
}
let parDomaine = true;
function vueSites() {
  const z = h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture…')));
  const RAISONS = { 'sans-reponses': tr('Unbound n\'écrit pas les réponses dans son journal. Ajoutez « log-replies: yes » dans la section server de unbound.conf.'), introuvable: tr('journal d\'Unbound introuvable.'), ancien: tr('agent à mettre à jour avec la commande de la page Réglages.'), injoignable: tr('serveur injoignable au dernier relevé.') };
  const REGIONS = { LAN: tr('Réseau local'), ZZ: tr('Inconnu'), '?': tr('Recherche en attente') };
  const region = c => { if (REGIONS[c]) return REGIONS[c]; try { return new Intl.DisplayNames([LOCALE], { type: 'region' }).of(c); } catch { return c; } };
  const vuePays = x => {
    if (!x.pays) return [];
    const total = x.parpays.reduce((n, p) => n + p[1], 0), max = Math.max(1, ...x.parpays.map(p => p[1])), l = x.parpays.slice(0, 15);
    return [h('div', { class: 'pays' }, h('h3', {}, tr('Pays des serveurs')), x.erreur_pays && h('p', { class: 'erreur' }, x.erreur_pays),
      x.parpays.some(p => !REGIONS[p[0]]) && carteMonde(x.parpays, region),
      l.length ? h('div', { class: 'barres large' }, l.map(([c, n, nbSites, ex]) => { const b = h('i'); b.style.width = `calc((100% - 130px) * ${n / max})`; return h('div', {}, h('span', {}, region(c)), h('div', {}, b, h('span', {}, tr`${nb(n)} (${(100 * n / total).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} %)`)), h('span', { class: 'aide exemples' }, tr`${pl(nbSites, tr('site'), tr('sites'))} : ${ex.join(', ')}${nbSites > ex.length ? '…' : ''}`)); })) : h('p', { class: 'aide' }, tr('Rien pour l\'instant.')),
      h('p', { class: 'aide' }, tr('Pays où l\'adresse du serveur est déclarée. Les grands services mondiaux y figurent souvent aux États-Unis, même s\'ils vous répondent depuis la France. Les demandes bloquées ne sont pas comptées.')))];
  };
  const lire = () => api(`sites?periode=${periode}&appareil=${encodeURIComponent(appareil)}${parDomaine ? '&grouper=1' : ''}`).then(x => {
    const nomDe = ip => (D.ptr.find(p => p.ip === ip) || {}).nom || (((baux && baux.appareils) || []).find(a => a.ip === ip || a.ip6.some(x => x.ip === ip)) || {}).nom;
    const titre = h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Sites demandés')), h('span', { class: 'aide' }, x.mode === 'non' ? tr('Désactivé : aucun site n\'est enregistré.') : `${JOURNAL[x.mode][0]}, ${pl(x.jours, tr('jour conservé'), tr('jours conservés'))}.`)), admin() && h('button', { class: 'fin', onclick: () => reglerJournal(x) }, x.mode === 'non' ? tr('Activer') : tr('Régler')));
    if (x.mode === 'non') return z.replaceChildren(titre);
    const ko = Object.entries(x.etats).filter(([, e]) => e !== 'ok').map(([n, e]) => h('p', { class: 'erreur' }, tr`${n} : ${RAISONS[e] || e}`));
    const table = (t, l, vide) => h('div', {}, h('h3', {}, t), l.length ? h('table', {}, h('tbody', {}, l)) : h('p', { class: 'aide' }, vide));
    const choisir = ip => { appareil = ip; lire(); };
    /* bouton qui ouvre, ou referme, un detail sous sa ligne */
    const deplier = (texte, aide, contenu, classe = '') => h('button', { class: 'lien ' + classe, 'aria-expanded': 'false', title: aide, onclick: async e => {
      const b = e.currentTarget, rangee = b.closest('tr'), ouvert = b.getAttribute('aria-expanded') === 'true';
      b.setAttribute('aria-expanded', String(!ouvert));
      if (ouvert) { if (rangee.nextSibling && rangee.nextSibling.className === 'detail') rangee.nextSibling.remove(); return; }
      const td = h('td', { colspan: rangee.children.length }, h('span', { class: 'aide' }, tr('Lecture…')));
      rangee.after(h('tr', { class: 'detail' }, td));
      try { td.replaceChildren(...await contenu()); } catch (err) { td.replaceChildren(h('span', { class: 'erreur' }, err.message)); }
    } }, texte);
    const nombre = (n, q) => h('td', { class: 'nombre' }, nb(n), q ? h('div', { class: 'aide' }, pl(q, tr('bloquée'), tr('bloquées'))) : null);
    const detail = (titre, lignes) => lignes.length ? h('table', {}, h('caption', {}, titre), h('tbody', {}, lignes)) : h('span', { class: 'aide' }, tr('Rien sur cette période.'));
    const lignesAppareils = (l, valeurs) => l.map(x => h('tr', {}, h('td', {}, x[0] ? [h('button', { class: 'lien', title: tr('Voir toutes les demandes de cet appareil'), onclick: () => choisir(x[0]) }, nomDe(x[0]) || x[0]), nomDe(x[0]) && h('span', { class: 'mono aide' }, x[0])] : tr('Appareil non enregistré')), nombre(...valeurs(x))));
    const lignesSites = l => l.map(([s, n, q]) => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, s)), nombre(n, q)));
    const domaineLien = nom => deplier(nom, tr('Voir les sites et les appareils'), async () => {
      const r = await api(`sites/domaine?periode=${periode}&domaine=${encodeURIComponent(nom)}&appareil=${encodeURIComponent(appareil)}`);
      return [detail(tr('Sites'), lignesSites(r.sites)), x.mode === 'appareils' && !appareil ? detail(tr('Appareils'), lignesAppareils(r.appareils, ([, n, q]) => [n, q])) : ''];
    }, 'mono');
    const siteDe = (nom, echecs) => x.mode !== 'appareils' ? h('span', { class: 'mono' }, nom) : deplier(nom, tr('Voir les appareils'), async () => {
      const l = await api(`sites/appareils?periode=${periode}&site=${encodeURIComponent(nom)}`);
      return [echecs ? detail(tr`Échecs de ${nom} par appareil`, lignesAppareils(l.filter(a => a[3]), a => [a[3]])) : detail(tr`Demandes de ${nom} par appareil`, lignesAppareils(l, ([, n, q]) => [n, q]))];
    }, 'mono');
    const appareilDe = ip => deplier(nomDe(ip) || ip, tr('Voir les sites demandés'), async () => {
      const l = (await api(`sites?periode=${periode}&appareil=${encodeURIComponent(ip)}${parDomaine ? '&grouper=1' : ''}`)).demandes;
      return [detail((parDomaine ? tr('Domaines') : tr('Sites')) + tr(' les plus demandés par ') + (nomDe(ip) || ip), lignesSites(l)), h('button', { class: 'lien', onclick: () => choisir(ip) }, tr('Limiter toute la page à cet appareil'))];
    });
    z.replaceChildren(titre, ...ko,
      ...(x.mode === 'appareils' && x.appareils.length ? [h('div', { class: 'barre' }, h('label', { for: 'j-app', class: 'ligne' }, tr('Appareil')), h('select', { id: 'j-app', class: 'court', onchange: e => choisir(e.target.value) }, h('option', { value: '' }, tr('Tous')), x.appareils.map(([ip]) => h('option', { value: ip, selected: ip === appareil }, nomDe(ip) ? `${nomDe(ip)} (${ip})` : ip))))] : []),
      h('div', { class: 'choix' }, [[true, tr('Par domaine')], [false, tr('Par site')]].map(([k, t]) => h('button', { 'aria-pressed': String(k === parDomaine), onclick: () => { parDomaine = k; lire(); } }, t))),
      h('div', { class: 'colonnes' },
        table(tr('Les plus demandés'), x.demandes.map(([s, n, , nbSites]) => h('tr', {}, h('td', {}, parDomaine ? domaineLien(s) : siteDe(s), nbSites > 1 && h('span', { class: 'aide' }, nb(nbSites) + tr(' sites'))), h('td', { class: 'nombre' }, nb(n)))), x.minutes ? tr`Rien pour l'instant. Relevé toutes les ${x.minutes} minutes.` : tr('Relevés désactivés.')),
        h('div', { class: 'pile' },
          table(tr('Les plus bloqués'), x.bloques.map(([s, n]) => h('tr', {}, h('td', {}, siteDe(s)), h('td', { class: 'nombre' }, nb(n)), h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien', 'aria-label': tr('Ne plus bloquer ') + s, onclick: () => confirmer(tr`Ne plus bloquer ${s} ?`, tr('Une exception sera ajoutée, valable aussi pour ses sous-domaines.'), tr('Ne plus bloquer'), 'blocage', { liste: 'exceptions', ajouter: [s] }, s + tr(' autorisé')) }, tr('Débloquer'))))), tr('Aucun site bloqué.')),
          table(tr('En échec'), x.echecs.map(([s, i, e]) => h('tr', {}, h('td', {}, siteDe(s, true), h('span', { class: 'aide' }, [i && tr('n\'existe pas'), e && (i ? pl(e, tr('erreur'), tr('erreurs')) : tr('erreur du serveur'))].filter(Boolean).join(', '))), h('td', { class: 'nombre' }, nb(i + e)))), x.anciens.length ? tr('Pas encore de relevé.') : tr('Aucun échec.'))),
        x.mode === 'appareils' && !appareil && table(tr('Appareils les plus actifs'), x.appareils.slice(0, 20).map(([ip, n, q]) => h('tr', {}, h('td', {}, appareilDe(ip), nomDe(ip) && h('span', { class: 'mono aide' }, ip)), nombre(n, q))), tr('Aucun appareil.'))),
      x.anciens.length ? h('p', { class: 'erreur' }, tr`Échecs non relevés sur ${x.anciens.join(', ')} : mettez son agent à jour avec la commande de la page Réglages.`) : '',
      x.echecs.length ? h('p', { class: 'aide' }, tr('« N\'existe pas » : souvent un ancien nom ou un appareil mal réglé. « Erreur » : serveur du site injoignable, ou signature DNSSEC invalide.')) : '',
      ...(x.bloques.length && !appareil ? [efficacite()] : []), ...vuePays(x));
  }).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
  /* ce que bloque chaque liste ; a part, car il faut relire les listes */
  function efficacite() {
    const e = h('div', { class: 'pays' }, h('h3', {}, tr('Efficacité des listes')), h('p', { class: 'aide' }, tr('Lecture…')));
    api('sites/listes?periode=' + periode).then(r => {
      const pc = n => r.total ? (100 * n / r.total).toLocaleString(LOCALE, { maximumFractionDigits: 1 }) + tr(' %') : '–';
      e.replaceChildren(h('h3', {}, tr('Efficacité des listes')), h('div', { class: 'table' }, h('table', {}, tete('efficacite', [tr('Liste'), tr('Demandes bloquées'), tr('Bloquées par elle seule'), tr('Sites différents')], { nombres: [1, 2, 3] }),
        h('tbody', {}, r.listes.map(l => h('tr', {}, h('td', {}, tm(l.nom)), h('td', { class: 'nombre', 'data-tri': l.demandes }, `${nb(l.demandes)} (${pc(l.demandes)})`), h('td', { class: 'nombre', 'data-tri': l.seule }, nb(l.seule)), h('td', { class: 'nombre', 'data-tri': l.sites }, nb(l.sites)))), r.autres ? h('tr', { class: 'fixe' }, h('td', { class: 'aide' }, tr('Plus dans aucune liste')), h('td', { class: 'nombre' }, `${nb(r.autres)} (${pc(r.autres)})`), h('td'), h('td')) : null))),
        h('p', { class: 'aide' }, tr('D\'après le contenu actuel des listes. Si une liste bloque des demandes sans jamais être la seule, les autres suffisent.')));
    }).catch(err => e.replaceChildren(h('h3', {}, tr('Efficacité des listes')), h('p', { class: 'erreur' }, err.message)));
    return e;
  }
  lire();
  if (!baux && voit('dhcp')) lireBaux().then(x => { if (x.appareils.length && z.isConnected) lire(); }).catch(() => {});   // noms des appareils, sans retarder l'affichage
  return z;
}

function changerMdp() {
  const mdp = (id, t, a) => [h('label', { for: id }, t), h('input', { type: 'password', id, autocomplete: a, required: true })];
  boite(tr('Changer le mot de passe'), [h('p', { class: 'aide' }, tr`Compte ${D.moi.nom} : ${ROLES[D.moi.role][0].toLowerCase()}.`), mdp('m-act', tr('Mot de passe actuel'), 'current-password'), mdp('m-1', tr('Nouveau mot de passe'), 'new-password'), h('div', { class: 'aide' }, tr('12 caractères au minimum.')), mdp('m-2', tr('Nouveau mot de passe, encore une fois'), 'new-password')],
    tr('Changer'), async () => {
      if ($('#m-1').value !== $('#m-2').value) throw new Error(tr('Les deux saisies diffèrent'));
      await api('motdepasse', { actuel: $('#m-act').value, nouveau: $('#m-1').value });
      avis(tr('Mot de passe changé. Les autres sessions sont fermées.'));
    });
}
/* ---------- DHCP ---------- */
let baux = null;                            // derniere lecture, gardee en memoire seulement
const suite = ok => x => avis(x.avertissement || ok, Boolean(x.avertissement));      // enregistre, mais peut-etre pas sur le secours
const lireBaux = async () => { baux = await api('dhcp'); return baux; };
function relierDhcp(s) {
  boite(s ? tr('Serveur DHCP') : tr('Relier un serveur DHCP'), [
    h('p', { class: 'aide' }, tr('Kea ou ISC dhcpd, en IPv4 et IPv6. Avec Kea, vous pourrez aussi gérer les réservations ; dhcpd est seulement lu.')),
    champ('q-ip', tr('Adresse IP du serveur DHCP'), s && s.hote, null, true), champ('q-port', tr('Port SSH'), String(s ? s.port : 22), null, true)
  ], tr('Enregistrer'), async () => { await api('dhcp', { adresse: $('#q-ip').value.trim(), port: $('#q-port').value.trim() }); baux = null; aller('serveurs'); });
}
const relierDhcpBouton = () => h('button', { class: 'principal', onclick: () => relierDhcp() }, tr('Relier un serveur DHCP'));
/* Serveur DHCP de secours : ajout, mise en service, retrait */
function ajouterSecours() {
  boite(tr('Ajouter un serveur de secours'), [
    h('p', {}, tr('Un second serveur Kea recopie les baux, les réseaux et les réservations du premier. Si le serveur principal s\'arrête, il répond à sa place au bout de 30 secondes.')),
    h('p', { class: 'aide' }, tr('Il lui faut Kea déjà installé (apt install kea-dhcp4-server, et kea-dhcp6-server pour l\'IPv6), une adresse fixe, et une carte dans les mêmes réseaux que le principal.')),
    champ('q-ip', tr('Adresse IP du serveur de secours'), '', null, true), champ('q-port', tr('Port SSH'), '22', null, true)
  ], tr('Ajouter'), async () => { await api('dhcp/secours', { adresse: $('#q-ip').value.trim(), port: $('#q-port').value.trim() }); dessiner(); });
}
const agirSecours = (action, corps, ok, attente) => async b => {
  const t = b.textContent; b.disabled = true; b.textContent = attente;
  try { const x = await api('dhcp/secours/' + action, corps); avis(x.avertissement || ok, Boolean(x.avertissement)); dessiner(); } finally { b.disabled = false; b.textContent = t; }
};
const activerSecours = () => boite(tr('Activer le serveur de secours ?'), [
  h('ul', {}, [tr('Sur le secours, les réseaux et les réservations de Kea sont remplacés par ceux du serveur principal. L\'ancienne configuration est gardée dans /var/backups/unbound-gui-dhcp.'),
    tr('Le serveur principal ne répond pas aux nouvelles demandes pendant quelques secondes. Les appareils déjà connectés gardent leur adresse.'),
    tr('Les deux serveurs échangent leurs baux par une liaison chiffrée : ports TCP 8067 (IPv4) et 8068 (IPv6), à ouvrir entre eux.'),
    tr('Si un pare-feu ou un switch relaie le DHCP, indiquez-y les deux serveurs.')].map(x => h('li', {}, x))),
  h('p', { class: 'aide' }, tr('Si la liaison ne s\'établit pas, tout est remis comme avant.'))
], tr('Activer'), agirSecours('activer', {}, tr('Serveur de secours activé'), tr('Activation…')));
function retirerSecours(s) {
  const forcer = h('input', { type: 'checkbox' });
  boite(tr('Retirer le serveur de secours ?'), s.lie ? [h('p', {}, tr('Le serveur principal restera seul. Kea ne répondra plus aux appareils sur le secours, pour ne pas avoir deux DHCP séparés sur le même réseau.')),
    s.erreur && h('p', { class: 'erreur' }, tr('Le secours ne répond pas : son réglage ne peut pas être changé d\'ici. S\'il redémarre un jour sur ce réseau, il distribuera à nouveau des adresses.')),
    s.erreur && h('label', { class: 'case' }, forcer, h('span', {}, tr('Le retirer quand même : il ne sera plus rallumé sur ce réseau')))] : h('p', {}, tr('Il n\'était pas encore en service.')),
  tr('Retirer'), agirSecours('retirer', { get forcer() { return forcer.checked; } }, tr('Serveur de secours retiré'), tr('Retrait…')), true);
}
const promouvoirSecours = () => boite(tr('Faire du secours le serveur principal ?'), [h('p', {}, tr('À faire si l\'ancien serveur principal est perdu. Le secours, qui répond déjà aux appareils, devient votre seul serveur DHCP, modifiable d\'ici.')),
  h('p', { class: 'erreur' }, tr('Ne rallumez pas l\'ancien serveur tel quel sur ce réseau : il distribuerait aussi des adresses. Réinstallez-le, puis ajoutez-le comme serveur de secours.'))], tr('Confirmer'), agirSecours('promouvoir', {}, tr('Le secours est devenu le serveur principal'), tr('En cours…')), true);
const NIVEAUX = { ok: ['local', tr('En ordre')], attente: ['', tr('En cours')], alerte: ['bloque', tr('À vérifier')], erreur: ['bloque', tr('Problème')] };
const commandeDhcp = (x, ouverte) => x.commande && h('details', ouverte ? { open: '' } : {}, h('summary', {}, tr('Commande pour le relier ou mettre à jour son agent')), h('p', { class: 'aide espace' }, tr('À lancer en root sur ce serveur DHCP.')), h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, x.commande)), h('button', { onclick: copier }, tr('Copier la commande')));
/* Recharger : Kea relit ses fichiers sans s'arreter. Redemarrer : le service s'arrete et repart. */
function relancerDhcp(x, secours, redemarrer) {
  const mot = redemarrer ? tr('Redémarrer') : tr('Recharger'), hote = (secours ? x.secours : x.serveur).hote;
  boite(redemarrer ? tr`Redémarrer le DHCP sur ${hote} ?` : tr`Recharger la configuration du DHCP sur ${hote} ?`, [
    h('p', {}, tr('Utile après une modification faite à la main dans ses fichiers. Les changements faits dans cette interface sont déjà pris en compte.')),
    h('p', { class: 'aide' }, redemarrer ? tr('La configuration est vérifiée avant l\'arrêt. Les nouvelles demandes attendent quelques secondes, et les appareils déjà connectés gardent leur adresse. La machine elle-même ne redémarre pas.') : tr('La configuration est vérifiée, puis Kea la relit sans s\'arrêter. Si elle contient une erreur, rien ne change.')),
    x.secours && x.secours.lie && !secours && h('p', { class: 'aide' }, tr('Vos modifications sont ensuite recopiées sur le serveur de secours.'))
  ], mot, async b => {
    b.disabled = true; b.textContent = tr('En cours…');
    try {
      const y = await api('dhcp/service/' + (redemarrer ? 'redemarrer' : 'relire'), { secours: Boolean(secours) });
      avis(y.avertissement || (redemarrer ? tr('Serveur DHCP redémarré') : tr('Configuration du DHCP rechargée')), Boolean(y.avertissement)); baux = null; dessiner();
    } finally { b.disabled = false; b.textContent = mot; }
  });
}
const boutonsDhcp = (x, secours, marche) => peut('serveurs') && [
  marche && h('button', { class: 'lien', 'aria-label': tr('Recharger le serveur DHCP') + (secours ? tr(' de secours') : ''), onclick: () => relancerDhcp(x, secours, false) }, tr('Recharger')),
  h('button', { class: 'lien', 'aria-label': tr('Redémarrer le serveur DHCP') + (secours ? tr(' de secours') : ''), onclick: () => relancerDhcp(x, secours, true) }, tr('Redémarrer'))];
const versionKea = v => v ? 'Kea ' + v : ['Kea', h('div', { class: 'aide' }, tr('Version inconnue : mettez à jour l\'agent avec la commande ci-dessous.'))];
function carteSecours(x) {
  const s = x.secours, titre = s && h('div', { class: 'barre serre' }, h('h2', { class: 'mono' }, s.hote), h('span', { class: 'note public' }, tr('Secours')), h('span', { class: 'fin' }, plus(s.hote, boutonsDhcp(x, true, !s.erreur), admin() && h('button', { class: 'lien danger', 'aria-label': tr('Retirer le serveur de secours'), onclick: () => retirerSecours(s) }, tr('Retirer')))));
  if (!s) return x.reglable && h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Serveur de secours')), h('span', { class: 'aide' }, tr('Un second serveur Kea prend le relais si celui-ci s\'arrête.'))), h('button', { class: 'fin', onclick: ajouterSecours }, tr('Ajouter un serveur de secours'))));
  if (!s.lie) return h('section', { class: 'carte' }, titre, s.erreur ? h('p', { class: 'erreur' }, s.erreur) : h('p', {}, tr('Relié, mais pas encore en service.')),
    admin() && !s.erreur && h('button', { class: 'principal', onclick: activerSecours }, tr('Activer le secours')), commandeDhcp(x, s.erreur));
  const [classe, mot] = s.niveau === 'ok' && s.a_jour === false ? ['', tr('À recopier')] : NIVEAUX[s.niveau];
  return h('section', { class: 'carte' }, titre, h('p', {}, h('span', { class: 'note ' + classe }, mot), ' ', s.texte), s.erreur && h('p', { class: 'erreur' }, s.erreur),
    !s.erreur && h('dl', {}, h('dt', {}, tr('Logiciel')), h('dd', {}, versionKea(s.kea))),
    zonePaquets(y => y.dhcp_secours),
    s.a_jour !== null && h('p', { class: 'aide' }, s.a_jour ? tr('Réseaux et réservations identiques sur les deux serveurs.') : tr('Réseaux ou réservations différents du serveur principal.')),
    admin() && s.a_jour === false && h('button', { class: 'principal', onclick: e => agirSecours('recopier', {}, tr('Le secours est à jour'), tr('Copie…'))(e.target).catch(y => avis(y.message, true)) }, tr('Recopier maintenant')),
    admin() && s.erreur_principal && s.lu_ici && h('button', { onclick: promouvoirSecours }, tr('En faire le serveur principal')), commandeDhcp(x, s.erreur));
}
/* Serveur DHCP, dans Réglages : meme presentation que les serveurs Unbound */
function carteDhcp() {
  const z = h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture du serveur DHCP…'))));
  const retirer = () => boite(tr('Retirer le serveur DHCP ?'), h('p', {}, tr('Ses appareils ne seront plus affichés ici. Le serveur DHCP lui-même n\'est pas modifié.')), tr('Retirer'), async () => { await api('dhcp', { supprimer: true }); baux = null; dessiner(); }, true);
  const montrer = x => {
    const kea = x.type === 'kea' && !x.erreur, panne = x.erreur || (x.secours && x.secours.erreur_principal) || '';
    if (!x.serveur) return z.replaceChildren(h('section', { class: 'carte' }, h('p', {}, admin() ? tr('Aucun serveur DHCP relié. En reliant le vôtre, vous verrez les appareils du réseau et leurs réservations dans Réseau.') : tr('Aucun serveur DHCP relié.')), admin() && relierDhcpBouton()));
    const principal = h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', { class: 'mono' }, x.serveur.hote), x.secours && h('span', { class: 'note public' }, tr('Principal')),
      h('span', { class: 'fin' }, plus(x.serveur.hote, boutonsDhcp(x, false, kea && !panne), admin() && !x.secours && h('button', { class: 'lien', 'aria-label': tr('Modifier le serveur DHCP'), onclick: () => relierDhcp(x.serveur) }, tr('Modifier')), admin() && !x.secours && h('button', { class: 'lien danger', 'aria-label': tr('Retirer le serveur DHCP'), onclick: retirer }, tr('Retirer'))))),
      panne ? h('p', { class: 'erreur' }, panne) : h('dl', {}, h('dt', {}, tr('Logiciel')), h('dd', {}, x.type === 'kea' ? versionKea(x.kea) : tr('ISC dhcpd, en lecture seulement')),
        !kea && [h('dt', {}, tr('Réseaux')), h('dd', {}, x.reseaux.length ? x.reseaux.map(r => h('div', {}, h('span', { class: 'mono' }, r.reseau), h('span', { class: 'aide' }, r.plages.length ? tr(' : ') + r.plages.map(p => p[0] === p[1] ? p[0] : tr`${p[0]} à ${p[1]}`).join(', ') : tr(' : aucune plage')))) : tr('aucun'))],
        h('dt', {}, tr('Appareils')), h('dd', {}, nb(x.appareils.length))),
      zonePaquets(y => y.dhcp),
      commandeDhcp(x, panne && !(x.secours && x.secours.lu_ici)));
    const second = carteSecours(x);
    z.replaceChildren(...(x.secours ? [h('div', { class: 'deux' }, principal, second)] : [principal, second || '']));
  };
  lireBaux().then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  return z;
}
/* Un reseau (ou VLAN) peut avoir une partie IPv4 et une partie IPv6 : elles sont reunies par leur VLAN, sinon par leur nom */
function grouper(l) {
  const r = new Map();
  l.forEach((s, i) => {
    const cle = s.vlan ? 'v' + s.vlan : s.nom ? 'n' + s.nom : 'i' + i, d = r.get(cle);
    if (d && !d[s.v]) d[s.v] = s; else r.set(d ? 'i' + i : cle, { [s.v]: s });
  });
  return [...r.values()];
}
const DUREES = [[600, '10 minutes'], [3600, tr('1 heure')], [28800, tr('8 heures')], [43200, tr('12 heures')], [86400, tr('1 jour')], [259200, tr('3 jours')], [604800, tr('7 jours')], [2592000, tr('30 jours')]];
const duree = s => (DUREES.find(d => d[0] === s) || [0, s % 3600 ? s % 60 ? nb(s) + tr(' secondes') : nb(s / 60) + tr(' minutes') : nb(s / 3600) + tr(' heures')])[1];
const plageTexte = p => p[0] === p[1] ? p[0] : tr`${p[0]} à ${p[1]}`;
function carteOccupation(x) {
  if (!x.occupation.length) return '';
  const nomDe = p => { const r = x.reseaux.find(r => r.plages.some(q => q[0] === p.debut && q[1] === p.fin)); return r && (r.nom || r.reseau); };
  return h('section', { class: 'carte' }, h('h2', {}, tr('Occupation des plages')), h('p', { class: 'aide' }, tr('Baux en cours, et adresses réservées dans la plage.')), h('div', { class: 'plages' }, x.occupation.map(p => {
    const i = h('i'); i.style.width = (p.total ? Math.min(100, 100 * p.pris / p.total) : 0) + '%';
    return h('div', {}, h('div', {}, h('b', {}, nomDe(p)), h('div', { class: 'mono aide' }, tr`${p.debut} à ${p.fin}`)), p.total ? h('div', { class: 'jauge' + (p.texte ? ' pleine' : '') }, i) : h('div'),
      h('div', {}, p.total ? tr`${nb(p.pris)} sur ${nb(p.total)} (${(100 * p.pris / p.total).toLocaleString(LOCALE, { maximumFractionDigits: 0 })} %)` : pl(p.pris, tr('adresse prise'), tr('adresses prises')), p.texte && h('div', {}, h('span', { class: 'note bloque' }, p.pris >= p.total ? tr('Pleine') : tr('Presque pleine')))));
  })));
}
function carteReseaux(x) {
  const groupes = grouper(x.reseaux), partout = (g, f) => ['4', '6'].filter(v => g[v]).map(v => f(g[v], v));
  const titre = g => { const s = g[4] || g[6]; return s.nom || (s.vlan ? 'VLAN ' + s.vlan : s.reseau); };
  const supprimer = g => {
    const n = partout(g, s => s.reservations).reduce((a, b) => a + b, 0);
    boite(tr`Supprimer ${titre(g)} ?`, [h('p', {}, tr('Kea ne donnera plus d\'adresse aux appareils de ce réseau. Ceux qui en ont une la perdront à la fin de leur bail.')), h('p', { class: 'mono' }, partout(g, s => s.reseau).join(', ')),
      n > 0 && h('p', { class: 'erreur' }, tr`${pl(n, tr('réservation sera supprimée'), tr('réservations seront supprimées'))} avec ce réseau.`)], tr('Supprimer'),
      async b => { b.disabled = true; try { await api('dhcp/reseau', { droits: x.droits, ancien: Object.fromEntries(partout(g, (s, v) => [v, s.reseau])) }).then(suite(tr('Réseau supprimé de Kea'))); await rafraichir(true); } finally { b.disabled = false; } }, true);
  };
  const lignes = (g, f) => partout(g, (s, v) => h('div', { class: 'famille' }, f(s, v)));
  const heritee = (s, k) => s.propre[k] && s.propre[k].length ? s.propre[k].join(', ') : s.herite[k] && s.herite[k].length ? s.herite[k].join(', ') : '';
  return h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Réseaux et plages')), h('span', { class: 'aide' }, tr('Un réseau par VLAN, en IPv4, en IPv6 ou les deux.'))), x.reglable && h('button', { class: 'principal fin', onclick: () => editerReseauDhcp(x) }, tr('Ajouter un réseau DHCP'))),
    !x.reglable && admin() && h('p', { class: 'note' }, x.interfaces.length ? x.secours && x.secours.lu_ici ? tr('Lu sur le serveur de secours. Les changements se font sur le serveur principal, quand il sera revenu.') : tr('La configuration de Kea ne peut pas être modifiée d\'ici.') : tr('Pour ajouter ou modifier des réseaux, mettez à jour l\'agent avec la commande ci-dessus.')),
    ['4', '6'].filter(v => !(v in x.droits)).map(v => h('p', { class: 'aide' }, tr`Kea n'est pas en marche en IPv${v} sur ce serveur.`)),
    h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('kea', [tr('Réseau'), tr('Adresses'), tr('Plages distribuées'), tr('Passerelle et DNS'), tr('Bail'), '']),
      h('tbody', {}, groupes.length ? groupes.map(g => { const s = g[4] || g[6]; return h('tr', {},
        h('td', { 'data-tri': titre(g) }, h('b', {}, s.nom || h('span', { class: 'aide' }, tr('Sans nom'))), s.vlan && h('div', {}, h('span', { class: 'note public' }, 'VLAN ' + s.vlan)), h('div', { class: 'aide' }, s.carte ? tr('Carte ') + s.carte : s.relais.length ? tr('Relais ') + s.relais.join(', ') : s.par_relais ? tr('Par un relais') : '')),
        h('td', {}, lignes(g, s => h('span', { class: 'mono' }, s.reseau))),
        h('td', {}, lignes(g, s => s.plages.length ? s.plages.map(p => h('span', { class: 'mono' }, plageTexte(p))) : h('span', { class: 'aide' }, tr('aucune')))),
        h('td', {}, lignes(g, (s, v) => [v === '4' && h('div', { class: 'aide' }, heritee(s, 'passerelle') ? tr('Passerelle ') + heritee(s, 'passerelle') : tr('Pas de passerelle')), v === '6' && s.routeur && h('div', { class: 'aide' }, tr('Passerelle ') + s.routeur), h('div', { class: 'aide' }, heritee(s, 'dns') ? 'DNS ' + heritee(s, 'dns') : tr('Pas de DNS'))])),
        h('td', { 'data-tri': s.propre.duree || s.herite.duree || '' }, lignes(g, s => h('span', { class: 'entier' }, duree(s.propre.duree || s.herite.duree)))),
        h('td', { class: 'actions' }, x.reglable && [h('button', { class: 'lien', 'aria-label': tr('Modifier ') + titre(g), onclick: () => editerReseauDhcp(x, g) }, tr('Modifier')), ' ', h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + titre(g), onclick: () => supprimer(g) }, tr('Supprimer'))])); }) : h('tr', {}, h('td', { colspan: 6, class: 'vide' }, tr('Aucun réseau.')))))));
}
/* g : reseau a modifier ({4: ..., 6: ...}) ; sans lui, nouveau reseau */
function editerReseauDhcp(x, g) {
  const s = g ? g[4] || g[6] : { nom: '', vlan: null, carte: '', relais: [] }, relais = g ? [...new Set(['4', '6'].flatMap(v => g[v] ? g[v].relais : []))] : [];
  const parRelais = g ? ['4', '6'].some(v => g[v] && g[v].par_relais) : true, mode = s.carte ? 'carte' : parRelais ? 'relais' : 'auto';
  const isoles = v => g && g[v] ? [] : x.reseaux.filter(r => r.v === v && !r.nom && !r.vlan && grouper(x.reseaux).some(y => y[v] === r && !y[v === '4' ? '6' : '4']) && !(g && (g[4] === r || g[6] === r)));
  const famille = v => {
    const z = h('div', {}), d = g && g[v], gv = x.dns_geres.filter(a => a.includes(':') === (v === '6')).join(', ');
    const remplir = d => {
      const id = k => `k-${k}${v}`, zone = (k, texte, val, aide, ph) => [h('label', { for: id(k) }, texte), h('input', { type: 'text', id: id(k), class: 'mono', value: val || '', placeholder: ph || '', autocomplete: 'off', spellcheck: 'false' }), aide && h('div', { class: 'aide' }, aide)];
      const ex = v === '4' ? ['192.168.20.0/24', '192.168.20.100 - 192.168.20.199', '192.168.20.1'] : ['2001:db8:20::/64', '2001:db8:20::1000 - 2001:db8:20::1fff'], her = d ? d.herite : { dns: [], domaine: [], duree: null, passerelle: [] };
      const du = d ? d.propre.duree : v === '4' ? 86400 : null;
      const nets = zone('reseau', tr('Réseau'), d && d.reseau, null, ex[0]); if (d) nets[1].readOnly = true;
      z.replaceChildren(...[...nets, h('label', { for: id('plages') }, tr('Plages à distribuer')), h('textarea', { id: id('plages'), rows: 2, placeholder: ex[1], spellcheck: 'false', value: d ? d.plages.map(p => p.join(' - ')).join('\n') : '' }), h('div', { class: 'aide' }, tr('Une par ligne. Aucune : seuls les appareils réservés reçoivent une adresse.')),
        v === '4' && zone('passerelle', tr('Passerelle'), d && d.propre.passerelle.join(', '), null, her.passerelle.join(', ') || ex[2]), v === '6' && zone('passerelle', tr('Passerelle'), d && d.routeur, tr('Notée dans le plan seulement. En IPv6, le DHCP ne transmet pas la passerelle : c\'est votre routeur qui l\'annonce aux appareils.'), '2001:db8:20::1'), zone('dns', tr('Serveurs DNS'), d ? d.propre.dns.join(', ') : gv, d && !d.propre.dns.length && her.dns.length ? tr('Vide : ceux du réglage général de Kea.') : null, her.dns.join(', ')),
        zone('domaine', tr('Domaine'), d && d.propre.domaine.join(', '), null, her.domaine.join(', ') || tr('facultatif')),
        h('label', { for: id('duree') }, tr('Durée des baux')), h('select', { id: id('duree') }, h('option', { value: '', selected: !du }, tr('Réglage général de Kea') + (her.duree ? ` (${duree(her.duree)})` : '')), DUREES.map(([n, t]) => h('option', { value: String(n), selected: du === n }, t)), du && !DUREES.some(e => e[0] === du) && h('option', { value: String(du), selected: true }, duree(du)))].flat().filter(Boolean));
    };
    const libres = isoles(v), dispo = v in x.droits;
    if (!dispo) z.append(h('p', { class: 'aide' }, tr`Kea n'est pas en marche en IPv${v} sur ce serveur.`));
    else if (d) remplir(d);
    const autre = g && g[v === '4' ? '6' : '4'];
    const garder = d && dispo && autre && h('select', { 'aria-label': tr`Partie IPv${v}`, onchange: e => { e.target.value ? remplir(d) : z.replaceChildren(h('p', { class: 'erreur' }, tr`La partie IPv${v} sera supprimée de Kea` + (d.reservations ? tr`, avec ${pl(d.reservations, tr('réservation'), tr('réservations'))}.` : '.'))); } }, h('option', { value: '1' }, tr`Garder l'IPv${v}`), h('option', { value: '' }, tr`Supprimer l'IPv${v}`));
    const choix = !d && dispo && h('select', { 'aria-label': tr`Partie IPv${v}`, id: 'k-choix' + v, onchange: e => { const c = e.target.value; c === '' ? z.replaceChildren() : remplir(c === 'neuf' ? null : libres[Number(c)]); } }, h('option', { value: '', selected: v === '6' || Boolean(g) }, tr`Pas d'IPv${v}`), h('option', { value: 'neuf', selected: v === '4' && !g }, tr('Nouveau réseau')), libres.map((r, i) => h('option', { value: String(i) }, tr('Réseau existant ') + r.reseau)));
    if (!d && dispo && v === '4' && !g) remplir(null);
    return { noeud: h('fieldset', {}, h('legend', {}, 'IPv' + v), choix, garder, z), ancien: () => d ? d.reseau : choix && /^\d+$/.test(choix.value) ? libres[Number(choix.value)].reseau : '' };
  };
  const f4 = famille('4'), f6 = famille('6'), cartes = x.interfaces, val = id => $(id) ? $(id).value.trim() : '';
  const zRelais = h('div', { hidden: mode !== 'relais' }, champ('k-relais', tr('Adresse du relais'), relais.join(', '), tr('Facultatif. À remplir seulement si le relais transmet depuis une adresse hors de ce réseau.'), true), x.relais.length > 0 && h('div', { class: 'aide' }, tr`Dans le relais, indiquez ${x.secours && x.secours.lie ? tr('les deux serveurs') : tr('ce serveur')} : ` + x.relais.join(', ') + '.')), zCarte = h('div', { hidden: mode !== 'carte' }, h('label', { for: 'k-carte' }, tr('Carte réseau')), h('select', { id: 'k-carte' }, cartes.map(c => h('option', { value: c.nom, selected: c.nom === s.carte }, c.nom + (c.vlan ? ` (VLAN ${c.vlan})` : '') + (c.adresses.length ? tr(' : ') + c.adresses.join(', ') : tr(' : sans adresse'))))), h('div', { class: 'aide' }, tr('La carte doit déjà exister sur le serveur, avec une adresse dans ce réseau.')));
  const bouton = (k, t, aide) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'k-mode', value: k, checked: k === mode, onchange: () => { zRelais.hidden = k !== 'relais'; zCarte.hidden = k !== 'carte'; } }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide)));
  boite(g ? tr('Modifier ') + (s.nom || s.reseau) : tr('Ajouter un réseau DHCP'), [h('div', { class: 'colonnes serrees' }, h('div', {}, champ('k-nom', tr('Nom'), s.nom)), h('div', {}, champ('k-vlan', tr('Numéro de VLAN'), s.vlan ? String(s.vlan) : '', tr('Facultatif, pour information.'), true))),
    h('div', { class: 'colonnes' }, f4.noeud, f6.noeud),
    h('fieldset', {}, h('legend', {}, tr('Comment les demandes arrivent')), mode === 'auto' && bouton('auto', tr('Comme aujourd\'hui'), tr('Aucun réglage particulier : Kea reconnaît le réseau à l\'adresse du relais ou de la carte.')),
      bouton('relais', tr('Par un relais DHCP'), tr('Le pare-feu ou le switch de ce VLAN transmet les demandes au serveur.')), zRelais, bouton('carte', tr('Par une carte réseau du serveur'), tr('Le serveur a lui-même une carte dans ce réseau.')), zCarte),
    !g && h('p', { class: 'note' }, tr('Vérifiez qu\'aucun autre DHCP ne sert déjà ce réseau, par exemple votre pare-feu ou votre box.'))
  ], tr('Enregistrer'), async b => {
    const m = $('input[name=k-mode]:checked').value, neuf = { nom: val('#k-nom'), vlan: val('#k-vlan'), carte: m === 'carte' ? val('#k-carte') : '', par_relais: m === 'relais', relais: m === 'relais' ? val('#k-relais') : '' };
    for (const v of ['4', '6']) for (const k of ['reseau', 'plages', 'passerelle', 'dns', 'domaine', 'duree']) neuf[k + v] = val(`#k-${k}${v}`);
    b.disabled = true;
    try { await api('dhcp/reseau', { droits: x.droits, ancien: { 4: f4.ancien(), 6: f6.ancien() }, neuf }).then(suite(tr('Réseau enregistré dans Kea'))); await rafraichir(true); } finally { b.disabled = false; }
  });
  $('#boite').classList.add('large');
}
/* Pages de la page Réglages */
/* Premieres adresses libres, reseau par reseau (calculees par le serveur) */
const versGrand = ip => { const [a, b = ''] = ip.split('::'), g = a ? a.split(':') : [], d = b ? b.split(':') : []; return [...g, ...Array(ip.includes('::') ? 8 - g.length - d.length : 0).fill('0'), ...d].reduce((n, x) => n * 65536n + BigInt('0x' + x), 0n); };
const dansReseau = (ip, r) => { if (!ip || !r || ip.includes(':') !== r.includes(':')) return false; const [d, l] = r.split('/'); return ip.includes(':') ? versGrand(ip) >> BigInt(128 - l) === versGrand(d) >> BigInt(128 - l) : Math.floor(versNb(ip) / 2 ** (32 - l)) === Math.floor(versNb(d) / 2 ** (32 - l)); };
const lieuDe = (l, ip) => l.find(x => dansReseau(ip, x.reseau) || dansReseau(ip, x.reseau6));
const proposer = (id, ip) => ip ? h('div', { class: 'aide' }, tr('Première libre : '), h('button', { type: 'button', class: 'lien mono', onclick: () => { $('#' + id).value = ip; } }, ip)) : '';
const choisirLieu = (l, id4, id6, choisi) => l.length > 0 && (l.length > 1 || !choisi) && [h('label', { for: 'l-lieu' }, tr('Réseau')), h('select', { id: 'l-lieu', onchange: e => { const x = l[e.target.value]; for (const [id, ip] of [[id4, x && x.ip], [id6, x && x.ip6]]) if ($('#' + id)) $('#' + id).value = ip || ''; } }, !choisi && h('option', { value: '' }, tr('Choisir un réseau')), l.map((x, i) => h('option', { value: String(i) }, [x.nom, x.reseau || x.reseau6].filter(Boolean).join(' · ')))), h('div', { class: 'aide' }, tr('Remplit les premières adresses libres.'))];
/* a : appareil de la liste ; sans lui, nouvelle reservation */
function editerReservation(a) {
  const d = baux.droits, r6 = a ? a.ip6.filter(x => x.reserve) : [], v6 = r6[0] || (a && a.ip6[0]) || {}, r4 = a && a.ip && a.reserve ? a.ip : '', modif = r4 || r6.length;
  const v = a || { nom: '', mac: '', ip: '' }, lieu = a ? lieuDe(baux.libres, a.ip) || lieuDe(baux.libres, v6.ip) : baux.libres[0];
  const envoyer = async () => {
    const val = id => $(id) ? $(id).value.trim() : '';
    await api('dhcp/reservation', { droits: d, ancien: modif ? { ip: d['4'] ? r4 : '', ip6: d['6'] ? r6.slice(0, 1).map(x => x.ip) : [] } : null, neuf: { nom: val('#r-nom'), mac: val('#r-mac'), ip: val('#r-ip'), ip6: val('#r-ip6'), duid: val('#r-duid') } }).then(suite(tr('Réservation enregistrée dans Kea')));
    await rafraichir(true);
  };
  boite(modif ? tr('Modifier la réservation') : a ? tr('Réserver une adresse') : tr('Ajouter une réservation'), [
    champ('r-nom', tr('Nom'), modif ? v.nom : etiquette(v.nom), tr('Facultatif. Lettres sans accent, chiffres et tirets.')), champ('r-mac', tr('Adresse MAC'), v.mac, tr('Exemple : 00:11:22:33:44:55'), true),
    !a && choisirLieu(baux.libres, 'r-ip', 'r-ip6', true),
    d['4'] ? [champ('r-ip', tr('Adresse IPv4'), a ? v.ip : lieu && lieu.ip, tr('Elle peut se trouver dans une plage dynamique : Kea ne la donnera à aucun autre appareil.'), true), a && proposer('r-ip', lieu && lieu.ip)] : null,
    d['6'] ? [champ('r-ip6', tr('Adresse IPv6'), !a ? lieu && lieu.ip6 : modif && !r6.length ? '' : v6.ip, tr('Facultatif. Videz ce champ si l\'appareil n\'utilise pas DHCPv6.'), true), a && proposer('r-ip6', lieu && lieu.ip6), champ('r-duid', tr('Identifiant IPv6 (DUID)'), v6.duid, tr('Facultatif. S\'il est vide, l\'adresse MAC est utilisée ; certains appareils ne la transmettent pas en IPv6.'), true)] : null,
    h('p', { class: 'aide espace' }, tr('Si l\'adresse change, l\'appareil la prendra au renouvellement de son bail, ou en se reconnectant au réseau.'))
  ], tr('Enregistrer'), async b => { b.disabled = true; try { await envoyer(); } finally { b.disabled = false; } });
}
function supprimerReservation(a) {
  const d = baux.droits, ancien = { ip: d['4'] && a.ip && a.reserve ? a.ip : '', ip6: d['6'] ? a.ip6.filter(x => x.reserve).map(x => x.ip) : [] };
  const i = [ancien.ip, ...ancien.ip6].filter(Boolean);
  boite(tr('Supprimer la réservation ?'), h('p', {}, tr`${a.nom || a.mac || tr('Cet appareil')} n'aura plus d'adresse fixe : ${i.join(', ')} pourra être donnée à un autre appareil si elle est dans une plage dynamique.`), tr('Supprimer'), async () => {
    await api('dhcp/reservation', { droits: d, ancien, neuf: null }).then(suite(tr('Réservation supprimée de Kea')));
    await rafraichir(true);
  }, true);
}
/* nom d'appareil -> etiquette DNS : « iPhone de Léa » -> iphone-de-lea */
const etiquette = nom => nom.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
function domaineCourant() {
  const n = new Map();
  for (const x of D.noms) n.set(domaineDe(x.nom), (n.get(domaineDe(x.nom)) || 0) + 1);
  return ([...n].sort((a, b) => b[1] - a[1])[0] || [''])[0];
}

/* ---------- acces en HTTPS ---------- */
const jour = s => new Date(s * 1000).toLocaleDateString(LOCALE, { dateStyle: 'long' });
const acces = async (action, corps, ok) => { await api('acces/' + action, corps); if (ok) avis(ok); dessiner(); };
const lireFichier = (f, base64) => new Promise((oui, non) => { const l = new FileReader(); l.onload = () => oui(base64 ? l.result.split(',')[1] : l.result); l.onerror = () => non(new Error(tr('Fichier illisible'))); base64 ? l.readAsDataURL(f) : l.readAsText(f); });
const secret = (id, texte, aide) => [h('label', { for: id }, texte), h('input', { type: 'password', id, class: 'mono', autocomplete: 'new-password' }), aide && h('div', { class: 'aide' }, aide)];
const fichier = (id, texte, types, aide) => [h('label', { for: id }, texte), h('input', { type: 'file', id, accept: types }), aide && h('div', { class: 'aide' }, aide)];
const nommerAcces = x => boite(tr('Nom de l\'interface'), [champ('w-nom', tr('Nom complet'), x.nom, tr('Exemple : dns.example.com. Laissez vide pour ne plus en utiliser.'), true),
  h('p', { class: 'aide espace' }, tr('Pour Let\'s Encrypt, prenez un nom dans un domaine qui vous appartient. Il peut ne marcher que chez vous.'))], tr('Enregistrer'), () => acces('nom', { nom: $('#w-nom').value }, tr('Nom enregistré')));
function importerCertificat(x) {
  const pem = h('div', {}, fichier('w-cert', tr('Certificat (PEM, CRT)'), '.pem,.crt,.cer,.txt', tr('Avec les certificats intermédiaires, s\'ils sont dans un autre fichier : choisissez les deux.')), fichier('w-cle', tr('Clé privée (PEM, KEY)'), '.pem,.key,.txt', tr('Inutile si elle est déjà dans le fichier du certificat.')));
  const pfx = h('div', { hidden: true }, fichier('w-pfx', tr('Fichier PFX ou P12'), '.pfx,.p12'));
  pem.querySelector('#w-cert').multiple = true;
  const choix = h('select', { id: 'w-forme', onchange: e => { pem.hidden = e.target.value === 'pfx'; pfx.hidden = !pem.hidden; } }, h('option', { value: 'pem' }, tr('Fichiers PEM : certificat et clé')), h('option', { value: 'pfx' }, tr('Fichier PFX ou P12 (Windows)')));
  boite(tr('Importer un certificat'), [h('p', {}, tr`Il doit être valable pour ${x.nom}.`), h('label', { for: 'w-forme' }, tr('Format')), choix, pem, pfx, secret('w-mdp', tr('Mot de passe'), tr('Seulement si le fichier PFX ou la clé en a un. Il n\'est pas gardé.'))], tr('Importer'), async b => {
    const f = id => [...$(id).files], corps = { mot_de_passe: $('#w-mdp').value };
    if (choix.value === 'pfx') { if (!f('#w-pfx').length) throw new Error(tr('Choisissez un fichier')); corps.pfx = await lireFichier(f('#w-pfx')[0], true); }
    else { if (!f('#w-cert').length) throw new Error(tr('Choisissez le fichier du certificat')); corps.certificat = (await Promise.all(f('#w-cert').map(y => lireFichier(y)))).join('\n'); corps.cle = (await Promise.all(f('#w-cle').map(y => lireFichier(y)))).join('\n'); }
    b.disabled = true; try { await acces('importer', corps, tr('Certificat installé')); } finally { b.disabled = false; }
  });
}
async function demanderAcme(x) {
  const zone = h('div', {}), a = x.acme, vu = await api('acces/dns').catch(() => ({ code: '', serveurs: [] })), depart = a.fournisseur || vu.code || 'ovh';
  const nomDe = c => tm(x.fournisseurs.find(f => f.code === c).nom), qui = h('p', { class: 'aide' });
  const choix = h('select', { id: 'w-four', onchange: () => montrer() }, x.fournisseurs.map(f => h('option', { value: f.code, selected: f.code === depart }, tm(f.nom))));
  const montrer = () => {
    const f = x.fournisseurs.find(y => y.code === choix.value), deja = a.fournisseur === f.code;
    const ecart = vu.code && vu.code !== f.code && f.code !== 'autre';
    qui.className = ecart ? 'erreur' : 'aide';
    qui.textContent = !vu.zone ? '' : vu.code ? tr`D'après le DNS public, ${vu.zone} est géré par ${nomDe(vu.code)}.` + (ecart ? tr(' Choisissez-le, sinon la demande échouera.') : '') : tr`Serveurs DNS publics de ${vu.zone} : ${vu.serveurs.join(', ')}.`;
    zone.replaceChildren(...[f.aide && h('p', { class: 'aide' }, f.aide), f.code === 'autre' ? [champ('w-code', tr('Code du fournisseur'), deja ? a.code : '', tr('Plus de 150 sont listés, avec leurs variables, sur https://go-acme.github.io/lego/dns/'), true),
      h('label', { for: 'w-var' }, tr('Variables')), h('textarea', { id: 'w-var', rows: 4, spellcheck: 'false', placeholder: tr('NOM=valeur') }), h('div', { class: 'aide' }, deja ? tr('Une par ligne. Laissez vide pour garder celles déjà enregistrées.') : tr('Une par ligne.'))]
      : f.champs.map(c => c.secret ? secret('w-' + c.id, c.texte, deja && tr('Laissez vide pour garder celui déjà enregistré.')) : champ('w-' + c.id, c.texte, deja ? a.valeurs[c.id] : '', null, true))].flat(3).filter(Boolean));
  };
  montrer();
  boite(tr('Certificat de Let\'s Encrypt'), [h('p', {}, tr`Gratuit et renouvelé tout seul. Pour prouver que ${x.nom} est à vous, l'interface crée un enregistrement temporaire dans votre DNS public. Rien n'est ouvert vers Internet.`),
    x.local && h('p', { class: 'erreur' }, tr('Ce nom se termine comme un domaine interne : Let\'s Encrypt le refusera. Importez plutôt un certificat.')),
    champ('w-email', tr('Adresse e-mail'), a.email, tr('Pour le compte Let\'s Encrypt.')), h('label', { for: 'w-four' }, tr('Où est géré le DNS de votre domaine ?')), choix, qui, zone,
    caseC('w-ok', tr('J\'accepte les conditions de Let\'s Encrypt'), false, tr('Le nom de l\'interface apparaîtra dans les registres publics de certificats.'))], tr('Demander le certificat'), async b => {
    const f = choix.value, valeurs = f === 'autre' ? { code: $('#w-code').value, variables: $('#w-var').value } : Object.fromEntries(x.fournisseurs.find(y => y.code === f).champs.map(c => [c.id, $('#w-' + c.id).value]));
    b.disabled = true; try { await acces('acme', { email: $('#w-email').value, fournisseur: f, valeurs, accord: $('#w-ok').checked }); } finally { b.disabled = false; }
  });
}
function pageAcces(z) {
  const montrer = x => {
    const c = x.certificat, noms = Object.entries(x.dns), sans = noms.filter(([, l]) => l && !l.length).map(([n]) => n), autre = noms.filter(([, l]) => l && l.length && x.ip && !l.includes(x.ip)), reste = c ? Math.floor((c.fin * 1000 - Date.now()) / 864e5) : 0;
    z.replaceChildren(x.proxy ? h('div', { class: 'bandeau carte' }, tr('HTTPS=oui est réglé dans .env : l\'interface est déjà derrière un proxy HTTPS. Vous n\'avez alors pas besoin de cette page.')) : '',
      h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, tr('1. Nom de l\'interface')), h('button', { class: 'fin', onclick: () => nommerAcces(x) }, x.nom ? tr('Modifier') : tr('Donner un nom'))),
        !x.nom ? h('p', { class: 'aide' }, tr('Un nom complet, comme dns.example.com, à la place de l\'adresse IP.')) : [h('p', { class: 'mono' }, x.nom),
          sans.length ? h('p', {}, tr`Ce nom n'existe pas encore sur ${new Intl.ListFormat(LOCALE).format(sans)}. `, x.ip && h('button', { onclick: e => { e.target.disabled = true; api('nom', { nom: x.nom, a: [x.ip], aaaa: [], sous_domaines: false, inverse: false }).then(async () => { await charger(); avis(tr('Nom créé sur vos serveurs DNS')); }).catch(y => { e.target.disabled = false; avis(y.message, true); }); } }, tr`Le créer vers ${x.ip}`))
            : autre.length ? h('p', { class: 'aide' }, tr`Vos serveurs DNS donnent ${autre[0][1].join(', ')} pour ce nom. L'adresse réglée dans .env est ${x.ip}.`)
              : noms.some(([, l]) => l) && h('p', { class: 'aide' }, tr('Vos serveurs DNS connaissent ce nom.'))]),
      h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, tr('2. Certificat')), x.nom && !x.en_cours && h('span', { class: 'fin' }, h('button', { class: c ? '' : 'principal', onclick: e => { const b = e.target; b.disabled = true; demanderAcme(x).catch(y => avis(y.message, true)).finally(() => { b.disabled = false; }); } }, 'Let\'s Encrypt'), ' ', h('button', { onclick: () => importerCertificat(x) }, tr('Importer')))),
        x.en_cours ? h('p', {}, h('span', { class: 'note' }, tr('En cours')), tr(' Demande à Let\'s Encrypt. Elle dure souvent une à deux minutes, parfois plus selon le fournisseur DNS.')) : [
          x.erreur && h('p', { class: 'erreur' }, x.erreur),
          !x.nom ? h('p', { class: 'aide' }, tr('Donnez d\'abord un nom à l\'interface.')) : !c && !x.erreur && h('p', { class: 'aide' }, tr('Let\'s Encrypt est gratuit et se renouvelle tout seul. Vous pouvez aussi importer votre propre certificat.'))],
        c && [h('dl', {}, h('dt', {}, tr('Origine')), h('dd', {}, x.source === 'acme' ? tr('Let\'s Encrypt, renouvelé automatiquement') : tr('Importé')), h('dt', {}, tr('Délivré par')), h('dd', {}, c.emetteur || tr('inconnu')), h('dt', {}, tr('Valable pour')), h('dd', { class: 'mono' }, c.noms.join(', ')),
          h('dt', {}, tr('Expire le')), h('dd', {}, `${jour(c.fin)} `, h('span', { class: 'note ' + (reste < 0 ? 'bloque' : reste < 15 ? '' : 'local') }, reste < 0 ? tr('expiré') : tr`dans ${reste} jours`))),
        !c.public && h('p', { class: 'aide' }, tr('Ce certificat vient d\'une autorité interne, ou il lui manque un certificat intermédiaire. Les navigateurs afficheront un avertissement s\'ils ne connaissent pas cette autorité.')),
        !x.en_cours && h('p', { class: 'espace' }, x.source === 'acme' && h('button', { onclick: e => { e.target.disabled = true; acces('renouveler', {}).catch(y => avis(y.message, true)); } }, tr('Renouveler maintenant')), ' ',
          h('button', { class: 'danger', onclick: () => boite(tr('Retirer le certificat ?'), h('p', {}, tr('L\'interface ne sera plus accessible qu\'en HTTP. Le certificat, sa clé et les identifiants du fournisseur DNS sont effacés.')), tr('Retirer'), () => acces('retirer', {}, tr('Certificat retiré')), true) }, tr('Retirer')))]),
      h('section', { class: 'carte' }, h('h2', {}, tr('3. Ouvrir en HTTPS')), !x.actif ? h('p', { class: 'aide' }, tr('Disponible une fois le certificat installé.')) : [
        x.securise ? h('p', {}, h('span', { class: 'note local' }, tr('Sécurisé')), tr(' Vous utilisez l\'interface en HTTPS.')) : h('p', {}, tr('L\'adresse est prête : '), h('a', { href: x.adresse }, x.adresse), tr('. Il faudra vous y reconnecter.')),
        h('label', { class: 'case' }, h('input', { type: 'checkbox', checked: x.redirige, disabled: !x.securise && !x.redirige, onchange: e => acces('redirection', { oui: e.target.checked }, e.target.checked ? tr('L\'interface s\'ouvre maintenant toujours en HTTPS') : tr('L\'interface s\'ouvre de nouveau aussi en HTTP')).catch(y => { e.target.checked = !e.target.checked; avis(y.message, true); }) }),
          h('span', {}, tr('Toujours passer en HTTPS'), h('span', { class: 'aide' }, h('br'), x.securise || x.redirige ? tr('Qui ouvre l\'adresse en HTTP est envoyé vers l\'adresse sécurisée.') : tr('À activer depuis l\'adresse en HTTPS, pour être sûr qu\'elle marche chez vous.'))))]));
    if (x.en_cours) setTimeout(() => { if (z.isConnected) lire(); }, 3000);
  };
  const lire = () => api('acces').then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  z.append(h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture…'))));
  lire();
  return z;
}

async function serveurChange(chemin, corps, ok) { await api(chemin, corps); await charger(); verifierAgents(); avis(ok); }
const versionVue = () => { try { return localStorage.getItem('version_vue'); } catch { return null; } };
const miseAJour = (v, commande) => [h('p', {}, h('a', { href: 'https://github.com/akoonet-projects/keabound-gui/releases/tag/' + v, target: '_blank', rel: 'noopener noreferrer' }, tr('Voir les nouveautés'))),
  h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, commande || 'git pull && ./install.sh')), h('button', { onclick: copier }, tr('Copier la commande'))];
function pageInterface() {
  const z = h('div', {});
  const regler = async (e, corps, ok) => { const c = e.target; c.disabled = true; try { const x = await api('interface', corps); if (ok) avis(ok); montrer(x); } catch (err) { avis(err.message, true); dessiner(); } };
  const montrer = x => z.replaceChildren(
    h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('div', {}, h('h2', {}, tr('Nom et certificat HTTPS')), h('span', { class: 'aide' }, location.protocol === 'https:' ? tr('Vous utilisez une adresse sécurisée.') : tr('L\'interface est ouverte sans HTTPS.'))), h('button', { class: 'fin', onclick: () => aller('acces') }, tr('Régler')))),
    h('section', { class: 'carte' }, h('h2', {}, tr('Langue')), h('label', { for: 'i-langue' }, tr('Langue de l\'interface')),
      h('select', { id: 'i-langue', class: 'court', onchange: async e => { try { await api('interface', { langue: e.target.value }); location.reload(); } catch (err) { avis(err.message, true); dessiner(); } } },
        [['', tr('Automatique, selon le navigateur')], ['fr', 'Français'], ['en', 'English']].map(([k, t]) => h('option', { value: k, selected: k === x.langue }, t))),
      h('div', { class: 'aide' }, tr('Ce choix vaut pour tous les utilisateurs et pour l\'écran de connexion.'))),
    h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Version')), h('span', { class: 'aide' }, x.verifie ? tr`Dernière vérification : ${quand(x.verifie)}.` : tr('Jamais vérifiée.'))),
      h('button', { class: 'fin', onclick: e => regler(e, { verifier: true }) }, tr('Vérifier maintenant'))),
      h('p', {}, tr`Version installée : ${x.version}. `, x.nouvelle ? h('b', {}, tr`La version ${x.nouvelle} est disponible.`) : x.verifie && tr('C\'est la dernière.')),
      x.nouvelle && [h('p', { class: 'aide' }, x.commande_maj ? tr('Pour mettre à jour, lancez cette commande en root sur le serveur de l\'interface. Si la version reste annoncée ensuite, elle n\'est pas encore proposée par cette installation.') : tr('Pour mettre à jour, lancez cette commande sur le serveur Docker, dans le dossier de l\'installation.')), miseAJour(x.nouvelle, x.commande_maj)],
      h('label', { class: 'case' }, h('input', { type: 'checkbox', checked: x.auto, onchange: e => regler(e, { auto: e.target.checked }, e.target.checked ? tr('Vérification quotidienne activée') : tr('Vérification quotidienne désactivée')) }),
        h('span', {}, tr('Vérifier chaque jour'), h('span', { class: 'aide' }, h('br'), tr('L\'interface demande à GitHub le numéro de la dernière version. Elle n\'installe rien toute seule.'))))),
    h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Sauvegarde')), h('span', { class: 'aide' }, x.sauvegarde ? tr`Dernière sauvegarde : ${quand(x.sauvegarde)}.` : tr('Aucune sauvegarde pour l\'instant.'))),
      h('span', { class: 'fin' }, h('button', { onclick: restaurer }, tr('Restaurer')), ' ', h('button', { class: 'principal', onclick: sauvegarder }, tr('Télécharger une sauvegarde')))),
      h('p', { class: 'aide' }, tr('Comptes, réglages, historique, clés SSH et certificat. Avec ce fichier, une nouvelle machine reprend la main sur vos serveurs. Les statistiques n\'y sont pas.'))));
  const memes = () => [h('label', { for: 's-act' }, tr('Votre mot de passe actuel')), h('input', { type: 'password', id: 's-act', autocomplete: 'current-password', required: true })];
  const sauvegarder = () => boite(tr('Télécharger une sauvegarde'), [h('p', { class: 'aide' }, tr('Le fichier contient les clés de l\'interface : il est chiffré avec le mot de passe que vous choisissez ici. Sans lui, la sauvegarde est inutilisable.')), ...memes(),
    h('label', { for: 's-code' }, tr('Mot de passe de la sauvegarde')), h('input', { type: 'password', id: 's-code', autocomplete: 'new-password', minlength: 12, required: true }), h('div', { class: 'aide' }, tr('12 caractères au minimum. Notez-le ailleurs que sur ce serveur.')),
    h('label', { for: 's-code2' }, tr('Encore une fois')), h('input', { type: 'password', id: 's-code2', autocomplete: 'new-password', required: true })], tr('Télécharger'), async b => {
      if ($('#s-code').value !== $('#s-code2').value) throw new Error(tr('Les deux saisies diffèrent'));
      b.disabled = true;
      try {
        const x = await api('sauvegarde', { actuel: $('#s-act').value, code: $('#s-code').value }), u = URL.createObjectURL(new Blob([Uint8Array.from(atob(x.fichier), c => c.charCodeAt(0))]));
        h('a', { href: u, download: x.nom }).click(); setTimeout(() => URL.revokeObjectURL(u), 60000); avis(tr('Sauvegarde téléchargée')); dessiner();
      } finally { b.disabled = false; }
    });
  const restaurer = () => boite(tr('Restaurer une sauvegarde'), [h('p', {}, tr('Les comptes, les réglages, l\'historique et les clés seront remplacés par ceux de la sauvegarde. Tout le monde sera déconnecté. Vos serveurs DNS et DHCP ne sont pas modifiés.')), ...memes(),
    h('label', { for: 's-fic' }, tr('Fichier de sauvegarde')), h('input', { type: 'file', id: 's-fic', accept: '.sauvegarde', required: true }), h('label', { for: 's-code' }, tr('Mot de passe de la sauvegarde')), h('input', { type: 'password', id: 's-code', autocomplete: 'off', required: true })], tr('Restaurer'), async b => {
      const f = $('#s-fic').files[0];
      if (f.size > 1.45e6) throw new Error(tr('Ce fichier est trop gros pour être une sauvegarde de l\'interface'));
      b.disabled = true;
      try {
        const o = new Uint8Array(await f.arrayBuffer()); let t = '';
        for (let i = 0; i < o.length; i += 8192) t += String.fromCharCode(...o.subarray(i, i + 8192));
        const x = await api('restauration', { actuel: $('#s-act').value, code: $('#s-code').value, fichier: btoa(t) });
        avis(tr`Sauvegarde du ${quand(x.date)} restaurée. L'interface redémarre…`);
        const attendre = async () => { try { if ((await fetch('api/tout')).status === 401) return location.reload(); } catch { /* elle redemarre */ } setTimeout(attendre, 1000); };
        setTimeout(attendre, 2000);
      } catch (x) { b.disabled = false; throw x; }
    }, true);
  api('interface').then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  return z;
}
/* Bandeau pour l'administrateur : agents plus anciens que cette version. Verifie a part, pour ne pas retarder l'affichage. */
/* Regles d'acces au DNS en vigueur sur chaque serveur, y compris celles d'autres fichiers d'Unbound */
let acl = null;
const lireAcl = () => acl || (acl = api('etat'));
const autorise = action => action.startsWith('allow');
/* Un reseau peut-il interroger les serveurs ? -> oui, non, partie (regle plus precise a l'interieur), selon (serveurs differents) ou '' */
function accesDns(serveurs, reseau) {
  const long = x => x.includes('/') ? Number(x.split('/')[1]) : x.includes(':') ? 128 : 32, dans = (petit, grand) => long(petit) >= long(grand) && dansReseau(petit.split('/')[0], grand.includes('/') ? grand : `${grand}/${long(grand)}`);
  const l = serveurs.filter(s => s.acl).map(s => {
    const regle = s.acl.filter(([x]) => dans(reseau, x)).sort((a, b) => long(b[0]) - long(a[0]))[0], ouvert = Boolean(regle) && autorise(regle[1]);      // sans regle, Unbound refuse
    return s.acl.some(([x, a]) => long(x) > long(reseau) && dans(x, reseau) && autorise(a) !== ouvert) ? 'partie' : ouvert ? 'oui' : 'non';
  });
  return !l.length ? '' : l.every(x => x === l[0]) ? l[0] : 'selon';
}
/* Mises a jour des logiciels, d'apres les depots de chaque serveur. Relues avec les serveurs. */
let paquets = null;
const lirePaquets = () => paquets || (paquets = api('paquets').catch(() => ({ serveurs: {}, dhcp: null, dhcp_secours: null })));
const libres = p => p ? p.maj.filter(m => !m.retenu) : [];
function etatPaquets(p) {
  if (!p || p.etat === 'injoignable') return '';
  const l = libres(p), retenus = p.maj.filter(m => m.retenu), un = l[0] || retenus[0], apk = p.outil === 'apk';
  const texte = { ancien: tr('Inconnues : mettez à jour l\'agent de ce serveur.'), inconnu: tr('Inconnues : ce logiciel ne vient pas des dépôts apt du serveur.'), ok: apk ? tr`Aucune. Listes apk du ${vuLe(p.lu)}.` : tr`Aucune. Listes apt du ${vuLe(p.lu)}.`,
    vieux: apk ? tr('Inconnues : lancez « apk update » sur ce serveur.') : p.lu ? tr`Inconnues : les listes apt datent du ${vuLe(p.lu)}. Lancez « apt-get update » sur ce serveur.` : tr('Inconnues : lancez « apt-get update » sur ce serveur.') }[p.etat];
  return [h('dt', {}, tr('Mises à jour')), h('dd', {}, texte || [h('span', { class: 'note' + (l.some(m => m.securite) ? ' bloque' : '') }, !l.length ? tr('Disponible, mais paquet bloqué par « apt-mark hold »') : l.some(m => m.securite) ? tr('Mise à jour de sécurité disponible') : tr('Mise à jour disponible')),
    h('div', { class: 'aide' }, tr`${un.nom} : ${un.avant} → ${un.apres}`),
    l.length > 0 && h('details', {}, h('summary', {}, tr('Commande pour mettre à jour')), h('p', { class: 'aide espace' }, tr('À lancer en root sur ce serveur. Le service s\'arrête quelques secondes : avec plusieurs serveurs, faites-les l\'un après l\'autre.')),
      h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, (apk ? 'apk update && apk add --upgrade ' : 'apt-get update && apt-get install --only-upgrade ') + l.map(m => m.nom).join(' '))), h('button', { type: 'button', onclick: copier }, tr('Copier la commande')))])];
}
const zonePaquets = quel => { if (!admin()) return ''; const z = h('dl', { class: 'paquets' }); lirePaquets().then(x => z.replaceChildren(...[etatPaquets(quel(x))].flat().filter(Boolean))); return z; };
async function verifierAgents() {
  if (!admin()) return $('#agents').replaceChildren();
  let x;
  try { x = await api('agents'); } catch { return; }
  let plages = [];
  if (x.dhcp && x.dhcp !== 'injoignable') try { const y = baux || await lireBaux(); plages = y.occupation.map(p => p.texte).filter(Boolean); } catch { /* l'onglet DHCP dira pourquoi */ }
  const l = Object.keys(x.serveurs).filter(n => x.serveurs[n] === 'ancien'), dhcp = [x.dhcp === 'ancien' && tr('serveur DHCP'), x.dhcp_secours === 'ancien' && tr('serveur DHCP de secours')].filter(Boolean), liste = new Intl.ListFormat(LOCALE).format(l);
  const bandeau = (titre, ou, commande) => h('div', { class: 'bandeau carte' }, h('h2', {}, titre), h('p', {}, tr`Il peut contenir des erreurs ou des failles déjà corrigées. Lancez cette commande en root ${ou}, puis cliquez sur «\u00a0Relire les serveurs\u00a0».`),
    h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, commande)), h('button', { onclick: copier }, tr('Copier la commande')));
  const v = x.version && x.version !== versionVue() && h('div', { class: 'bandeau carte' }, h('h2', {}, tr`La version ${x.version} est disponible`), h('p', {}, x.commande_maj ? tr`Vous utilisez la ${D.version}. Pour mettre à jour, lancez cette commande en root sur le serveur de l'interface. Si la version reste annoncée ensuite, elle n'est pas encore proposée par cette installation.` : tr`Vous utilisez la ${D.version}. Pour mettre à jour, lancez cette commande sur le serveur Docker, dans le dossier de l'installation.`), miseAJour(x.version, x.commande_maj),
    ' ', h('button', { onclick: e => { try { localStorage.setItem('version_vue', x.version); } catch { /* sans stockage : le bandeau reviendra */ } e.target.closest('.bandeau').remove(); } }, tr('Masquer')));
  $('#agents').replaceChildren(...(v ? [v] : []), ...(x.https ? [h('div', { class: 'bandeau carte' }, h('h2', {}, tr('Certificat HTTPS')), h('p', {}, x.https), h('button', { onclick: () => aller('acces') }, tr('Voir le certificat')))] : []), ...(l.length ? [bandeau(tr`L'agent de ${liste} n'est pas à jour`, l.length > 1 ? tr('sur chacun de ces serveurs') : tr('sur ce serveur'), D.commande)] : []),
    ...plages.map(t => h('div', { class: 'bandeau carte' }, h('h2', {}, tr('Plage DHCP')), h('p', {}, t), h('button', { onclick: () => aller('plages') }, tr('Voir l\'occupation des plages')))), ...(dhcp.length ? [bandeau(tr`L'agent du ${dhcp.join(tr(' et du '))} n'est pas à jour`, dhcp.length > 1 ? tr('sur chacun de ces serveurs') : tr('sur ce serveur'), x.commande_dhcp)] : []));
}
/* Commande a lancer sur un serveur pas encore relie, avec ou sans les reglages d'un autre */
function relier(s) {
  const sources = D.serveurs.filter(x => x.ok && x.nom !== s.nom), d = $('#boite');
  const cmd = h('span', { class: 'retour' }), err = h('p', { class: 'erreur', role: 'alert' }), aide = h('p', { class: 'aide' }), bouton = h('button', { type: 'button', class: 'principal', onclick: copier }, tr('Copier la commande'));
  const choix = h('select', { id: 'l-src', onchange: () => preparer() }, sources.map(x => h('option', { value: x.nom }, tr`Copier ceux de ${x.nom} (serveur neuf)`)), h('option', { value: '' }, tr('Garder ceux de ce serveur')));
  const preparer = async () => {
    const source = choix.value;
    err.textContent = ''; cmd.textContent = source ? tr('Préparation…') : D.commande; bouton.disabled = Boolean(source);
    aide.textContent = source ? tr`Tous les réglages de ${source} remplacent ceux de ${s.nom}, avec les adresses d'écoute adaptées. L'ancienne configuration est sauvegardée dans /root. Commande valable 30 minutes.` : tr`${s.nom} garde son unbound.conf. Vous choisirez ensuite quels noms, blocages, redirections et réseaux garder.`;
    if (!source) return;
    try { const x = await api('modele', { source, cible: s.nom }); if (choix.value === source) { cmd.textContent = x.commande; bouton.disabled = false; } }
    catch (e) { if (choix.value === source) { cmd.textContent = ''; err.textContent = e.message; } }
  };
  d.replaceChildren(h('div', {}, h('h2', {}, tr('Relier ') + s.nom), h('p', { class: 'aide' }, tr('Unbound et SSH doivent déjà être installés sur ce serveur.')), h('label', { for: 'l-src' }, tr('Réglages d\'Unbound')), choix, aide, h('p', {}, tr('Lancez en root sur ce serveur :')), h('pre', { tabindex: 0 }, cmd), err,
    h('div', { class: 'pied' }, h('button', { type: 'button', onclick: async () => { d.close(); try { await charger(); verifierAgents(); } catch (e) { avis(e.message, true); } } }, tr('C\'est fait, relire les serveurs')))));
  d.querySelector('pre').after(bouton);
  if (!d.open) d.showModal();
  preparer();
}
const dateRacine = d => d ? new Date(d).toLocaleDateString(LOCALE, { dateStyle: 'long' }) : tr('date inconnue');
const racineDe = r => r ? [h('dt', {}, tr('Serveurs racine')), h('dd', {}, { ok: tr('liste du ') + dateRacine(r.date), integre: tr('liste intégrée à Unbound'), paquet: tr('gérés par le système'), ailleurs: tr('fichier hors de /etc/unbound') }[r.etat] || r.etat)] : [];
function carteRacine() {
  const z = h('div', { class: 'espace' });
  const montrer = x => z.replaceChildren(h('div', { class: 'barre' }, h('div', {}, h('span', { class: 'aide' }, x.verifie ? tr`Dernière vérification : ${quand(x.verifie)}. Liste officielle du ${dateRacine(x.date)}.` : tr('Jamais vérifiée depuis l\'interface.'))),
    peut('serveurs') && h('button', { class: 'fin', onclick: async e => {
      const b = e.target; b.disabled = true; b.textContent = tr('En cours…');
      try { const y = await api('racine', {}); avis(y.resultats.map(r => tr`${r.serveur} : ${r.message}`).join(tr(' ; ')), y.resultats.some(r => !r.ok)); dessiner(); } catch (err) { avis(err.message, true); b.disabled = false; b.textContent = tr('Mettre à jour'); }
    } }, tr('Mettre à jour'))),
    h('label', { class: 'case' }, h('input', { type: 'checkbox', checked: x.auto, disabled: !peut('serveurs'), onchange: async e => { const c = e.target; try { await api('racine', { auto: c.checked }); avis(c.checked ? tr('Mise à jour mensuelle activée') : tr('Mise à jour mensuelle désactivée')); } catch (err) { avis(err.message, true); c.checked = !c.checked; } } }), h('span', {}, tr('Mettre à jour chaque mois'), h('span', { class: 'aide' }, h('br'), tr('Ces adresses changent rarement. Si une tâche planifiée le fait déjà sur vos serveurs, ce n\'est pas nécessaire.')))));
  api('racine').then(montrer).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
  return z;
}
function editerServeur(s) {
  boite(s ? tr('Modifier ') + s.nom : tr('Ajouter un serveur'), [
    champ('v-nom', tr('Nom'), s ? s.nom : 'dns' + (D.serveurs.length + 1)), champ('v-ip', tr('Adresse IP'), s && s.adresse, null, true), champ('v-port', tr('Port SSH'), String(s ? s.port : 22), null, true),
    !s && h('p', { class: 'aide espace' }, tr('À l\'étape suivante, vous pourrez lui donner les réglages d\'un serveur existant.'))
  ], s ? tr('Enregistrer') : tr('Ajouter'), async () => {
    const nom = $('#v-nom').value.trim();
    await serveurChange('serveur', { ancien: s && s.nom, nom, adresse: $('#v-ip').value.trim(), port: $('#v-port').value.trim() }, s ? tr('Serveur modifié') : tr('Serveur ajouté'));
    const neuf = D.serveurs.find(x => x.nom === nom);
    if (!s && neuf && !neuf.ok) setTimeout(() => relier(neuf));
  });
}

/* ---------- graphiques ---------- */
const COULEURS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
function s(tag, attrs, ...enfants) {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...enfants.flat());
  return e;
}
function echelle(max) {
  if (!(max > 0)) return [0, 1];
  const p = 10 ** Math.floor(Math.log10(max / 4)), pas = [1, 2, 2.5, 5, 10].map(x => x * p).find(x => max / x <= 4);
  return Array.from({ length: Math.ceil(max / pas - 1e-9) + 1 }, (_, i) => i * pas);
}
const dec = v => v.toLocaleString(LOCALE, { maximumFractionDigits: v < 10 ? 1 : 0 });
function courbes(x) {
  const L = Math.max(300, Math.min(1100, $('#vue').clientWidth - 98)), H = 250, g = 44, d = 14, haut = 10, bas = 26, n = x.serveurs[0].courbe.length;
  const jour = x.pas > 1800;
  const heure = (i, long) => new Date((x.debut + i * x.pas) * 1000).toLocaleString(LOCALE, long ? { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' } : jour ? { day: 'numeric', month: 'short' } : { hour: '2-digit', minute: '2-digit' });
  const grad = echelle(Math.max(0, ...x.serveurs.flatMap(v => v.courbe.map(c => c || 0)))), max = grad[grad.length - 1];
  const X = i => g + (L - g - d) * (i + .5) / n, Y = v => haut + (H - haut - bas) * (1 - v / max);
  const svg = s('svg', { viewBox: `0 0 ${L} ${H}`, width: L, height: H, role: 'img', 'aria-label': tr('Requêtes par minute, par serveur. Valeurs dans le tableau ci-dessous.') });
  for (const t of grad) svg.append(s('line', { x1: g, x2: L - d, y1: Y(t), y2: Y(t), class: 'grille' }), s('text', { x: g - 8, y: Y(t) + 4, 'text-anchor': 'end' }, dec(t)));
  // Reperes : un par jour, au premier releve du jour ; sinon a intervalles reguliers
  const reperes = Array.from({ length: n }, (_, i) => i).filter(i => !jour || (i > 0 && heure(i) !== heure(i - 1)));
  const saut = Math.ceil(reperes.length / Math.max(3, Math.floor(L / 130)));
  for (const i of reperes.filter((_, k) => k % saut === (jour ? 0 : Math.floor(saut / 2)))) svg.append(s('text', { x: X(i), y: H - 6, 'text-anchor': 'middle' }, heure(i)));
  x.serveurs.forEach((v, k) => {
    let chemin = '', leve = true;
    v.courbe.forEach((c, i) => {
      if (c == null) { leve = true; return; }
      chemin += `${leve ? 'M' : 'L'}${X(i).toFixed(1)} ${Y(c).toFixed(1)}`; leve = false;
      if (v.courbe[i - 1] == null && v.courbe[i + 1] == null) svg.append(s('circle', { cx: X(i), cy: Y(c), r: 4, fill: COULEURS[k % 8] }));
    });
    svg.append(s('path', { d: chemin, fill: 'none', stroke: COULEURS[k % 8], 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
  });
  const trait = s('line', { y1: haut, y2: H - bas, class: 'viseur', visibility: 'hidden' }), bulle = h('div', { class: 'bulle', hidden: true });
  svg.append(trait);
  svg.addEventListener('pointermove', e => {
    const r = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - r.left) * L / r.width - g) / (L - g - d) * n)));
    trait.setAttribute('x1', X(i)); trait.setAttribute('x2', X(i)); trait.setAttribute('visibility', 'visible');
    bulle.hidden = false;
    bulle.replaceChildren(h('b', {}, heure(i, true)), ...x.serveurs.map((v, k) => h('div', {}, pastille(k), v.nom, h('span', {}, v.courbe[i] == null ? tr('pas de mesure') : dec(v.courbe[i]) + ' /min'))));
    bulle.style.left = Math.max(0, Math.min(r.width - bulle.offsetWidth, X(i) * r.width / L + (i > n / 2 ? -bulle.offsetWidth - 12 : 12))) + 'px';
  });
  svg.addEventListener('pointerleave', () => { trait.setAttribute('visibility', 'hidden'); bulle.hidden = true; });
  return [x.serveurs.length > 1 && h('div', { class: 'legende' }, x.serveurs.map((v, k) => h('span', {}, pastille(k), v.nom))), h('div', { class: 'graphe' }, svg, bulle),
    h('details', {}, h('summary', {}, tr('Voir les valeurs')), h('div', { class: 'table haute' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, tr('Début')), x.serveurs.map(v => h('th', {}, v.nom)))),
      h('tbody', {}, Array.from({ length: n }, (_, i) => i).filter(i => x.serveurs.some(v => v.courbe[i] != null)).reverse().map(i => h('tr', {}, h('td', {}, heure(i, true)), x.serveurs.map(v => h('td', {}, v.courbe[i] == null ? '' : dec(v.courbe[i]))))))))) ];
}
const pastille = k => { const e = h('i', { class: 'pastille' }); e.style.background = COULEURS[k % 8]; return e; };

/* ---------- vues ---------- */
async function copier(e) {
  const texte = e.target.parentElement.querySelector('.retour');
  try { await navigator.clipboard.writeText(texte.textContent); avis(tr('Commande copiée')); }
  catch { getSelection().selectAllChildren(texte); avis(tr('Commande sélectionnée : faites Ctrl+C')); } // presse-papiers absent sans HTTPS
}
const recherche = (texte, maj) => h('input', { type: 'search', placeholder: texte, 'aria-label': texte, value: filtre, oninput: e => { filtre = e.target.value; maj(); } });
const garde = (...t) => t.join(' ').toLowerCase().includes(filtre.trim().toLowerCase());
const diff = l => h('pre', { tabindex: 0 }, l.map(x => h('span', { class: /^(---|\+\+\+|@@)/.test(x) ? 'titre' : x[0] === '+' ? 'plus' : x[0] === '-' ? 'moins' : '' }, (ANGLAIS && x.replace(/^(---|\+\+\+) (.+)/, (_, a, b) => `${a} ${traduire(b).replace(' : ', ': ')}`)) || x || ' ')));

/* ---------- noms crees a partir des reservations DHCP ---------- */
function carteNomsAuto(l) {
  if (!voit('dhcp')) return l.length ? h('section', { class: 'carte' }, h('h2', {}, tr('Noms automatiques')), tableAuto(l)) : '';
  const etat = h('div', {}), z = h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Noms automatiques')), h('span', { class: 'aide' }, tr('Créés à partir des réservations DHCP, et tenus à jour avec elles.'))),
    peut('noms', 'dhcp') && h('button', { class: 'fin', onclick: e => reglerAuto(e.target) }, tr('Choisir les réseaux'))), l.length ? tableAuto(l) : h('p', { class: 'aide' }, tr('Aucun pour l\'instant. Choisissez un domaine pour chaque réseau dont les réservations doivent avoir un nom.')), etat);
  api('noms-auto').then(x => etat.replaceChildren(...[x.reseaux.some(r => r.domaine) && x.erreur && h('p', { class: 'erreur' }, tr('Liste non mise à jour : ') + x.erreur),
    x.laisses.length > 0 && h('details', { class: 'espace' }, h('summary', {}, pl(x.laisses.length, tr('réservation sans nom automatique'), tr('réservations sans nom automatique'))), h('ul', {}, x.laisses.map(a => h('li', {}, h('span', { class: 'mono' }, a.nom || a.ip), ' ', a.raison))))].filter(Boolean))).catch(() => {});
  return z;
}
const tableAuto = l => h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('auto', [tr('Nom'), 'IPv4', 'IPv6']), h('tbody', {}, l.map(n => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, n.nom)), h('td', {}, n.a.map(i => h('span', { class: 'mono' }, i))), h('td', {}, n.aaaa.map(i => h('span', { class: 'mono' }, i))))))));
async function reglerAuto(b) {
  b.disabled = true;
  let x;
  try { x = await api('noms-auto'); } catch (e) { return avis(e.message, true); } finally { b.disabled = false; }
  if (!x.reseaux.length) return avis(x.erreur || tr('Reliez d\'abord un serveur DHCP dans Réglages'), true);
  boite(tr('Noms automatiques'), [h('p', { class: 'aide' }, tr('Une réservation « nas » donne nas.maison.lan, avec sa résolution inverse. Laissez vide un réseau dont les appareils n\'ont pas besoin de nom.')),
    x.reseaux.map((r, i) => champ('a-' + i, tr('Domaine pour ') + (r.nom ? `${r.nom} (${r.reseau})` : r.reseau), r.domaine, i ? null : tr('Exemple : ') + (domaineCourant() || 'maison.lan'), true))], tr('Enregistrer'),
  async b => { b.disabled = true; b.textContent = tr('En cours…'); try { await api('noms-auto', { domaines: Object.fromEntries(x.reseaux.map((r, i) => [r.reseau, $('#a-' + i).value.trim()])) }); await charger(); avis(tr('Noms automatiques mis à jour')); } finally { b.disabled = false; b.textContent = tr('Enregistrer'); } });
}

/* ---------- plan d'adressage ---------- */
let vuePlan = 'tous', reseauPlan = '', pagePlan = 0;
const versNb = ip => ip.split('.').reduce((a, x) => a * 256 + Number(x), 0), versIp = n => [24, 16, 8, 0].map(d => Math.floor(n / 2 ** d) % 256).join('.');
const vuLe = t => t ? new Date(t * 1000).toLocaleDateString(LOCALE, { dateStyle: 'medium' }) : '';
const ETATS_PLAN = { conflit: tr('Conflit'), passerelle: tr('Passerelle ou DNS'), reserve: tr('Réservée'), bail: tr('Bail en cours'), fixe: tr('Notée ou nommée'), inconnue: tr('Répond au ping, inconnue'), plage: tr('Libre, dans une plage DHCP'), libre: tr('Libre') };
const etatDe = a => a.conflit ? 'conflit' : a.role ? 'passerelle' : a.reserve ? 'reserve' : a.fin ? 'bail' : a.fiche || a.noms.length ? 'fixe' : 'inconnue';
const reveil = async (mac, reseau, b) => { b.disabled = true; try { const x = await api('plan/reveiller', { mac, reseau }); avis(x.direct ? tr`Signal de réveil envoyé par ${x.par.join(', ')}` : tr`Aucun de vos serveurs n'a de carte dans ce réseau. ${x.par[0]} a envoyé le signal à travers le routeur, qui peut le refuser.`, !x.direct); } catch (e) { avis(e.message, true); } finally { b.disabled = false; } };
const reseauDe = (x, ip) => ip && x.reseaux.find(r => dansReseau(ip, r.reseau));
function pagePlanReseau(z, page) {
  const relire = () => Promise.all([api('plan'), voit('dhcp') && !baux ? lireBaux().catch(() => null) : null]).then(([x]) => montrer(x)).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  const ecrire = peut('plan');
  const montrer = x => z.replaceChildren(...[x.erreur && h('p', { class: 'erreur' }, tr('Serveur DHCP non lu : ') + x.erreur), { adresses, appareils }[page](x)].flat().filter(Boolean));

  /* Un appareil ou une adresse : notes, adresses, et comment il les recoit. Un seul formulaire pour la fiche et la reservation.
     voulu : 'reserve' ou 'fixe', pour ouvrir le formulaire sur ce choix */
  const ouvrir = (x, a, f, voulu) => {
    f = f || x.fiches.find(y => y.id === a.fiche) || null; const vue = f; if (f && !f.id) f = null;
    a = a || x.adresses.find(y => [vue.ip, vue.ip6, vue.vu].includes(y.ip) && (!vue.mac || y.mac === vue.mac)) || { ip: vue.ip || vue.ip6, mac: vue.mac, noms: [], nom: vue.nom };
    const mac = (f && f.mac) || a.mac, six = a.ip.includes(':'), deLui = x.adresses.filter(y => y === a || mac && y.mac === mac), droits = x.type === 'kea' ? x.droits : {}, regle = Object.values(droits).some(Boolean);
    const bail = baux && (baux.appareils.find(y => y.ip === a.ip && y.mac === mac && a.ip) || baux.appareils.find(y => mac && y.mac === mac));
    /* reservation en place, puis adresses du moment */
    const res4 = (deLui.find(y => y.reserve && !y.ip.includes(':')) || {}).ip || '', res6 = deLui.filter(y => y.reserve && y.ip.includes(':')).map(y => y.ip), reserve = Boolean(res4 || res6.length), parDhcp = deLui.some(y => y.fin);
    const libreEncore = ip => ip && !x.adresses.some(y => y.ip === ip && y.mac !== mac) ? ip : '', vu = f && f.vu ? libreEncore(f.vu) : '';
    const du4 = (deLui.find(y => y.fin && !y.ip.includes(':')) || {}).ip || (vu.includes(':') ? '' : vu), du6 = (deLui.find(y => y.fin && y.ip.includes(':')) || {}).ip || (mac ? ipv6De(x, mac)[0] : '') || (vu.includes(':') ? vu : '');
    const connuDhcp = reserve || parDhcp || Boolean(f && f.fin), note = Boolean(f && (f.ip || f.ip6)), nouveau = !a.ip && !vue, libre = Boolean(a.ip) && !f && !connuDhcp && !a.mac && !a.noms.length && !a.role;
    const depart = reserve ? 'reserve' : note ? 'fixe' : connuDhcp ? 'dhcp' : 'fixe', nom = (f && f.nom) || a.nom || '', r = reseauDe(x, a.ip || du4 || du6), domaine = r && x.domaines[r.reseau], lieu = lieuDe(x.libres, a.ip || du4 || du6);
    const infos = [[tr('Adresse MAC'), !ecrire && mac], [tr('Adresse IPv4'), !ecrire && deLui.filter(y => !y.ip.includes(':')).map(y => y.ip).join(', ')], [tr('Adresses IPv6'), (!ecrire || ipv6De(x, mac).length > 1) && ipv6De(x, mac, f).join(', ')], [tr('Fabricant'), f && (f.fabricant || (f.aleatoire && tr('Adresse aléatoire, choisie par l\'appareil')))], [tr('Nom annoncé'), f && f.nom_vu], [tr('Noms locaux'), a.noms.join(', ')], [tr('Bail'), a.fin === -1 ? tr('sans fin') : a.fin ? tr('jusqu\'au ') + quand(a.fin * 1000) : ''],
      [tr('Première apparition'), f && vuLe(f.debut)], [tr('Dernière apparition'), f && vuLe(f.fin)], ['Ping', a.ping && tr('répond')]].filter(([, v]) => v);
    const r4 = r && r.v === 4 ? r : reseauDe(x, du4 || res4), boutons = [!ecrire && bail && regle && h('button', { type: 'button', onclick: () => { $('#boite').close(); editerReservation(bail); } }, reserve ? tr('Modifier la réservation') : tr('Réserver')), !ecrire && bail && regle && reserve && h('button', { type: 'button', class: 'danger', onclick: () => { $('#boite').close(); supprimerReservation(bail); } }, tr('Supprimer la réservation')),
      mac && r4 && ecrire && h('button', { type: 'button', onclick: e => reveil(mac, r4.reseau, e.target) }, tr('Réveiller'))].filter(Boolean);
    const contenu = [a.conflit && h('p', { class: 'erreur' }, a.conflit), infos.length > 0 && h('dl', {}, infos.map(([k, v]) => [h('dt', {}, k), h('dd', { class: k === tr('Adresse MAC') ? 'mono' : '' }, v)])), boutons.length > 0 && h('p', { class: 'espace actions-fiche' }, boutons)];
    const titre = [nom, a.ip || du4 || du6].filter(Boolean).join(' · ') || mac || (voulu === 'reserve' ? tr('Ajouter une réservation') : tr('Appareil avec IP fixe'));
    if (!ecrire) { boite(titre, contenu, tr('Fermer'), () => {}); return; }

    /* une reservation que l'on ne peut pas changer d'ici reste le seul choix */
    const fige = reserve && !regle, modes = [connuDhcp && !fige && 'dhcp', (fige || regle && !(r && !r.dhcp && !connuDhcp)) && 'reserve', !fige && 'fixe'].filter(Boolean);
    let mode = voulu && modes.includes(voulu) ? voulu : depart;
    const TEXTES = { dhcp: [tr('Par le DHCP, elles peuvent changer'), tr('Rien n\'est réservé.')], reserve: [tr('Par le DHCP, toujours les mêmes'), fige ? tr('Réservation à changer sur le serveur DHCP, ou par un utilisateur qui en a le droit.') : tr('Réservation dans Kea, d\'après l\'adresse MAC.') + (domaine ? ' ' + tr`Son nom sera créé dans ${domaine}.` : '')], fixe: [tr('Réglées sur l\'appareil lui-même'), tr('Simple note : rien ne change dans le DHCP.')] };
    const lieux = voulu === 'reserve' ? x.libres.filter(l => l.dhcp) : x.libres, premier = nouveau && mode === 'reserve' && lieux[0], actuel = !reserve && !note;
    const ip4 = res4 || (f && f.ip) || (actuel && du4) || (!reserve && !six ? a.ip : '') || (libre && six && !a.ping && lieu ? lieu.ip : '') || (premier ? premier.ip : ''), ip6 = res6[0] || (f && f.ip6) || (actuel && du6) || (!reserve && six ? a.ip : '') || (libre && !six && !a.ping && lieu ? lieu.ip6 : '') || (premier ? premier.ip6 : '');
    const duid = bail ? ((bail.ip6.find(y => y.ip === (res6[0] || du6)) || {}).duid || '') : '';
    const suggerer = (id, texte, ip) => ip ? h('div', { class: 'aide' }, texte, h('button', { type: 'button', class: 'lien mono', onclick: () => { $('#' + id).value = ip; } }, ip)) : '';
    const aide4 = h('div', {}, !ip4 && suggerer('n-ip', du4 ? tr('Adresse actuelle : ') : tr('Première libre : '), du4 || (lieu && lieu.ip))), aide6 = h('div', {}, !ip6 && suggerer('n-ip6', du6 ? tr('Adresse actuelle : ') : tr('Première libre : '), du6 || (lieu && lieu.ip6)));
    const change = h('p', { class: 'note espace', hidden: true }, tr('La réservation sera supprimée de Kea.')), renouveler = h('p', { class: 'aide' }, tr('Si l\'adresse change, l\'appareil la prendra au renouvellement de son bail, ou en se reconnectant au réseau.')), zoneDuid = h('details', { class: 'espace' }, h('summary', {}, tr('Identifiant IPv6 (DUID)')), champ('n-duid', tr('Identifiant IPv6 (DUID)'), duid, tr('Facultatif. S\'il est vide, l\'adresse MAC est utilisée ; certains appareils ne la transmettent pas en IPv6.'), true));
    const zoneNom = a.ip && !a.noms.length && peut('noms') && h('div', {}, caseC('n-dns', tr('Créer un nom local'), false, h('input', { type: 'text', id: 'n-fqdn', class: 'mono', 'aria-label': tr('Nom complet'), value: nom ? etiquette(nom) + '.' + domaineCourant() : '' })));
    const appliquer = () => {
      const lu = mode === 'dhcp' || fige;
      for (const [id, v] of [['n-ip', du4 || ip4], ['n-ip6', du6 || ip6], ['n-mac', mac]]) { const e = $('#' + id); e.readOnly = lu; if (mode === 'dhcp') e.value = v || ''; }
      for (const e of [aide4, aide6]) e.hidden = lu;
      change.hidden = !reserve || mode === 'reserve'; renouveler.hidden = mode !== 'reserve' || fige; zoneDuid.hidden = mode !== 'reserve' || fige || !droits['6'];
      if (zoneNom) zoneNom.hidden = mode === 'dhcp' || mode === 'reserve' && Boolean(domaine);
    };
    let fait = null;                    // Kea a deja accepte : un second essai ne le refait pas
    boite(titre, [...contenu, champ('n-nom', tr('Nom'), nom), nouveau && choisirLieu(lieux, 'n-ip', 'n-ip6', Boolean(premier)),
      champ('n-ip', tr('Adresse IPv4'), ip4, null, true), aide4, champ('n-ip6', tr('Adresse IPv6'), ip6, null, true), aide6, champ('n-mac', tr('Adresse MAC'), mac, !mac && tr('Exemple : 00:11:22:33:44:55'), true),
      modes.length > 1 || fige ? h('fieldset', {}, h('legend', {}, tr('Comment reçoit-il ces adresses ?')), modes.map(m => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'n-mode', value: m, checked: m === mode, onchange: () => { mode = m; appliquer(); } }), h('span', {}, TEXTES[m][0], h('span', { class: 'aide' }, h('br'), TEXTES[m][1])))), change, renouveler, zoneDuid) : '',
      champ('n-lieu', tr('Emplacement'), f && f.lieu, tr('Exemple : Lyon, baie 2')), h('label', { for: 'n-notes' }, tr('Notes')), h('textarea', { id: 'n-notes', rows: 3, maxlength: 1000, value: (f && f.notes) || '' }), zoneNom,
      f && h('p', { class: 'espace' }, h('button', { type: 'button', class: 'lien danger', onclick: async () => { try { await api('plan/fiche', { id: f.id, supprimer: true }); $('#boite').close(); avis(tr('Fiche supprimée')); await rafraichir(); } catch (e) { avis(e.message, true); } } }, tr('Supprimer cette fiche')))], tr('Enregistrer'), async b => {
      const v = i => $('#n-' + i) ? $('#n-' + i).value.trim() : '', dns = zoneNom && !zoneNom.hidden && $('#n-dns').checked, court = etiquette(v('nom'));
      if (mode === 'reserve' && !fige && !v('mac') && !v('duid')) throw new Error(tr('Indiquez l\'adresse MAC pour réserver l\'adresse'));
      if (mode === 'fixe' && !v('ip') && !v('ip6')) throw new Error(tr('Indiquez une adresse IP'));
      /* Kea n'est appele que si la reservation change vraiment. Une adresse d'une version qu'il ne sert pas reste une note */
      const garde4 = mode === 'reserve' && Boolean(droits['4']), garde6 = mode === 'reserve' && Boolean(droits['6']), nomRes = reserve && bail && v('nom') === nom ? bail.nom : court;
      const neuf = { nom: nomRes, mac: v('mac'), ip: garde4 ? v('ip') : '', ip6: garde6 ? v('ip6') : '', duid: v('duid') }, pareil = reserve && neuf.nom === (bail ? bail.nom : nom) && neuf.mac.toLowerCase() === (mac || '') && neuf.ip === res4 && neuf.ip6 === (res6[0] || '') && neuf.duid === duid;
      const demande = fige ? null : mode === 'reserve' ? !pareil && { ancien: reserve ? { ip: droits['4'] ? res4 : '', ip6: droits['6'] ? res6.slice(0, 1) : [] } : null, neuf } : reserve && { ancien: { ip: droits['4'] ? res4 : '', ip6: droits['6'] ? res6 : [] }, neuf: null };
      b.disabled = true;
      try {
        if (demande && !fait) fait = await api('dhcp/reservation', { droits, ...demande });
        await api('plan/fiche', { id: f ? f.id : '', nom: v('nom'), lieu: v('lieu'), mac: v('mac'), ip: mode === 'fixe' || mode === 'reserve' && !fige && !garde4 ? v('ip') : '', ip6: mode === 'fixe' || mode === 'reserve' && !fige && !garde6 ? v('ip6') : '', notes: v('notes') });
        if (dns) await api('nom', { ancien: null, nom: v('fqdn') || `${court}.${domaineCourant()}`, a: [v('ip')].filter(Boolean), aaaa: [v('ip6')].filter(Boolean), sous_domaines: false, inverse: true });
        suite(tr('Enregistré'))(fait || {}); await rafraichir(Boolean(fait));
      } finally { b.disabled = false; }
    });
    appliquer();
  };
  const ipv6De = (x, mac, f) => [...new Set([f && f.ip6, ...x.adresses.filter(y => mac && y.mac === mac && y.ip.includes(':')).map(y => y.ip), ...((baux && mac && (baux.appareils.find(y => y.mac === mac) || {}).ip6) || []).map(y => y.ip)].filter(Boolean))];

  const adresses = x => {
    if (!x.reseaux.length) return h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('h2', {}, tr('Réseaux')), ecrire && h('button', { class: 'principal fin', onclick: () => editerReseau(x) }, tr('Ajouter un réseau hors DHCP'))), h('p', { class: 'vide' }, tr('Aucun réseau. Reliez votre serveur DHCP dans Réglages, ou ajoutez vos réseaux à la main.')));
    const r = x.reseaux.find(y => y.reseau === reseauPlan) || x.reseaux[0], corps = h('tbody');
    const DNS = { oui: [tr('Autorisé'), 'local'], non: [tr('Refusé'), 'bloque'], partie: [tr('En partie'), ''], selon: [tr('Selon le serveur'), ''] };
    const celluleDns = y => {
      const td = h('td'), regle = D.reseaux.find(z => z.reseau === y.reseau);
      lireAcl().then(l => {
        const e = accesDns(l, y.reseau); if (!e) return;
        const nouvelle = e === 'non' && !regle && !l.some(v => (v.acl || []).some(([z]) => z === y.reseau));
        td.dataset.tri = DNS[e][0]; td.replaceChildren(h('button', { class: 'note ' + DNS[e][1], 'aria-label': tr('Accès au DNS de ') + y.reseau + tr(' : ') + DNS[e][0], onclick: () => peut('reseaux') && (regle || nouvelle) ? editerAcces(regle, { reseau: y.reseau, action: 'allow', nom: y.nom }) : aller('reseaux') }, DNS[e][0]));
      }).catch(() => {});
      return td;
    };
    const choisir = y => { reseauPlan = y.reseau; pagePlan = 0; montrer(x); }, connu = x.type && !x.erreur;      // DHCP muet : on ne sait pas qui il sert
    const maj = () => corps.replaceChildren(...x.reseaux.filter(y => garde(y.reseau, y.nom, y.site, String(y.vlan || ''))).map(y => h('tr', { class: 'choix-ligne' + (y === r ? ' choisi' : ''), onclick: e => { if (!e.target.closest('button')) choisir(y); } },
      h('td', { class: 'entier' }, h('button', { class: 'lien mono', 'aria-pressed': String(y === r), onclick: () => choisir(y) }, y.reseau)), h('td', { 'data-tri': y.nom }, h('span', { class: 'cadre' + (connu ? y.dhcp ? ' dhcp' : ' hors' : ''), title: connu ? y.dhcp ? tr('Distribué par le DHCP') : tr('Hors DHCP') : '' }, y.nom || tr('Sans nom')), y.vlan && h('div', {}, h('span', { class: 'note public' }, 'VLAN ' + y.vlan))), h('td', {}, y.site), h('td', { 'data-tri': y.pris }, y.v === 4 ? tr`${nb(y.pris)} sur ${nb(2 ** (32 - y.reseau.split('/')[1]) - 2)}` : pl(y.pris, tr('adresse connue'), tr('adresses connues'))), voit('reseaux') && celluleDns(y),
      h('td', { class: 'actions' }, ecrire && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + y.reseau, onclick: () => editerReseau(x, y) }, tr('Modifier')), ecrire && !y.dhcp && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + y.reseau, onclick: () => boite(tr`Supprimer ${y.reseau} ?`, h('p', {}, tr('Le réseau quitte le plan. Les fiches des appareils sont gardées.')), tr('Supprimer'), async () => { await api('plan/reseau', { ancien: y.reseau, supprimer: true }); await rafraichir(); }, true) }, tr('Supprimer'))))));
    maj();
    return [h('section', { class: 'carte' }, h('div', { class: 'barre' }, x.reseaux.length > 6 ? recherche(tr('Chercher un réseau, un site ou un VLAN'), maj) : h('h2', {}, tr('Réseaux')), h('span', { class: 'aide' }, pl(x.reseaux.length, tr('réseau'), tr('réseaux'))), ecrire && h('button', { class: 'principal fin', onclick: () => editerReseau(x) }, tr('Ajouter un réseau hors DHCP'))),
      h('div', { class: 'legende' }, h('span', { class: 'aide' }, tr('Cliquez sur un réseau pour afficher ses adresses.')), connu && h('span', { class: 'fin' }, h('i', { class: 'cadre dhcp' }), tr('Distribué par le DHCP')), connu && h('span', {}, h('i', { class: 'cadre hors' }), tr('Hors DHCP'))), h('div', { class: 'table defile' }, h('table', {}, tete('plan', [tr('Réseau'), tr('Nom'), tr('Site'), tr('Adresses prises'), ...(voit('reseaux') ? ['DNS'] : []), '']), corps))), r.v === 4 ? grille(x, r) : liste6(x, r)];
  };
  const entete = (r, ...fin) => h('div', { class: 'barre' }, h('div', {}, h('h2', {}, r.nom || r.reseau), h('span', { class: 'aide' }, [r.nom && r.reseau, r.site, r.passerelle && tr('Passerelle ') + r.passerelle, r.notes].filter(Boolean).join(' · '))), h('span', { class: 'fin' }, fin));
  const grille = (x, r) => {
    const [d, l] = r.reseau.split('/'), debut = versNb(d), taille = 2 ** (32 - l), par = new Map(x.adresses.filter(a => !a.ip.includes(':')).map(a => [versNb(a.ip), a]));
    const plages = r.plages.filter(p => !p[0].includes(':')).map(p => p.map(versNb)), dansPlage = n => plages.some(([a, b]) => n >= a && n <= b), hors = n => l < 31 && (n === debut || n === debut + taille - 1);
    pagePlan = Math.min(pagePlan, Math.ceil(taille / 256) - 1);
    const de = debut + pagePlan * 256, n = Math.min(256, taille), vide = i => ({ ip: versIp(i), nom: '', mac: '', noms: [], fiche: '' });
    const inconnues = x.adresses.filter(a => a.reseau === r.reseau && etatDe(a) === 'inconnue').length;
    const detecter = async b => { b.disabled = true; b.textContent = tr('Détection…'); try { const v = await api('plan/ping', { reseau: r.reseau, debut: versIp(de) }); avis(pl(v.vus, tr('adresse répond'), tr('adresses répondent'))); relire(); } catch (e) { avis(e.message, true); b.disabled = false; b.textContent = tr('Détecter par ping'); } };
    return h('section', { class: 'carte' }, entete(r, ecrire && h('button', { onclick: e => detecter(e.target) }, tr('Détecter par ping')), ecrire && h('button', { onclick: () => { if (!r.libre) return avis(tr('Ce réseau n\'a plus d\'adresse libre'), true); const i = versNb(r.libre); pagePlan = Math.floor((i - debut) / 256); montrer(x); ouvrir(x, vide(i)); } }, tr('Première adresse libre'))),
      r.ping > 0 && h('p', { class: 'aide' }, tr`Dernière détection : ${quand(r.ping * 1000)}. ` + (inconnues ? tr`${pl(inconnues, tr('adresse inconnue répond'), tr('adresses inconnues répondent'))} : cliquez dessus pour les noter.` : tr('Toutes les adresses qui répondent sont connues.')) + ' ' + tr('Un appareil éteint, ou qui bloque le ping, n\'est pas détecté.')),
      taille > 256 && h('div', { class: 'barre' }, h('label', { for: 'g-page', class: 'ligne' }, tr('Adresses')), h('select', { id: 'g-page', class: 'court', onchange: e => { pagePlan = Number(e.target.value); montrer(x); } }, Array.from({ length: taille / 256 }, (_, i) => { const a = debut + i * 256; let c = 0; for (const k of par.keys()) if (k >= a && k < a + 256) c++; return h('option', { value: i, selected: i === pagePlan }, tr`${versIp(a)} à ${versIp(a + 255)}` + (c ? ` (${c})` : '')); }))),
      h('div', { class: 'grille-ip' }, Array.from({ length: n }, (_, k) => { const i = de + k, a = par.get(i), e = a ? etatDe(a) : hors(i) ? 'hors' : dansPlage(i) ? 'plage' : 'libre', t = hors(i) ? tr('Adresse du réseau ou de diffusion') : ETATS_PLAN[e];
        const detail = [versIp(i), a && (a.nom || a.noms[0] || a.mac), t, a && a.ping && e !== 'inconnue' && tr('répond au ping')].filter(Boolean).join(' · '); return h('button', { class: 'ip ' + e + (a && a.ping ? ' repond' : ''), title: detail, 'aria-label': detail, disabled: hors(i) && !a, onclick: () => ouvrir(x, a || vide(i)) }, String(i % 256)); })),
      h('div', { class: 'legende' }, Object.entries(ETATS_PLAN).filter(([k]) => k !== 'inconnue' || r.ping).map(([k, t]) => h('span', {}, h('i', { class: 'ip ' + k }), t)), r.ping > 0 && h('span', {}, h('i', { class: 'ip repond' }), tr('Point vert : répond au ping'))), occupees(x, x.adresses.filter(a => { const i = a.ip.includes(':') ? -1 : versNb(a.ip); return i >= de && i < de + n; })));
  };
  const occupees = (x, l) => l.length ? h('details', { class: 'espace' }, h('summary', {}, tr('Voir la liste')), tableAdresses(x, l)) : '';
  const tableAdresses = (x, l) => h('div', { class: 'table' }, h('table', {}, tete('adresses', [tr('Adresse'), tr('Nom'), tr('État'), '']), h('tbody', {}, l.map(a => h('tr', {}, h('td', { class: 'mono' }, a.ip), h('td', {}, a.nom || a.noms.join(', '), a.conflit && h('div', { class: 'erreur' }, a.conflit)), h('td', {}, ETATS_PLAN[etatDe(a)]), h('td', { class: 'actions' }, h('button', { class: 'lien', 'aria-label': tr('Ouvrir ') + a.ip, onclick: () => ouvrir(x, a) }, tr('Ouvrir'))))))));
  const liste6 = (x, r) => { const l = x.adresses.filter(a => a.reseau === r.reseau); return h('section', { class: 'carte' }, entete(r, ecrire && r.libre && h('button', { onclick: () => ouvrir(x, { ip: r.libre, nom: '', mac: '', noms: [], fiche: '' }) }, tr('Première adresse libre'))), l.length ? tableAdresses(x, l) : h('p', { class: 'vide' }, tr('Aucune adresse connue dans ce réseau.'))); };
  /* un lieu : sa partie IPv4, sa partie IPv6, ou les deux */
  const editerReseau = (x, r) => {
    const autre = r && x.reseaux.find(y => r.v === 4 ? y.reseau === r.jumeau : y.jumeau === r.reseau), q = r && (r.v === 4 ? r : autre), s = r && (r.v === 6 ? r : autre), l = [r, autre].filter(Boolean), de = k => (l.find(y => y[k]) || {})[k] || '';
    const partie = (v, y, ex) => [y && y.dhcp ? [h('label', {}, tr`Réseau IPv${v}`), h('div', { class: 'mono' }, y.reseau)] : champ('t-res' + v, tr`Réseau IPv${v}`, y && y.reseau, tr('Exemple : ') + ex, true), champ('t-pas' + v, tr`Passerelle IPv${v}`, y && y.passerelle, v === 6 && tr('Une adresse du réseau, ou celle en fe80:: du routeur.'), true)];
    boite(r ? tr('Modifier ') + (r.nom || r.reseau) : tr('Ajouter un réseau hors DHCP'), [h('p', { class: 'aide' }, l.some(y => y.dhcp) ? tr('Ce réseau vient du DHCP. Son adresse et ses plages se changent dans « Réseaux et plages ».') : tr('Pour les réseaux que votre DHCP ne sert pas : autre site, serveurs, équipements. En IPv4, en IPv6 ou les deux.')),
      champ('t-nom', tr('Nom'), de('nom')), h('div', { class: 'colonnes' }, h('div', {}, partie(4, q, '192.168.20.0/24')), h('div', {}, partie(6, s, '2001:db8:20::/64'))),
      champ('t-site', tr('Site'), de('site'), tr('Exemple : Lyon')), champ('t-vlan', tr('Numéro de VLAN'), String(de('vlan'))), champ('t-notes', tr('Notes'), de('notes'))], tr('Enregistrer'), async () => {
      const val = (v, y) => $('#t-res' + v) ? $('#t-res' + v).value.trim() : y.reseau, r4 = val(4, q), r6 = val(6, s);
      await api('plan/reseau', { ancien: q ? q.reseau : '', reseau: r4, passerelle: $('#t-pas4').value, ancien6: s ? s.reseau : '', reseau6: r6, passerelle6: $('#t-pas6').value, nom: $('#t-nom').value, site: $('#t-site').value, vlan: $('#t-vlan').value, notes: $('#t-notes').value });
      if (!r) reseauPlan = r4 || r6; avis(tr('Réseau enregistré')); await rafraichir();
    });
    $('#boite').classList.add('large');
  };

  /* une ligne par appareil : fiches, et reservations d'appareils jamais vus */
  const appareils = x => {
    const connues = new Set(x.fiches.map(f => f.mac).filter(Boolean)), l = [...x.fiches.map(f => ({ ...f, a: x.adresses.find(a => f.mac ? a.mac === f.mac : a.ip === f.ip || a.ip === f.ip6) })),
      ...x.adresses.filter(a => a.reserve && !a.ip.includes(':') && !connues.has(a.mac)).map(a => ({ id: '', mac: a.mac, nom: a.nom, nom_vu: '', ip: '', vu: a.ip, ip6: '', lieu: '', notes: '', fin: 0, debut: 0, connu: true, fabricant: '', a }))];
    const filtres = { tous: () => true, nouveaux: f => !f.connu, reserves: f => f.a && f.a.reserve, conflits: f => f.a && f.a.conflit }, combien = k => l.filter(filtres[k]).length;
    if (!combien(vuePlan)) vuePlan = 'tous';
    const connus = async ids => { try { await api('plan/connus', { ajouter: ids }); await rafraichir(); } catch (e) { avis(e.message, true); } };
    const corps = h('tbody'), vide = t => corps.append(h('tr', {}, h('td', { colspan: 5, class: 'vide' }, t)));
    const regle = baux && Object.values(baux.droits).some(Boolean), v6 = f => ipv6De(x, f.mac, f);
    const ligne = f => { const six = v6(f), ip = f.ip || (f.vu.includes(':') ? '' : f.vu), r = reseauDe(x, ip || six[0]), nom = f.nom || f.nom_vu || f.mac || ip || six[0], bail = regle && f.mac && baux.appareils.find(y => y.mac === f.mac); return h('tr', {},
      h('td', { 'data-tri': f.nom || f.nom_vu }, h('button', { class: 'lien nom', onclick: () => ouvrir(x, f.a || null, f) }, nom), !f.connu && h('span', { class: 'note' }, tr('Nouveau')), f.lieu && h('div', { class: 'aide' }, f.lieu)),
      h('td', {}, ip && h('span', { class: 'mono' }, ip), six.map(i => h('span', { class: 'mono' }, i)), h('span', { class: 'aide entier' }, [r && (r.nom || r.reseau), f.a && (f.a.reserve ? tr('réservée') : f.a.fin ? tr('bail en cours') : '')].filter(Boolean).join(' · ')), f.a && f.a.conflit && h('div', { class: 'erreur' }, f.a.conflit)),
      h('td', { class: 'entier' }, h('span', { class: 'mono' }, f.mac), h('span', { class: 'aide' }, f.fabricant || (f.aleatoire ? tr('Adresse aléatoire') : ''))), h('td', { class: 'entier', 'data-tri': f.fin || '' }, f.fin ? vuLe(f.fin) : ''),
      h('td', { class: 'actions' }, !f.connu && ecrire && h('button', { class: 'lien', 'aria-label': tr('Reconnaître ') + nom, onclick: () => connus([f.id]) }, tr('Reconnaître')), bail && !bail.reserve && !bail.ip6.some(y => y.reserve) && h('button', { class: 'lien', 'aria-label': tr('Réserver une adresse pour ') + nom, onclick: () => ecrire ? ouvrir(x, f.a || null, f, 'reserve') : editerReservation(bail) }, tr('Réserver')))); };
    const maj = () => { const t = f => f.nom || f.nom_vu || '~', m = l.filter(f => filtres[vuePlan](f) && garde(f.nom, f.nom_vu, f.mac, f.ip, f.vu, ...v6(f), f.fabricant, f.lieu, f.notes)).sort((a, b) => a.connu - b.connu || t(a).localeCompare(t(b))), ordre = TRIS.get('appareils'), cle = ordre && [f => f.nom || f.nom_vu, f => f.ip || f.vu || v6(f)[0], f => f.mac, f => f.fin || ''][ordre.col]; if (cle) m.sort((a, b) => comparer(valeurTri(cle(a)), valeurTri(cle(b)), ordre.sens)); corps.replaceChildren(...m.slice(0, 500).map(ligne)); if (!m.length) vide(l.length ? tr('Aucun appareil ne correspond à cette recherche.') : tr('Aucun appareil.')); if (m.length > 500) vide(tr('Seuls les 500 premiers sont affichés : précisez la recherche.')); };
    maj();
    const nouveaux = l.filter(f => !f.connu);
    return [admin() && !x.type && !x.erreur && h('section', { class: 'carte' }, h('p', {}, tr('En reliant votre serveur DHCP, vous verrez ici les appareils connectés et leurs réservations. Ils porteront aussi leur nom dans les statistiques.')), relierDhcpBouton()),
      h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche(tr('Chercher un nom, une adresse, un fabricant ou un lieu'), maj), h('span', { class: 'fin' }, regle && h('button', { class: 'principal', onclick: () => ecrire ? ouvrir(x, { ip: '', mac: '', nom: '', noms: [], fiche: '' }, null, 'reserve') : editerReservation() }, tr('Ajouter une réservation')),
        ecrire && h('button', { onclick: () => ouvrir(x, { ip: '', mac: '', nom: '', noms: [], fiche: '' }, null, 'fixe') }, tr('Appareil avec IP fixe')))),
        h('div', { class: 'choix', role: 'group', 'aria-label': tr('Filtrer') }, [['tous', tr('Tous')], ['nouveaux', tr('Nouveaux')], ['reserves', tr('Réservés')], ['conflits', tr('Conflits')]].filter(([k]) => k === 'tous' || combien(k)).map(([k, t]) => h('button', { 'aria-pressed': String(vuePlan === k), onclick: () => { vuePlan = k; montrer(x); } }, `${t} (${nb(combien(k))})`)), vuePlan === 'nouveaux' && ecrire && nouveaux.length > 1 && h('button', { class: 'lien', onclick: () => connus(nouveaux.map(f => f.id)) }, tr('Tout reconnaître'))),
        h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('appareils', [tr('Appareil'), tr('Adresse IP'), tr('Adresse MAC'), tr('Dernière apparition'), ''], { avant: maj }), corps)),
        h('details', { class: 'espace aide' }, h('summary', {}, tr('Comment lire cette liste')), h('p', { class: 'espace' }, tr('« Nouveau » : votre DHCP n\'avait encore jamais vu cette adresse MAC. Un téléphone peut revenir avec une autre adresse aléatoire, et paraître nouveau. Un appareil sans nom, lieu ni notes est oublié 180 jours après sa dernière apparition.'))))];
  };
  relirePage = relire; relire();
  return z;
}

/* ---------- reseaux et plages du DHCP ---------- */
const alertesDhcp = x => x.alertes.length ? h('details', { class: 'bandeau carte' }, h('summary', {}, pl(x.alertes.length, tr('point à vérifier dans le DHCP'), tr('points à vérifier dans le DHCP'))), h('ul', {}, x.alertes.map(a => a.code === undefined ? h('li', {}, a) : h('li', {}, a.texte, h('pre', { tabindex: 0 }, (a.code || tr('(aucune : toutes les adresses de la plage sont réservées)')).split('\n').map(l => h('span', {}, l))))))) : '';
function pagePlages(z) {
  const montrer = x => z.replaceChildren(...(!x.serveur ? [h('section', { class: 'carte' }, h('p', {}, tr('Aucun serveur DHCP relié.')), admin() && relierDhcpBouton())] : x.erreur ? [h('section', { class: 'carte' }, h('p', { class: 'erreur' }, x.erreur), voit('serveurs') && h('button', { onclick: () => aller('serveurs') }, tr('Voir les serveurs')))]
    : [alertesDhcp(x), carteOccupation(x), x.type === 'kea' ? carteReseaux(x) : ''].filter(Boolean)));
  lireBaux().then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  return z;
}

/* ---------- accueil : ce qui va, ce qui demande une action ---------- */
function pageAccueil() {
  const etat = (id, titre, detail, action, genre = '', teinte = { 'e-dns': 'noms', 'e-blocage': 'blocage', 'e-stats': 'activite', 'e-maj': 'reglages' }[id] || 'reseau') => h('div', { class: 'etat ' + genre, id }, h('span', { class: 'tuile', 'data-rubrique': teinte }, h('span', { class: 'icone ' + teinte }), h('i', { class: 'point' })), h('div', {}, h('b', {}, titre), h('div', { class: 'aide' }, detail)), action || '');
  const bouton = (t, f) => h('button', { onclick: f }, t), noms = D.serveurs.map(x => x.nom).join(', '), ko = D.serveurs.filter(x => !x.ok).map(x => x.nom);
  const lignes = [etat('e-dns', tr('Serveurs DNS'), ko.length ? tr`Injoignable : ${ko.join(', ')}` : D.ecart ? tr('Leur contenu est différent') : tr`${noms} : tout fonctionne`, voit('serveurs') && bouton(tr('Voir'), () => aller('serveurs')), ko.length ? 'ko' : D.ecart ? 'alerte' : 'ok')];
  if (voit('dhcp')) {
    const l = etat('e-dhcp', 'DHCP', tr('Lecture…')); lignes.push(l);
    lireBaux().then(x => l.replaceWith(!x.serveur ? admin() ? etat('e-dhcp', 'DHCP', tr('Aucun serveur DHCP relié.'), bouton(tr('Relier'), () => relierDhcp())) : '' : x.erreur || (x.secours && x.secours.erreur_principal) ? etat('e-dhcp', 'DHCP', x.erreur || (x.secours && x.secours.texte), voit('serveurs') && bouton(tr('Voir'), () => aller('serveurs')), 'ko')
      : etat('e-dhcp', 'DHCP', [pl(x.appareils.length, tr('appareil'), tr('appareils')), x.alertes.length && pl(x.alertes.length, tr('point à vérifier'), tr('points à vérifier'))].filter(Boolean).join(' · '), bouton(tr('Voir'), () => aller(x.alertes.length ? 'plages' : 'dhcp')), x.alertes.length ? 'alerte' : 'ok'))).catch(e => l.replaceWith(etat('e-dhcp', 'DHCP', e.message, '', 'ko')));
  }
  if (voit('plan') && D.nouveaux) lignes.push(etat('e-nouveaux', pl(D.nouveaux, tr('nouvel appareil'), tr('nouveaux appareils')), tr('Jamais vus par votre DHCP auparavant'), bouton(tr('Vérifier'), () => { vuePlan = 'nouveaux'; aller('dhcp'); }), 'alerte'));
  if (admin()) {
    const l = h('div', { hidden: true }); lignes.push(l);
    lirePaquets().then(x => {
      const tous = [...Object.entries(x.serveurs), ['DHCP', x.dhcp], [tr('DHCP de secours'), x.dhcp_secours]].filter(([, p]) => p), a = tous.filter(([, p]) => libres(p).length), vieux = tous.filter(([, p]) => p.etat === 'vieux').map(([n]) => n), secu = a.some(([, p]) => libres(p).some(m => m.securite));
      if (a.length) l.replaceWith(etat('e-maj', secu ? tr('Mise à jour de sécurité disponible') : tr('Mise à jour disponible'), a.map(([n, p]) => tr`${n} : ${libres(p)[0].nom} ${libres(p)[0].apres}`).join(' · '), bouton(tr('Voir'), () => aller('serveurs')), secu ? 'ko' : 'alerte'));
      else if (vieux.length) l.replaceWith(etat('e-maj', tr('Mises à jour non vérifiées'), tr`Listes apt trop anciennes : ${vieux.join(', ')}`, bouton(tr('Voir'), () => aller('serveurs'))));
    });
  }
  if (voit('blacklist')) lignes.push(etat('e-blocage', D.pause ? tr('Blocage en pause') : D.nb_listes || D.bloques.length ? tr('Blocage actif') : tr('Aucun blocage'), pl(D.nb_listes + D.bloques.length, tr('domaine bloqué'), tr('domaines bloqués')), !D.nb_listes && !D.bloques.length ? bouton(tr('Choisir des listes'), () => aller('blacklist')) : peut('blacklist') && !D.pause && bouton(tr('Mettre en pause'), mettreEnPause), D.pause ? 'alerte' : D.nb_listes || D.bloques.length ? 'ok' : ''));
  if (voit('stats')) {
    const l = etat('e-stats', tr('Activité'), tr('Lecture…')); lignes.push(l);
    api('stats?periode=24h').then(x => { const q = x.serveurs.reduce((n, v) => n + v.total.requetes, 0), b = x.serveurs.reduce((n, v) => n + v.total.nxdomain, 0); l.replaceWith(etat('e-stats', tr('Activité'), q ? tr`${pl(q, tr('requête'), tr('requêtes'))} en 24 heures, ${(100 * b / q).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} % sans réponse ou bloquées` : tr('Pas encore de relevé'), bouton(tr('Voir'), () => aller('stats')), 'ok')); }).catch(() => l.remove());
  }
  const z = h('input', { type: 'text', class: 'mono', placeholder: tr('Nom ou adresse IP'), 'aria-label': tr('Nom ou adresse IP'), autocomplete: 'off', spellcheck: 'false' });
  return [h('section', { class: 'carte etats' }, lignes), voit('tester') && h('section', { class: 'carte' }, h('h2', {}, tr('Un site ne marche pas ?')), h('p', { class: 'aide' }, tr('Voyez ce que répond chaque serveur, et quelle règle bloque le nom.')),
    h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); if (!z.value.trim()) return z.focus(); essai = z.value.trim(); aller('tester'); } }, z, h('button', { class: 'principal' }, tr('Tester'))))];
}

/* ---------- recherche dans toute l'interface ---------- */
let annuaire = null;                        // appareils et adresses, relus a chaque ouverture de la recherche
function chercherPartout() {
  const q = $('#chercher').value.trim().toLowerCase(), z = $('#trouve');
  if (q.length < 2) return z.replaceChildren();
  const a = (...t) => t.join(' ').toLowerCase().includes(q), r = [], ajouter = (titre, detail, page, f) => r.push(h('button', { type: 'button', onclick: () => { $('#chercher').value = ''; z.replaceChildren(); aller(page); if (f !== undefined) { filtre = f; dessiner(); } } }, h('b', {}, titre), h('span', { class: 'aide' }, detail)));
  if (voit('noms')) for (const n of D.noms) if (r.length < 6 && a(n.nom, ...n.a, ...n.aaaa)) ajouter(n.nom, tr('Nom local') + ' · ' + [...n.a, ...n.aaaa].join(', '), 'noms', n.nom);
  if (annuaire) { let k = 0; for (const f of [...annuaire.fiches, ...annuaire.adresses.filter(y => y.reserve && !annuaire.fiches.some(z => z.mac === y.mac))]) if (k < 5 && a(f.nom, f.nom_vu, f.mac, f.ip, f.ip6, f.vu, f.lieu, f.notes)) { k++; ajouter(f.nom || f.nom_vu || f.mac, tr('Appareil') + ' · ' + (f.ip || f.vu), 'dhcp', f.mac || f.ip); } }
  if (voit('blacklist')) for (const d of [...D.bloques, ...D.exceptions]) if (r.length < 14 && a(d)) ajouter(d, D.bloques.includes(d) ? tr('Bloqué à la main') : tr('Exception'), 'domaines');
  if (voit('zones')) for (const y of D.zones) if (r.length < 14 && a(y.nom, y.reseau || '')) ajouter(y.reseau || y.nom, tr('Redirection'), 'zones');
  if (voit('tester') && /^[\w.:-]+$/.test(q)) r.push(h('button', { type: 'button', onclick: () => { $('#chercher').value = ''; z.replaceChildren(); essai = q; aller('tester'); } }, h('b', {}, tr`Tester « ${q} »`), h('span', { class: 'aide' }, tr('Demander la réponse à chaque serveur'))));
  z.replaceChildren(...(r.length ? r : [h('p', { class: 'aide' }, tr('Rien trouvé'))]));
}

const VUES = {
  noms() {
    const manuels = D.noms.filter(n => !n.auto), autos = D.noms.filter(n => n.auto);
    const table = h('table', { class: 'noms' });
    const ligneNom = n => h('tr', {},
      h('td', {}, h('span', { class: 'mono' }, n.nom), n.alertes.map(a => h('span', { class: 'note' }, a)), n.autres.map(a => h('span', { class: 'aide' }, a))),
      h('td', {}, n.a.map(i => h('span', { class: 'mono' }, i))), h('td', {}, n.aaaa.map(i => h('span', { class: 'mono' }, i))),
      h('td', { class: 'actions' }, peut('noms') && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + n.nom, onclick: () => editerNom(n) }, tr('Modifier')),
        peut('noms') && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + n.nom, onclick: () => confirmer(tr`Supprimer ${n.nom} ?`, tr('Le nom ne sera plus déclaré localement : Unbound interrogera le DNS public. Sa résolution inverse est retirée aussi.'), tr('Supprimer'), 'nom/supprimer', { nom: n.nom }, tr('Nom supprimé')) }, tr('Supprimer'))));
    const maj = () => {
      const groupes = new Map();
      for (const n of manuels.filter(n => garde(n.nom, ...n.a, ...n.aaaa))) {
        const d = domaineDe(n.nom);
        groupes.set(d, [...(groupes.get(d) || []), n]);
      }
      const corps = [...groupes].sort(([a], [b]) => a.localeCompare(b)).map(([d, l]) => {
        const ouvert = Boolean(filtre.trim()) || !replies.has(d), alertes = l.filter(n => n.alertes.length).length;
        return h('tbody', {}, h('tr', { class: 'groupe' }, h('th', { colspan: 3, scope: 'rowgroup' },
          h('button', { class: 'pli', 'aria-expanded': String(ouvert), onclick: () => { if (filtre.trim()) return; replies.has(d) ? replies.delete(d) : replies.add(d); garderReplies(); maj(); for (const b of table.querySelectorAll('.pli')) if (b.dataset.domaine === d) b.focus(); }, 'data-domaine': d }, d),
          h('span', { class: 'aide' }, pl(l.length, tr('nom'), tr('noms'))), !ouvert && alertes ? h('span', { class: 'note' }, pl(alertes, tr('alerte'), tr('alertes'))) : null),
          h('td', { class: 'actions' }, peut('noms') && h('button', { class: 'lien', 'aria-label': tr('Ajouter un nom dans ') + d, onclick: () => editerNom(null, d) }, tr('Ajouter')))),
        ouvert && l.map(ligneNom));
      });
      table.replaceChildren(tete('noms', [tr('Nom'), 'IPv4', 'IPv6', '']), ...corps);
      if (!corps.length) table.append(h('tbody', {}, h('tr', {}, h('td', { colspan: 4, class: 'vide' }, manuels.length ? tr('Aucun nom ne correspond à cette recherche.') : tr('Aucun nom local.')))));
    };
    maj();
    const nbDomaines = new Set(manuels.map(n => domaineDe(n.nom))).size;
    return [h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche(tr('Chercher un nom ou une adresse'), maj), h('span', { class: 'aide' }, `${pl(manuels.length, tr('nom'), tr('noms'))}, ${pl(nbDomaines, 'domaine', tr('domaines'))}`), ouverte('fichier') && h('button', { class: 'fin', onclick: () => aller('fichier') }, tr('Éditer le fichier')), peut('noms') && h('button', { class: 'principal' + (ouverte('fichier') ? '' : ' fin'), onclick: () => editerNom() }, tr('Ajouter un nom'))),
      h('div', { class: 'table' }, table)), carteNomsAuto(autos)];
  },
  inverse() {
    const ptr = D.ptr.filter(p => !p.auto), groupes = new Map();
    for (const p of ptr) { const k = p.nom.toLowerCase(), g = groupes.get(k) || { nom: p.nom, ips: [], alertes: [] }; g.ips.push(p.ip); if (p.alerte) g.alertes.push(`${p.ip} : ${p.alerte}`); groupes.set(k, g); }
    const corps = h('tbody'), adressesDe = (g, six) => h('td', {}, g.ips.filter(i => i.includes(':') === six).map(i => h('span', { class: 'mono' }, i)));
    const maj = () => {
      const l = [...groupes.values()].filter(g => garde(g.nom, ...g.ips)).sort((a, b) => a.nom.localeCompare(b.nom));
      corps.replaceChildren(...l.map(g => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, g.nom), g.alertes.map(a => h('div', {}, h('span', { class: 'note' }, tr('À vérifier : ') + a)))), adressesDe(g, false), adressesDe(g, true),
        h('td', { class: 'actions' }, peut('inverse') && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + g.nom, onclick: () => editerPtr(g) }, tr('Modifier')),
          peut('inverse') && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + g.nom, onclick: () => confirmer(tr`Supprimer la résolution inverse de ${g.nom} ?`, g.ips.length > 1 ? tr`Ces adresses ne renverront plus ce nom : ${g.ips.join(', ')}.` : tr('Cette adresse ne renverra plus ce nom.'), tr('Supprimer'), 'ptr', { ancien: { nom: g.nom, ips: g.ips } }, tr('Résolution inverse supprimée')) }, tr('Supprimer'))))));
      if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 4, class: 'vide' }, tr('Aucune ligne à afficher.'))));
    };
    maj();
    return h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche(tr('Chercher une adresse ou un nom'), maj), peut('inverse') && h('button', { class: 'principal fin', onclick: () => editerPtr() }, tr('Ajouter'))),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('inverse', [tr('Nom renvoyé'), 'IPv4', 'IPv6', '']), corps)));
  },
  dhcp() {
    if (voit('plan')) return pagePlanReseau(h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture du réseau…')))), 'appareils');
    const z = h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture du serveur DHCP…'))));
    const montrer = x => {
      if (!x.serveur) return z.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, tr('Appareils du réseau')), h('p', {}, admin() ? tr('En reliant votre serveur DHCP, vous verrez ici les appareils connectés et leurs réservations. Ils porteront aussi leur nom dans les statistiques.') : tr('Aucun serveur DHCP relié. Prévenez un administrateur.')), admin() && relierDhcpBouton()));
      if (x.erreur) return z.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, tr('Serveur DHCP ') + x.serveur.hote), h('p', { class: 'erreur' }, x.erreur), admin() && h('button', { onclick: () => aller('serveurs') }, tr('Ouvrir Réglages'))));
      const locaux = new Map();
      for (const n of D.noms) for (const i of [...n.a, ...n.aaaa]) locaux.set(i, [...(locaux.get(i) || []), n.nom]);
      const fixe = a => a.reserve || a.ip6.some(x => x.reserve);
      const ecrire = Object.values(x.droits).some(Boolean);
      const nomsDe = a => [...new Set([a.ip, ...a.ip6.map(x => x.ip)].flatMap(i => locaux.get(i) || []))];
      const corps = h('tbody');
      const maj = () => {
        const l = x.appareils.filter(a => garde(a.nom, a.ip, a.mac, ...a.ip6.map(x => x.ip), ...nomsDe(a)));
        corps.replaceChildren(...l.map(a => h('tr', {}, h('td', {}, a.nom || h('span', { class: 'aide' }, tr('Sans nom'))), h('td', {}, a.ip && h('span', { class: 'mono' }, a.ip), a.ip6.map(x => h('span', { class: 'mono aide', title: x.reserve ? tr('Réservée') : x.fin ? tr('Bail jusqu\'au ') + quand(x.fin * 1000) : '' }, x.ip))), h('td', { class: 'entier' }, h('span', { class: 'mono' }, a.mac)),
          h('td', {}, a.reserve ? h('span', { class: 'note local' }, tr('Réservée')) : h('span', { class: 'aide' }, a.fin ? tr('Bail jusqu\'au ') + quand(a.fin * 1000) : tr('Bail sans fin'))),
          h('td', {}, nomsDe(a).map(n => h('span', { class: 'mono' }, n))),
          h('td', { class: 'actions' }, ecrire && h('button', { class: 'lien', 'aria-label': (fixe(a) ? tr('Modifier la réservation de ') : tr('Réserver une adresse pour ')) + (a.nom || a.ip || a.ip6[0].ip), onclick: () => editerReservation(a) }, fixe(a) ? tr('Modifier') : tr('Réserver')), ' ', ecrire && fixe(a) && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer la réservation de ') + (a.nom || a.ip || a.ip6[0].ip), onclick: () => supprimerReservation(a) }, tr('Supprimer')), ' ', peut('noms') && h('button', { class: 'lien', 'aria-label': tr('Créer un nom local pour ') + (a.nom || a.ip || a.ip6[0].ip), onclick: () => editerNom(null, domaineCourant(), { ...a, etiquette: etiquette(a.nom) }) }, tr('Créer un nom'))))));
        if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 6, class: 'vide' }, x.appareils.length ? tr('Aucun appareil ne correspond à cette recherche.') : tr('Aucun bail en cours ni réservation.'))));
      };
      maj();
      z.replaceChildren(...(x.alertes.length ? [h('section', { class: 'bandeau carte' }, h('h2', {}, pl(x.alertes.length, tr('point à vérifier'), tr('points à vérifier'))), h('ul', {}, x.alertes.map(a => a.code === undefined ? h('li', {}, a) : h('li', {}, a.texte, h('pre', { tabindex: 0 }, (a.code || tr('(aucune : toutes les adresses de la plage sont réservées)')).split('\n').map(l => h('span', {}, l)))))))] : []),
        carteOccupation(x),
        h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche(tr('Chercher un appareil ou une adresse'), maj), h('span', { class: 'aide' }, pl(x.appareils.length, tr('appareil'), tr('appareils'))), ecrire && h('button', { class: 'principal fin', onclick: () => editerReservation() }, tr('Ajouter une réservation'))),
          x.notes.map(n => h('p', { class: 'aide' }, n)),
          h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('baux', [tr('Appareil'), tr('Adresse IP'), tr('Adresse MAC'), tr('Attribution'), tr('Noms locaux'), '']), corps))));
    };
    lireBaux().then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
    return z;
  },
  blacklist() {
    const ajouter = async e => {
      const b = e.target; b.disabled = true;
      let l;
      try { l = await api('catalogue'); } catch (x) { return avis(x.message, true); } finally { b.disabled = false; }
      const somme = h('p', { class: 'aide espace', 'aria-live': 'polite' }), choisies = () => l.filter(x => !x.deja && $('#c-' + x.id).checked);
      const compter = () => { const n = choisies().reduce((a, x) => a + x.nombre, 0); somme.textContent = n ? tr`Environ ${nb(n)} domaines, doublons compris. Prévoyez ${nb(Math.ceil(n / 25000) * 10)} Mo de mémoire sur chaque serveur Unbound.` : ''; };
      const groupe = (g, titre, aide) => h('fieldset', { class: 'catalogue', onchange: compter }, h('legend', {}, titre), aide && h('div', { class: 'aide' }, aide), l.filter(x => x.groupe === g).map(x =>
        h('label', { class: 'case' }, h('input', { type: 'checkbox', id: 'c-' + x.id, checked: x.deja, disabled: x.deja }), h('span', {}, x.nom, h('span', { class: 'aide' }, ` (${x.deja ? tr('déjà ajoutée') : nb(x.nombre)})`), h('span', { class: 'aide' }, h('br'), x.texte)))));
      boite(tr('S\'abonner à des listes'), [groupe('general', tr('Publicité et pistage'), tr('Une seule suffit : elles se recoupent beaucoup.')), groupe('securite', tr('Sécurité')), groupe('contenu', tr('Contenus à interdire')), somme,
        h('details', { class: 'espace' }, h('summary', {}, tr('Une autre liste')), champ('s-url', tr('Adresse de la liste'), '', tr('Formats acceptés : hosts (Pi-hole), un domaine par ligne, AdBlock, dnsmasq, Unbound, RPZ.'), true), champ('s-nom', tr('Nom affiché')))],
        tr('S\'abonner'), async b => {
          const ids = choisies().map(x => x.id), url = $('#s-url').value.trim(), nom = $('#s-nom').value.trim();
          if (!ids.length && !url) throw new Error(tr('Choisissez au moins une liste'));
          if (ids.length) await agir(b, 'sources', { ajouter: ids }, ids.length > 1 ? tr('Listes ajoutées') : tr('Liste ajoutée'));
          if (url) await agir(b, 'sources', { url, nom }, tr('Liste ajoutée'));
        });
    };
    return [peut('blacklist') && !D.pause && h('div', { class: 'barre' }, h('span', { class: 'aide' }, tr('Un site ne marche plus ? Suspendez le blocage quelques minutes pour vérifier.')), h('button', { class: 'fin', onclick: mettreEnPause }, tr('Mettre en pause'))),
    h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Listes automatiques')), h('span', { class: 'aide' }, tr`${pl(D.nb_listes, tr('domaine bloqué'), tr('domaines bloqués'))} sans les doublons. Mise à jour chaque jour à ${D.heure} h 07.`)),
      peut('blacklist') && h('button', { class: 'fin', disabled: !D.sources.length, onclick: e => direct(e.target, 'sources/actualiser', {}, tr('Listes mises à jour')) }, tr('Mettre à jour maintenant')), peut('blacklist') && h('button', { class: 'principal', onclick: ajouter }, tr('S\'abonner à des listes'))),
      D.sources.length ? h('div', { class: 'table' }, h('table', {}, tete('listes', [tr('Active'), tr('Liste'), tr('Domaines'), tr('Dernière mise à jour'), '']), h('tbody', {}, D.sources.map(s => h('tr', {},
        h('td', { 'data-tri': s.active ? 0 : 1 }, h('input', { type: 'checkbox', checked: s.active, disabled: !peut('blacklist'), 'aria-label': tr('Activer ') + s.nom, onchange: async e => { const c = e.target; c.disabled = true; try { await agir(null, 'sources', { id: s.id, active: c.checked }, tr('Liste ') + (c.checked ? tr('activée') : tr('désactivée'))); } catch (x) { avis(x.message, true); c.checked = !c.checked; c.disabled = false; } } })),
        h('td', { 'data-tri': s.nom || s.url }, s.nom, h('span', { class: 'mono aide' }, s.url)), h('td', { 'data-tri': s.nombre }, nb(s.nombre)), h('td', { 'data-tri': instant(s.date) }, quand(s.date), s.erreur && h('div', {}, h('span', { class: 'note bloque' }, s.erreur))),
        h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + s.nom, onclick: () => confirmer(tr`Supprimer la liste ${s.nom} ?`, tr('Ses domaines ne seront plus bloqués, sauf s\'ils sont dans une autre liste.'), tr('Supprimer'), 'sources', { id: s.id, supprimer: true }, tr('Liste supprimée')) }, tr('Supprimer')))))))) : h('p', { class: 'vide' }, tr('Aucun abonnement. Choisissez vos listes avec le bouton « S\'abonner à des listes ».')))];
  },
  domaines() {
    const liste = (genre, titre, aide, bouton, vide) => {
      const z = h('input', { type: 'text', class: 'mono', placeholder: tr('exemple.com'), 'aria-label': titre, autocomplete: 'off', spellcheck: 'false' });
      const l = D[genre];
      return h('section', { class: 'carte' }, h('h2', {}, titre), h('p', { class: 'aide' }, aide),
        peut('blacklist') && h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); direct(e.submitter, 'blocage', { liste: genre, ajouter: mots(z.value) }, tr('Enregistré')); } }, z, h('button', { class: 'principal' }, bouton)),
        l.length ? h('table', {}, tete(genre, [tr('Domaine'), '']), h('tbody', {}, l.map(d => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, d)), h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien danger', 'aria-label': tr('Retirer ') + d, onclick: e => direct(e.target, 'blocage', { liste: genre, retirer: [d] }, d + tr(' retiré')) }, tr('Retirer'))))))) : h('p', { class: 'aide' }, vide));
    };
    return h('div', { class: 'deux' },
      liste('bloques', tr('Domaines bloqués à la main'), tr('Le domaine et tous ses sous-domaines ne répondent plus.'), tr('Bloquer'), tr('Aucun domaine bloqué à la main.')),
      liste('exceptions', tr('Exceptions'), tr('Jamais bloqués, même s\'ils figurent dans une liste.'), tr('Autoriser'), tr('Aucune exception.')));
  },
  zones() {
    const ailleurs = h('div');
    api('etat').then(l => {
      const connues = new Set(D.zones.map(z => z.nom)), vues = new Map();
      l.forEach(e => (e.redirections || []).filter(z => !connues.has(z.nom)).forEach(z => vues.set(z.nom, [...(vues.get(z.nom) || []), e.nom])));
      if (vues.size) ailleurs.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, tr('Déclarées ailleurs')), h('p', { class: 'aide' }, tr('Ces redirections viennent d\'un autre fichier d\'Unbound. Elles s\'appliquent, mais ne se modifient pas ici.')),
        h('table', {}, h('tbody', {}, [...vues].map(([z, n]) => h('tr', {}, h('td', { class: 'mono' }, z || tr('Toutes les requêtes (.)')), h('td', {}, n.join(', '))))))));
    }).catch(() => {});
    return [h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Redirections de zones')), h('span', { class: 'aide' }, tr('Les noms de ces domaines sont demandés à vos propres serveurs DNS, pas à Internet.'))), peut('zones') && h('button', { class: 'principal fin', onclick: () => editerZone() }, tr('Ajouter une redirection'))),
      D.zones.length ? h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('zones', [tr('Zone'), tr('Serveurs DNS interrogés'), tr('Options'), '']), h('tbody', {}, D.zones.map(z => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, z.reseau || z.nom), z.reseau && h('span', { class: 'aide' }, tr('Résolution inverse'))), h('td', {}, z.adresses.map(a => h('span', { class: 'mono' }, a))),
        h('td', { class: 'aide' }, [z.sans_dnssec ? tr('DNSSEC non exigé') : tr('DNSSEC exigé'), z.prive && !z.reseau && tr('Adresses privées acceptées'), z.secours && tr('DNS public en cas de panne')].filter(Boolean).map(t => h('div', {}, t))),
        h('td', { class: 'actions' }, peut('zones') && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + z.nom, onclick: () => editerZone(z) }, tr('Modifier')),
          peut('zones') && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + z.nom, onclick: () => confirmer(tr`Supprimer la redirection ${z.reseau || z.nom} ?`, tr('Ces noms seront demandés au DNS public. S\'ils n\'existent que chez vous, ils ne répondront plus.'), tr('Supprimer'), 'zone/supprimer', { nom: z.nom }, tr('Redirection supprimée')) }, tr('Supprimer')))))))) : h('p', { class: 'vide' }, tr('Aucune redirection.'))), ailleurs];
  },
  reseaux() {
    const ailleurs = h('div');
    lireAcl().then(l => {
      const connus = new Set(D.reseaux.map(r => r.reseau)), vus = new Map();
      l.forEach(e => (e.acl || []).filter(([r]) => !connus.has(r)).forEach(([r, a]) => vus.set(r + ' ' + a, [...(vus.get(r + ' ' + a) || []), e.nom])));
      if (vus.size) ailleurs.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, tr('Déclarés ailleurs')), h('p', { class: 'aide' }, tr('Ces règles viennent d\'un autre fichier d\'Unbound. Elles s\'appliquent, mais ne se modifient pas ici.')),
        h('table', {}, h('tbody', {}, [...vus].map(([k, n]) => { const [r, a] = k.split(' '); return h('tr', {}, h('td', { class: 'mono' }, r), h('td', {}, ACTIONS[a] || a), h('td', {}, n.join(', '))); })))));
    }).catch(() => {});
    return [D.docker && h('div', { class: 'bandeau carte' }, tr`Le serveur Docker (${D.docker}) n'est pas autorisé : « Tester un nom » n'aura pas de réponse.`),
      h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Accès au DNS')), h('span', { class: 'aide' }, tr('Quels réseaux peuvent interroger vos serveurs Unbound. Si plusieurs règles conviennent, la plus précise l\'emporte. Sans règle, l\'accès est refusé.'))), peut('reseaux') && h('button', { class: 'principal fin', onclick: () => editerAcces() }, tr('Ajouter une règle d\'accès'))),
      D.reseaux.length ? h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('acces', [tr('Réseau'), tr('Nom'), tr('Accès'), '']), h('tbody', {}, D.reseaux.map(r => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, r.reseau), /^(0\.0\.0\.0|::)\/0$/.test(r.reseau) && h('span', { class: 'aide' }, tr('Tout le reste'))), h('td', {}, r.nom),
        h('td', {}, h('span', { class: 'note ' + (r.action.startsWith('allow') ? 'local' : 'bloque') }, ACTIONS[r.action] || r.action), r.public && h('div', {}, h('span', { class: 'note' }, tr('Réseau public : à vérifier')))),
        h('td', { class: 'actions' }, peut('reseaux') && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + r.reseau, onclick: () => editerAcces(r) }, tr('Modifier')),
          peut('reseaux') && h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + r.reseau, onclick: () => confirmer(tr`Supprimer ${r.reseau} ?`, r.action.startsWith('allow') ? tr('Les appareils de ce réseau n\'auront plus de DNS, sauf si une autre règle les autorise.') : tr('Cette règle ne s\'appliquera plus.'), tr('Supprimer'), 'reseau/supprimer', { reseau: r.reseau }, tr('Réseau supprimé')) }, tr('Supprimer')))))))) : h('p', { class: 'vide' }, tr('Aucune règle gérée ici.'))), ailleurs];
  },
  stats() {
    const z = h('div', {}, h('p', { class: 'aide' }, tr('Lecture…')));
    const choix = h('div', { class: 'choix' }, [['24h', tr('24 heures')], ['7j', tr('7 jours')], ['30j', tr('30 jours')]].map(([k, t]) => h('button', { 'aria-pressed': String(k === periode), onclick: () => { periode = k; dessiner(); } }, t)));
    api('stats?periode=' + periode).then(x => {
      if (!x.minutes) return z.replaceChildren(h('p', { class: 'vide' }, tr('Les relevés sont désactivés (MESURE_MINUTES=0).')));
      if (!x.mesures) return z.replaceChildren(h('p', { class: 'vide' }, tr`Pas encore de relevé. Le premier apparaît ${x.minutes > 1 ? x.minutes + tr(' minutes') : tr('une minute')} après le démarrage de l'interface.`));
      const tot = k => x.serveurs.reduce((n, v) => n + v.total[k], 0), q = tot('requetes');
      const pc = (a, b) => b ? (100 * a / b).toLocaleString(LOCALE, { maximumFractionDigits: 1 }) + tr(' %') : '–';
      const sec = x.serveurs.reduce((t, v) => v.dnssec ? t.map((n, i) => n + v.dnssec[i]) : t, [0, 0, 0]);
      const max = Math.max(1, ...x.types.map(t => t[1]));
      z.replaceChildren(
        h('div', { class: 'tuiles' }, [[tr('Requêtes'), nb(q)], [tr('Servies par le cache'), pc(tot('cache'), q)], [tr('Inexistants ou bloqués'), pc(tot('nxdomain'), q)], [tr('Échecs (SERVFAIL)'), pc(tot('servfail'), q)], ...(sec[0] ? [[tr('Vérifiées par DNSSEC'), pc(sec[1], sec[0])]] : [])].map(([t, v]) => h('div', { class: 'carte' }, h('span', { class: 'aide' }, t), h('strong', {}, v)))),
        h('section', { class: 'carte' }, h('h2', {}, tr('Requêtes par minute')), courbes(x)),
        h('div', { class: 'deux' },
          h('section', { class: 'carte' }, h('h2', {}, tr('Par serveur')), h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, h('th'), x.serveurs.map(v => h('th', {}, v.nom)))), h('tbody', {},
            [[tr('Requêtes'), v => nb(v.total.requetes)], [tr('Servies par le cache'), v => pc(v.total.cache, v.total.requetes)], [tr('Temps moyen hors cache'), v => v.duree == null ? '–' : dec(v.duree) + ' ms'], [tr('Réponses périmées servies'), v => nb(v.total.expirees)], [tr('Inexistants ou bloqués'), v => nb(v.total.nxdomain)], [tr('Échecs (SERVFAIL)'), v => nb(v.total.servfail)], [tr('Accès refusés'), v => nb(v.total.refusees)], [tr('Vérifiées par DNSSEC'), v => v.dnssec ? pc(v.dnssec[1], v.dnssec[0]) : '–'], [tr('Rejetées par DNSSEC'), v => v.dnssec ? nb(v.dnssec[2]) : '–']]
              .map(([t, f]) => h('tr', {}, h('td', {}, t), x.serveurs.map(v => h('td', {}, f(v))))))))),
          h('section', { class: 'carte' }, h('h2', {}, tr('Par type de demande')), x.types.length ? h('div', { class: 'barres' }, x.types.map(([t, n]) => { const b = h('i'); b.style.width = `calc((100% - 70px) * ${n / max})`; return h('div', { title: tr`${t} : ${nb(n)} requêtes, ${pc(n, q)}` }, h('span', { class: 'mono' }, t), h('div', {}, b, h('span', {}, nb(n)))); })) : h('p', { class: 'aide' }, tr('Détail absent : ajoutez « extended-statistics: yes » dans unbound.conf.')))),
        h('p', { class: 'aide' }, tr`Relevé toutes les ${x.minutes} minutes, gardé 90 jours. Ces totaux ne séparent pas les blocages des noms inexistants.`));
    }).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    return [choix, z, vueActivite()];
  },
  sites() { return vueSites(); },
  plages() { return pagePlages(h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture du serveur DHCP…'))))); },
  accueil() { return pageAccueil(); },
  essai() { return VUES.tester(); },              // la meme page, aussi dans Blocage
  tester() {
    const z = h('input', { type: 'text', class: 'mono', value: essai, placeholder: tr('Nom ou adresse IP'), 'aria-label': tr('Nom ou adresse IP'), autocomplete: 'off', spellcheck: 'false' });
    const res = h('div');
    const lancer = async () => {
      essai = z.value.trim(); if (!essai) return;
      res.replaceChildren(h('p', { class: 'aide' }, tr('Interrogation des serveurs…')));
      try {
        const x = await api('tester?nom=' + encodeURIComponent(essai));
        const cle = s => JSON.stringify(s.reponses.map(r => [r.code, [...r.valeurs].sort()]));
        const local = !['public', 'exception'].includes(x.origine.genre);
        res.replaceChildren(h('p', {}, h('span', { class: 'note ' + x.origine.genre }, x.origine.texte), ' ',
          x.origine.genre === 'bloque' && peut('blacklist') && h('button', { class: 'lien', onclick: async e => { await direct(e.target, 'blocage', { liste: 'exceptions', ajouter: [x.nom] }, x.nom + tr(' autorisé')); } }, tr('Ne plus bloquer ce nom')),
          x.origine.genre === 'public' && peut('blacklist') && x.nom.includes('.') && h('button', { class: 'lien danger', onclick: async e => { await direct(e.target, 'blocage', { liste: 'bloques', ajouter: [x.nom] }, x.nom + tr(' bloqué')); } }, tr('Bloquer ce nom'))),
          h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, [tr('Serveur'), tr('Type'), tr('État'), tr('Réponse')].map(t => h('th', {}, t)))), h('tbody', {}, x.serveurs.flatMap(s => s.reponses.map((r, i) => h('tr', {}, h('td', {}, i ? '' : s.nom), h('td', {}, r.type), h('td', {}, tm(r.code)), h('td', {}, r.valeurs.length ? r.valeurs.map(v => h('span', { class: 'mono' }, v)) : h('span', { class: 'aide' }, tr('aucune'))))))))),
          new Set(x.serveurs.map(cle)).size > 1 && local ? h('p', { class: 'erreur' }, tr('Les serveurs ne répondent pas la même chose.')) : '');
      } catch (e) { res.replaceChildren(h('p', { class: 'erreur' }, e.message)); }
    };
    if (essai) lancer();
    return h('section', { class: 'carte' }, h('h2', {}, tr('Que répond chaque serveur ?')), h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); lancer(); } }, z, h('button', { class: 'principal' }, tr('Tester'))), res);
  },
  fichier() {
    const base = brouillon || { texte: D.fichier, sha: D.fichier_sha };
    const t = h('textarea', { rows: 26, spellcheck: 'false', 'aria-label': tr('Contenu de a-records.conf'), value: base.texte, oninput: () => { brouillon = { texte: t.value, sha: base.sha }; } });
    return h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, 'a-records.conf'), h('button', { class: 'fin', onclick: () => aller('noms') }, tr('Retour aux noms locaux'))), h('p', { class: 'aide' }, tr('Pour les modifications en masse. Seules les lignes local-zone, local-data, local-data-ptr et les commentaires sont acceptées.')), t,
      h('div', { class: 'pied' }, h('button', { onclick: () => { brouillon = null; dessiner(); } }, tr('Annuler les modifications')),
        h('button', { class: 'principal', onclick: async e => { try { await agir(e.target, 'fichier', { texte: t.value, sha: base.sha }, tr('Fichier enregistré')); brouillon = null; dessiner(); } catch (x) { avis(x.message, true); } } }, tr('Enregistrer sur les serveurs'))));
  },
  historique() {
    const s = h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture…')));
    api('historique').then(l => s.replaceChildren(h('h2', {}, tr('Historique')), h('p', { class: 'aide' }, tr('Noms locaux, blocages manuels, exceptions, redirections et réseaux. Les listes automatiques ne sont pas concernées par un retour en arrière.')),
      l.length ? h('div', { class: 'table' }, h('table', {}, tete('historique', [tr('Date'), tr('Modification'), '']), h('tbody', {}, l.map(v => h('tr', {}, h('td', { class: 'aide', 'data-tri': instant(v.date) }, quand(v.date)), h('td', {}, v.action, v.par && h('span', { class: 'aide' }, tr(' par ') + v.par), v.resultat.filter(r => !r.ok).map(r => h('div', {}, h('span', { class: 'note' }, tr`${r.serveur} : ${r.message}`)))),
        h('td', { class: 'actions' }, CONTENU.every(voit) && h('button', { class: 'lien', onclick: () => voir(v) }, peut('historique', ...CONTENU) ? tr('Comparer et restaurer') : tr('Comparer')))))))) : h('p', { class: 'vide' }, tr('Aucune modification pour l\'instant.'))))
      .catch(e => s.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    const voir = async v => {
      try {
        const x = await api('historique/' + v.id);
        if (!x.diff.length) return avis(tr('Cette version est identique à la version actuelle'));
        if (!peut('historique', ...CONTENU)) {
          $('#boite').replaceChildren(h('div', {}, h('h2', {}, tr('Version du ') + quand(v.date)), h('p', {}, tr('En vert, ce qui y figure et n\'existe plus. En rouge, ce qui a été ajouté depuis.')), diff(x.diff), h('div', { class: 'pied' }, h('button', { type: 'button', onclick: () => $('#boite').close() }, tr('Fermer')))));
          return $('#boite').showModal();
        }
        boite(tr('Revenir au ') + quand(v.date) + tr(' ?'), [h('p', {}, tr('En vert, ce qui sera remis. En rouge, ce qui sera retiré.')), diff(x.diff)], tr('Restaurer cette version'), b => agir(b, 'historique/' + v.id, {}, tr('Version restaurée')));
      } catch (e) { avis(e.message, true); }
    };
    return s;
  },
  serveurs() {
    const etats = D.serveurs.map(() => h('dl', {}, h('dt', {}, tr('Lecture…'))));
    api('etat').then(l => l.forEach((e, i) => {
      if (!etats[i] || D.serveurs[i].nom !== e.nom) return;
      const s = D.serveurs[i];
      etats[i].replaceChildren(h('dt', {}, tr('Adresse')), h('dd', { class: 'mono' }, s.adresse + (s.port === 22 ? '' : tr`, port SSH ${s.port}`)),
        ...(e.erreur ? [h('dt', {}, tr('Erreur')), h('dd', { class: 'erreur' }, e.erreur)] : [h('dt', {}, 'Unbound'), h('dd', {}, `${e.version}, ${e.actif ? tr('en marche') : tr('arrêté')}`),
          ...racineDe(e.racine), h('dt', {}, tr('Requêtes depuis le rechargement')), h('dd', {}, nb(e.requetes)), h('dt', {}, tr('Servies par le cache')), h('dd', {}, e.cache == null ? tr('pas encore de requête') : e.cache.toLocaleString(LOCALE) + tr(' %'))]));
    })).catch(e => avis(e.message, true));
    const retirer = s => boite(tr`Retirer ${s.nom} ?`, h('p', {}, tr('L\'interface ne le gérera plus et ses statistiques seront effacées. Unbound continue de fonctionner sur ce serveur, avec sa configuration actuelle.')), tr('Retirer'), () => serveurChange('serveur/supprimer', { nom: s.nom }, s.nom + tr(' retiré')), true);
    const redemarrer = s => boite(s ? tr`Redémarrer Unbound sur ${s.nom} ?` : tr('Redémarrer Unbound sur tous les serveurs ?'),
      [h('p', {}, s ? tr('Ce serveur ne répond plus aux demandes DNS pendant quelques secondes, et son cache est vidé.') : tr('Les serveurs redémarrent l\'un après l\'autre, pour que le DNS reste disponible. Si l\'un échoue, les suivants ne sont pas touchés. Leur cache est vidé.')),
        h('p', { class: 'aide' }, tr('La configuration est vérifiée avant l\'arrêt. La machine elle-même ne redémarre pas.'))],
      tr('Redémarrer'), async b => {
        b.disabled = true; b.textContent = tr('Redémarrage…');
        try {
          const x = await api('redemarrer', s ? { nom: s.nom } : {});
          await charger(); avis(x.resultats.map(r => tr`${r.serveur} : ${r.message}`).join(tr(' ; ')), x.resultats.some(r => !r.ok));
        } finally { b.disabled = false; b.textContent = tr('Redémarrer'); }
      });
    return [D.mdp_env && h('div', { class: 'bandeau carte' }, tr('L\'ancien mot de passe est encore en clair dans .env, où il ne sert plus. Sur le serveur Docker, lancez ./install.sh pour le retirer.')),
      h('div', { class: 'barre' }, h('h2', {}, tr('Serveurs Unbound')), h('span', { class: 'fin' }, D.serveurs.length > 1 && peut('serveurs') && plus(tr('Serveurs Unbound'), h('button', { onclick: () => redemarrer() }, tr('Tout redémarrer'))), ' ', admin() && h('button', { class: 'principal', onclick: () => editerServeur() }, tr('Ajouter un serveur')))),
      h('div', { class: 'deux' }, D.serveurs.map((s, i) => h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, s.nom), h('span', { class: 'fin' }, plus(s.nom, !s.ok && admin() && h('button', { class: 'lien', 'aria-label': tr('Relier ') + s.nom, onclick: () => relier(s) }, tr('Relier')), s.ok && peut('serveurs') && h('button', { class: 'lien', 'aria-label': tr('Redémarrer Unbound sur ') + s.nom, onclick: () => redemarrer(s) }, tr('Redémarrer')), admin() && h('button', { class: 'lien', 'aria-label': tr('Modifier ') + s.nom, onclick: () => editerServeur(s) }, tr('Modifier')),
        D.serveurs.length > 1 && admin() && h('button', { class: 'lien danger', 'aria-label': tr('Retirer ') + s.nom, onclick: () => retirer(s) }, tr('Retirer'))))), etats[i], zonePaquets(x => x.serveurs[s.nom])))),
      admin() && h('details', { class: 'carte' }, h('summary', {}, tr('Relier un serveur Unbound, ou mettre à jour son agent')), h('p', { class: 'aide espace' }, tr('À lancer en root sur chaque serveur Unbound, pour le relier ou mettre à jour son agent. La commande contient la clé publique de l\'interface, qui n\'est pas secrète.')), h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, D.commande)),
      h('button', { onclick: copier }, tr('Copier la commande'))), h('details', { class: 'carte' }, h('summary', {}, tr('Liste des serveurs racine (root.hints)')), carteRacine()), voit('dhcp') && [h('div', { class: 'barre' }, h('h2', {}, tr('Serveurs DHCP'))), carteDhcp()]].flat();
  },
  plan() { return pagePlanReseau(h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture du réseau…')))), 'adresses'); },
  interface() { return [pageInterface()]; },
  acces() { return [h('p', {}, h('button', { onclick: () => aller('interface') }, tr('Retour à Interface'))), pageAcces(h('div', {}))]; },
  utilisateurs() {
    const s = h('section', { class: 'carte' }, h('p', { class: 'aide' }, tr('Lecture…')));
    api('utilisateurs').then(l => s.replaceChildren(h('div', { class: 'barre' }, h('div', {}, h('h2', {}, tr('Utilisateurs')), h('span', { class: 'aide' }, tr('Chacun se connecte avec son nom et son mot de passe. Un changement de droits s\'applique aussitôt.'))), h('button', { class: 'principal fin', onclick: () => editerUtilisateur() }, tr('Ajouter un utilisateur'))),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, tete('comptes', [tr('Nom'), tr('Droits'), tr('Pages'), '']), h('tbody', {}, l.map(u => h('tr', {},
        h('td', {}, u.nom, u.nom === D.moi.nom && h('span', { class: 'aide' }, tr(' (vous)'))), h('td', {}, ROLES[u.role][0]),
        h('td', { class: 'pages' }, u.role === 'admin' ? tr('Toutes') : u.pages.length === PAGES.length ? tr('Toutes') : PAGES.filter(([k]) => u.pages.includes(k)).map(([, t]) => t).join(', ')),
        h('td', { class: 'actions' }, u.principal ? h('span', { class: 'aide' }, tr('Compte principal')) : u.nom !== D.moi.nom && [h('button', { class: 'lien', 'aria-label': tr('Modifier ') + u.nom, onclick: () => editerUtilisateur(u) }, tr('Modifier')), ' ',
          h('button', { class: 'lien danger', 'aria-label': tr('Supprimer ') + u.nom, onclick: () => boite(tr`Supprimer ${u.nom} ?`, h('p', {}, tr('Ce compte ne pourra plus se connecter, et sa session se ferme aussitôt. Ses modifications restent dans l\'historique.')), tr('Supprimer'), async () => { await api('utilisateur/supprimer', { nom: u.nom }); avis(tr('Utilisateur supprimé')); dessiner(); }, true) }, tr('Supprimer'))])))))))).catch(e => s.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    return [s];
  }
};
const ROLES = { lecture: [tr('Lecture seule'), tr('Voit les pages choisies, sans rien pouvoir modifier.')], ecriture: [tr('Lecture et écriture'), tr('Voit et modifie les pages choisies.')], admin: [tr('Administrateur'), tr('Accès complet. Gère aussi les utilisateurs, la liste des serveurs, la liaison DHCP et l\'enregistrement des sites demandés.')] };
const PAGES = [['noms', tr('Noms locaux')], ['inverse', tr('Résolution inverse')], ['zones', tr('Redirections')], ['dhcp', 'DHCP'], ['plan', tr('Appareils et adresses')], ['blacklist', tr('Blocage')], ['tester', tr('Tester un nom')], ['stats', tr('Statistiques')], ['sites', tr('Sites demandés')], ['historique', tr('Historique')], ['reseaux', tr('Accès au DNS')], ['serveurs', tr('Serveurs')]];
const AIDES = { sites: tr('Montre la navigation des utilisateurs.'), historique: tr('Liste les modifications de toutes les pages. Comparer demande aussi Noms locaux, Résolution inverse, Blocage, Redirections et Accès au DNS.') };
function editerUtilisateur(u) {
  const v = u || { nom: '', role: 'lecture', pages: PAGES.map(p => p[0]).filter(p => p !== 'sites') };
  const pages = h('fieldset', { hidden: v.role === 'admin' }, h('legend', {}, tr('Pages')), h('div', { class: 'grille-pages' }, PAGES.map(([k, t]) => h('label', { class: 'case' }, h('input', { type: 'checkbox', name: 'u-page', value: k, checked: v.pages.includes(k) }), h('span', {}, t, AIDES[k] && h('span', { class: 'aide' }, h('br'), AIDES[k]))))));
  boite(u ? tr('Modifier ') + u.nom : tr('Ajouter un utilisateur'), [champ('u-nom', tr('Nom'), v.nom, tr('Lettres sans accent, chiffres, point et tiret.')),
    h('label', { for: 'u-mdp' }, tr('Mot de passe')), h('input', { type: 'password', id: 'u-mdp', autocomplete: 'new-password' }), h('div', { class: 'aide' }, u ? tr('Laissez vide pour le garder. Le changer ferme les sessions de cet utilisateur.') : tr('12 caractères au minimum. L\'utilisateur pourra le changer lui-même.')),
    h('fieldset', {}, h('legend', {}, tr('Droits')), Object.entries(ROLES).map(([k, [t, aide]]) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'u-role', value: k, checked: k === v.role, onchange: () => { pages.hidden = k === 'admin'; } }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide))))), pages
  ], u ? tr('Enregistrer') : tr('Ajouter'), async b => {
    b.disabled = true;
    try {
      await api('utilisateur', { ancien: u && u.nom, nom: $('#u-nom').value, mot_de_passe: $('#u-mdp').value, role: $('input[name=u-role]:checked').value, pages: [...document.querySelectorAll('input[name=u-page]:checked')].map(x => x.value) });
      avis(u ? tr('Utilisateur modifié') : tr('Utilisateur ajouté')); dessiner();
    } finally { b.disabled = false; }
  });
}

const contenu = c => tr`${pl(c[0], tr('nom'), tr('noms'))}, ${pl(c[1], tr('blocage'), tr('blocages'))}, ${pl(c[2], tr('redirection'), tr('redirections'))} et ${pl(c[3], tr('réseau'), tr('réseaux'))}`;
/* Bandeau de la pause, mis a jour sans redessiner la page : une saisie en cours ne doit pas disparaitre. */
let minuterie = 0;
function bandeauPause() {
  clearTimeout(minuterie);
  const suivre = s => { minuterie = setTimeout(async () => { try { const x = await api('tout'); D.pause = x.pause; D.en_pause = x.en_pause; } catch { /* nouvel essai plus tard */ } bandeauPause(); }, s * 1000); };
  const reprendre = h('button', { class: 'fin', onclick: e => direct(e.target, 'pause', { minutes: 0 }, tr('Blocage repris')) }, tr('Bloquer à nouveau'));
  if (D.pause) suivre(D.pause + 15); else if (D.en_pause.length) suivre(30);
  $('#pause').replaceChildren(...(D.pause ? [h('div', { class: 'bandeau carte barre' }, h('div', {}, h('h2', {}, tr`Blocage en pause jusqu'à ${new Date(Date.now() + D.pause * 1000).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' })}`), h('span', {}, tr('Publicités et sites malveillants ne sont plus filtrés. Le blocage reprendra tout seul.'))), peut('blacklist') && reprendre)]
    : D.en_pause.length ? [h('div', { class: 'bandeau carte barre' }, h('div', {}, h('h2', {}, tr`Le blocage n'a pas encore repris sur ${D.en_pause.join(', ')}`), h('span', {}, tr('L\'interface réessaie toute seule.'))), peut('blacklist') && reprendre)] : []));
}
const mettreEnPause = () => boite(tr('Mettre le blocage en pause'), [h('p', {}, tr('Plus rien ne sera bloqué, pour tous les appareils : ni les listes, ni les domaines bloqués à la main.')),
  h('label', { for: 'p-duree' }, tr('Durée')), h('select', { id: 'p-duree', class: 'court' }, [5, 15, 30, 60].map(m => h('option', { value: m, selected: m === 15 }, m === 60 ? tr('1 heure') : tr`${m} minutes`))),
  h('p', { class: 'aide espace' }, tr('Pour un seul site, ajoutez plutôt une exception. Rechargez ensuite la page qui ne marchait pas.'))], tr('Mettre en pause'), b => agir(b, 'pause', { minutes: Number($('#p-duree').value) }, tr('Blocage en pause')), true);

function aller(k) { onglet = k; filtre = ''; history.replaceState(null, '', '#' + k); dessiner(); }
/* tout ce qui entoure la page : menu, titre, avertissements */
function cadre() {
  if (ANCIENNES[onglet]) onglet = ANCIENNES[onglet]();
  if (!VUES[onglet] || !ouverte(onglet)) onglet = 'accueil';
  $('#compte').textContent = D.moi.nom;
  $('#etat-serveurs').replaceChildren(...D.serveurs.filter(s => D.ecart || !s.ok).map(s => h('span', { class: 'serveur' + (!s.ok ? ' ko' : D.ecart ? ' ecart' : ''), title: s.erreur }, h('b', {}, s.nom), s.ok ? tr('différent') : tr('injoignable'))));
  bandeauPause();
  // Menu construit une seule fois, pour ne pas perdre le focus du clavier
  if (!$('#onglets').childElementCount) $('#onglets').append(...MENU.map(([k, t, pages]) => h('button', { 'data-rubrique': k, onclick: () => aller(pages.find(p => ouverte(p[0]))[0]) }, h('span', { class: 'icone ' + k }), h('span', {}, t), h('span', { class: 'compte' }))));
  const rubrique = rubriqueDe(onglet), pages = rubrique[2].filter(p => ouverte(p[0]));
  for (const b of $('#onglets').children) {
    const m = MENU.find(x => x[0] === b.dataset.rubrique); b.hidden = !m[2].some(p => ouverte(p[0]));
    if (m[0] === 'reseau') b.lastChild.textContent = D.nouveaux || '';
    m === rubrique ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
  }
  document.body.dataset.rubrique = rubrique[0];      // donne sa couleur a la page
  document.title = rubrique[1] + ' · Keabound-GUI';
  $('#titre').replaceChildren(h('h1', {}, h('span', { class: 'tuile' }, h('span', { class: 'icone ' + rubrique[0] })), rubrique[1]), pages.length > 1 && h('div', { class: 'choix', role: 'group', 'aria-label': rubrique[1] }, pages.map(([k, t]) => h('button', { 'aria-pressed': String(k === parent(onglet)), onclick: () => aller(k) }, t))) || '');
  $('#agents').hidden = onglet !== 'accueil';
  const ko = D.serveurs.filter(s => !s.ok), e = D.ecart;
  $('#ecart').replaceChildren(
    ...ko.map(s => h('div', { class: 'bandeau carte' }, h('h2', {}, tr`${s.nom} est injoignable`), h('span', {}, s.erreur + tr('. Les modifications s\'appliqueront seulement aux autres serveurs.')))),
    ...(e && onglet !== 'accueil' ? [h('div', { class: 'bandeau carte barre' }, h('b', {}, tr`${e.serveurs[0]} et ${e.serveurs[1]} n'ont pas le même contenu`), h('button', { class: 'fin', onclick: () => aller('accueil') }, tr('Choisir la version à garder')))] : e ? [h('div', { class: 'bandeau carte' }, h('h2', {}, tr`${e.serveurs[0]} et ${e.serveurs[1]} n'ont pas le même contenu`), !e.contenu ? h('span', {}, tr('Un administrateur doit choisir la version à garder.')) : [h('p', {}, tr`${peut(...CONTENU) ? tr('Choisissez la version à garder avant toute modification. ') : ''}${e.serveurs[0]} contient ${contenu(e.contenu[0])} ; ${e.serveurs[1]}, ${contenu(e.contenu[1])}. En vert, ce qui n'est que sur ${e.serveurs[1]}. En rouge, ce qui n'est que sur ${e.serveurs[0]}.`), diff(e.diff),
      peut(...CONTENU) && h('div', { class: 'barre' }, e.serveurs.map((n, i) => h('button', { onclick: () => confirmer(tr`Garder la version de ${n} ?`, tr`${n} contient ${contenu(e.contenu[i])}. Cette version remplacera celle des autres serveurs, qui reste dans l'historique.`, tr`Garder ${n}`, 'synchroniser', { source: n }, tr('Serveurs synchronisés')) }, tr`Garder la version de ${n}`)))])] : []));
}
function dessiner() {
  relirePage = null; cadre();
  const lisible = D.serveurs.some(s => s.ok) || ['accueil', 'serveurs', 'historique', 'dhcp', 'plan', 'plages', 'utilisateurs', 'acces', 'interface', 'stats', 'sites'].includes(onglet);
  $('#vue').replaceChildren(...[lisible ? VUES[onglet]() : h('p', { class: 'vide' }, tr('Aucun serveur joignable. ') + (admin() ? tr('La page Réglages donne la commande à lancer sur chacun.') : tr('Prévenez un administrateur.')))].flat().filter(Boolean));
}
const relireTout = async () => { D = await api('tout'); jeton = D.jeton; paquets = acl = null; };
async function charger() {
  await relireTout();
  $('#connexion').hidden = true; $('#appli').hidden = false;
  dessiner();
}
/* Apres un enregistrement : tout est relu, sans quitter l'endroit de la page.
   Apres un changement dans Kea, une seconde lecture montre les noms automatiques, que le serveur ecrit un peu plus tard. */
let relirePage = null;                      // relit la page affichee sur place, si elle sait le faire
async function rafraichir(encore) {
  const page = relirePage; baux = null;
  try { await relireTout(); if (page && page === relirePage) { cadre(); await page(); } else dessiner(); } catch (e) { if (!e.reconnexion) avis(e.message, true); return; }
  const ici = relirePage, k = onglet;
  if (encore) setTimeout(() => { if (!$('#boite').open && !$('#appli').hidden && ici === relirePage && k === onglet && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) rafraichir(); }, 6000);
}
function montrerConnexion() { if ($('#boite').open) $('#boite').close(); $('#appli').hidden = true; $('#connexion').hidden = false; $('#mdp').focus(); }

$('#connexion').addEventListener('submit', async e => {
  e.preventDefault(); $('#cx-erreur').textContent = '';
  const nom = $('#utilisateur').value.trim().toLowerCase();
  try {
    await api('connexion', { nom, mot_de_passe: $('#mdp').value }); $('#mdp').value = '';
    try { localStorage.setItem('utilisateur', nom); } catch { /* sans stockage : a retaper */ }
    if (D && D.moi.nom !== nom) return location.reload();      // rien ne doit rester de l'utilisateur precedent
    await charger(); verifierAgents();
  } catch (x) { $('#cx-erreur').textContent = x.message; }
});
$('#recharger').addEventListener('click', async e => { const b = e.target; b.disabled = true; try { await charger(); verifierAgents(); avis(tr('Serveurs relus')); } catch (x) { avis(x.message, true); } b.disabled = false; });
document.documentElement.lang = LANGUE;
for (const e of document.querySelectorAll('[data-tr]')) e.textContent = tr(e.textContent);
$('#compte').title = tr('Changer le mot de passe'); $('#onglets').setAttribute('aria-label', tr('Rubriques'));
$('#compte').addEventListener('click', changerMdp);
$('#utilisateur').value = (() => { try { return localStorage.getItem('utilisateur'); } catch { return ''; } })() || 'admin';
$('#sortir').addEventListener('click', async () => { try { await api('deconnexion', {}); } catch { } location.reload(); });
$('#chercher').placeholder = tr('Chercher un nom, une adresse, un appareil'); $('#chercher').setAttribute('aria-label', $('#chercher').placeholder);
$('#chercher').addEventListener('focus', () => { if (voit('plan')) api('plan').then(x => { annuaire = x; chercherPartout(); }).catch(() => {}); });
$('#chercher').addEventListener('input', chercherPartout);
$('#recherche').addEventListener('keydown', e => { if (e.key === 'Escape') { $('#chercher').value = ''; $('#trouve').replaceChildren(); } });
$('#recherche').addEventListener('submit', e => { e.preventDefault(); const b = $('#trouve button'); if (b) b.click(); });
document.addEventListener('click', e => { if (!$('#recherche').contains(e.target)) $('#trouve').replaceChildren(); });
if (location.hash.length > 1) onglet = location.hash.slice(1);
charger().then(verifierAgents).catch(e => { if (!e.reconnexion) { montrerConnexion(); $('#cx-erreur').textContent = e.message; } });
