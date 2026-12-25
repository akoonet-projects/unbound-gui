"""Listes de blocage proposees dans l'interface. Les adresses et les tailles viennent de leurs auteurs (decembre 2026)."""
HAGEZI = 'https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/{}-onlydomains.txt'

# identifiant -> (groupe, nom, adresse, domaines environ, description)
CATALOGUE = {
    'hagezi-light': ('general', 'HaGeZi Light', HAGEZI.format('light'), 104_000, 'Publicité et pistage, avec très peu de sites gênés.'),
    'hagezi-normal': ('general', 'HaGeZi Normal', HAGEZI.format('multi'), 198_000, 'Publicité, pistage et sites malveillants.'),
    'hagezi-pro': ('general', 'HaGeZi Pro', HAGEZI.format('pro'), 241_000, 'Protection plus large. Celle que son auteur recommande.'),
    'hagezi-pro-plus': ('general', 'HaGeZi Pro++', HAGEZI.format('pro.plus'), 271_000, 'Plus sévère : prévoyez des exceptions.'),
    'oisd-small': ('general', 'OISD small', 'https://small.oisd.nl/unbound', 70_000, 'Publicité surtout, dans une petite liste.'),
    'oisd-big': ('general', 'OISD big', 'https://big.oisd.nl/unbound', 218_000, 'Publicité, pistage et sites malveillants, sans gêner la navigation.'),
    'stevenblack': ('general', 'StevenBlack', 'https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts', 92_000, 'Regroupe plusieurs listes connues, contre la publicité et les sites malveillants.'),
    'red-flag': ('securite', 'red.flag.domains', 'https://dl.red.flag.domains/pihole/red.flag.domains.txt', 25_000, 'Domaines français récents et suspects : hameçonnage, faux sites.'),
    'hagezi-tif': ('securite', 'HaGeZi Threat Intelligence', HAGEZI.format('tif.medium'), 272_000, 'Logiciels malveillants, hameçonnage et arnaques. Version moyenne.'),
    'hagezi-tif-full': ('securite', 'HaGeZi Threat Intelligence, complète', HAGEZI.format('tif'), 866_000, 'La même en version complète, très lourde.'),
    'hagezi-fake': ('securite', 'HaGeZi Fake', HAGEZI.format('fake'), 10_000, 'Fausses boutiques, arnaques et abonnements pièges.'),
    'hagezi-social': ('contenu', 'HaGeZi Social', HAGEZI.format('social'), 8_000, 'Réseaux sociaux : Facebook, Instagram, TikTok, X, Snapchat…'),
    'hagezi-nsfw': ('contenu', 'HaGeZi NSFW', HAGEZI.format('nsfw'), 316_000, 'Sites pour adultes.'),
    'hagezi-gambling': ('contenu', 'HaGeZi Gambling', HAGEZI.format('gambling.medium'), 121_000, 'Jeux d\'argent. Version moyenne.'),
    'hagezi-bypass': ('contenu', 'HaGeZi DoH, VPN, Tor, proxy', HAGEZI.format('doh-vpn-proxy-bypass'), 15_000, 'Services qui permettent de contourner votre DNS.'),
}
