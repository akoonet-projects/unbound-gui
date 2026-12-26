#!/bin/bash
# Relie un serveur Unbound a keabound-gui. En root :
#   setup.sh "ssh-ed25519 AAAA... keabound-gui" [IP du serveur Docker]
#            [adresse du modele, empreinte, adresse de ce serveur]
#   setup.sh --uninstall
# La commande exacte est affichee dans l'interface, page Reglages, Serveurs.
# Peut etre relance sans danger (mise a jour de l'agent).
set -euo pipefail
umask 022

# Seulement pour la commande affichee par les versions 2026.12.4 et precedentes
BRUT=https://raw.githubusercontent.com/akoonet-projects/keabound-gui/main/server
CONF=/etc/unbound/unbound.conf
AGENT=/usr/local/sbin/keabound-gui-agent
MAISON=/var/lib/keabound-gui

stop() { echo "ERREUR : $1" >&2; exit 1; }

# Une session SSH a peine fermee peut laisser un processus, qui bloquerait userdel
supprimer_compte() {
  id "$1" >/dev/null 2>&1 || return 0
  loginctl terminate-user "$1" >/dev/null 2>&1 || true
  for _ in 1 2 3 4 5; do
    userdel "$1" 2>/dev/null && return 0
    pkill -KILL -u "$1" 2>/dev/null || true
    sleep 1
  done
  userdel "$1" || stop "compte $1 impossible a supprimer"
}

desinstaller() {
  rm -f /etc/sudoers.d/keabound-gui "$AGENT" /etc/sudoers.d/unbound-gui /usr/local/sbin/unbound-gui-agent
  supprimer_compte keaboundgui; supprimer_compte unboundgui
  rm -rf "$MAISON" /var/lib/unbound-gui || true
  echo "Agent et cle retires. La configuration d'Unbound et les blocages restent en place."
}

ajouter_a_la_conf() {   # $1 = texte ; remet le fichier en etat si Unbound le refuse
  local copie
  copie=$(mktemp); cp -p "$CONF" "$copie"
  [ -f "$CONF.avant-gui" ] || cp -p "$CONF" "$CONF.avant-gui"
  printf '\n# Ajoute par keabound-gui\n%s\n' "$1" >> "$CONF"
  if ! unbound-checkconf >/dev/null; then
    cp -p "$copie" "$CONF"; rm -f "$copie"; stop "ajout refuse par Unbound, unbound.conf remis en etat"
  fi
  rm -f "$copie"
}

# Ce qu'Unbound applique vraiment : reseaux autorises, redirections, zones sans DNSSEC
photo() {
  unbound-checkconf -o access-control | sort -u
  unbound-control list_forwards | sort
  unbound-control list_insecure | sort
}

# Deplace les redirections et reseaux de unbound.conf vers les fichiers geres.
# Rien ne doit changer pour Unbound : sinon, tout est remis comme avant.
importer() {
  local dossier=/etc/unbound/gestion copie neuf avant n
  if [ -f $dossier/zones.conf ] && [ -f $dossier/reseaux.conf ]; then return 0; fi
  install -d -m 755 $dossier
  unbound-control reload >/dev/null; sleep 1
  avant=$(photo); copie=$(mktemp); neuf=$(mktemp); cp -p "$CONF" "$copie"
  if awk -v zones=$dossier/zones.conf -v reseaux=$dossier/reseaux.conf -f "$1" "$CONF" "$CONF" > "$neuf" && [ -s "$neuf" ]; then
    [ -f "$CONF.avant-gui" ] || cp -p "$CONF" "$CONF.avant-gui"
    cat "$neuf" > "$CONF"
    printf '\n# Ajoute par keabound-gui\ninclude: "/etc/unbound/gestion/*.conf"\n' >> "$CONF"
    chmod 644 $dossier/*.conf
    if unbound-checkconf >/dev/null 2>&1 && unbound-control reload >/dev/null && sleep 1 && [ "$(photo)" = "$avant" ]; then
      n=$(grep -c '^forward-zone:' $dossier/zones.conf || true)
      echo "Repris de unbound.conf : $n redirection(s), $(grep -c 'access-control:' $dossier/reseaux.conf || true) reseau(x)."
      rm -f "$copie" "$neuf"; return 0
    fi
  fi
  cat "$copie" > "$CONF"; rm -f "$copie" "$neuf"
  printf 'server:\n' > $dossier/zones.conf; printf 'server:\n' > $dossier/reseaux.conf; chmod 644 $dossier/*.conf
  ajouter_a_la_conf 'include: "/etc/unbound/gestion/*.conf"'
  echo "Redirections et reseaux de unbound.conf laisses en place : leur reprise aurait change le comportement d'Unbound."
}

# ---------- reprise des reglages d'un autre serveur (facultatif) ----------

relancer() {
  if [ -d /run/systemd/system ]; then
    systemctl restart unbound || return 1
  else
    if [ -s /run/unbound.pid ]; then kill "$(cat /run/unbound.pid)" 2>/dev/null || true; else pkill -x unbound || true; fi
    sleep 1; unbound -c "$CONF" || return 1
  fi
  for _ in 1 2 3 4 5 6 7 8 9 10; do unbound-control status >/dev/null 2>&1 && return 0; sleep 0.5; done
  return 1
}

# Adresse de ce serveur dans le meme reseau que $1 ; vide s'il n'y en a pas
adresse_locale() {
  local r src dev
  r=$(ip -o route get "$1" 2>/dev/null | head -1) || return 0
  case "$r" in
    local\ *) echo "$1"; return 0 ;;
    *\ via\ *|"") return 0 ;;
  esac
  src=$(sed -n 's/.* src \([^ ]*\).*/\1/p' <<<"$r"); dev=$(sed -n 's/.* dev \([^ ]*\).*/\1/p' <<<"$r")
  # IPv6 : pas d'adresse temporaire, elle change regulierement
  if [[ "$src" == *:* ]] && [[ "$(ip -6 -o addr show dev "$dev" temporary 2>/dev/null)" == *" $src/"* ]]; then
    src=$(ip -6 -o addr show dev "$dev" scope global -temporary 2>/dev/null | sed -n 's/.* inet6 \([^/]*\).*/\1/p' | head -1)
  fi
  echo "$src"
}

# Remplace les adresses d'ecoute de l'autre serveur par celles de celui-ci
adapter_adresses() {
  local principale="$1" a n motif avant apres f
  local -a fichiers; mapfile -t fichiers < <(find /etc/unbound -type f -name '*.conf')
  ecoutes() { grep -hoE '^[[:space:]]*(outgoing-)?interface:[[:space:]]*"?[0-9A-Fa-f.:]*[.:][0-9A-Fa-f.:]*' "${fichiers[@]}" | sed 's/.*interface:[[:space:]]*"*//' | sort -u | grep -vE '^(127\..*|::1|0\.0\.0\.0|::0?)$' || true; }
  avant=$(ecoutes)
  for a in $avant; do
    n=$(adresse_locale "$a")
    if [ -z "$n" ] && [ -n "$principale" ] && { [[ "$a" == *:* && "$principale" == *:* ]] || [[ "$a" != *:* && "$principale" != *:* ]]; } && [ "$(adresse_locale "$principale")" = "$principale" ]; then n=$principale; fi
    motif=${a//./\\.}
    if [ -n "$n" ]; then
      [ "$n" = "$a" ] || echo "  Ecoute : $a remplacee par $n"
      sed -i -E "s/^([[:space:]]*(outgoing-)?interface:[[:space:]]*\"?)$motif([\"@[:space:]]|\$)/\\1$n\\3/" "${fichiers[@]}"
    else
      echo "  Ecoute : $a retiree, ce serveur n'a pas d'adresse dans ce reseau"
      sed -i -E "s/^([[:space:]]*(outgoing-)?interface:[[:space:]]*\"?$motif([\"@[:space:]].*)?)\$/#unbound-gui# \\1/" "${fichiers[@]}"
    fi
  done
  for f in "${fichiers[@]}"; do         # deux adresses peuvent etre devenues la meme
    n=$(awk '/^[ \t]*(outgoing-)?interface:/ { k = $1 $2; if (k in vu) next; vu[k] = 1 } { print }' "$f"; echo x); printf '%s' "${n%x}" > "$f"
  done
  apres=$(ecoutes)
  [ -z "$avant" ] || [ -n "$apres" ]
}

copier_modele() {
  local url="$1" somme="$2" adresse="$3" tmp liste sauvegarde motif=""
  [[ "$url" =~ ^http://[][A-Za-z0-9.:-]+/modele/[A-Za-z0-9_-]+$ ]] || stop "adresse du modele invalide"
  [[ "$somme" =~ ^[0-9a-f]{64}$ ]] || stop "empreinte du modele invalide"
  [[ -z "$adresse" || "$adresse" =~ ^[0-9a-fA-F.:]+$ ]] || adresse=""
  tmp=$(mktemp)
  if command -v curl >/dev/null; then curl -fsS --max-time 60 "$url" -o "$tmp" || true; else wget -qO "$tmp" -T 60 "$url" || true; fi
  [ -s "$tmp" ] || { rm -f "$tmp"; stop "reglages non recus : la commande est valable 30 minutes, et ce serveur doit joindre l'interface ($url)"; }
  [ "$(sha256sum < "$tmp" | cut -d' ' -f1)" = "$somme" ] || { rm -f "$tmp"; stop "les reglages recus ne correspondent pas a l'empreinte : rien n'a ete change"; }
  if grep -qv '^[-h]' <<<"$(tar -tvzf "$tmp" 2>/dev/null || true)"; then rm -f "$tmp"; stop "contenu du modele inattendu : rien n'a ete change"; fi
  liste=$(tar -tzf "$tmp" 2>/dev/null || true)
  if grep -qvE '^[A-Za-z0-9_./-]+\.(conf|hints)$' <<<"$liste" || grep -qE '(^|/)\.\.(/|$)|^/' <<<"$liste" || ! grep -qx 'unbound.conf' <<<"$liste"; then
    rm -f "$tmp"; stop "contenu du modele inattendu : rien n'a ete change"
  fi
  sauvegarde="/root/unbound.avant-gui-$(date +%Y%m%d-%H%M%S)"
  cp -a /etc/unbound "$sauvegarde"
  echo "Configuration actuelle sauvegardee dans $sauvegarde"
  find /etc/unbound \( -type f -o -type l \) -name '*.conf' -delete
  tar -C /etc/unbound --no-same-owner --no-same-permissions -xzf "$tmp"; rm -f "$tmp"
  if ! adapter_adresses "$adresse"; then motif="ce serveur n'a aucune adresse pour remplacer celles du modele"
  elif ! motif=$(unbound-checkconf 2>&1); then motif="Unbound refuse ces reglages : $(tail -2 <<<"$motif" | tr '\n' ' ')"
  elif ! relancer; then motif="Unbound ne demarre pas avec ces reglages (port 53 deja utilise ?)"
  else motif=""; fi
  if [ -n "$motif" ]; then
    find /etc/unbound -mindepth 1 -delete; cp -a "$sauvegarde/." /etc/unbound/
    relancer || true
    stop "$motif. Configuration d'origine remise en place"
  fi
  echo "Reglages copies."
}

installer() {
  local cle="${1:-}" source="${2:-}" ici tmp import opt f
  [[ "$cle" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._@-]+)?$ ]] || stop "cle publique attendue : copiez la commande affichee dans l'interface, page Réglages > Serveurs"
  [[ -z "$source" || "$source" =~ ^[0-9a-fA-F.:]+$ ]] || stop "adresse IP du serveur Docker invalide"

  command -v unbound-checkconf >/dev/null || stop "Unbound n'est pas installe"
  [ -z "${3:-}" ] || copier_modele "$3" "${4:-}" "${5:-}"
  unbound-checkconf >/dev/null || stop "la configuration actuelle d'Unbound est invalide : corrigez-la d'abord"
  unbound-control status >/dev/null 2>&1 || stop "unbound-control ne repond pas. Ajoutez a $CONF puis redemarrez Unbound :
remote-control:
  control-enable: yes
  control-interface: /run/unbound.ctl"
  command -v sshd >/dev/null || [ -x /usr/sbin/sshd ] || stop "le serveur SSH n'est pas installe (apt install openssh-server)"
  if ! command -v sudo >/dev/null; then apt-get update -q && apt-get install -y -q sudo; fi

  # Agent et outil d'import : a cote de ce script (depot clone), sinon telecharges
  tmp=$(mktemp) import=$(mktemp)
  ici="$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd || true)"
  if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "$ici/keabound-gui-agent" ]; then
    cp "$ici/keabound-gui-agent" "$tmp"; cp "$ici/importer.awk" "$import"
  elif command -v curl >/dev/null; then
    { curl -fsSL "$BRUT/keabound-gui-agent" -o "$tmp" && curl -fsSL "$BRUT/importer.awk" -o "$import"; } || stop "telechargement de l'agent impossible"
  else
    { wget -qO "$tmp" "$BRUT/keabound-gui-agent" && wget -qO "$import" "$BRUT/importer.awk"; } || stop "telechargement de l'agent impossible"
  fi
  if [ "$(head -1 "$tmp")" != '#!/bin/bash' ] || ! bash -n "$tmp"; then rm -f "$tmp"; stop "agent telecharge illisible"; fi
  install -m 755 -o root -g root "$tmp" "$AGENT"; rm -f "$tmp"

  # Compte sans mot de passe, limite a l'agent
  id keaboundgui >/dev/null 2>&1 || useradd --system --home-dir "$MAISON" --shell /bin/sh keaboundgui
  usermod -p '*' keaboundgui
  install -d -m 755 -o root -g root "$MAISON" "$MAISON/.ssh"
  # shellcheck disable=SC2016  # SSH_ORIGINAL_COMMAND doit rester tel quel
  opt='restrict,command="sudo -n /usr/local/sbin/keabound-gui-agent \"$SSH_ORIGINAL_COMMAND\""'
  [ -z "$source" ] || opt="from=\"$source\",$opt"
  printf '%s %s\n' "$opt" "$cle" > "$MAISON/.ssh/authorized_keys"
  chmod 644 "$MAISON/.ssh/authorized_keys"
  echo "keaboundgui ALL=(root) NOPASSWD: $AGENT" > /etc/sudoers.d/keabound-gui
  chmod 440 /etc/sudoers.d/keabound-gui
  visudo -cf /etc/sudoers.d/keabound-gui >/dev/null || { rm -f /etc/sudoers.d/keabound-gui; stop "regle sudo refusee"; }

  # Avant la 2026.12.22, l'agent et son compte portaient l'ancien nom. Le compte sert encore, avec la meme cle et le nouvel
  # agent, jusqu'a ce que l'interface soit passee au nouveau : elle demande alors a l'agent de le retirer.
  if id unboundgui >/dev/null 2>&1; then
    # shellcheck disable=SC2016
    printf '#!/bin/bash\nexec %s "$@"\n' "$AGENT" > "$MAISON/ancien-nom"
    install -m 755 -o root -g root "$MAISON/ancien-nom" /usr/local/sbin/unbound-gui-agent; rm -f "$MAISON/ancien-nom"
    install -d -m 755 -o root -g root /var/lib/unbound-gui /var/lib/unbound-gui/.ssh
    sed 's#/keabound-gui-agent#/unbound-gui-agent#' "$MAISON/.ssh/authorized_keys" > /var/lib/unbound-gui/.ssh/authorized_keys
  fi

  # Fichiers geres
  install -d -m 755 /etc/unbound/blacklist
  [ -f /etc/unbound/a-records.conf ] || install -m 644 /dev/null /etc/unbound/a-records.conf
  for f in gestion-manuel gestion-listes; do
    [ -f "/etc/unbound/blacklist/$f.conf" ] || printf 'server:\n' > "/etc/unbound/blacklist/$f.conf"
  done
  if ! grep -rqsE '^[[:space:]]*include(-toplevel)?:.*a-records\.conf' "$CONF" /etc/unbound/unbound.conf.d/; then
    ajouter_a_la_conf $'server:\n  include: "/etc/unbound/a-records.conf"'
  fi
  if ! grep -qE '^[[:space:]]*include(-toplevel)?:.*gestion-\*\.conf' "$CONF"; then
    ajouter_a_la_conf 'include: "/etc/unbound/blacklist/gestion-*.conf"'
  fi
  importer "$import"; rm -f "$import"
  unbound-control reload >/dev/null

  # Ancienne version de l'outil (unbound-ui)
  rm -f /etc/sudoers.d/unbound-ui /usr/local/sbin/unbound-ui-agent
  supprimer_compte unboundui; rm -rf /var/lib/unbound-ui || true

  if grep -qi '^allow\(users\|groups\) ' <<<"$(/usr/sbin/sshd -T 2>/dev/null || true)"; then
    echo "ATTENTION : SSH limite les comptes autorises (AllowUsers ou AllowGroups). Ajoutez-y keaboundgui."
  fi
  [ -n "$source" ] || echo "ATTENTION : sans adresse IP du serveur Docker, la cle de l'interface est acceptee depuis n'importe quelle machine."
  echo "OK : $(hostname) est relie. Cliquez sur « Relire les serveurs » dans l'interface."
}

[ "$(id -u)" = 0 ] || stop "a lancer en root"
case "${1:-}" in
  --uninstall) desinstaller ;;
  *) installer "${@:1:5}" ;;
esac
