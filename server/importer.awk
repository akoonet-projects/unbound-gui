# Extrait de unbound.conf les redirections et les reseaux autorises.
# Variables : zones, reseaux (fichiers a ecrire). Sortie : unbound.conf avec
# ces lignes mises en commentaire. Deux passes : la premiere repere les blocs
# simples, la seconde ecrit. Tout ce qui sort de l'ordinaire est laisse en place.
function net(s) { sub(/[ \t]*#.*$/, "", s); gsub(/^[ \t]+|[ \t\r]+$/, "", s); return s }
function valeur(s) { sub(/^[^:]*:[ \t]*/, "", s); gsub(/"/, "", s); return s }
function nomcle(s) { s = tolower(s); sub(/\.$/, "", s); return s }
function clore() {
  if (bloc && simple && nom != "" && nadr > 0 && !(nom in vues)) { ok[bloc] = 1; vues[nom] = 1; noms[++nz] = nom; adr[nom] = adrs; sec[nom] = premier }
  bloc = 0
}
FNR == 1 { passe++; if (passe == 2) clore(); bloc = 0; section = "server"; }
{
  t = net($0)
  if (t ~ /^(server|forward-zone|stub-zone|remote-control|auth-zone|view|python|dynlib|cachedb|redis|dnscrypt|dnstap|rpz|ipset):$/) {
    if (passe == 1) clore(); else bloc = 0
    section = substr(t, 1, length(t) - 1)
    if (section == "forward-zone") { bloc = FNR; simple = 1; nom = ""; nadr = 0; adrs = ""; premier = "no" }
  } else if (t ~ /^include(-toplevel)?:/) {
    if (passe == 1) clore(); else bloc = 0
    if (section == "forward-zone") section = "?"
  }
}
passe == 1 && bloc && FNR > bloc && t != "" {
  if (t ~ /^name:[ \t]*"?[A-Za-z0-9_][A-Za-z0-9._-]*"?$/ && nom == "") nom = nomcle(valeur(t))
  else if (t ~ /^forward-addr:[ \t]*[0-9A-Fa-f.:]+(@[0-9]+)?$/) { adrs = adrs "  forward-addr: " valeur(t) "\n"; nadr++ }
  else if (t ~ /^forward-first:[ \t]*(yes|no)$/) premier = valeur(t)
  else simple = 0
}
passe == 2 {
  if (bloc && (bloc in ok) && t != "") { print "#unbound-gui# " $0; next }
  if (section == "server" && t ~ /^access-control:[ \t]*[0-9A-Fa-f.:]+(\/[0-9]+)?[ \t]+[a-z_]+$/) {
    lib = $0; if (sub(/^[^#]*#[ \t]*/, "", lib)) gsub(/[\r"]/, "", lib); else lib = ""
    v = valeur(t); sub(/[ \t]+/, " ", v)
    acces = acces "  access-control: " v (lib != "" ? "  # " lib : "") "\n"
    print "#unbound-gui# " $0; next
  }
  if (section == "server" && t ~ /^(domain-insecure|private-domain):/ && (nomcle(valeur(t)) in vues)) {
    m = t; sub(/:.*/, "", m)
    drap = drap "  " m ": \"" nomcle(valeur(t)) "\"\n"
    print "#unbound-gui# " $0; next
  }
  print
}
END {
  printf "server:\n%s", drap > zones
  for (i = 1; i <= nz; i++) {
    printf "forward-zone:\n  name: \"%s\"\n%s", noms[i], adr[noms[i]] > zones
    if (sec[noms[i]] == "yes") print "  forward-first: yes" > zones
  }
  printf "server:\n%s", acces > reseaux
}
