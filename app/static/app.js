'use strict';
const $ = s => document.querySelector(s);
let D = null, jeton = '', onglet = 'noms', filtre = '', brouillon = null, essai = '';
const ONGLETS = [['noms', 'Noms locaux'], ['inverse', 'Résolution inverse'], ['blacklist', 'Blacklist'], ['tester', 'Tester un nom'], ['fichier', 'Fichier'], ['historique', 'Historique'], ['serveurs', 'Serveurs']];

function h(tag, attrs = {}, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (['value', 'checked', 'disabled', 'hidden'].includes(k)) e[k] = v;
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
  d.replaceChildren(h('form', {
    onsubmit: async e => { e.preventDefault(); err.textContent = ''; try { await action(b); d.close(); } catch (x) { err.textContent = x.message; } }
  }, h('h2', {}, titre), contenu, err, h('div', { class: 'pied' }, h('button', { type: 'button', onclick: () => d.close() }, 'Annuler'), b)));
  d.showModal();
}
const champ = (id, texte, valeur, aide, mono) => [h('label', { for: id }, texte), h('input', { type: 'text', id, value: valeur || '', class: mono ? 'mono' : '', autocomplete: 'off', spellcheck: 'false' }), aide && h('div', { class: 'aide' }, aide)];
const caseC = (id, texte, coche, aide) => h('label', { class: 'case' }, h('input', { type: 'checkbox', id, checked: coche }), h('span', {}, texte, aide && h('span', { class: 'aide' }, h('br'), aide)));
const mots = s => s.split(/[\s,;]+/).filter(Boolean);

function editerNom(n) {
  const v = n || { nom: '', a: [], aaaa: [], type: 'redirect', inverse: true };
  boite(n ? 'Modifier ' + n.nom : 'Ajouter un nom', [
    champ('f-nom', 'Nom complet', v.nom, 'Exemple : nas.exemple.fr', true),
    champ('f-a', 'Adresse IPv4', v.a.join(' '), null, true),
    champ('f-aaaa', 'Adresse IPv6', v.aaaa.join(' '), 'Pour plusieurs adresses, séparez-les par un espace.', true),
    caseC('f-sous', 'Répondre aussi pour les sous-domaines', !v.type || v.type === 'redirect', 'Type redirect. Décochez pour ne répondre qu\'au nom exact.'),
    caseC('f-inv', 'Créer la résolution inverse', v.inverse, 'Retrouver le nom court à partir de l\'adresse IP.')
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

/* ---------- vues ---------- */
async function copier() {
  try { await navigator.clipboard.writeText(D.commande); avis('Commande copiée'); }
  catch { getSelection().selectAllChildren($('.retour')); avis('Commande sélectionnée : faites Ctrl+C'); } // presse-papiers absent sans HTTPS
}
const recherche = (texte, maj) => h('input', { type: 'search', placeholder: texte, 'aria-label': texte, value: filtre, oninput: e => { filtre = e.target.value; maj(); } });
const garde = (...t) => t.join(' ').toLowerCase().includes(filtre.trim().toLowerCase());
const diff = l => h('pre', { tabindex: 0 }, l.map(x => h('span', { class: /^(---|\+\+\+|@@)/.test(x) ? 'titre' : x[0] === '+' ? 'plus' : x[0] === '-' ? 'moins' : '' }, x || ' ')));

const VUES = {
  noms() {
    const corps = h('tbody');
    const maj = () => {
      const l = D.noms.filter(n => garde(n.nom, ...n.a, ...n.aaaa));
      corps.replaceChildren(...l.map(n => h('tr', {},
        h('td', {}, h('span', { class: 'mono' }, n.nom), n.alertes.map(a => h('span', { class: 'note' }, a)), n.autres.map(a => h('span', { class: 'aide' }, a))),
        h('td', {}, n.a.map(i => h('span', { class: 'mono' }, i))), h('td', {}, n.aaaa.map(i => h('span', { class: 'mono' }, i))),
        h('td', { class: 'actions' }, h('button', { class: 'lien', 'aria-label': 'Modifier ' + n.nom, onclick: () => editerNom(n) }, 'Modifier'),
          h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + n.nom, onclick: () => confirmer(`Supprimer ${n.nom} ?`, 'Le nom ne sera plus déclaré localement : Unbound interrogera le DNS public. Sa résolution inverse est retirée aussi.', 'Supprimer', 'nom/supprimer', { nom: n.nom }, 'Nom supprimé') }, 'Supprimer')))));
      if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 4, class: 'vide' }, D.noms.length ? 'Aucun nom ne correspond à cette recherche.' : 'Aucun nom local.')));
    };
    maj();
    return h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche('Chercher un nom ou une adresse', maj), h('span', { class: 'aide' }, pl(D.noms.length, 'nom', 'noms')), h('button', { class: 'principal fin', onclick: () => editerNom() }, 'Ajouter un nom')),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Nom', 'IPv4', 'IPv6', ''].map(t => h('th', {}, t)))), corps)));
  },
  inverse() {
    const corps = h('tbody');
    const maj = () => {
      const l = D.ptr.filter(p => garde(p.ip, p.nom));
      corps.replaceChildren(...l.map(p => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, p.ip)), h('td', {}, h('span', { class: 'mono' }, p.nom), p.alerte && h('span', { class: 'note' }, 'À vérifier : ' + p.alerte)),
        h('td', { class: 'actions' }, h('button', { class: 'lien', 'aria-label': 'Modifier ' + p.ip, onclick: () => editerPtr({ ip: p.ip, nom: p.nom }) }, 'Modifier'),
          h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + p.ip, onclick: () => confirmer(`Supprimer ${p.ip} → ${p.nom} ?`, 'Cette adresse ne renverra plus ce nom.', 'Supprimer', 'ptr', { ancien: { ip: p.ip, nom: p.nom } }, 'Résolution inverse supprimée') }, 'Supprimer')))));
      if (!l.length) corps.append(h('tr', {}, h('td', { colspan: 3, class: 'vide' }, 'Aucune ligne à afficher.')));
    };
    maj();
    return h('section', { class: 'carte' }, h('div', { class: 'barre' }, recherche('Chercher une adresse ou un nom', maj), h('button', { class: 'principal fin', onclick: () => editerPtr() }, 'Ajouter')),
      h('div', { class: 'table' }, h('table', { class: 'noms' }, h('thead', {}, h('tr', {}, ['Adresse IP', 'Nom renvoyé', ''].map(t => h('th', {}, t)))), corps)));
  },
  blacklist() {
    const liste = (genre, titre, aide, bouton, vide) => {
      const z = h('input', { type: 'text', class: 'mono', placeholder: 'exemple.com', 'aria-label': titre, autocomplete: 'off', spellcheck: 'false' });
      const l = D[genre];
      return h('section', { class: 'carte' }, h('h2', {}, titre), h('p', { class: 'aide' }, aide),
        h('form', { class: 'barre', onsubmit: e => { e.preventDefault(); direct(e.submitter, 'blocage', { liste: genre, ajouter: mots(z.value) }, 'Enregistré'); } }, z, h('button', { class: 'principal' }, bouton)),
        l.length ? h('table', {}, h('tbody', {}, l.map(d => h('tr', {}, h('td', {}, h('span', { class: 'mono' }, d)), h('td', { class: 'actions' }, h('button', { class: 'lien danger', 'aria-label': 'Retirer ' + d, onclick: e => direct(e.target, 'blocage', { liste: genre, retirer: [d] }, d + ' retiré') }, 'Retirer')))))) : h('p', { class: 'aide' }, vide));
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
      h('button', { class: 'fin', disabled: !D.sources.length, onclick: e => direct(e.target, 'sources/actualiser', {}, 'Listes mises à jour') }, 'Mettre à jour maintenant'), h('button', { class: 'principal', onclick: ajouter }, 'S\'abonner à une liste')),
      D.sources.length ? h('div', { class: 'table' }, h('table', {}, h('thead', {}, h('tr', {}, ['Active', 'Liste', 'Domaines', 'Dernière mise à jour', ''].map(t => h('th', {}, t)))), h('tbody', {}, D.sources.map(s => h('tr', {},
        h('td', {}, h('input', { type: 'checkbox', checked: s.active, 'aria-label': 'Activer ' + s.nom, onchange: async e => { const c = e.target; c.disabled = true; try { await agir(null, 'sources', { id: s.id, active: c.checked }, 'Liste ' + (c.checked ? 'activée' : 'désactivée')); } catch (x) { avis(x.message, true); c.checked = !c.checked; c.disabled = false; } } })),
        h('td', {}, s.nom, h('span', { class: 'mono aide' }, s.url)), h('td', {}, nb(s.nombre)), h('td', {}, quand(s.date), s.erreur && h('div', {}, h('span', { class: 'note bloque' }, s.erreur))),
        h('td', { class: 'actions' }, h('button', { class: 'lien danger', 'aria-label': 'Supprimer ' + s.nom, onclick: () => confirmer(`Supprimer la liste ${s.nom} ?`, 'Ses domaines ne seront plus bloqués, sauf s\'ils sont dans une autre liste.', 'Supprimer', 'sources', { id: s.id, supprimer: true }, 'Liste supprimée') }, 'Supprimer'))))))) : h('p', { class: 'vide' }, 'Aucun abonnement. Par exemple red.flag.domains, qui recense des domaines français suspects.'))];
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
          x.origine.genre === 'bloque' && h('button', { class: 'lien', onclick: async e => { await direct(e.target, 'blocage', { liste: 'exceptions', ajouter: [x.nom] }, x.nom + ' autorisé'); } }, 'Ne plus bloquer ce nom'),
          x.origine.genre === 'public' && x.nom.includes('.') && h('button', { class: 'lien danger', onclick: async e => { await direct(e.target, 'blocage', { liste: 'bloques', ajouter: [x.nom] }, x.nom + ' bloqué'); } }, 'Bloquer ce nom')),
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
    return h('section', { class: 'carte' }, h('h2', {}, 'a-records.conf'), h('p', { class: 'aide' }, 'Pour les modifications en masse. Seules les lignes local-zone, local-data, local-data-ptr et les commentaires sont acceptées.'), t,
      h('div', { class: 'pied' }, h('button', { onclick: () => { brouillon = null; dessiner(); } }, 'Annuler les modifications'),
        h('button', { class: 'principal', onclick: async e => { try { await agir(e.target, 'fichier', { texte: t.value, sha: base.sha }, 'Fichier enregistré'); brouillon = null; dessiner(); } catch (x) { avis(x.message, true); } } }, 'Enregistrer sur les serveurs')));
  },
  historique() {
    const s = h('section', { class: 'carte' }, h('p', { class: 'aide' }, 'Lecture…'));
    api('historique').then(l => s.replaceChildren(h('h2', {}, 'Historique'), h('p', { class: 'aide' }, 'Noms locaux, blocages manuels et exceptions. Les listes automatiques ne sont pas concernées par un retour en arrière.'),
      l.length ? h('div', { class: 'table' }, h('table', {}, h('tbody', {}, l.map(v => h('tr', {}, h('td', { class: 'aide' }, quand(v.date)), h('td', {}, v.action, v.resultat.filter(r => !r.ok).map(r => h('div', {}, h('span', { class: 'note' }, `${r.serveur} : ${r.message}`)))),
        h('td', { class: 'actions' }, h('button', { class: 'lien', onclick: () => voir(v) }, 'Comparer et restaurer'))))))) : h('p', { class: 'vide' }, 'Aucune modification pour l\'instant.')))
      .catch(e => s.replaceChildren(h('p', { class: 'erreur' }, e.message)));
    const voir = async v => {
      try {
        const x = await api('historique/' + v.id);
        if (!x.diff.length) return avis('Cette version est identique à la version actuelle');
        boite('Revenir au ' + quand(v.date) + ' ?', [h('p', {}, 'En vert, ce qui sera remis. En rouge, ce qui sera retiré.'), diff(x.diff)], 'Restaurer cette version', b => agir(b, 'historique/' + v.id, {}, 'Version restaurée'));
      } catch (e) { avis(e.message, true); }
    };
    return s;
  },
  serveurs() {
    const z = h('div', { class: 'deux' }, D.serveurs.map(s => h('section', { class: 'carte' }, h('h2', {}, s.nom), h('p', { class: 'aide' }, 'Lecture…'))));
    api('etat').then(l => z.replaceChildren(...l.map((e, i) => h('section', { class: 'carte' }, h('h2', {}, e.nom), h('dl', {}, h('dt', {}, 'Adresse'), h('dd', { class: 'mono' }, D.serveurs[i].adresse),
      e.erreur ? [h('dt', {}, 'Erreur'), h('dd', { class: 'erreur' }, e.erreur)] : [h('dt', {}, 'Unbound'), h('dd', {}, `${e.version}, ${e.actif ? 'en marche' : 'arrêté'}`),
        h('dt', {}, 'Requêtes depuis le rechargement'), h('dd', {}, nb(e.requetes)), h('dt', {}, 'Servies par le cache'), h('dd', {}, e.cache == null ? 'pas encore de requête' : e.cache.toLocaleString('fr-FR') + ' %')]))))).catch(e => avis(e.message, true));
    return [z, h('section', { class: 'carte' }, h('h2', {}, 'Relier un serveur'), h('p', { class: 'aide' }, 'À lancer en root sur chaque serveur Unbound. La commande contient la clé publique de l\'interface, qui n\'est pas secrète.'), h('pre', { tabindex: 0 }, h('span', { class: 'retour' }, D.commande)),
      h('button', { onclick: copier }, 'Copier la commande'))];
  }
};

function dessiner() {
  $('#etat-serveurs').replaceChildren(...D.serveurs.map(s => h('span', { class: 'serveur' + (!s.ok ? ' ko' : D.ecart ? ' ecart' : ''), title: s.erreur }, h('b', {}, s.nom), s.ok ? (D.ecart ? 'différent' : 'à jour') : 'injoignable')));
  // Barre construite une seule fois, pour ne pas perdre le focus du clavier
  if (!$('#onglets').childElementCount) $('#onglets').append(...ONGLETS.map(([k, t]) => h('button', { 'data-onglet': k, onclick: () => { onglet = k; filtre = ''; history.replaceState(null, '', '#' + k); dessiner(); } }, t)));
  for (const b of $('#onglets').children) b.dataset.onglet === onglet ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
  const ko = D.serveurs.filter(s => !s.ok), e = D.ecart;
  $('#ecart').replaceChildren(
    ...ko.map(s => h('div', { class: 'bandeau carte' }, h('h2', {}, `${s.nom} est injoignable`), h('span', {}, s.erreur + '. Les modifications s\'appliqueront seulement aux autres serveurs.'))),
    ...(e ? [h('div', { class: 'bandeau carte' }, h('h2', {}, `${e.serveurs[0]} et ${e.serveurs[1]} n'ont pas le même contenu`), h('p', {}, `Choisissez la version à garder avant toute modification. En vert, ce qui n'est que sur ${e.serveurs[1]}. En rouge, ce qui n'est que sur ${e.serveurs[0]}.`), diff(e.diff),
      h('div', { class: 'barre' }, e.serveurs.map(n => h('button', { onclick: () => confirmer(`Garder la version de ${n} ?`, `Elle remplacera celle des autres serveurs. Leur version actuelle reste dans l'historique.`, `Garder ${n}`, 'synchroniser', { source: n }, 'Serveurs synchronisés') }, `Garder la version de ${n}`))))] : []));
  const lisible = D.serveurs.some(s => s.ok) || onglet === 'serveurs' || onglet === 'historique';
  $('#vue').replaceChildren(...[lisible ? VUES[onglet]() : h('p', { class: 'vide' }, 'Aucun serveur joignable. L\'onglet Serveurs donne la commande à lancer sur chacun.')].flat());
}
async function charger() {
  D = await api('tout'); jeton = D.jeton;
  $('#connexion').hidden = true; $('#appli').hidden = false;
  dessiner();
}
function montrerConnexion() { if ($('#boite').open) $('#boite').close(); $('#appli').hidden = true; $('#connexion').hidden = false; $('#mdp').focus(); }

$('#connexion').addEventListener('submit', async e => {
  e.preventDefault(); $('#cx-erreur').textContent = '';
  try { await api('connexion', { mot_de_passe: $('#mdp').value }); $('#mdp').value = ''; await charger(); } catch (x) { $('#cx-erreur').textContent = x.message; }
});
$('#recharger').addEventListener('click', async e => { const b = e.target; b.disabled = true; try { await charger(); avis('Serveurs relus'); } catch (x) { avis(x.message, true); } b.disabled = false; });
$('#sortir').addEventListener('click', async () => { try { await api('deconnexion', {}); } catch { } montrerConnexion(); });
if (ONGLETS.some(o => '#' + o[0] === location.hash)) onglet = location.hash.slice(1);
charger().catch(e => { if (e.message !== 'Reconnectez-vous') { montrerConnexion(); $('#cx-erreur').textContent = e.message; } });
