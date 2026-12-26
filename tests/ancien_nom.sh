#!/bin/bash
# Refait dans $1 les scripts de liaison d'avant la 2026.12.22, quand les agents et les comptes portaient l'ancien nom
set -euo pipefail
mkdir -p "$1"
for f in server/*; do sed 's/keabound-gui/unbound-gui/g; s/keaboundgui/unboundgui/g' "$f" > "$1/$(basename "${f/keabound/unbound}")"; done
# Ni le passage d'un nom a l'autre, ni la commande qui le termine
# shellcheck disable=SC2016  # $ANCIEN est cherche tel quel
sed -i '/^  if id unboundgui >/,/^  fi$/d; /^  if id "$ANCIEN" >/,/^  fi$/d' "$1"/setup*.sh
sed -i '/^nettoyer() {$/,/^}$/d; s/^  nettoyer) .*//' "$1"/*-agent
