'use strict';
const $ = s => document.querySelector(s);
let D = null, jeton = '', onglet = 'noms', filtre = '', brouillon = null, essai = '', periode = '24h', appareil = '';
const ONGLETS = [['noms', 'Noms locaux'], ['inverse', 'Résolution inverse'], ['dhcp', 'DHCP'], ['blacklist', 'Blacklist'], ['zones', 'Redirections'], ['reseaux', 'Réseaux autorisés'], ['tester', 'Tester un nom'], ['stats', 'Statistiques'], ['historique', 'Historique'], ['serveurs', 'Administration']];
const parent = k => ({ fichier: 'noms', utilisateurs: 'serveurs', acces: 'serveurs' })[k] || k;      // onglet a allumer pour une page qui n'a pas le sien
/* Droits du compte connecte. Le serveur les verifie a chaque demande ; ici, on masque seulement ce qui serait refuse. */
const admin = () => D.moi.role === 'admin';
const voit = p => D.moi.pages.includes(p);
const peut = (...p) => admin() || (D.moi.role === 'ecriture' && p.every(voit));
const CONTENU = ['noms', 'inverse', 'blacklist', 'zones', 'reseaux'];
const ouverte = k => k === 'utilisateurs' || k === 'acces' ? admin() : k === 'fichier' ? peut('noms', 'inverse') : k === 'stats' ? voit('stats') || voit('sites') : voit(k);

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
const nb = n => Number(n).toLocaleString('fr-FR');
const pl = (n, un, des) => `${nb(n)} ${n > 1 ? des : un}`;
const quand = d => d ? new Date(d).toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }) : 'jamais';

async function api(chemin, corps) {
  const o = corps === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jeton': jeton }, body: JSON.stringify(corps) };
  let r;
  try { r = await fetch('api/' + chemin, o); } catch { throw new Error('L\'interface ne répond pas'); }
  const x = await r.json().catch(() => ({ erreur: 'Erreur interne : voir les journaux du conteneur' }));
  if (r.status === 401) { montrerConnexion(); throw new Error('Reconnectez-vous'); }
  if (!r.ok) throw new Error(x.erreur || 'Erreur ' + r.status);
  return x;
}
function avis(texte, ko) {
  const e = h('div', { class: ko ? 'ko' : '' }, texte);
  $('#avis').replaceChildren(e);
  setTimeout(() => e.remove(), ko ? 12000 : 5000);
}
async function agir(bouton, chemin, corps, ok) {
  const t = bouton && bouton.textContent;
  if (bouton) { bouton.disabled = true; bouton.textContent = 'En cours…'; }
  try {
    const x = await api(chemin, corps);
    const ko = x.resultats.filter(r => !r.ok);
    avis(ko.length ? 'Appliqué en partie. ' + ko.map(r => `${r.serveur} : ${r.message}`).join(' ; ') : `${ok}, appliqué sur ${x.resultats.map(r => r.serveur).join(' et ')}`, ko.length);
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
  }, h('h2', {}, titre), contenu, err, h('div', { class: 'pied' }, h('button', { type: 'button', onclick: () => d.close() }, 'Annuler'), b)));
  d.showModal();
  const premier = d.querySelector('input');
  if (premier && premier.value[0] === '.') premier.setSelectionRange(0, 0);   // nom a completer devant le domaine
}
const champ = (id, texte, valeur, aide, mono) => [h('label', { for: id }, texte), h('input', { type: 'text', id, value: valeur || '', class: mono ? 'mono' : '', autocomplete: 'off', spellcheck: 'false' }), aide && h('div', { class: 'aide' }, aide)];
const caseC = (id, texte, coche, aide) => h('label', { class: 'case' }, h('input', { type: 'checkbox', id, checked: coche }), h('span', {}, texte, aide && h('span', { class: 'aide' }, h('br'), aide)));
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
  boite(n ? 'Modifier ' + n.nom : 'Ajouter un nom', [
    champ('f-nom', 'Nom complet', v.nom, 'Exemple : nas.exemple.fr', true),
    champ('f-a', 'Adresse IPv4', v.a.join(' '), null, true),
    champ('f-aaaa', 'Adresse IPv6', v.aaaa.join(' '), 'Pour plusieurs adresses, séparez-les par un espace.', true),
    caseC('f-sous', 'Répondre aussi pour les sous-domaines', !v.type || v.type === 'redirect', 'Type redirect. Décochez pour ne répondre qu\'au nom exact.'),
    caseC('f-inv', 'Créer la résolution inverse', v.inverse, 'Retrouver le nom court à partir de l\'adresse IP.'),
    appareil && !appareil.reserve && h('p', { class: 'note espace' }, 'Cette adresse n\'est pas réservée dans le DHCP : elle peut passer à un autre appareil. ' + (baux && baux.type === 'kea' ? 'Réservez-la d\'abord.' : 'Réservez-la d\'abord, hors de la plage dynamique.'))
  ], 'Enregistrer', b => agir(b, 'nom', { ancien: n && n.nom, nom: $('#f-nom').value.trim(), a: mots($('#f-a').value), aaaa: mots($('#f-aaaa').value), sous_domaines: $('#f-sous').checked, inverse: $('#f-inv').checked }, 'Nom enregistré'));
}
function confirmer(titre, texte, valider, chemin, corps, ok) {
  boite(titre, h('p', {}, texte), valider, b => agir(b, chemin, corps, ok), true);
}
function editerPtr(p) {
  boite(p ? 'Modifier la résolution inverse' : 'Ajouter une résolution inverse', [champ('p-ip', 'Adresse IP', p && p.ip, null, true), champ('p-nom', 'Nom renvoyé', p && p.nom, 'Exemple : nas', true)],
    'Enregistrer', b => {
      if (!$('#p-ip').value.trim()) throw new Error('Indiquez une adresse IP');
      return agir(b, 'ptr', { ancien: p, ip: $('#p-ip').value.trim(), nom: $('#p-nom').value.trim() }, 'Résolution inverse enregistrée');
    });
}

function editerZone(z) {
  const v = z || { nom: '', reseau: '', adresses: [], sans_dnssec: true, prive: true, secours: false };
  boite(z ? 'Modifier ' + (z.reseau || z.nom) : 'Ajouter une redirection', [
    champ('z-nom', 'Domaine ou réseau', v.reseau || v.nom, 'Un domaine (entreprise.lan), ou un réseau (192.168.10.0/24) pour retrouver les noms à partir des adresses IP.', true),
    champ('z-ip', 'Serveurs DNS à interroger', v.adresses.join(' '), 'Adresses IP séparées par un espace. Port différent de 53 : 192.168.1.5@5353', true),
    caseC('z-sec', 'Ne pas exiger DNSSEC', v.sans_dnssec, 'À cocher pour un domaine interne non signé, sinon Unbound peut refuser ses réponses.'),
    caseC('z-priv', 'Accepter les adresses privées', v.prive, 'À cocher si ces serveurs renvoient des adresses en 192.168.x.x ou 10.x.x.x.'),
    caseC('z-sup', 'En cas de panne, essayer le DNS public', v.secours, 'À laisser décoché pour un domaine interne : son nom partirait sur Internet.')
  ], 'Enregistrer', b => agir(b, 'zone', { ancien: z && z.nom, nom: $('#z-nom').value.trim(), adresses: mots($('#z-ip').value), sans_dnssec: $('#z-sec').checked, prive: $('#z-priv').checked, secours: $('#z-sup').checked }, 'Redirection enregistrée'));
}
const ACTIONS = { allow: 'Autorisé', refuse: 'Refusé', deny: 'Ignoré' };
function editerReseau(r) {
  const v = r || { reseau: '', action: 'allow', nom: '' };
  const choix = { ...ACTIONS, ...(ACTIONS[v.action] ? {} : { [v.action]: v.action }) };
  boite(r ? 'Modifier ' + r.reseau : 'Ajouter un réseau', [
    champ('r-net', 'Réseau ou adresse', v.reseau, 'Exemples : 192.168.1.0/24, 2001:db8::/64, 192.168.1.50', true), champ('r-nom', 'Nom (facultatif)', v.nom, 'Exemple : Invités'),
    h('label', { for: 'r-act' }, 'Accès'), h('select', { id: 'r-act' }, Object.entries(choix).map(([k, t]) => h('option', { value: k, selected: k === v.action }, t))),
    h('div', { class: 'aide' }, 'Refusé : l\'appareil reçoit une réponse de refus. Ignoré : il n\'en reçoit aucune.')
  ], 'Enregistrer', b => agir(b, 'reseau', { ancien: r && r.reseau, reseau: $('#r-net').value.trim(), action: $('#r-act').value, nom: $('#r-nom').value.trim() }, 'Réseau enregistré'));
}

const JOURNAL = { non: ['Désactivé', 'Rien n\'est enregistré. Choisir ce mode efface ce qui l\'a été.'], sites: ['Sites seulement', 'Les sites demandés, sans savoir par qui.'], appareils: ['Sites et appareils', 'Les sites demandés par chaque adresse IP.'] };
function reglerJournal(r) {
  boite('Sites demandés', [h('fieldset', {}, h('legend', {}, 'Que faut-il enregistrer ?'), Object.entries(JOURNAL).map(([k, [t, aide]]) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'j-mode', value: k, checked: k === r.mode }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide))))),
    caseC('j-pays', 'Indiquer le pays des serveurs', r.pays, 'L\'interface demande à vos DNS l\'adresse de chaque site, puis cherche son pays dans une base téléchargée chaque mois. Aucun site n\'est transmis à un service de géolocalisation.'),
    h('label', { for: 'j-jours' }, 'Conservation, en jours'), h('input', { type: 'number', id: 'j-jours', min: 1, max: 30, value: r.jours, required: true }),
    h('p', { class: 'aide espace' }, 'Ces données montrent la navigation des utilisateurs. Informez-les et, au travail, vérifiez vos obligations (RGPD).')
  ], 'Enregistrer', async b => {
    b.disabled = true;
    try { await api('journal', { mode: $('input[name=j-mode]:checked').value, jours: Number($('#j-jours').value), pays: $('#j-pays').checked }); appareil = ''; avis('Réglage enregistré'); dessiner(); } finally { b.disabled = false; }
  });
}
/* ---------- carte du monde ---------- */
let fondMonde = null, vueMonde = 'monde';
const PALIERS = [[0, '#9dc8f7', 'moins de 1 %'], [1, '#519ced', '1 à 5 %'], [5, '#2370cd', '5 à 20 %'], [20, '#0e3d7e', '20 % et plus']];
function carteMonde(parpays, region) {
  const zone = h('div', { class: 'graphe monde' }), total = parpays.reduce((n, p) => n + p[1], 0), de = new Map(parpays.map(p => [p[0], p]));
  const part = c => 100 * de.get(c)[1] / total, couleur = c => de.has(c) ? PALIERS.filter(([min]) => part(c) >= min).pop()[1] : '#e3eaec';
  (fondMonde || (fondMonde = fetch('monde.json').then(r => { if (!r.ok) throw new Error(); return r.json(); }))).then(m => {
    const bulle = h('div', { class: 'bulle', hidden: true }), svg = s('svg', { viewBox: `0 0 ${m.largeur} ${m.hauteur}`, role: 'img', 'aria-label': 'Carte du monde : part des demandes par pays. Les mêmes chiffres sont dans la liste qui suit.' });
    svg.append(s('path', { d: m.autres, fill: '#e3eaec' }));
    for (const [c, d] of Object.entries(m.pays)) svg.append(s('path', { d, fill: couleur(c), 'data-pays': c }));
    for (const [c, [x, y]] of Object.entries(m.points)) if (de.has(c)) svg.append(s('circle', { cx: x, cy: y, r: 5, fill: couleur(c), 'data-pays': c }));
    const cadrer = () => {
      const europe = vueMonde === 'europe', v = europe ? m.europe : [0, 0, m.largeur, m.hauteur];
      svg.setAttribute('viewBox', v.join(' '));
      for (const p of svg.querySelectorAll('circle')) p.setAttribute('r', 5 * v[2] / m.largeur);
      for (const b of choix.children) b.setAttribute('aria-pressed', b.value === vueMonde);
    };
    const choix = h('div', { class: 'choix' }, [['monde', 'Monde'], ['europe', 'Europe']].map(([k, t]) => h('button', { value: k, onclick: () => { vueMonde = k; cadrer(); } }, t)));
    const survol = e => {
      const c = e.target.dataset && e.target.dataset.pays, p = c && de.get(c), r = zone.getBoundingClientRect();
      bulle.hidden = !c; if (!c) return;
      bulle.replaceChildren(h('b', {}, region(c)), h('div', {}, p ? `${pl(p[1], 'demande', 'demandes')} (${part(c).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %), ${pl(p[2], 'site', 'sites')}` : 'Aucune demande'));
      const x = e.clientX - r.left, y = e.clientY - r.top;
      bulle.style.left = Math.max(0, Math.min(r.width - bulle.offsetWidth, x + (x > r.width / 2 ? -bulle.offsetWidth - 14 : 14))) + 'px';
      bulle.style.top = Math.max(0, Math.min(r.height - bulle.offsetHeight, y + 14)) + 'px';
    };
    svg.addEventListener('pointermove', survol); svg.addEventListener('pointerdown', survol); svg.addEventListener('pointerleave', () => { bulle.hidden = true; });
    zone.append(svg, bulle);
    zone.before(choix); zone.after(h('div', { class: 'legende' }, PALIERS.map(([, f, t]) => { const i = h('i', { class: 'pastille' }); i.style.background = f; return h('span', {}, i, t); })));
    cadrer();
  }).catch(() => { fondMonde = null; zone.replaceChildren(h('p', { class: 'aide' }, 'Carte non chargée. Actualisez la page.')); });
  return zone;
}
/* ---------- activite par heure ---------- */
const TEINTES = ['#e8f1fb', '#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#1b64be', '#0e3d7e'];
function vueActivite() {
  const z = h('section', { class: 'carte' }, h('h2', {}, 'Activité par heure'), h('p', { class: 'aide' }, 'Lecture…'));
  api('stats/activite').then(l => {
    const jours = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'], cases = jours.map(() => Array.from({ length: 24 }, () => [0, 0])), dates = new Set();
    for (const [t, n, sec] of l) { const d = new Date(t * 1000), c = cases[(d.getDay() + 6) % 7][d.getHours()]; c[0] += n; c[1] += sec; dates.add(d.toDateString()); }
    const v = cases.map(j => j.map(([n, sec]) => sec >= 600 ? 3600 * n / sec : null)), max = Math.max(1, ...v.flat().map(x => x || 0));
    const teinte = x => x == null ? '' : TEINTES[Math.min(TEINTES.length - 1, Math.floor(x / max * TEINTES.length))];
    if (!v.flat().some(x => x != null)) return z.replaceChildren(h('h2', {}, 'Activité par heure'), h('p', { class: 'aide' }, 'Pas encore assez de relevés.'));
    const info = h('p', { class: 'aide', 'aria-live': 'polite' }), repos = dates.size < 14 ? `${pl(dates.size, 'jour mesuré', 'jours mesurés')} : la grille devient fiable après deux semaines.` : 'Survolez ou touchez une case pour voir sa valeur.';
    info.textContent = repos;
    const dire = (j, i) => `${jours[j]}, ${i} h à ${i + 1} h : ${v[j][i] == null ? 'pas de mesure' : nb(Math.round(v[j][i])) + ' requêtes par heure en moyenne'}`;
    const table = h('table', { class: 'chaleur' }, h('thead', {}, h('tr', {}, h('th'), Array.from({ length: 24 }, (_, i) => h('th', { scope: 'col' }, i % 3 ? h('span', { class: 'cache' }, i + ' h') : i + ' h')))),
      h('tbody', {}, jours.map((j, k) => h('tr', {}, h('th', { scope: 'row' }, j.slice(0, 3) + '.'), v[k].map((x, i) => { const c = h('td', { 'aria-label': dire(k, i), 'data-case': k + '-' + i }); c.style.background = teinte(x); return c; })))));
    const montrer = e => { const c = e.target.dataset && e.target.dataset.case; info.textContent = c ? dire(...c.split('-').map(Number)) : repos; };
    table.addEventListener('pointerover', montrer); table.addEventListener('pointerdown', montrer); table.addEventListener('pointerleave', () => { info.textContent = repos; });
    z.replaceChildren(h('div', { class: 'barre serre' }, h('div', {}, h('h2', {}, 'Activité par heure'), h('span', { class: 'aide' }, 'Requêtes de tous les serveurs, moyenne sur 28 jours au plus.')), h('div', { class: 'legende fin' }, h('span', {}, 'Moins'), h('span', { class: 'rampe' }, TEINTES.map(t => { const i = h('i'); i.style.background = t; return i; })), h('span', {}, `Plus (${nb(Math.round(max))} par heure)`))),
      h('div', { class: 'table' }, table), info);
  }).catch(e => z.replaceChildren(h('h2', {}, 'Activité par heure'), h('p', { class: 'erreur' }, e.message)));
  return z;
}
let parDomaine = true;
function vueSites() {
  const z = h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture…'));
  const RAISONS = { 'sans-reponses': 'Unbound n\'écrit pas les réponses dans son journal. Ajoutez « log-replies: yes » dans la section server de unbound.conf.', introuvable: 'journal d\'Unbound introuvable.', ancien: 'agent à mettre à jour avec la commande de l\'onglet Serveurs.', injoignable: 'serveur injoignable au dernier relevé.' };
  const REGIONS = { LAN: 'Réseau local', ZZ: 'Inconnu', '?': 'Recherche en attente' };
  const region = c => { if (REGIONS[c]) return REGIONS[c]; try { return new Intl.DisplayNames(['fr'], { type: 'region' }).of(c); } catch { return c; } };
  const vuePays = x => {
    if (!x.pays) return [];
    const total = x.parpays.reduce((n, p) => n + p[1], 0), max = Math.max(1, ...x.parpays.map(p => p[1])), l = x.parpays.slice(0, 15);
    return [h('div', { class: 'pays' }, h('h3', {}, 'Pays des serveurs'), x.erreur_pays && h('p', { class: 'erreur' }, x.erreur_pays),
      x.parpays.some(p => !REGIONS[p[0]]) && carteMonde(x.parpays, region),
      l.length ? h('div', { class: 'barres large' }, l.map(([c, n, nbSites, ex]) => { const b = h('i'); b.style.width = `calc((100% - 130px) * ${n / max})`; return h('div', {}, h('span', {}, region(c)), h('div', {}, b, h('span', {}, `${nb(n)} (${(100 * n / total).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %)`)), h('span', { class: 'aide exemples' }, `${pl(nbSites, 'site', 'sites')} : ${ex.join(', ')}${nbSites > ex.length ? '…' : ''}`)); })) : h('p', { class: 'aide' }, 'Rien pour l\'instant.'),
      h('p', { class: 'aide' }, 'Pays où l\'adresse du serveur est déclarée. Les grands services mondiaux y figurent souvent aux États-Unis, même s\'ils vous répondent depuis la France. Les demandes bloquées ne sont pas comptées.'))];
  };
  const lire = () => api(`sites?periode=${periode}&appareil=${encodeURIComponent(appareil)}${parDomaine ? '&grouper=1' : ''}`).then(x => {
    const nomDe = ip => (D.ptr.find(p => p.ip === ip) || {}).nom || (((baux && baux.appareils) || []).find(a => a.ip === ip || a.ip6.some(x => x.ip === ip)) || {}).nom;
    const titre = h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Sites demandés'), h('span', { class: 'aide' }, x.mode === 'non' ? 'Désactivé : aucun site n\'est enregistré.' : `${JOURNAL[x.mode][0]}, ${pl(x.jours, 'jour conservé', 'jours conservés')}.`)), admin() && h('button', { class: 'fin', onclick: () => reglerJournal(x) }, x.mode === 'non' ? 'Activer' : 'Régler'));
    if (x.mode === 'non') return z.replaceChildren(titre);
    const ko = Object.entries(x.etats).filter(([, e]) => e !== 'ok').map(([n, e]) => h('p', { class: 'erreur' }, `${n} : ${RAISONS[e] || e}`));
    const table = (t, l, vide) => h('div', {}, h('h3', {}, t), l.length ? h('table', {}, h('tbody', {}, l)) : h('p', { class: 'aide' }, vide));
    const choisir = ip => { appareil = ip; lire(); };
    /* bouton qui ouvre, ou referme, un detail sous sa ligne */
    const deplier = (texte, aide, contenu, classe = '') => h('button', { class: 'lien ' + classe, 'aria-expanded': 'false', title: aide, onclick: async e => {
      const b = e.currentTarget, tr = b.closest('tr'), ouvert = b.getAttribute('aria-expanded') === 'true';
      b.setAttribute('aria-expanded', String(!ouvert));
      if (ouvert) { if (tr.nextSibling && tr.nextSibling.className === 'detail') tr.nextSibling.remove(); return; }
      const td = h('td', { colspan: tr.children.length }, h('span', { class: 'aide' }, 'Lecture…'));
      tr.after(h('tr', { class: 'detail' }, td));
      try { td.replaceChildren(...await contenu()); } catch (err) { td.replaceChildren(h('span', { class: 'erreur' }, err.message)); }
    } }, texte);
    const nombre = (n, q) => h('td', { class: 'nombre' }, nb(n), q ? h('div', { class: 'aide' }, pl(q, 'bloquée', 'bloquées')) : null);
    const detail = (titre, lignes) => lignes.length ? h('table', {}, h('caption', {}, titre), h('tbody', {}, lignes)) : h('span', { class: 'aide' }, 'Rien sur cette période.');
    const lignesAppareils = (l, valeurs) => l.map(x => h('tr', {}, h('td', {}, x[0] ? [h('button', { class: 'lien', title: 'Voir toutes les demandes de cet appareil', onclick: () => choisir(x[0]) }, nomDe(x[0]) || x[0]), nomDe(x[0]) && h('span', { class: 'mono aide' }, x[0])] : 'Appareil non enregistré'), nombre(...valeurs(x))));
    const lignesSites = l => l.map(([s, n, q]) => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, s)), nombre(n, q)));
    const domaineLien = nom => deplier(nom, 'Voir les sites et les appareils', async () => {
      const r = await api(`sites/domaine?periode=${periode}&domaine=${encodeURIComponent(nom)}&appareil=${encodeURIComponent(appareil)}`);
      return [detail('Sites', lignesSites(r.sites)), x.mode === 'appareils' && !appareil ? detail('Appareils', lignesAppareils(r.appareils, ([, n, q]) => [n, q])) : ''];
    }, 'mono');
    const siteDe = (nom, echecs) => x.mode !== 'appareils' ? h('span', { class: 'mono' }, nom) : deplier(nom, 'Voir les appareils', async () => {
      const l = await api(`sites/appareils?periode=${periode}&site=${encodeURIComponent(nom)}`);
      return [echecs ? detail(`Échecs de ${nom} par appareil`, lignesAppareils(l.filter(a => a[3]), a => [a[3]])) : detail(`Demandes de ${nom} par appareil`, lignesAppareils(l, ([, n, q]) => [n, q]))];
    }, 'mono');
    const appareilDe = ip => deplier(nomDe(ip) || ip, 'Voir les sites demandés', async () => {
      const l = (await api(`sites?periode=${periode}&appareil=${encodeURIComponent(ip)}${parDomaine ? '&grouper=1' : ''}`)).demandes;
      return [detail((parDomaine ? 'Domaines' : 'Sites') + ' les plus demandés par ' + (nomDe(ip) || ip), lignesSites(l)), h('button', { class: 'lien', onclick: () => choisir(ip) }, 'Limiter toute la page à cet appareil')];
    });
    z.replaceChildren(titre, ...ko,
      ...(x.mode === 'appareils' && x.appareils.length ? [h('div', { class: 'barre' }, h('label', { for: 'j-app', class: 'ligne' }, 'Appareil'), h('select', { id: 'j-app', class: 'court', onchange: e => choisir(e.target.value) }, h('option', { value: '' }, 'Tous'), x.appareils.map(([ip]) => h('option', { value: ip, selected: ip === appareil }, nomDe(ip) ? `${nomDe(ip)} (${ip})` : ip))))] : []),
      h('div', { class: 'choix' }, [[true, 'Par domaine'], [false, 'Par site']].map(([k, t]) => h('button', { 'aria-pressed': String(k === parDomaine), onclick: () => { parDomaine = k; lire(); } }, t))),
      h('div', { class: 'colonnes' },
        table('Les plus demandés', x.demandes.map(([s, n, , nbSites]) => h('tr', {}, h('td', {}, parDomaine ? domaineLien(s) : siteDe(s), nbSites > 1 && h('span', { class: 'aide' }, nb(nbSites) + ' sites')), h('td', { class: 'nombre' }, nb(n)))), x.minutes ? `Rien pour l'instant. Relevé toutes les ${x.minutes} minutes.` : 'Relevés désactivés.'),
        h('div', { class: 'pile' },
          table('Les plus bloqués', x.bloques.map(([s, n]) => h('tr', {}, h('td', {}, siteDe(s)), h('td', { class: 'nombre' }, nb(n)), h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien', 'aria-label': 'Ne plus bloquer ' + s, onclick: () => confirmer(`Ne plus bloquer ${s} ?`, 'Une exception sera ajoutée, valable aussi pour ses sous-domaines.', 'Ne plus bloquer', 'blocage', { liste: 'exceptions', ajouter: [s] }, s + ' autorisé') }, 'Débloquer')))), 'Aucun site bloqué.'),
          table('En échec', x.echecs.map(([s, i, e]) => h('tr', {}, h('td', {}, siteDe(s, true), h('span', { class: 'aide' }, [i && 'n\'existe pas', e && (i ? pl(e, 'erreur', 'erreurs') : 'erreur du serveur')].filter(Boolean).join(', '))), h('td', { class: 'nombre' }, nb(i + e)))), x.anciens.length ? 'Pas encore de relevé.' : 'Aucun échec.')),
        x.mode === 'appareils' && !appareil && table('Appareils les plus actifs', x.appareils.slice(0, 20).map(([ip, n, q]) => h('tr', {}, h('td', {}, appareilDe(ip), nomDe(ip) && h('span', { class: 'mono aide' }, ip)), nombre(n, q))), 'Aucun appareil.')),
      x.anciens.length ? h('p', { class: 'erreur' }, `Échecs non relevés sur ${x.anciens.join(', ')} : mettez son agent à jour avec la commande de l'onglet Administration.`) : '',
      x.echecs.length ? h('p', { class: 'aide' }, '« N\'existe pas » : souvent un ancien nom ou un appareil mal réglé. « Erreur » : serveur du site injoignable, ou signature DNSSEC invalide.') : '',
      ...(x.bloques.length && !appareil ? [efficacite()] : []), ...vuePays(x));
  }).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
  /* ce que bloque chaque liste ; a part, car il faut relire les listes */
  function efficacite() {
    const e = h('div', { class: 'pays' }, h('h3', {}, 'Efficacité des listes'), h('p', { class: 'aide' }, 'Lecture…'));
    api('sites/listes?periode=' + periode).then(r => {
      const pc = n => r.total ? (100 * n / r.total).toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + ' %' : '–';
      e.replaceChildren(h('h3', {}, 'Efficacité des listes'), h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, ['Liste', 'Demandes bloquées', 'Bloquées par elle seule', 'Sites différents'].map((t, i) => h('th', { class: i ? 'nombre' : '' }, t)))),
        h('tbody', {}, r.listes.map(l => h('tr', {}, h('td', {}, l.nom), h('td', { class: 'nombre' }, `${nb(l.demandes)} (${pc(l.demandes)})`), h('td', { class: 'nombre' }, nb(l.seule)), h('td', { class: 'nombre' }, nb(l.sites)))), r.autres ? h('tr', {}, h('td', { class: 'aide' }, 'Plus dans aucune liste'), h('td', { class: 'nombre' }, `${nb(r.autres)} (${pc(r.autres)})`), h('td'), h('td')) : null))),
        h('p', { class: 'aide' }, 'D\'après le contenu actuel des listes. Si une liste bloque des demandes sans jamais être la seule, les autres suffisent.'));
    }).catch(err => e.replaceChildren(h('h3', {}, 'Efficacité des listes'), h('p', { class: 'erreur' }, err.message)));
    return e;
  }
  lire();
  if (!baux && voit('dhcp')) lireBaux().then(x => { if (x.appareils.length && z.isConnected) lire(); }).catch(() => {});   // noms des appareils, sans retarder l'affichage
  return z;
}

function changerMdp() {
  const mdp = (id, t, a) => [h('label', { for: id }, t), h('input', { type: 'password', id, autocomplete: a, required: true })];
  boite('Changer le mot de passe', [h('p', { class: 'aide' }, `Compte ${D.moi.nom} : ${ROLES[D.moi.role][0].toLowerCase()}.`), mdp('m-act', 'Mot de passe actuel', 'current-password'), mdp('m-1', 'Nouveau mot de passe', 'new-password'), h('div', { class: 'aide' }, '12 caractères au minimum.'), mdp('m-2', 'Nouveau mot de passe, encore une fois', 'new-password')],
    'Changer', async () => {
      if ($('#m-1').value !== $('#m-2').value) throw new Error('Les deux saisies diffèrent');
      await api('motdepasse', { actuel: $('#m-act').value, nouveau: $('#m-1').value });
      avis('Mot de passe changé. Les autres sessions sont fermées.');
    });
}
/* ---------- DHCP ---------- */
let baux = null;                            // derniere lecture, gardee en memoire seulement
const suite = ok => x => avis(x.avertissement || ok, Boolean(x.avertissement));      // enregistre, mais peut-etre pas sur le secours
const lireBaux = async () => { baux = await api('dhcp'); return baux; };
function relierDhcp(s) {
  boite(s ? 'Serveur DHCP' : 'Relier un serveur DHCP', [
    h('p', { class: 'aide' }, 'Kea ou ISC dhcpd, en IPv4 et IPv6. Avec Kea, vous pourrez aussi gérer les réservations ; dhcpd est seulement lu.'),
    champ('q-ip', 'Adresse IP du serveur DHCP', s && s.hote, null, true), champ('q-port', 'Port SSH', String(s ? s.port : 22), null, true)
  ], 'Enregistrer', async () => { await api('dhcp', { adresse: $('#q-ip').value.trim(), port: $('#q-port').value.trim() }); baux = null; aller('serveurs'); });
}
const relierDhcpBouton = () => h('button', { class: 'principal', onclick: () => relierDhcp() }, 'Relier un serveur DHCP');
/* Serveur DHCP de secours : ajout, mise en service, retrait */
function ajouterSecours() {
  boite('Ajouter un serveur de secours', [
    h('p', {}, 'Un second serveur Kea recopie les baux, les réseaux et les réservations du premier. Si le serveur principal s\'arrête, il répond à sa place au bout de 30 secondes.'),
    h('p', { class: 'aide' }, 'Il lui faut Kea déjà installé (apt install kea-dhcp4-server, et kea-dhcp6-server pour l\'IPv6), une adresse fixe, et une carte dans les mêmes réseaux que le principal.'),
    champ('q-ip', 'Adresse IP du serveur de secours', '', null, true), champ('q-port', 'Port SSH', '22', null, true)
  ], 'Ajouter', async () => { await api('dhcp/secours', { adresse: $('#q-ip').value.trim(), port: $('#q-port').value.trim() }); dessiner(); });
}
const agirSecours = (action, corps, ok, attente) => async b => {
  const t = b.textContent; b.disabled = true; b.textContent = attente;
  try { const x = await api('dhcp/secours/' + action, corps); avis(x.avertissement || ok, Boolean(x.avertissement)); dessiner(); } finally { b.disabled = false; b.textContent = t; }
};
const activerSecours = () => boite('Activer le serveur de secours ?', [
  h('ul', {}, ['Sur le secours, les réseaux et les réservations de Kea sont remplacés par ceux du serveur principal. L\'ancienne configuration est gardée dans /var/backups/unbound-gui-dhcp.',
    'Le serveur principal ne répond pas aux nouvelles demandes pendant quelques secondes. Les appareils déjà connectés gardent leur adresse.',
    'Les deux serveurs échangent leurs baux par une liaison chiffrée : ports TCP 8067 (IPv4) et 8068 (IPv6), à ouvrir entre eux.',
    'Si un pare-feu ou un switch relaie le DHCP, indiquez-y les deux serveurs.'].map(x => h('li', {}, x))),
  h('p', { class: 'aide' }, 'Si la liaison ne s\'établit pas, tout est remis comme avant.')
], 'Activer', agirSecours('activer', {}, 'Serveur de secours activé', 'Activation…'));
function retirerSecours(s) {
  const forcer = h('input', { type: 'checkbox' });
  boite('Retirer le serveur de secours ?', s.lie ? [h('p', {}, 'Le serveur principal restera seul. Kea ne répondra plus aux appareils sur le secours, pour ne pas avoir deux DHCP séparés sur le même réseau.'),
    s.erreur && h('p', { class: 'erreur' }, 'Le secours ne répond pas : son réglage ne peut pas être changé d\'ici. S\'il redémarre un jour sur ce réseau, il distribuera à nouveau des adresses.'),
    s.erreur && h('label', { class: 'case' }, forcer, h('span', {}, 'Le retirer quand même : il ne sera plus rallumé sur ce réseau'))] : h('p', {}, 'Il n\'était pas encore en service.'),
  'Retirer', agirSecours('retirer', { get forcer() { return forcer.checked; } }, 'Serveur de secours retiré', 'Retrait…'), true);
}
const promouvoirSecours = () => boite('Faire du secours le serveur principal ?', [h('p', {}, 'À faire si l\'ancien serveur principal est perdu. Le secours, qui répond déjà aux appareils, devient votre seul serveur DHCP, modifiable d\'ici.'),
  h('p', { class: 'erreur' }, 'Ne rallumez pas l\'ancien serveur tel quel sur ce réseau : il distribuerait aussi des adresses. Réinstallez-le, puis ajoutez-le comme serveur de secours.')], 'Confirmer', agirSecours('promouvoir', {}, 'Le secours est devenu le serveur principal', 'En cours…'), true);
const NIVEAUX = { ok: ['local', 'En ordre'], attente: ['', 'En cours'], alerte: ['bloque', 'À vérifier'], erreur: ['bloque', 'Problème'] };
const commandeDhcp = (x, ouverte) => x.commande && h('details', ouverte ? { open: '' } : {}, h('summary', {}, 'Commande pour le relier ou mettre à jour son agent'), h('p', { class: 'aide espace' }, 'À lancer en root sur ce serveur DHCP.'), h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, x.commande)), h('button', { onclick: copier }, 'Copier la commande'));
/* Recharger : Kea relit ses fichiers sans s'arreter. Redemarrer : le service s'arrete et repart. */
function relancerDhcp(x, secours, redemarrer) {
  const mot = redemarrer ? 'Redémarrer' : 'Recharger', hote = (secours ? x.secours : x.serveur).hote;
  boite(redemarrer ? `Redémarrer le DHCP sur ${hote} ?` : `Recharger la configuration du DHCP sur ${hote} ?`, [
    h('p', {}, 'Utile après une modification faite à la main dans ses fichiers. Les changements faits dans cette interface sont déjà pris en compte.'),
    h('p', { class: 'aide' }, redemarrer ? 'La configuration est vérifiée avant l\'arrêt. Les nouvelles demandes attendent quelques secondes, et les appareils déjà connectés gardent leur adresse. La machine elle-même ne redémarre pas.' : 'La configuration est vérifiée, puis Kea la relit sans s\'arrêter. Si elle contient une erreur, rien ne change.'),
    x.secours && x.secours.lie && !secours && h('p', { class: 'aide' }, 'Vos modifications sont ensuite recopiées sur le serveur de secours.')
  ], mot, async b => {
    b.disabled = true; b.textContent = 'En cours…';
    try {
      const y = await api('dhcp/service/' + (redemarrer ? 'redemarrer' : 'relire'), { secours: Boolean(secours) });
      avis(y.avertissement || (redemarrer ? 'Serveur DHCP redémarré' : 'Configuration du DHCP rechargée'), Boolean(y.avertissement)); baux = null; dessiner();
    } finally { b.disabled = false; b.textContent = mot; }
  });
}
const boutonsDhcp = (x, secours, marche) => peut('serveurs') && [
  marche && h('button', { class: 'lien', 'aria-label': 'Recharger le serveur DHCP' + (secours ? ' de secours' : ''), onclick: () => relancerDhcp(x, secours, false) }, 'Recharger'),
  h('button', { class: 'lien', 'aria-label': 'Redémarrer le serveur DHCP' + (secours ? ' de secours' : ''), onclick: () => relancerDhcp(x, secours, true) }, 'Redémarrer')];
function carteSecours(x) {
  const s = x.secours, titre = s && h('div', { class: 'barre serre' }, h('h2', { class: 'mono' }, s.hote), h('span', { class: 'note public' }, 'Secours'), h('span', { class: 'fin' }, boutonsDhcp(x, true, !s.erreur), admin() && h('button', { class: 'lien danger', 'aria-label': 'Retirer le serveur de secours', onclick: () => retirerSecours(s) }, 'Retirer')));
  if (!s) return x.reglable && h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Serveur de secours'), h('span', { class: 'aide' }, 'Un second serveur Kea prend le relais si celui-ci s\'arrête.')), h('button', { class: 'fin', onclick: ajouterSecours }, 'Ajouter un serveur de secours')));
  if (!s.lie) return h('section', { class: 'carte' }, titre, s.erreur ? h('p', { class: 'erreur' }, s.erreur) : h('p', {}, 'Relié, mais pas encore en service.'),
    admin() && !s.erreur && h('button', { class: 'principal', onclick: activerSecours }, 'Activer le secours'), commandeDhcp(x, s.erreur));
  const [classe, mot] = s.niveau === 'ok' && s.a_jour === false ? ['', 'À recopier'] : NIVEAUX[s.niveau];
  return h('section', { class: 'carte' }, titre, h('p', {}, h('span', { class: 'note ' + classe }, mot), ' ', s.texte), s.erreur && h('p', { class: 'erreur' }, s.erreur),
    s.a_jour !== null && h('p', { class: 'aide' }, s.a_jour ? 'Réseaux et réservations identiques sur les deux serveurs.' : 'Réseaux ou réservations différents du serveur principal.'),
    admin() && s.a_jour === false && h('button', { class: 'principal', onclick: e => agirSecours('recopier', {}, 'Le secours est à jour', 'Copie…')(e.target).catch(y => avis(y.message, true)) }, 'Recopier maintenant'),
    admin() && s.erreur_principal && s.lu_ici && h('button', { onclick: promouvoirSecours }, 'En faire le serveur principal'), commandeDhcp(x, s.erreur));
}
/* Serveur DHCP, dans Administration : meme presentation que les serveurs Unbound */
function carteDhcp() {
  const z = h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture du serveur DHCP…')));
  const retirer = () => boite('Retirer le serveur DHCP ?', h('p', {}, 'Ses appareils ne seront plus affichés ici. Le serveur DHCP lui-même n\'est pas modifié.'), 'Retirer', async () => { await api('dhcp', { supprimer: true }); baux = null; dessiner(); }, true);
  const montrer = x => {
    const kea = x.type === 'kea' && !x.erreur, panne = x.erreur || (x.secours && x.secours.erreur_principal) || '';
    if (!x.serveur) return z.replaceChildren(h('section', { class: 'carte' }, h('p', {}, admin() ? 'Aucun serveur DHCP relié. En reliant le vôtre, vous verrez les appareils du réseau et leurs réservations dans l\'onglet DHCP.' : 'Aucun serveur DHCP relié.'), admin() && relierDhcpBouton()));
    const principal = h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', { class: 'mono' }, x.serveur.hote), x.secours && h('span', { class: 'note public' }, 'Principal'),
      h('span', { class: 'fin' }, boutonsDhcp(x, false, kea && !panne), admin() && !x.secours && h('button', { class: 'lien', 'aria-label': 'Modifier le serveur DHCP', onclick: () => relierDhcp(x.serveur) }, 'Modifier'), admin() && !x.secours && h('button', { class: 'lien danger', 'aria-label': 'Retirer le serveur DHCP', onclick: retirer }, 'Retirer'))),
      panne ? h('p', { class: 'erreur' }, panne) : h('dl', {}, h('dt', {}, 'Logiciel'), h('dd', {}, x.type === 'kea' ? 'Kea' : 'ISC dhcpd, en lecture seulement'),
        !kea && [h('dt', {}, 'Réseaux'), h('dd', {}, x.reseaux.length ? x.reseaux.map(r => h('div', {}, h('span', { class: 'mono' }, r.reseau), h('span', { class: 'aide' }, r.plages.length ? ' : ' + r.plages.map(p => p[0] === p[1] ? p[0] : `${p[0]} à ${p[1]}`).join(', ') : ' : aucune plage'))) : 'aucun')],
        h('dt', {}, 'Appareils'), h('dd', {}, nb(x.appareils.length))),
      commandeDhcp(x, panne && !(x.secours && x.secours.lu_ici)));
    const second = carteSecours(x);
    z.replaceChildren(...(x.secours ? [h('div', { class: 'deux' }, principal, second)] : [principal, second || '']), ...(kea ? [carteReseaux(x)] : []));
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
const DUREES = [[600, '10 minutes'], [3600, '1 heure'], [28800, '8 heures'], [43200, '12 heures'], [86400, '1 jour'], [259200, '3 jours'], [604800, '7 jours'], [2592000, '30 jours']];
const duree = s => (DUREES.find(d => d[0] === s) || [0, s % 3600 ? s % 60 ? nb(s) + ' secondes' : nb(s / 60) + ' minutes' : nb(s / 3600) + ' heures'])[1];
const plageTexte = p => p[0] === p[1] ? p[0] : `${p[0]} à ${p[1]}`;
function carteReseaux(x) {
  const groupes = grouper(x.reseaux), partout = (g, f) => ['4', '6'].filter(v => g[v]).map(v => f(g[v], v));
  const titre = g => { const s = g[4] || g[6]; return s.nom || (s.vlan ? 'VLAN ' + s.vlan : s.reseau); };
  const supprimer = g => {
    const n = partout(g, s => s.reservations).reduce((a, b) => a + b, 0);
    boite(`Supprimer ${titre(g)} ?`, [h('p', {}, 'Kea ne donnera plus d\'adresse aux appareils de ce réseau. Ceux qui en ont une la perdront à la fin de leur bail.'), h('p', { class: 'mono' }, partout(g, s => s.reseau).join(', ')),
      n > 0 && h('p', { class: 'erreur' }, `${pl(n, 'réservation sera supprimée', 'réservations seront supprimées')} avec ce réseau.`)], 'Supprimer',
      async b => { b.disabled = true; try { await api('dhcp/reseau', { droits: x.droits, ancien: Object.fromEntries(partout(g, (s, v) => [v, s.reseau])) }).then(suite('Réseau supprimé de Kea')); dessiner(); } finally { b.disabled = false; } }, true);
  };
  const lignes = (g, f) => partout(g, (s, v) => h('div', { class: 'famille' }, f(s, v)));
  const heritee = (s, k) => s.propre[k] && s.propre[k].length ? s.propre[k].join(', ') : s.herite[k] && s.herite[k].length ? s.herite[k].join(', ') : '';
  return h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Réseaux et plages'), h('span', { class: 'aide' }, 'Un réseau par VLAN, en IPv4, en IPv6 ou les deux.')), x.reglable && h('button', { class: 'principal fin', onclick: () => editerReseauDhcp(x) }, 'Ajouter un réseau')),
    !x.reglable && admin() && h('p', { class: 'note' }, x.interfaces.length ? x.secours && x.secours.lu_ici ? 'Lu sur le serveur de secours. Les changements se font sur le serveur principal, quand il sera revenu.' : 'La configuration de Kea ne peut pas être modifiée d\'ici.' : 'Pour ajouter ou modifier des réseaux, mettez à jour l\'agent avec la commande ci-dessus.'),
    ['4', '6'].filter(v => !(v in x.droits)).map(v => h('p', { class: 'aide' }, `Kea n'est pas en marche en IPv${v} sur ce serveur.`)),
    h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Réseau', 'Adresses', 'Plages distribuées', 'Passerelle et DNS', 'Bail', ''].map(t => h('th', {}, t)))),
      h('tbody', {}, groupes.length ? groupes.map(g => { const s = g[4] || g[6]; return h('tr', {},
        h('td', {}, h('b', {}, s.nom || h('span', { class: 'aide' }, 'Sans nom')), s.vlan && h('div', {}, h('span', { class: 'note public' }, 'VLAN ' + s.vlan)), h('div', { class: 'aide' }, s.carte ? 'Carte ' + s.carte : s.relais.length ? 'Relais ' + s.relais.join(', ') : s.par_relais ? 'Par un relais' : '')),
        h('td', {}, lignes(g, s => h('span', { class: 'mono' }, s.reseau))),
        h('td', {}, lignes(g, s => s.plages.length ? s.plages.map(p => h('span', { class: 'mono' }, plageTexte(p))) : h('span', { class: 'aide' }, 'aucune'))),
        h('td', {}, lignes(g, (s, v) => [v === '4' && h('div', { class: 'aide' }, heritee(s, 'passerelle') ? 'Passerelle ' + heritee(s, 'passerelle') : 'Pas de passerelle'), h('div', { class: 'aide' }, heritee(s, 'dns') ? 'DNS ' + heritee(s, 'dns') : 'Pas de DNS')])),
        h('td', {}, lignes(g, s => h('span', { class: 'entier' }, duree(s.propre.duree || s.herite.duree)))),
        h('td', { class: 'actions' }, x.reglable && [h('button', { class: 'lien', 'aria-label': 'Modifier ' + titre(g), onclick: () => editerReseauDhcp(x, g) }, 'Modifier'), ' ', h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + titre(g), onclick: () => supprimer(g) }, 'Supprimer')])); }) : h('tr', {}, h('td', { colspan: 6, class: 'vide' }, 'Aucun réseau.'))))));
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
      const nets = zone('reseau', 'Réseau', d && d.reseau, null, ex[0]); if (d) nets[1].readOnly = true;
      z.replaceChildren(...[...nets, h('label', { for: id('plages') }, 'Plages à distribuer'), h('textarea', { id: id('plages'), rows: 2, placeholder: ex[1], spellcheck: 'false', value: d ? d.plages.map(p => p.join(' - ')).join('\n') : '' }), h('div', { class: 'aide' }, 'Une par ligne. Aucune : seuls les appareils réservés reçoivent une adresse.'),
        v === '4' && zone('passerelle', 'Passerelle', d && d.propre.passerelle.join(', '), null, her.passerelle.join(', ') || ex[2]), zone('dns', 'Serveurs DNS', d ? d.propre.dns.join(', ') : gv, d && !d.propre.dns.length && her.dns.length ? 'Vide : ceux du réglage général de Kea.' : null, her.dns.join(', ')),
        zone('domaine', 'Domaine', d && d.propre.domaine.join(', '), null, her.domaine.join(', ') || 'facultatif'),
        h('label', { for: id('duree') }, 'Durée des baux'), h('select', { id: id('duree') }, h('option', { value: '', selected: !du }, 'Réglage général de Kea' + (her.duree ? ` (${duree(her.duree)})` : '')), DUREES.map(([n, t]) => h('option', { value: String(n), selected: du === n }, t)), du && !DUREES.some(e => e[0] === du) && h('option', { value: String(du), selected: true }, duree(du)))].flat().filter(Boolean));
    };
    const libres = isoles(v), dispo = v in x.droits;
    if (!dispo) z.append(h('p', { class: 'aide' }, `Kea n'est pas en marche en IPv${v} sur ce serveur.`));
    else if (d) remplir(d);
    const autre = g && g[v === '4' ? '6' : '4'];
    const garder = d && dispo && autre && h('select', { 'aria-label': `Partie IPv${v}`, onchange: e => { e.target.value ? remplir(d) : z.replaceChildren(h('p', { class: 'erreur' }, `La partie IPv${v} sera supprimée de Kea` + (d.reservations ? `, avec ${pl(d.reservations, 'réservation', 'réservations')}.` : '.'))); } }, h('option', { value: '1' }, `Garder l'IPv${v}`), h('option', { value: '' }, `Supprimer l'IPv${v}`));
    const choix = !d && dispo && h('select', { 'aria-label': `Partie IPv${v}`, id: 'k-choix' + v, onchange: e => { const c = e.target.value; c === '' ? z.replaceChildren() : remplir(c === 'neuf' ? null : libres[Number(c)]); } }, h('option', { value: '', selected: v === '6' || Boolean(g) }, `Pas d'IPv${v}`), h('option', { value: 'neuf', selected: v === '4' && !g }, 'Nouveau réseau'), libres.map((r, i) => h('option', { value: String(i) }, 'Réseau existant ' + r.reseau)));
    if (!d && dispo && v === '4' && !g) remplir(null);
    return { noeud: h('fieldset', {}, h('legend', {}, 'IPv' + v), choix, garder, z), ancien: () => d ? d.reseau : choix && /^\d+$/.test(choix.value) ? libres[Number(choix.value)].reseau : '' };
  };
  const f4 = famille('4'), f6 = famille('6'), cartes = x.interfaces, val = id => $(id) ? $(id).value.trim() : '';
  const zRelais = h('div', { hidden: mode !== 'relais' }, champ('k-relais', 'Adresse du relais', relais.join(', '), 'Facultatif. À remplir seulement si le relais transmet depuis une adresse hors de ce réseau.', true), x.relais.length > 0 && h('div', { class: 'aide' }, `Dans le relais, indiquez ${x.secours && x.secours.lie ? 'les deux serveurs' : 'ce serveur'} : ` + x.relais.join(', ') + '.')), zCarte = h('div', { hidden: mode !== 'carte' }, h('label', { for: 'k-carte' }, 'Carte réseau'), h('select', { id: 'k-carte' }, cartes.map(c => h('option', { value: c.nom, selected: c.nom === s.carte }, c.nom + (c.vlan ? ` (VLAN ${c.vlan})` : '') + (c.adresses.length ? ' : ' + c.adresses.join(', ') : ' : sans adresse')))), h('div', { class: 'aide' }, 'La carte doit déjà exister sur le serveur, avec une adresse dans ce réseau.'));
  const bouton = (k, t, aide) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'k-mode', value: k, checked: k === mode, onchange: () => { zRelais.hidden = k !== 'relais'; zCarte.hidden = k !== 'carte'; } }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide)));
  boite(g ? 'Modifier ' + (s.nom || s.reseau) : 'Ajouter un réseau', [h('div', { class: 'colonnes serrees' }, h('div', {}, champ('k-nom', 'Nom', s.nom)), h('div', {}, champ('k-vlan', 'Numéro de VLAN', s.vlan ? String(s.vlan) : '', 'Facultatif, pour information.', true))),
    h('div', { class: 'colonnes' }, f4.noeud, f6.noeud),
    h('fieldset', {}, h('legend', {}, 'Comment les demandes arrivent'), mode === 'auto' && bouton('auto', 'Comme aujourd\'hui', 'Aucun réglage particulier : Kea reconnaît le réseau à l\'adresse du relais ou de la carte.'),
      bouton('relais', 'Par un relais DHCP', 'Le pare-feu ou le switch de ce VLAN transmet les demandes au serveur.'), zRelais, bouton('carte', 'Par une carte réseau du serveur', 'Le serveur a lui-même une carte dans ce réseau.'), zCarte),
    !g && h('p', { class: 'note' }, 'Vérifiez qu\'aucun autre DHCP ne sert déjà ce réseau, par exemple votre pare-feu ou votre box.')
  ], 'Enregistrer', async b => {
    const m = $('input[name=k-mode]:checked').value, neuf = { nom: val('#k-nom'), vlan: val('#k-vlan'), carte: m === 'carte' ? val('#k-carte') : '', par_relais: m === 'relais', relais: m === 'relais' ? val('#k-relais') : '' };
    for (const v of ['4', '6']) for (const k of ['reseau', 'plages', 'passerelle', 'dns', 'domaine', 'duree']) neuf[k + v] = val(`#k-${k}${v}`);
    b.disabled = true;
    try { await api('dhcp/reseau', { droits: x.droits, ancien: { 4: f4.ancien(), 6: f6.ancien() }, neuf }).then(suite('Réseau enregistré dans Kea')); dessiner(); } finally { b.disabled = false; }
  });
  $('#boite').classList.add('large');
}
/* Pages de l'onglet Administration */
const pagesAdmin = () => admin() && h('div', { class: 'choix', role: 'group', 'aria-label': 'Administration' }, [['serveurs', 'Serveurs'], ['utilisateurs', 'Utilisateurs'], ['acces', 'Accès HTTPS']].map(([k, t]) => h('button', { 'aria-pressed': String(onglet === k), onclick: () => aller(k) }, t)));
/* a : appareil de la liste ; sans lui, nouvelle reservation */
function editerReservation(a) {
  const d = baux.droits, r6 = a ? a.ip6.filter(x => x.reserve) : [], v6 = r6[0] || (a && a.ip6[0]) || {}, r4 = a && a.ip && a.reserve ? a.ip : '', modif = r4 || r6.length;
  const v = a || { nom: '', mac: '', ip: '' };
  const envoyer = async () => {
    const val = id => $(id) ? $(id).value.trim() : '';
    await api('dhcp/reservation', { droits: d, ancien: modif ? { ip: d['4'] ? r4 : '', ip6: d['6'] ? r6.slice(0, 1).map(x => x.ip) : [] } : null, neuf: { nom: val('#r-nom'), mac: val('#r-mac'), ip: val('#r-ip'), ip6: val('#r-ip6'), duid: val('#r-duid') } }).then(suite('Réservation enregistrée dans Kea'));
    dessiner();
  };
  boite(modif ? 'Modifier la réservation' : a ? 'Réserver une adresse' : 'Ajouter une réservation', [
    champ('r-nom', 'Nom', modif ? v.nom : etiquette(v.nom), 'Facultatif. Lettres sans accent, chiffres et tirets.'), champ('r-mac', 'Adresse MAC', v.mac, 'Exemple : 00:11:22:33:44:55', true),
    d['4'] ? champ('r-ip', 'Adresse IPv4', v.ip, 'Elle peut se trouver dans une plage dynamique : Kea ne la donnera à aucun autre appareil.', true) : null,
    d['6'] ? [champ('r-ip6', 'Adresse IPv6', modif && !r6.length ? '' : v6.ip, 'Facultatif.', true), champ('r-duid', 'Identifiant IPv6 (DUID)', v6.duid, 'Facultatif. S\'il est vide, l\'adresse MAC est utilisée ; certains appareils ne la transmettent pas en IPv6.', true)] : null,
    h('p', { class: 'aide espace' }, 'Si l\'adresse change, l\'appareil la prendra au renouvellement de son bail, ou en se reconnectant au réseau.')
  ], 'Enregistrer', async b => { b.disabled = true; try { await envoyer(); } finally { b.disabled = false; } });
}
function supprimerReservation(a) {
  const d = baux.droits, ancien = { ip: d['4'] && a.ip && a.reserve ? a.ip : '', ip6: d['6'] ? a.ip6.filter(x => x.reserve).map(x => x.ip) : [] };
  const i = [ancien.ip, ...ancien.ip6].filter(Boolean);
  boite('Supprimer la réservation ?', h('p', {}, `${a.nom || a.mac || 'Cet appareil'} n'aura plus d'adresse fixe : ${i.join(', ')} pourra être donnée à un autre appareil si elle est dans une plage dynamique.`), 'Supprimer', async () => {
    await api('dhcp/reservation', { droits: d, ancien, neuf: null }).then(suite('Réservation supprimée de Kea'));
    dessiner();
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
const jour = s => new Date(s * 1000).toLocaleDateString('fr-FR', { dateStyle: 'long' });
const acces = async (action, corps, ok) => { await api('acces/' + action, corps); if (ok) avis(ok); dessiner(); };
const lireFichier = (f, base64) => new Promise((oui, non) => { const l = new FileReader(); l.onload = () => oui(base64 ? l.result.split(',')[1] : l.result); l.onerror = () => non(new Error('Fichier illisible')); base64 ? l.readAsDataURL(f) : l.readAsText(f); });
const secret = (id, texte, aide) => [h('label', { for: id }, texte), h('input', { type: 'password', id, class: 'mono', autocomplete: 'new-password' }), aide && h('div', { class: 'aide' }, aide)];
const fichier = (id, texte, types, aide) => [h('label', { for: id }, texte), h('input', { type: 'file', id, accept: types }), aide && h('div', { class: 'aide' }, aide)];
const nommerAcces = x => boite('Nom de l\'interface', [champ('w-nom', 'Nom complet', x.nom, 'Exemple : dns.example.com. Laissez vide pour ne plus en utiliser.', true),
  h('p', { class: 'aide espace' }, 'Pour Let\'s Encrypt, prenez un nom dans un domaine qui vous appartient. Il peut ne marcher que chez vous.')], 'Enregistrer', () => acces('nom', { nom: $('#w-nom').value }, 'Nom enregistré'));
function importerCertificat(x) {
  const pem = h('div', {}, fichier('w-cert', 'Certificat (PEM, CRT)', '.pem,.crt,.cer,.txt', 'Avec les certificats intermédiaires, s\'ils sont dans un autre fichier : choisissez les deux.'), fichier('w-cle', 'Clé privée (PEM, KEY)', '.pem,.key,.txt', 'Inutile si elle est déjà dans le fichier du certificat.'));
  const pfx = h('div', { hidden: true }, fichier('w-pfx', 'Fichier PFX ou P12', '.pfx,.p12'));
  pem.querySelector('#w-cert').multiple = true;
  const choix = h('select', { id: 'w-forme', onchange: e => { pem.hidden = e.target.value === 'pfx'; pfx.hidden = !pem.hidden; } }, h('option', { value: 'pem' }, 'Fichiers PEM : certificat et clé'), h('option', { value: 'pfx' }, 'Fichier PFX ou P12 (Windows)'));
  boite('Importer un certificat', [h('p', {}, `Il doit être valable pour ${x.nom}.`), h('label', { for: 'w-forme' }, 'Format'), choix, pem, pfx, secret('w-mdp', 'Mot de passe', 'Seulement si le fichier PFX ou la clé en a un. Il n\'est pas gardé.')], 'Importer', async b => {
    const f = id => [...$(id).files], corps = { mot_de_passe: $('#w-mdp').value };
    if (choix.value === 'pfx') { if (!f('#w-pfx').length) throw new Error('Choisissez un fichier'); corps.pfx = await lireFichier(f('#w-pfx')[0], true); }
    else { if (!f('#w-cert').length) throw new Error('Choisissez le fichier du certificat'); corps.certificat = (await Promise.all(f('#w-cert').map(y => lireFichier(y)))).join('\n'); corps.cle = (await Promise.all(f('#w-cle').map(y => lireFichier(y)))).join('\n'); }
    b.disabled = true; try { await acces('importer', corps, 'Certificat installé'); } finally { b.disabled = false; }
  });
}
async function demanderAcme(x) {
  const zone = h('div', {}), a = x.acme, vu = await api('acces/dns').catch(() => ({ code: '', serveurs: [] })), depart = a.fournisseur || vu.code || 'ovh';
  const nomDe = c => x.fournisseurs.find(f => f.code === c).nom, qui = h('p', { class: 'aide' });
  const choix = h('select', { id: 'w-four', onchange: () => montrer() }, x.fournisseurs.map(f => h('option', { value: f.code, selected: f.code === depart }, f.nom)));
  const montrer = () => {
    const f = x.fournisseurs.find(y => y.code === choix.value), deja = a.fournisseur === f.code;
    const ecart = vu.code && vu.code !== f.code && f.code !== 'autre';
    qui.className = ecart ? 'erreur' : 'aide';
    qui.textContent = !vu.zone ? '' : vu.code ? `D'après le DNS public, ${vu.zone} est géré par ${nomDe(vu.code)}.` + (ecart ? ' Choisissez-le, sinon la demande échouera.' : '') : `Serveurs DNS publics de ${vu.zone} : ${vu.serveurs.join(', ')}.`;
    zone.replaceChildren(...[f.aide && h('p', { class: 'aide' }, f.aide), f.code === 'autre' ? [champ('w-code', 'Code du fournisseur', deja ? a.code : '', 'Plus de 150 sont listés, avec leurs variables, sur https://go-acme.github.io/lego/dns/', true),
      h('label', { for: 'w-var' }, 'Variables'), h('textarea', { id: 'w-var', rows: 4, spellcheck: 'false', placeholder: 'NOM=valeur' }), h('div', { class: 'aide' }, deja ? 'Une par ligne. Laissez vide pour garder celles déjà enregistrées.' : 'Une par ligne.')]
      : f.champs.map(c => c.secret ? secret('w-' + c.id, c.texte, deja && 'Laissez vide pour garder celui déjà enregistré.') : champ('w-' + c.id, c.texte, deja ? a.valeurs[c.id] : '', null, true))].flat(3).filter(Boolean));
  };
  montrer();
  boite('Certificat de Let\'s Encrypt', [h('p', {}, `Gratuit et renouvelé tout seul. Pour prouver que ${x.nom} est à vous, l'interface crée un enregistrement temporaire dans votre DNS public. Rien n'est ouvert vers Internet.`),
    x.local && h('p', { class: 'erreur' }, 'Ce nom se termine comme un domaine interne : Let\'s Encrypt le refusera. Importez plutôt un certificat.'),
    champ('w-email', 'Adresse e-mail', a.email, 'Pour le compte Let\'s Encrypt.'), h('label', { for: 'w-four' }, 'Où est géré le DNS de votre domaine ?'), choix, qui, zone,
    caseC('w-ok', 'J\'accepte les conditions de Let\'s Encrypt', false, 'Le nom de l\'interface apparaîtra dans les registres publics de certificats.')], 'Demander le certificat', async b => {
    const f = choix.value, valeurs = f === 'autre' ? { code: $('#w-code').value, variables: $('#w-var').value } : Object.fromEntries(x.fournisseurs.find(y => y.code === f).champs.map(c => [c.id, $('#w-' + c.id).value]));
    b.disabled = true; try { await acces('acme', { email: $('#w-email').value, fournisseur: f, valeurs, accord: $('#w-ok').checked }); } finally { b.disabled = false; }
  });
}
function pageAcces(z) {
  const montrer = x => {
    const c = x.certificat, noms = Object.entries(x.dns), sans = noms.filter(([, l]) => l && !l.length).map(([n]) => n), autre = noms.filter(([, l]) => l && l.length && x.ip && !l.includes(x.ip)), reste = c ? Math.floor((c.fin * 1000 - Date.now()) / 864e5) : 0;
    z.replaceChildren(x.proxy ? h('div', { class: 'bandeau carte' }, 'HTTPS=oui est réglé dans .env : l\'interface est déjà derrière un proxy HTTPS. Vous n\'avez alors pas besoin de cette page.') : '',
      h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, '1. Nom de l\'interface'), h('button', { class: 'fin', onclick: () => nommerAcces(x) }, x.nom ? 'Modifier' : 'Donner un nom')),
        !x.nom ? h('p', { class: 'aide' }, 'Un nom complet, comme dns.example.com, à la place de l\'adresse IP.') : [h('p', { class: 'mono' }, x.nom),
          sans.length ? h('p', {}, `Ce nom n'existe pas encore sur ${new Intl.ListFormat('fr').format(sans)}. `, x.ip && h('button', { onclick: e => { e.target.disabled = true; api('nom', { nom: x.nom, a: [x.ip], aaaa: [], sous_domaines: false, inverse: false }).then(async () => { await charger(); avis('Nom créé sur vos serveurs DNS'); }).catch(y => { e.target.disabled = false; avis(y.message, true); }); } }, `Le créer vers ${x.ip}`))
            : autre.length ? h('p', { class: 'aide' }, `Vos serveurs DNS donnent ${autre[0][1].join(', ')} pour ce nom. L'adresse réglée dans .env est ${x.ip}.`)
              : noms.some(([, l]) => l) && h('p', { class: 'aide' }, 'Vos serveurs DNS connaissent ce nom.')]),
      h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, '2. Certificat'), x.nom && !x.en_cours && h('span', { class: 'fin' }, h('button', { class: c ? '' : 'principal', onclick: e => { const b = e.target; b.disabled = true; demanderAcme(x).catch(y => avis(y.message, true)).finally(() => { b.disabled = false; }); } }, 'Let\'s Encrypt'), ' ', h('button', { onclick: () => importerCertificat(x) }, 'Importer'))),
        x.en_cours ? h('p', {}, h('span', { class: 'note' }, 'En cours'), ' Demande à Let\'s Encrypt. Elle dure souvent une à deux minutes, parfois plus selon le fournisseur DNS.') : [
          x.erreur && h('p', { class: 'erreur' }, x.erreur),
          !x.nom ? h('p', { class: 'aide' }, 'Donnez d\'abord un nom à l\'interface.') : !c && !x.erreur && h('p', { class: 'aide' }, 'Let\'s Encrypt est gratuit et se renouvelle tout seul. Vous pouvez aussi importer votre propre certificat.')],
        c && [h('dl', {}, h('dt', {}, 'Origine'), h('dd', {}, x.source === 'acme' ? 'Let\'s Encrypt, renouvelé automatiquement' : 'Importé'), h('dt', {}, 'Délivré par'), h('dd', {}, c.emetteur || 'inconnu'), h('dt', {}, 'Valable pour'), h('dd', { class: 'mono' }, c.noms.join(', ')),
          h('dt', {}, 'Expire le'), h('dd', {}, `${jour(c.fin)} `, h('span', { class: 'note ' + (reste < 0 ? 'bloque' : reste < 15 ? '' : 'local') }, reste < 0 ? 'expiré' : `dans ${reste} jours`))),
        !c.public && h('p', { class: 'aide' }, 'Ce certificat vient d\'une autorité interne, ou il lui manque un certificat intermédiaire. Les navigateurs afficheront un avertissement s\'ils ne connaissent pas cette autorité.'),
        !x.en_cours && h('p', { class: 'espace' }, x.source === 'acme' && h('button', { onclick: e => { e.target.disabled = true; acces('renouveler', {}).catch(y => avis(y.message, true)); } }, 'Renouveler maintenant'), ' ',
          h('button', { class: 'danger', onclick: () => boite('Retirer le certificat ?', h('p', {}, 'L\'interface ne sera plus accessible qu\'en HTTP. Le certificat, sa clé et les identifiants du fournisseur DNS sont effacés.'), 'Retirer', () => acces('retirer', {}, 'Certificat retiré'), true) }, 'Retirer'))]),
      h('section', { class: 'carte' }, h('h2', {}, '3. Ouvrir en HTTPS'), !x.actif ? h('p', { class: 'aide' }, 'Disponible une fois le certificat installé.') : [
        x.securise ? h('p', {}, h('span', { class: 'note local' }, 'Sécurisé'), ' Vous utilisez l\'interface en HTTPS.') : h('p', {}, 'L\'adresse est prête : ', h('a', { href: x.adresse }, x.adresse), '. Il faudra vous y reconnecter.'),
        h('label', { class: 'case' }, h('input', { type: 'checkbox', checked: x.redirige, disabled: !x.securise && !x.redirige, onchange: e => acces('redirection', { oui: e.target.checked }, e.target.checked ? 'L\'interface s\'ouvre maintenant toujours en HTTPS' : 'L\'interface s\'ouvre de nouveau aussi en HTTP').catch(y => { e.target.checked = !e.target.checked; avis(y.message, true); }) }),
          h('span', {}, 'Toujours passer en HTTPS', h('span', { class: 'aide' }, h('br'), x.securise || x.redirige ? 'Qui ouvre l\'adresse en HTTP est envoyé vers l\'adresse sécurisée.' : 'À activer depuis l\'adresse en HTTPS, pour être sûr qu\'elle marche chez vous.')))]));
    if (x.en_cours) setTimeout(() => { if (z.isConnected) lire(); }, 3000);
  };
  const lire = () => api('acces').then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
  z.append(h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture…')));
  lire();
  return z;
}

async function serveurChange(chemin, corps, ok) { await api(chemin, corps); await charger(); verifierAgents(); avis(ok); }
/* Bandeau pour l'administrateur : agents plus anciens que cette version. Verifie a part, pour ne pas retarder l'affichage. */
async function verifierAgents() {
  if (!admin()) return $('#agents').replaceChildren();
  let x;
  try { x = await api('agents'); } catch { return; }
  const l = Object.keys(x.serveurs).filter(n => x.serveurs[n] === 'ancien'), dhcp = [x.dhcp === 'ancien' && 'serveur DHCP', x.dhcp_secours === 'ancien' && 'serveur DHCP de secours'].filter(Boolean), liste = new Intl.ListFormat('fr').format(l);
  const bandeau = (titre, ou, commande) => h('div', { class: 'bandeau carte' }, h('h2', {}, titre), h('p', {}, `Il peut contenir des erreurs ou des failles déjà corrigées. Lancez cette commande en root ${ou}, puis cliquez sur «\u00a0Relire les serveurs\u00a0».`),
    h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, commande)), h('button', { onclick: copier }, 'Copier la commande'));
  $('#agents').replaceChildren(...(x.https ? [h('div', { class: 'bandeau carte' }, h('h2', {}, 'Certificat HTTPS'), h('p', {}, x.https), h('button', { onclick: () => aller('acces') }, 'Voir le certificat'))] : []), ...(l.length ? [bandeau(`L'agent de ${liste} n'est pas à jour`, l.length > 1 ? 'sur chacun de ces serveurs' : 'sur ce serveur', D.commande)] : []),
    ...(dhcp.length ? [bandeau(`L'agent du ${dhcp.join(' et du ')} n'est pas à jour`, dhcp.length > 1 ? 'sur chacun de ces serveurs' : 'sur ce serveur', x.commande_dhcp)] : []));
}
/* Commande a lancer sur un serveur pas encore relie, avec ou sans les reglages d'un autre */
function relier(s) {
  const sources = D.serveurs.filter(x => x.ok && x.nom !== s.nom), d = $('#boite');
  const cmd = h('span', { class: 'retour' }), err = h('p', { class: 'erreur', role: 'alert' }), aide = h('p', { class: 'aide' }), bouton = h('button', { type: 'button', class: 'principal', onclick: copier }, 'Copier la commande');
  const choix = h('select', { id: 'l-src', onchange: () => preparer() }, sources.map(x => h('option', { value: x.nom }, `Copier ceux de ${x.nom} (serveur neuf)`)), h('option', { value: '' }, 'Garder ceux de ce serveur'));
  const preparer = async () => {
    const source = choix.value;
    err.textContent = ''; cmd.textContent = source ? 'Préparation…' : D.commande; bouton.disabled = Boolean(source);
    aide.textContent = source ? `Tous les réglages de ${source} remplacent ceux de ${s.nom}, avec les adresses d'écoute adaptées. L'ancienne configuration est sauvegardée dans /root. Commande valable 30 minutes.` : `${s.nom} garde son unbound.conf. Vous choisirez ensuite quels noms, blocages, redirections et réseaux garder.`;
    if (!source) return;
    try { const x = await api('modele', { source, cible: s.nom }); if (choix.value === source) { cmd.textContent = x.commande; bouton.disabled = false; } }
    catch (e) { if (choix.value === source) { cmd.textContent = ''; err.textContent = e.message; } }
  };
  d.replaceChildren(h('div', {}, h('h2', {}, 'Relier ' + s.nom), h('p', { class: 'aide' }, 'Unbound et SSH doivent déjà être installés sur ce serveur.'), h('label', { for: 'l-src' }, 'Réglages d\'Unbound'), choix, aide, h('p', {}, 'Lancez en root sur ce serveur :'), h('pre', { tabindex: 0 }, cmd), err,
    h('div', { class: 'pied' }, h('button', { type: 'button', onclick: async () => { d.close(); try { await charger(); verifierAgents(); } catch (e) { avis(e.message, true); } } }, 'C\'est fait, relire les serveurs'))));
  d.querySelector('pre').after(bouton);
  if (!d.open) d.showModal();
  preparer();
}
const dateRacine = d => d ? new Date(d).toLocaleDateString('fr-FR', { dateStyle: 'long' }) : 'date inconnue';
const racineDe = r => r ? [h('dt', {}, 'Serveurs racine'), h('dd', {}, { ok: 'liste du ' + dateRacine(r.date), integre: 'liste intégrée à Unbound', paquet: 'gérés par le système', ailleurs: 'fichier hors de /etc/unbound' }[r.etat] || r.etat)] : [];
function carteRacine() {
  const z = h('section', { class: 'carte' });
  const montrer = x => z.replaceChildren(h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Liste des serveurs racine (root.hints)'), h('span', { class: 'aide' }, x.verifie ? `Dernière vérification : ${quand(x.verifie)}. Liste officielle du ${dateRacine(x.date)}.` : 'Jamais vérifiée depuis l\'interface.')),
    peut('serveurs') && h('button', { class: 'fin', onclick: async e => {
      const b = e.target; b.disabled = true; b.textContent = 'En cours…';
      try { const y = await api('racine', {}); avis(y.resultats.map(r => `${r.serveur} : ${r.message}`).join(' ; '), y.resultats.some(r => !r.ok)); dessiner(); } catch (err) { avis(err.message, true); b.disabled = false; b.textContent = 'Mettre à jour'; }
    } }, 'Mettre à jour')),
    h('label', { class: 'case' }, h('input', { type: 'checkbox', checked: x.auto, disabled: !peut('serveurs'), onchange: async e => { const c = e.target; try { await api('racine', { auto: c.checked }); avis(c.checked ? 'Mise à jour mensuelle activée' : 'Mise à jour mensuelle désactivée'); } catch (err) { avis(err.message, true); c.checked = !c.checked; } } }), h('span', {}, 'Mettre à jour chaque mois', h('span', { class: 'aide' }, h('br'), 'Ces adresses changent rarement. Si une tâche planifiée le fait déjà sur vos serveurs, ce n\'est pas nécessaire.'))));
  api('racine').then(montrer).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
  return z;
}
function editerServeur(s) {
  boite(s ? 'Modifier ' + s.nom : 'Ajouter un serveur', [
    champ('v-nom', 'Nom', s ? s.nom : 'dns' + (D.serveurs.length + 1)), champ('v-ip', 'Adresse IP', s && s.adresse, null, true), champ('v-port', 'Port SSH', String(s ? s.port : 22), null, true),
    !s && h('p', { class: 'aide espace' }, 'À l\'étape suivante, vous pourrez lui donner les réglages d\'un serveur existant.')
  ], s ? 'Enregistrer' : 'Ajouter', async () => {
    const nom = $('#v-nom').value.trim();
    await serveurChange('serveur', { ancien: s && s.nom, nom, adresse: $('#v-ip').value.trim(), port: $('#v-port').value.trim() }, s ? 'Serveur modifié' : 'Serveur ajouté');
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
const dec = v => v.toLocaleString('fr-FR', { maximumFractionDigits: v < 10 ? 1 : 0 });
function courbes(x) {
  const L = Math.max(300, Math.min(1100, $('#vue').clientWidth - 98)), H = 250, g = 44, d = 14, haut = 10, bas = 26, n = x.serveurs[0].courbe.length;
  const jour = x.pas > 1800;
  const heure = (i, long) => new Date((x.debut + i * x.pas) * 1000).toLocaleString('fr-FR', long ? { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' } : jour ? { day: 'numeric', month: 'short' } : { hour: '2-digit', minute: '2-digit' });
  const grad = echelle(Math.max(0, ...x.serveurs.flatMap(v => v.courbe.map(c => c || 0)))), max = grad[grad.length - 1];
  const X = i => g + (L - g - d) * (i + .5) / n, Y = v => haut + (H - haut - bas) * (1 - v / max);
  const svg = s('svg', { viewBox: `0 0 ${L} ${H}`, width: L, height: H, role: 'img', 'aria-label': 'Requêtes par minute, par serveur. Valeurs dans le tableau ci-dessous.' });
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
    bulle.replaceChildren(h('b', {}, heure(i, true)), ...x.serveurs.map((v, k) => h('div', {}, pastille(k), v.nom, h('span', {}, v.courbe[i] == null ? 'pas de mesure' : dec(v.courbe[i]) + ' /min'))));
    bulle.style.left = Math.max(0, Math.min(r.width - bulle.offsetWidth, X(i) * r.width / L + (i > n / 2 ? -bulle.offsetWidth - 12 : 12))) + 'px';
  });
  svg.addEventListener('pointerleave', () => { trait.setAttribute('visibility', 'hidden'); bulle.hidden = true; });
  return [x.serveurs.length > 1 && h('div', { class: 'legende' }, x.serveurs.map((v, k) => h('span', {}, pastille(k), v.nom))), h('div', { class: 'graphe' }, svg, bulle),
    h('details', {}, h('summary', {}, 'Voir les valeurs'), h('div', { class: 'table haute' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Début'), x.serveurs.map(v => h('th', {}, v.nom)))),
      h('tbody', {}, Array.from({ length: n }, (_, i) => i).filter(i => x.serveurs.some(v => v.courbe[i] != null)).reverse().map(i => h('tr', {}, h('td', {}, heure(i, true)), x.serveurs.map(v => h('td', {}, v.courbe[i] == null ? '' : dec(v.courbe[i]))))))))) ];
}
const pastille = k => { const e = h('i', { class: 'pastille' }); e.style.background = COULEURS[k % 8]; return e; };

/* ---------- vues ---------- */
async function copier(e) {
  const texte = e.target.parentElement.querySelector('.retour');
  try { await navigator.clipboard.writeText(texte.textContent); avis('Commande copiée'); }
  catch { getSelection().selectAllChildren(texte); avis('Commande sélectionnée : faites Ctrl+C'); } // presse-papiers absent sans HTTPS
}
const recherche = (texte, maj) => h('input', { type: 'search', placeholder: texte, 'aria-label': texte, value: filtre, oninput: e => { filtre = e.target.value; maj(); } });
const garde = (...t) => t.join(' ').toLowerCase().includes(filtre.trim().toLowerCase());
const diff = l => h('pre', { tabindex: 0 }, l.map(x => h('span', { class: /^(---|\+\+\+|@@)/.test(x) ? 'titre' : x[0] === '+' ? 'plus' : x[0] === '-' ? 'moins' : '' }, x || ' ')));

const VUES = {
  noms() {
    const table = h('table', { class: 'noms' });
    const ligneNom = n => h('tr', {},
      h('td', {}, h('span', { class: 'mono' }, n.nom), n.alertes.map(a => h('span', { class: 'note' }, a)), n.autres.map(a => h('span', { class: 'aide' }, a))),
      h('td', {}, n.a.map(i => h('span', { class: 'mono' }, i))), h('td', {}, n.aaaa.map(i => h('span', { class: 'mono' }, i))),
      h('td', { class: 'actions' }, peut('noms') && h('button', { class: 'lien', 'aria-label': 'Modifier ' + n.nom, onclick: () => editerNom(n) }, 'Modifier'),
        peut('noms') && h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + n.nom, onclick: () => confirmer(`Supprimer ${n.nom} ?`, 'Le nom ne sera plus déclaré localement : Unbound interrogera le DNS public. Sa résolution inverse est retirée aussi.', 'Supprimer', 'nom/supprimer', { nom: n.nom }, 'Nom supprimé') }, 'Supprimer')));
    const maj = () => {
      const groupes = new Map();
      for (const n of D.noms.filter(n => garde(n.nom, ...n.a, ...n.aaaa))) {
        const d = domaineDe(n.nom);
        groupes.set(d, [...(groupes.get(d) || []), n]);
      }
      const corps = [...groupes].sort(([a], [b]) => a.localeCompare(b)).map(([d, l]) => {
        const ouvert = Boolean(filtre.trim()) || !replies.has(d), alertes = l.filter(n => n.alertes.length).length;
        return h('tbody', {}, h('tr', { class: 'groupe' }, h('th', { colspan: 3, scope: 'rowgroup' },
          h('button', { class: 'pli', 'aria-expanded': String(ouvert), onclick: () => { if (filtre.trim()) return; replies.has(d) ? replies.delete(d) : replies.add(d); garderReplies(); maj(); for (const b of table.querySelectorAll('.pli')) if (b.dataset.domaine === d) b.focus(); }, 'data-domaine': d }, d),
          h('span', { class: 'aide' }, pl(l.length, 'nom', 'noms')), !ouvert && alertes ? h('span', { class: 'note' }, pl(alertes, 'alerte', 'alertes')) : null),
          h('td', { class: 'actions' }, peut('noms') && h('button', { class: 'lien', 'aria-label': 'Ajouter un nom dans ' + d, onclick: () => editerNom(null, d) }, 'Ajouter'))),
        ouvert && l.map(ligneNom));
      });
      table.replaceChildren(h('thead', {}, h('tr', {}, ['Nom', 'IPv4', 'IPv6', ''].map(t => h('th', {}, t)))), ...corps);
      if (!corps.length) table.append(h('tbody', {}, h('tr', {}, h('td', { colspan: 4, class: 'vide' }, D.noms.length ? 'Aucun nom ne correspond à cette recherche.' : 'Aucun nom local.'))));
    };
    maj();
    const nbDomaines = new Set(D.noms.map(n => domaineDe(n.nom))).size;
    return h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche('Chercher un nom ou une adresse', maj), h('span', { class: 'aide' }, `${pl(D.noms.length, 'nom', 'noms')}, ${pl(nbDomaines, 'domaine', 'domaines')}`), ouverte('fichier') && h('button', { class: 'fin', onclick: () => aller('fichier') }, 'Éditer le fichier'), peut('noms') && h('button', { class: 'principal' + (ouverte('fichier') ? '' : ' fin'), onclick: () => editerNom() }, 'Ajouter un nom')),
      h('div', { class: 'table' }, table));
  },
  inverse() {
    const corps = h('tbody');
    const maj = () => {
      const l = D.ptr.filter(p => garde(p.ip, p.nom));
      corps.replaceChildren(...l.map(p => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, p.ip)), h('td', {}, h('span', { class: 'mono' }, p.nom), p.alerte && h('span', { class: 'note' }, 'À vérifier : ' + p.alerte)),
        h('td', { class: 'actions' }, peut('inverse') && h('button', { class: 'lien', 'aria-label': 'Modifier ' + p.ip, onclick: () => editerPtr({ ip: p.ip, nom: p.nom }) }, 'Modifier'),
          peut('inverse') && h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + p.ip, onclick: () => confirmer(`Supprimer ${p.ip} → ${p.nom} ?`, 'Cette adresse ne renverra plus ce nom.', 'Supprimer', 'ptr', { ancien: { ip: p.ip, nom: p.nom } }, 'Résolution inverse supprimée') }, 'Supprimer')))));
      if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 3, class: 'vide' }, 'Aucune ligne à afficher.')));
    };
    maj();
    return h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche('Chercher une adresse ou un nom', maj), peut('inverse') && h('button', { class: 'principal fin', onclick: () => editerPtr() }, 'Ajouter')),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Adresse IP', 'Nom renvoyé', ''].map(t => h('th', {}, t)))), corps)));
  },
  dhcp() {
    const z = h('div', {}, h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture du serveur DHCP…')));
    const montrer = x => {
      if (!x.serveur) return z.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, 'Appareils du réseau'), h('p', {}, admin() ? 'En reliant votre serveur DHCP, vous verrez ici les appareils connectés et leurs réservations. Ils porteront aussi leur nom dans les statistiques.' : 'Aucun serveur DHCP relié. Prévenez un administrateur.'), admin() && relierDhcpBouton()));
      if (x.erreur) return z.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, 'Serveur DHCP ' + x.serveur.hote), h('p', { class: 'erreur' }, x.erreur), admin() && h('button', { onclick: () => aller('serveurs') }, 'Ouvrir Administration')));
      const locaux = new Map();
      for (const n of D.noms) for (const i of [...n.a, ...n.aaaa]) locaux.set(i, [...(locaux.get(i) || []), n.nom]);
      const fixe = a => a.reserve || a.ip6.some(x => x.reserve);
      const ecrire = Object.values(x.droits).some(Boolean);
      const nomsDe = a => [...new Set([a.ip, ...a.ip6.map(x => x.ip)].flatMap(i => locaux.get(i) || []))];
      const corps = h('tbody');
      const maj = () => {
        const l = x.appareils.filter(a => garde(a.nom, a.ip, a.mac, ...a.ip6.map(x => x.ip), ...nomsDe(a)));
        corps.replaceChildren(...l.map(a => h('tr', {}, h('td', {}, a.nom || h('span', { class: 'aide' }, 'Sans nom')), h('td', {}, a.ip && h('span', { class: 'mono' }, a.ip), a.ip6.map(x => h('span', { class: 'mono aide', title: x.reserve ? 'Réservée' : x.fin ? 'Bail jusqu\'au ' + quand(x.fin * 1000) : '' }, x.ip))), h('td', { class: 'entier' }, h('span', { class: 'mono' }, a.mac)),
          h('td', {}, a.reserve ? h('span', { class: 'note local' }, 'Réservée') : h('span', { class: 'aide' }, a.fin ? 'Bail jusqu\'au ' + quand(a.fin * 1000) : 'Bail sans fin')),
          h('td', {}, nomsDe(a).map(n => h('span', { class: 'mono' }, n))),
          h('td', { class: 'actions' }, ecrire && h('button', { class: 'lien', 'aria-label': (fixe(a) ? 'Modifier la réservation de ' : 'Réserver une adresse pour ') + (a.nom || a.ip || a.ip6[0].ip), onclick: () => editerReservation(a) }, fixe(a) ? 'Modifier' : 'Réserver'), ' ', ecrire && fixe(a) && h('button', { class: 'lien danger', 'aria-label': 'Supprimer la réservation de ' + (a.nom || a.ip || a.ip6[0].ip), onclick: () => supprimerReservation(a) }, 'Supprimer'), ' ', peut('noms') && h('button', { class: 'lien', 'aria-label': 'Créer un nom local pour ' + (a.nom || a.ip || a.ip6[0].ip), onclick: () => editerNom(null, domaineCourant(), { ...a, etiquette: etiquette(a.nom) }) }, 'Créer un nom')))));
        if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 6, class: 'vide' }, x.appareils.length ? 'Aucun appareil ne correspond à cette recherche.' : 'Aucun bail en cours ni réservation.')));
      };
      maj();
      z.replaceChildren(...(x.alertes.length ? [h('section', { class: 'bandeau carte' }, h('h2', {}, pl(x.alertes.length, 'point à vérifier', 'points à vérifier')), h('ul', {}, x.alertes.map(a => a.code === undefined ? h('li', {}, a) : h('li', {}, a.texte, h('pre', { tabindex: 0 }, (a.code || '(aucune : toutes les adresses de la plage sont réservées)').split('\n').map(l => h('span', {}, l)))))))] : []),
        h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche('Chercher un appareil ou une adresse', maj), h('span', { class: 'aide' }, pl(x.appareils.length, 'appareil', 'appareils')), ecrire && h('button', { class: 'principal fin', onclick: () => editerReservation() }, 'Ajouter une réservation')),
          x.notes.map(n => h('p', { class: 'aide' }, n)),
          h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Appareil', 'Adresse IP', 'Adresse MAC', 'Adresse', 'Noms locaux', ''].map((t, i) => h('th', {}, i === 3 ? 'Attribution' : t)))), corps))));
    };
    lireBaux().then(montrer).catch(e => z.replaceChildren(h('section', { class: 'carte' }, h('p', { class: 'erreur' }, e.message))));
    return z;
  },
  blacklist() {
    const liste = (genre, titre, aide, bouton, vide) => {
      const z = h('input', { type: 'text', class: 'mono', placeholder: 'exemple.com', 'aria-label': titre, autocomplete: 'off', spellcheck: 'false' });
      const l = D[genre];
      return h('section', { class: 'carte' }, h('h2', {}, titre), h('p', { class: 'aide' }, aide),
        peut('blacklist') && h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); direct(e.submitter, 'blocage', { liste: genre, ajouter: mots(z.value) }, 'Enregistré'); } }, z, h('button', { class: 'principal' }, bouton)),
        l.length ? h('table', {}, h('tbody', {}, l.map(d => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, d)), h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien danger', 'aria-label': 'Retirer ' + d, onclick: e => direct(e.target, 'blocage', { liste: genre, retirer: [d] }, d + ' retiré') }, 'Retirer')))))) : h('p', { class: 'aide' }, vide));
    };
    const rouge = 'https://dl.red.flag.domains/pihole/red.flag.domains.txt';
    const ajouter = () => {
      const propose = D.sources.some(s => s.url === rouge) ? '' : rouge;
      boite('S\'abonner à une liste', [champ('s-url', 'Adresse de la liste', propose, 'Formats acceptés : hosts (Pi-hole), un domaine par ligne, AdBlock, dnsmasq, Unbound, RPZ.', true), champ('s-nom', 'Nom affiché', propose && 'red.flag.domains')],
        'S\'abonner', b => agir(b, 'sources', { url: $('#s-url').value.trim(), nom: $('#s-nom').value.trim() }, 'Liste ajoutée'));
    };
    return [h('div', { class: 'deux' },
      liste('bloques', 'Domaines bloqués à la main', 'Le domaine et tous ses sous-domaines ne répondent plus.', 'Bloquer', 'Aucun domaine bloqué à la main.'),
      liste('exceptions', 'Exceptions', 'Jamais bloqués, même s\'ils figurent dans une liste.', 'Autoriser', 'Aucune exception.')),
    h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Listes automatiques'), h('span', { class: 'aide' }, `${pl(D.nb_listes, 'domaine bloqué', 'domaines bloqués')} sans les doublons. Mise à jour chaque jour à ${D.heure} h 07.`)),
      peut('blacklist') && h('button', { class: 'fin', disabled: !D.sources.length, onclick: e => direct(e.target, 'sources/actualiser', {}, 'Listes mises à jour') }, 'Mettre à jour maintenant'), peut('blacklist') && h('button', { class: 'principal', onclick: ajouter }, 'S\'abonner à une liste')),
      D.sources.length ? h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, ['Active', 'Liste', 'Domaines', 'Dernière mise à jour', ''].map(t => h('th', {}, t)))), h('tbody', {}, D.sources.map(s => h('tr', {},
        h('td', {}, h('input', { type: 'checkbox', checked: s.active, disabled: !peut('blacklist'), 'aria-label': 'Activer ' + s.nom, onchange: async e => { const c = e.target; c.disabled = true; try { await agir(null, 'sources', { id: s.id, active: c.checked }, 'Liste ' + (c.checked ? 'activée' : 'désactivée')); } catch (x) { avis(x.message, true); c.checked = !c.checked; c.disabled = false; } } })),
        h('td', {}, s.nom, h('span', { class: 'mono aide' }, s.url)), h('td', {}, nb(s.nombre)), h('td', {}, quand(s.date), s.erreur && h('div', {}, h('span', { class: 'note bloque' }, s.erreur))),
        h('td', { class: 'actions' }, peut('blacklist') && h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + s.nom, onclick: () => confirmer(`Supprimer la liste ${s.nom} ?`, 'Ses domaines ne seront plus bloqués, sauf s\'ils sont dans une autre liste.', 'Supprimer', 'sources', { id: s.id, supprimer: true }, 'Liste supprimée') }, 'Supprimer'))))))) : h('p', { class: 'vide' }, 'Aucun abonnement. Par exemple red.flag.domains, qui recense des domaines français suspects.'))];
  },
  zones() {
    const ailleurs = h('div');
    api('etat').then(l => {
      const connues = new Set(D.zones.map(z => z.nom)), vues = new Map();
      l.forEach(e => (e.redirections || []).filter(z => !connues.has(z.nom)).forEach(z => vues.set(z.nom, [...(vues.get(z.nom) || []), e.nom])));
      if (vues.size) ailleurs.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, 'Déclarées ailleurs'), h('p', { class: 'aide' }, 'Ces redirections viennent d\'un autre fichier d\'Unbound. Elles s\'appliquent, mais ne se modifient pas ici.'),
        h('table', {}, h('tbody', {}, [...vues].map(([z, n]) => h('tr', {}, h('td', { class: 'mono' }, z || 'Toutes les requêtes (.)'), h('td', {}, n.join(', '))))))));
    }).catch(() => {});
    return [h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Redirections de zones'), h('span', { class: 'aide' }, 'Les noms de ces domaines sont demandés à vos propres serveurs DNS, pas à Internet.')), peut('zones') && h('button', { class: 'principal fin', onclick: () => editerZone() }, 'Ajouter une redirection')),
      D.zones.length ? h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Zone', 'Serveurs DNS interrogés', 'Options', ''].map(t => h('th', {}, t)))), h('tbody', {}, D.zones.map(z => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, z.reseau || z.nom), z.reseau && h('span', { class: 'aide' }, 'Résolution inverse')), h('td', {}, z.adresses.map(a => h('span', { class: 'mono' }, a))),
        h('td', { class: 'aide' }, [z.sans_dnssec ? 'DNSSEC non exigé' : 'DNSSEC exigé', z.prive && !z.reseau && 'Adresses privées acceptées', z.secours && 'DNS public en cas de panne'].filter(Boolean).map(t => h('div', {}, t))),
        h('td', { class: 'actions' }, peut('zones') && h('button', { class: 'lien', 'aria-label': 'Modifier ' + z.nom, onclick: () => editerZone(z) }, 'Modifier'),
          peut('zones') && h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + z.nom, onclick: () => confirmer(`Supprimer la redirection ${z.reseau || z.nom} ?`, 'Ces noms seront demandés au DNS public. S\'ils n\'existent que chez vous, ils ne répondront plus.', 'Supprimer', 'zone/supprimer', { nom: z.nom }, 'Redirection supprimée') }, 'Supprimer'))))))) : h('p', { class: 'vide' }, 'Aucune redirection.')), ailleurs];
  },
  reseaux() {
    const ailleurs = h('div');
    api('etat').then(l => {
      const connus = new Set(D.reseaux.map(r => r.reseau)), vus = new Map();
      l.forEach(e => (e.acl || []).filter(([r]) => !connus.has(r)).forEach(([r, a]) => vus.set(r + ' ' + a, [...(vus.get(r + ' ' + a) || []), e.nom])));
      if (vus.size) ailleurs.replaceChildren(h('section', { class: 'carte' }, h('h2', {}, 'Déclarés ailleurs'), h('p', { class: 'aide' }, 'Ces règles viennent d\'un autre fichier d\'Unbound. Elles s\'appliquent, mais ne se modifient pas ici.'),
        h('table', {}, h('tbody', {}, [...vus].map(([k, n]) => { const [r, a] = k.split(' '); return h('tr', {}, h('td', { class: 'mono' }, r), h('td', {}, ACTIONS[a] || a), h('td', {}, n.join(', '))); })))));
    }).catch(() => {});
    return [D.docker && h('div', { class: 'bandeau carte' }, `Le serveur Docker (${D.docker}) n'est pas autorisé : « Tester un nom » n'aura pas de réponse.`),
      h('section', { class: 'carte' }, h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Réseaux autorisés'), h('span', { class: 'aide' }, 'Qui peut interroger vos serveurs DNS. Si plusieurs règles conviennent, la plus précise l\'emporte. Sans règle, l\'accès est refusé.')), peut('reseaux') && h('button', { class: 'principal fin', onclick: () => editerReseau() }, 'Ajouter un réseau')),
      D.reseaux.length ? h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Réseau', 'Nom', 'Accès', ''].map(t => h('th', {}, t)))), h('tbody', {}, D.reseaux.map(r => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, r.reseau), /^(0\.0\.0\.0|::)\/0$/.test(r.reseau) && h('span', { class: 'aide' }, 'Tout le reste')), h('td', {}, r.nom),
        h('td', {}, h('span', { class: 'note ' + (r.action.startsWith('allow') ? 'local' : 'bloque') }, ACTIONS[r.action] || r.action), r.public && h('div', {}, h('span', { class: 'note' }, 'Réseau public : à vérifier'))),
        h('td', { class: 'actions' }, peut('reseaux') && h('button', { class: 'lien', 'aria-label': 'Modifier ' + r.reseau, onclick: () => editerReseau(r) }, 'Modifier'),
          peut('reseaux') && h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + r.reseau, onclick: () => confirmer(`Supprimer ${r.reseau} ?`, r.action.startsWith('allow') ? 'Les appareils de ce réseau n\'auront plus de DNS, sauf si une autre règle les autorise.' : 'Cette règle ne s\'appliquera plus.', 'Supprimer', 'reseau/supprimer', { reseau: r.reseau }, 'Réseau supprimé') }, 'Supprimer'))))))) : h('p', { class: 'vide' }, 'Aucune règle gérée ici.')), ailleurs];
  },
  stats() {
    const z = h('div', {}, h('p', { class: 'aide' }, 'Lecture…'));
    const choix = h('div', { class: 'choix' }, [['24h', '24 heures'], ['7j', '7 jours'], ['30j', '30 jours']].map(([k, t]) => h('button', { 'aria-pressed': String(k === periode), onclick: () => { periode = k; dessiner(); } }, t)));
    if (voit('stats')) api('stats?periode=' + periode).then(x => {
      if (!x.minutes) return z.replaceChildren(h('p', { class: 'vide' }, 'Les relevés sont désactivés (MESURE_MINUTES=0).'));
      if (!x.mesures) return z.replaceChildren(h('p', { class: 'vide' }, `Pas encore de relevé. Le premier apparaît ${x.minutes > 1 ? x.minutes + ' minutes' : 'une minute'} après le démarrage de l'interface.`));
      const tot = k => x.serveurs.reduce((n, v) => n + v.total[k], 0), q = tot('requetes');
      const pc = (a, b) => b ? (100 * a / b).toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + ' %' : '–';
      const sec = x.serveurs.reduce((t, v) => v.dnssec ? t.map((n, i) => n + v.dnssec[i]) : t, [0, 0, 0]);
      const max = Math.max(1, ...x.types.map(t => t[1]));
      z.replaceChildren(
        h('div', { class: 'tuiles' }, [['Requêtes', nb(q)], ['Servies par le cache', pc(tot('cache'), q)], ['Inexistants ou bloqués', pc(tot('nxdomain'), q)], ['Échecs (SERVFAIL)', pc(tot('servfail'), q)], ...(sec[0] ? [['Vérifiées par DNSSEC', pc(sec[1], sec[0])]] : [])].map(([t, v]) => h('div', { class: 'carte' }, h('span', { class: 'aide' }, t), h('strong', {}, v)))),
        h('section', { class: 'carte' }, h('h2', {}, 'Requêtes par minute'), courbes(x)),
        h('div', { class: 'deux' },
          h('section', { class: 'carte' }, h('h2', {}, 'Par serveur'), h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, h('th'), x.serveurs.map(v => h('th', {}, v.nom)))), h('tbody', {},
            [['Requêtes', v => nb(v.total.requetes)], ['Servies par le cache', v => pc(v.total.cache, v.total.requetes)], ['Temps moyen hors cache', v => v.duree == null ? '–' : dec(v.duree) + ' ms'], ['Réponses périmées servies', v => nb(v.total.expirees)], ['Inexistants ou bloqués', v => nb(v.total.nxdomain)], ['Échecs (SERVFAIL)', v => nb(v.total.servfail)], ['Accès refusés', v => nb(v.total.refusees)], ['Vérifiées par DNSSEC', v => v.dnssec ? pc(v.dnssec[1], v.dnssec[0]) : '–'], ['Rejetées par DNSSEC', v => v.dnssec ? nb(v.dnssec[2]) : '–']]
              .map(([t, f]) => h('tr', {}, h('td', {}, t), x.serveurs.map(v => h('td', {}, f(v))))))))),
          h('section', { class: 'carte' }, h('h2', {}, 'Par type de demande'), x.types.length ? h('div', { class: 'barres' }, x.types.map(([t, n]) => { const b = h('i'); b.style.width = `calc((100% - 70px) * ${n / max})`; return h('div', { title: `${t} : ${nb(n)} requêtes, ${pc(n, q)}` }, h('span', { class: 'mono' }, t), h('div', {}, b, h('span', {}, nb(n)))); })) : h('p', { class: 'aide' }, 'Détail absent : ajoutez « extended-statistics: yes » dans unbound.conf.'))),
        h('p', { class: 'aide' }, `Relevé toutes les ${x.minutes} minutes, gardé 90 jours. Ces totaux ne séparent pas les blocages des noms inexistants.`));
    }).catch(e => z.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    return [choix, voit('stats') && z, voit('stats') && vueActivite(), voit('sites') && vueSites()];
  },
  tester() {
    const z = h('input', { type: 'text', class: 'mono', value: essai, placeholder: 'Nom ou adresse IP', 'aria-label': 'Nom ou adresse IP', autocomplete: 'off', spellcheck: 'false' });
    const res = h('div');
    const lancer = async () => {
      essai = z.value.trim(); if (!essai) return;
      res.replaceChildren(h('p', { class: 'aide' }, 'Interrogation des serveurs…'));
      try {
        const x = await api('tester?nom=' + encodeURIComponent(essai));
        const cle = s => JSON.stringify(s.reponses.map(r => [r.code, [...r.valeurs].sort()]));
        const local = !['public', 'exception'].includes(x.origine.genre);
        res.replaceChildren(h('p', {}, h('span', { class: 'note ' + x.origine.genre }, x.origine.texte), ' ',
          x.origine.genre === 'bloque' && peut('blacklist') && h('button', { class: 'lien', onclick: async e => { await direct(e.target, 'blocage', { liste: 'exceptions', ajouter: [x.nom] }, x.nom + ' autorisé'); } }, 'Ne plus bloquer ce nom'),
          x.origine.genre === 'public' && peut('blacklist') && x.nom.includes('.') && h('button', { class: 'lien danger', onclick: async e => { await direct(e.target, 'blocage', { liste: 'bloques', ajouter: [x.nom] }, x.nom + ' bloqué'); } }, 'Bloquer ce nom')),
          h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, ['Serveur', 'Type', 'État', 'Réponse'].map(t => h('th', {}, t)))), h('tbody', {}, x.serveurs.flatMap(s => s.reponses.map((r, i) => h('tr', {}, h('td', {}, i ? '' : s.nom), h('td', {}, r.type), h('td', {}, r.code), h('td', {}, r.valeurs.length ? r.valeurs.map(v => h('span', { class: 'mono' }, v)) : h('span', { class: 'aide' }, 'aucune')))))))),
          new Set(x.serveurs.map(cle)).size > 1 && local ? h('p', { class: 'erreur' }, 'Les serveurs ne répondent pas la même chose.') : '');
      } catch (e) { res.replaceChildren(h('p', { class: 'erreur' }, e.message)); }
    };
    if (essai) lancer();
    return h('section', { class: 'carte' }, h('h2', {}, 'Que répond chaque serveur ?'), h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); lancer(); } }, z, h('button', { class: 'principal' }, 'Tester')), res);
  },
  fichier() {
    const base = brouillon || { texte: D.fichier, sha: D.fichier_sha };
    const t = h('textarea', { rows: 26, spellcheck: 'false', 'aria-label': 'Contenu de a-records.conf', value: base.texte, oninput: () => { brouillon = { texte: t.value, sha: base.sha }; } });
    return h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, 'a-records.conf'), h('button', { class: 'fin', onclick: () => aller('noms') }, 'Retour aux noms locaux')), h('p', { class: 'aide' }, 'Pour les modifications en masse. Seules les lignes local-zone, local-data, local-data-ptr et les commentaires sont acceptées.'), t,
      h('div', { class: 'pied' }, h('button', { onclick: () => { brouillon = null; dessiner(); } }, 'Annuler les modifications'),
        h('button', { class: 'principal', onclick: async e => { try { await agir(e.target, 'fichier', { texte: t.value, sha: base.sha }, 'Fichier enregistré'); brouillon = null; dessiner(); } catch (x) { avis(x.message, true); } } }, 'Enregistrer sur les serveurs')));
  },
  historique() {
    const s = h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture…'));
    api('historique').then(l => s.replaceChildren(h('h2', {}, 'Historique'), h('p', { class: 'aide' }, 'Noms locaux, blocages manuels, exceptions, redirections et réseaux. Les listes automatiques ne sont pas concernées par un retour en arrière.'),
      l.length ? h('div', { class: 'table' }, h('table', {}, h('tbody', {}, l.map(v => h('tr', {}, h('td', { class: 'aide' }, quand(v.date)), h('td', {}, v.action, v.par && h('span', { class: 'aide' }, ' par ' + v.par), v.resultat.filter(r => !r.ok).map(r => h('div', {}, h('span', { class: 'note' }, `${r.serveur} : ${r.message}`)))),
        h('td', { class: 'actions' }, CONTENU.every(voit) && h('button', { class: 'lien', onclick: () => voir(v) }, peut('historique', ...CONTENU) ? 'Comparer et restaurer' : 'Comparer'))))))) : h('p', { class: 'vide' }, 'Aucune modification pour l\'instant.')))
      .catch(e => s.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    const voir = async v => {
      try {
        const x = await api('historique/' + v.id);
        if (!x.diff.length) return avis('Cette version est identique à la version actuelle');
        if (!peut('historique', ...CONTENU)) {
          $('#boite').replaceChildren(h('div', {}, h('h2', {}, 'Version du ' + quand(v.date)), h('p', {}, 'En vert, ce qui y figure et n\'existe plus. En rouge, ce qui a été ajouté depuis.'), diff(x.diff), h('div', { class: 'pied' }, h('button', { type: 'button', onclick: () => $('#boite').close() }, 'Fermer'))));
          return $('#boite').showModal();
        }
        boite('Revenir au ' + quand(v.date) + ' ?', [h('p', {}, 'En vert, ce qui sera remis. En rouge, ce qui sera retiré.'), diff(x.diff)], 'Restaurer cette version', b => agir(b, 'historique/' + v.id, {}, 'Version restaurée'));
      } catch (e) { avis(e.message, true); }
    };
    return s;
  },
  serveurs() {
    const etats = D.serveurs.map(() => h('dl', {}, h('dt', {}, 'Lecture…')));
    api('etat').then(l => l.forEach((e, i) => {
      if (!etats[i] || D.serveurs[i].nom !== e.nom) return;
      const s = D.serveurs[i];
      etats[i].replaceChildren(h('dt', {}, 'Adresse'), h('dd', { class: 'mono' }, s.adresse + (s.port === 22 ? '' : `, port SSH ${s.port}`)),
        ...(e.erreur ? [h('dt', {}, 'Erreur'), h('dd', { class: 'erreur' }, e.erreur)] : [h('dt', {}, 'Unbound'), h('dd', {}, `${e.version}, ${e.actif ? 'en marche' : 'arrêté'}`),
          ...racineDe(e.racine), h('dt', {}, 'Requêtes depuis le rechargement'), h('dd', {}, nb(e.requetes)), h('dt', {}, 'Servies par le cache'), h('dd', {}, e.cache == null ? 'pas encore de requête' : e.cache.toLocaleString('fr-FR') + ' %')]));
    })).catch(e => avis(e.message, true));
    const retirer = s => boite(`Retirer ${s.nom} ?`, h('p', {}, 'L\'interface ne le gérera plus et ses statistiques seront effacées. Unbound continue de fonctionner sur ce serveur, avec sa configuration actuelle.'), 'Retirer', () => serveurChange('serveur/supprimer', { nom: s.nom }, s.nom + ' retiré'), true);
    const redemarrer = s => boite(s ? `Redémarrer Unbound sur ${s.nom} ?` : 'Redémarrer Unbound sur tous les serveurs ?',
      [h('p', {}, s ? 'Ce serveur ne répond plus aux demandes DNS pendant quelques secondes, et son cache est vidé.' : 'Les serveurs redémarrent l\'un après l\'autre, pour que le DNS reste disponible. Si l\'un échoue, les suivants ne sont pas touchés. Leur cache est vidé.'),
        h('p', { class: 'aide' }, 'La configuration est vérifiée avant l\'arrêt. La machine elle-même ne redémarre pas.')],
      'Redémarrer', async b => {
        b.disabled = true; b.textContent = 'Redémarrage…';
        try {
          const x = await api('redemarrer', s ? { nom: s.nom } : {});
          await charger(); avis(x.resultats.map(r => `${r.serveur} : ${r.message}`).join(' ; '), x.resultats.some(r => !r.ok));
        } finally { b.disabled = false; b.textContent = 'Redémarrer'; }
      });
    return [pagesAdmin(), D.mdp_env && h('div', { class: 'bandeau carte' }, 'L\'ancien mot de passe est encore en clair dans .env, où il ne sert plus. Sur le serveur Docker, lancez ./install.sh pour le retirer.'),
      h('div', { class: 'barre' }, h('h2', {}, 'Serveurs Unbound'), h('span', { class: 'fin' }, D.serveurs.length > 1 && peut('serveurs') && h('button', { onclick: () => redemarrer() }, 'Tout redémarrer'), ' ', admin() && h('button', { class: 'principal', onclick: () => editerServeur() }, 'Ajouter un serveur'))),
      h('div', { class: 'deux' }, D.serveurs.map((s, i) => h('section', { class: 'carte' }, h('div', { class: 'barre serre' }, h('h2', {}, s.nom), h('span', { class: 'fin' }, !s.ok && admin() && h('button', { class: 'lien', 'aria-label': 'Relier ' + s.nom, onclick: () => relier(s) }, 'Relier'), s.ok && peut('serveurs') && h('button', { class: 'lien', 'aria-label': 'Redémarrer Unbound sur ' + s.nom, onclick: () => redemarrer(s) }, 'Redémarrer'), admin() && h('button', { class: 'lien', 'aria-label': 'Modifier ' + s.nom, onclick: () => editerServeur(s) }, 'Modifier'),
        D.serveurs.length > 1 && admin() && h('button', { class: 'lien danger', 'aria-label': 'Retirer ' + s.nom, onclick: () => retirer(s) }, 'Retirer'))), etats[i]))),
      admin() && h('section', { class: 'carte' }, h('h2', {}, 'Relier un serveur Unbound'), h('p', { class: 'aide' }, 'À lancer en root sur chaque serveur Unbound, pour le relier ou mettre à jour son agent. La commande contient la clé publique de l\'interface, qui n\'est pas secrète.'), h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, D.commande)),
      h('button', { onclick: copier }, 'Copier la commande')), carteRacine(), voit('dhcp') && [h('div', { class: 'barre' }, h('h2', {}, 'Serveurs DHCP')), carteDhcp()], h('p', { class: 'aide' }, 'unbound-gui ' + D.version)].flat();
  },
  acces() { return [pagesAdmin(), pageAcces(h('div', {}))]; },
  utilisateurs() {
    const s = h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture…'));
    api('utilisateurs').then(l => s.replaceChildren(h('div', { class: 'barre' }, h('div', {}, h('h2', {}, 'Utilisateurs'), h('span', { class: 'aide' }, 'Chacun se connecte avec son nom et son mot de passe. Un changement de droits s\'applique aussitôt.')), h('button', { class: 'principal fin', onclick: () => editerUtilisateur() }, 'Ajouter un utilisateur')),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Nom', 'Droits', 'Pages', ''].map(t => h('th', {}, t)))), h('tbody', {}, l.map(u => h('tr', {},
        h('td', {}, u.nom, u.nom === D.moi.nom && h('span', { class: 'aide' }, ' (vous)')), h('td', {}, ROLES[u.role][0]),
        h('td', { class: 'pages' }, u.role === 'admin' ? 'Toutes' : u.pages.length === PAGES.length ? 'Toutes' : PAGES.filter(([k]) => u.pages.includes(k)).map(([, t]) => t).join(', ')),
        h('td', { class: 'actions' }, u.principal ? h('span', { class: 'aide' }, 'Compte principal') : u.nom !== D.moi.nom && [h('button', { class: 'lien', 'aria-label': 'Modifier ' + u.nom, onclick: () => editerUtilisateur(u) }, 'Modifier'), ' ',
          h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + u.nom, onclick: () => boite(`Supprimer ${u.nom} ?`, h('p', {}, 'Ce compte ne pourra plus se connecter, et sa session se ferme aussitôt. Ses modifications restent dans l\'historique.'), 'Supprimer', async () => { await api('utilisateur/supprimer', { nom: u.nom }); avis('Utilisateur supprimé'); dessiner(); }, true) }, 'Supprimer')])))))))).catch(e => s.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    return [pagesAdmin(), s];
  }
};
const ROLES = { lecture: ['Lecture seule', 'Voit les pages choisies, sans rien pouvoir modifier.'], ecriture: ['Lecture et écriture', 'Voit et modifie les pages choisies.'], admin: ['Administrateur', 'Accès complet. Gère aussi les utilisateurs, la liste des serveurs, la liaison DHCP et l\'enregistrement des sites demandés.'] };
const PAGES = [...ONGLETS.slice(0, -1).flatMap(o => o[0] === 'stats' ? [o, ['sites', 'Sites demandés']] : [o]), ['serveurs', 'Serveurs']];
const AIDES = { sites: 'Montre la navigation des utilisateurs, dans Statistiques.', historique: 'Liste les modifications de toutes les pages. Comparer demande aussi Noms locaux, Résolution inverse, Blacklist, Redirections et Réseaux autorisés.' };
function editerUtilisateur(u) {
  const v = u || { nom: '', role: 'lecture', pages: PAGES.map(p => p[0]).filter(p => p !== 'sites') };
  const pages = h('fieldset', { hidden: v.role === 'admin' }, h('legend', {}, 'Pages'), h('div', { class: 'grille-pages' }, PAGES.map(([k, t]) => h('label', { class: 'case' }, h('input', { type: 'checkbox', name: 'u-page', value: k, checked: v.pages.includes(k) }), h('span', {}, t, AIDES[k] && h('span', { class: 'aide' }, h('br'), AIDES[k]))))));
  boite(u ? 'Modifier ' + u.nom : 'Ajouter un utilisateur', [champ('u-nom', 'Nom', v.nom, 'Lettres sans accent, chiffres, point et tiret.'),
    h('label', { for: 'u-mdp' }, 'Mot de passe'), h('input', { type: 'password', id: 'u-mdp', autocomplete: 'new-password' }), h('div', { class: 'aide' }, u ? 'Laissez vide pour le garder. Le changer ferme les sessions de cet utilisateur.' : '12 caractères au minimum. L\'utilisateur pourra le changer lui-même.'),
    h('fieldset', {}, h('legend', {}, 'Droits'), Object.entries(ROLES).map(([k, [t, aide]]) => h('label', { class: 'case' }, h('input', { type: 'radio', name: 'u-role', value: k, checked: k === v.role, onchange: () => { pages.hidden = k === 'admin'; } }), h('span', {}, t, h('span', { class: 'aide' }, h('br'), aide))))), pages
  ], u ? 'Enregistrer' : 'Ajouter', async b => {
    b.disabled = true;
    try {
      await api('utilisateur', { ancien: u && u.nom, nom: $('#u-nom').value, mot_de_passe: $('#u-mdp').value, role: $('input[name=u-role]:checked').value, pages: [...document.querySelectorAll('input[name=u-page]:checked')].map(x => x.value) });
      avis(u ? 'Utilisateur modifié' : 'Utilisateur ajouté'); dessiner();
    } finally { b.disabled = false; }
  });
}

const contenu = c => `${pl(c[0], 'nom', 'noms')}, ${pl(c[1], 'blocage', 'blocages')}, ${pl(c[2], 'redirection', 'redirections')} et ${pl(c[3], 'réseau', 'réseaux')}`;
function aller(k) { onglet = k; filtre = ''; history.replaceState(null, '', '#' + k); dessiner(); }
function dessiner() {
  if (!ouverte(onglet)) onglet = (ONGLETS.find(([k]) => ouverte(k)) || ['noms'])[0];
  $('#compte').textContent = D.moi.nom;
  document.body.dataset.onglet = onglet;      // donne sa couleur a la rubrique
  $('#etat-serveurs').replaceChildren(...D.serveurs.map(s => h('span', { class: 'serveur' + (!s.ok ? ' ko' : D.ecart ? ' ecart' : ''), title: s.erreur }, h('b', {}, s.nom), s.ok ? (D.ecart ? 'différent' : 'à jour') : 'injoignable')));
  // Barre construite une seule fois, pour ne pas perdre le focus du clavier
  if (!$('#onglets').childElementCount) $('#onglets').append(...ONGLETS.map(([k, t]) => h('button', { 'data-onglet': k, onclick: () => aller(k) }, t)));
  for (const b of $('#onglets').children) b.hidden = !ouverte(b.dataset.onglet);
  for (const b of $('#onglets').children) b.dataset.onglet === parent(onglet) ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
  const ko = D.serveurs.filter(s => !s.ok), e = D.ecart;
  $('#ecart').replaceChildren(
    ...ko.map(s => h('div', { class: 'bandeau carte' }, h('h2', {}, `${s.nom} est injoignable`), h('span', {}, s.erreur + '. Les modifications s\'appliqueront seulement aux autres serveurs.'))),
    ...(e ? [h('div', { class: 'bandeau carte' }, h('h2', {}, `${e.serveurs[0]} et ${e.serveurs[1]} n'ont pas le même contenu`), !e.contenu ? h('span', {}, 'Un administrateur doit choisir la version à garder.') : [h('p', {}, `${peut(...CONTENU) ? 'Choisissez la version à garder avant toute modification. ' : ''}${e.serveurs[0]} contient ${contenu(e.contenu[0])} ; ${e.serveurs[1]}, ${contenu(e.contenu[1])}. En vert, ce qui n'est que sur ${e.serveurs[1]}. En rouge, ce qui n'est que sur ${e.serveurs[0]}.`), diff(e.diff),
      peut(...CONTENU) && h('div', { class: 'barre' }, e.serveurs.map((n, i) => h('button', { onclick: () => confirmer(`Garder la version de ${n} ?`, `${n} contient ${contenu(e.contenu[i])}. Cette version remplacera celle des autres serveurs, qui reste dans l'historique.`, `Garder ${n}`, 'synchroniser', { source: n }, 'Serveurs synchronisés') }, `Garder la version de ${n}`)))])] : []));
  const lisible = D.serveurs.some(s => s.ok) || ['serveurs', 'historique', 'utilisateurs', 'acces'].includes(onglet);
  $('#vue').replaceChildren(...[lisible ? VUES[onglet]() : h('p', { class: 'vide' }, 'Aucun serveur joignable. ' + (admin() ? 'L\'onglet Administration donne la commande à lancer sur chacun.' : 'Prévenez un administrateur.'))].flat().filter(Boolean));
}
async function charger() {
  D = await api('tout'); jeton = D.jeton;
  $('#connexion').hidden = true; $('#appli').hidden = false;
  dessiner();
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
$('#recharger').addEventListener('click', async e => { const b = e.target; b.disabled = true; try { await charger(); verifierAgents(); avis('Serveurs relus'); } catch (x) { avis(x.message, true); } b.disabled = false; });
$('#compte').addEventListener('click', changerMdp);
$('#utilisateur').value = (() => { try { return localStorage.getItem('utilisateur'); } catch { return ''; } })() || 'admin';
$('#sortir').addEventListener('click', async () => { try { await api('deconnexion', {}); } catch { } location.reload(); });
if (VUES[location.hash.slice(1)]) onglet = location.hash.slice(1);
charger().then(verifierAgents).catch(e => { if (e.message !== 'Reconnectez-vous') { montrerConnexion(); $('#cx-erreur').textContent = e.message; } });
