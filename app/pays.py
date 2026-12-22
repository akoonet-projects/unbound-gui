"""Pays d'une adresse IPv4, d'apres une base telechargee (aucun service externe interroge)."""
import ipaddress
import re
import socket
from array import array
from bisect import bisect_right

URL = 'https://github.com/sapics/ip-location-db/releases/download/latest/server-country-ipv4.csv'
EMPREINTE = 'https://github.com/sapics/ip-location-db/releases/download/checksum/server-country-ipv4.csv.sha256'
LIGNE = re.compile(r'^(\d+\.\d+\.\d+\.\d+),(\d+\.\d+\.\d+\.\d+),([A-Z]{2})$')


class Base:
    def __init__(self, texte):
        self.debut, self.fin, self.code, codes = array('L'), array('L'), [], {}
        avant = -1
        for l in texte.splitlines():
            if m := LIGNE.match(l):
                a, b = (int.from_bytes(socket.inet_aton(x), 'big') for x in (m[1], m[2]))
                if a <= avant or b < a:
                    raise ValueError('plages mal ordonnées')
                avant = b
                self.debut.append(a)
                self.fin.append(b)
                self.code.append(codes.setdefault(m[3], m[3]))
        if len(self.code) < 1000:
            raise ValueError('base incomplète')

    def pays(self, ip):
        x = ipaddress.IPv4Address(ip)
        if x.is_private or x.is_loopback or x.is_link_local:
            return 'LAN'
        i = bisect_right(self.debut, int(x)) - 1
        return self.code[i] if i >= 0 and int(x) <= self.fin[i] else 'ZZ'
