"""Detection des adresses occupees, par ping. Sans droit particulier : Docker ouvre ces sockets aux programmes ordinaires."""
import errno
import select
import socket
import struct
import time

LOT = 256                                 # au-dela, la table des voisins de Linux deborde


def _somme(p):
    s = sum(struct.unpack(f'!{len(p) // 2}H', p))
    s = (s >> 16) + (s & 0xffff)
    return ~(s + (s >> 16)) & 0xffff


def _paquet(n):
    corps = b'unbound-gui ping'
    p = struct.pack('!BBHHH', 8, 0, 0, 0, n & 0xffff)
    return struct.pack('!BBHHH', 8, 0, _somme(p + corps), 0, n & 0xffff) + corps


def _lot(s, ips, attente):
    """Deux passages : un appareil en veille ne repond souvent qu'au second."""
    reste, vus = set(ips), set()
    for tour in range(2):
        for i in sorted(reste, key=ips.index):
            try:
                s.sendto(_paquet(tour + 1), (i, 0))
            except OSError as e:
                if e.errno in (errno.EPERM, errno.EACCES, errno.ENETUNREACH):
                    raise
            time.sleep(0.002)
        fin = time.monotonic() + attente
        while reste and (d := fin - time.monotonic()) > 0 and select.select([s], [], [], d)[0]:
            try:
                p, (qui, _) = s.recvfrom(1024)
            except OSError:
                continue
            if p[:1] == b'\0' and qui in reste:      # 0 : reponse a un ping
                reste.discard(qui)
                vus.add(qui)
    return vus


def detecter(ips, attente=1.2):
    """-> les adresses IPv4 qui repondent. PermissionError si le systeme refuse le ping."""
    vus = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP) as s:
        for k in range(0, len(ips), LOT):
            vus |= _lot(s, ips[k:k + LOT], attente)
    return vus
