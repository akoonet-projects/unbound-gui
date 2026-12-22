# unbound-gui

[Français](README.md) · **English**

A web interface to manage several Unbound DNS servers at once: local names, domain blocking, zone forwarding, allowed networks and statistics. The interface itself is in French.

![Local names](docs/screenshots/noms-locaux.png)

## Features

- **Local names**: search, add, edit and delete entries in `a-records.conf`, grouped by domain. Your comments are kept and likely typos are flagged.
- **Reverse lookups**: find a name from an IP address.
- **Devices** (optional): connect your DHCP server to see the devices on the network, name them in the statistics and spot address conflicts.
- **Blacklist**: block a domain by hand, subscribe to lists updated every night, add exceptions.
- **Forwarding**: send an internal domain, or the reverse lookups of a network, to your own DNS servers.
- **Allowed networks**: choose who may query your servers. The interface refuses to lock everyone out or to open the DNS to the whole Internet.
- **Statistics**: queries, cache, failures and query types over 24 hours, 7 or 30 days, with an endpoint for Prometheus or Zabbix.
- **Requested sites** (off by default): the most requested and most blocked sites, with or without per-device detail.
- **Test a name**: see what each server answers and which rule blocks a name.
- **Synchronisation**: if the servers differ, the interface shows the difference and asks which version to keep.
- **History**: compare and restore an earlier version.

Every change goes through `unbound-checkconf`. If Unbound rejects it or fails to reload, the previous version is put back.

![Statistics](docs/screenshots/statistiques.png)

## Installation

You need a server with Docker (and Docker Compose), and one or more Unbound servers running Debian or Ubuntu, reachable over SSH.

**1. On the Docker server**

```bash
git clone https://github.com/akoonet-projects/unbound-gui.git
cd unbound-gui
./install.sh
```

The script asks for the addresses of your Unbound servers and a password, starts the interface, then prints the command for step 2.

**2. On each Unbound server, as root**

Back up the configuration first:

```bash
cp -a /etc/unbound /root/unbound.backup
```

Then paste the command printed by `install.sh`, also shown in the Serveurs tab. It looks like this:

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup.sh | bash -s -- "ssh-ed25519 AAAA... unbound-gui" 192.168.1.10
```

Forwards and networks already in `unbound.conf` are taken over by the interface. The script checks that Unbound applies exactly the same rules before and after; otherwise it puts everything back. Special cases, such as an encrypted (TLS) forward, stay in `unbound.conf`.

If that server cannot reach GitHub, copy the `server/` folder to it and run `bash server/setup.sh` with the same two arguments.

**3. Open the interface**: `http://DOCKER_SERVER_IP:8053`

## Adding a server

1. Install Unbound and SSH on the new server: `apt install unbound openssh-server curl`.
2. In the Serveurs tab, click « Ajouter un serveur ».
3. Choose its settings, then run the command shown as root:

| Choice | Result |
|---|---|
| **Copier ceux de…** (copy those of an existing server) | For a new server. It receives everything: `unbound.conf`, included files, names, blocks, forwards and networks. Listening addresses are replaced with its own. |
| **Garder ceux de ce serveur** (keep its own) | For a server that is already configured. Then keep the version of an **existing** server to send it names, blocks, forwards and networks. |

About the copy:

- The previous configuration is saved in `/root/unbound.avant-gui-DATE`. If Unbound rejects the new settings, it is put back.
- The command is valid for 30 minutes and contains a hash that guarantees what is received. The new server must be able to reach the interface.
- Keys and certificates (`*.key`, `*.pem`) are not copied. If your settings use them, install them on the new server first, outside `/etc/unbound` or in the same place.
- The agent of the copied server must be up to date (2026.12.3 or later).

## Connecting a DHCP server

Optional, for **ISC dhcpd**, IPv4 and IPv6 (`dhcpd.conf` and `dhcpd6.conf`). The interface reads its configuration and leases, **and cannot change them**:

1. In the Appareils tab, click « Relier un serveur DHCP » and enter its address.
2. Run the command shown, as root, on the DHCP server.

You get:

- the list of reservations and current leases, with a button to create a local name;
- device names in the statistics;
- warnings: a reserved address that is also inside a dynamic range, a local name pointing to a dynamic address, a DNS server announced by DHCP but not managed here, or the reverse.

The device list is read each time it is shown and is not stored by the interface. Secrets in the DHCP configuration are masked before being sent. A device's IPv6 addresses are attached to its IPv4 address through its MAC address, when its DHCPv6 identifier contains it. Devices that pick their own IPv6 address (SLAAC) are not listed.

![Devices](docs/screenshots/appareils.png)

To remove the agent from the DHCP server:

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup-dhcp.sh | bash -s -- --uninstall
```

## Updating

```bash
cd unbound-gui
git pull
./install.sh
```

Your settings (`.env`) and data are kept. Then run the step 2 command again if the interface shows « Agent à mettre à jour ».

## Settings

In `.env`, then `docker compose up -d` to apply them:

| Setting | Purpose |
|---|---|
| `SERVEURS` | servers at first start; afterwards they are managed in the Serveurs tab. `name=address`, separated by commas (`name=address@port` if SSH is not on port 22) |
| `PORT_WEB` | port of the interface, 8053 by default |
| `IP_DOCKER` | address of the Docker server, the only one allowed to use the SSH key |
| `HEURE_LISTES` | hour at which lists are updated, 0 to 23 |
| `MESURE_MINUTES` | minutes between two statistics readings, 5 by default, 0 to turn them off |
| `JETON_METRIQUES` | token that enables and protects `/metrics`; empty by default |
| `HTTPS` | `oui` if access is only over HTTPS, behind a proxy |

## Requested sites and privacy

This feature is set at the bottom of the Statistiques tab:

| Mode | What is recorded |
|---|---|
| Désactivé (default) | Nothing. Choosing this mode erases what was recorded. |
| Sites seulement | Requested sites, without device addresses: these never leave the Unbound server. |
| Sites et appareils | Sites requested by each IP address. |

An option adds the **country of the servers**: the interface asks your DNS for the IPv4 address of each site, then looks up its country in a database downloaded every month ([ip-location-db](https://github.com/sapics/ip-location-db), public domain). No site is sent to a geolocation service. It is the country where the address is registered: large global services often show as the United States even when they answer from elsewhere.

Data is counted per hour and kept for 7 days, adjustable from 1 to 30. Nothing from before activation is read.

The feature relies on Unbound's log, which must contain replies. In the `server:` section of `unbound.conf`:

```
log-replies: yes
```

That log exists on each server independently of the interface: turning the feature off here does not stop it.

**This data shows what people browse.** Tell them and, at work, check your legal obligations (GDPR).

![Requested sites](docs/screenshots/sites.png)

## Root servers

The Serveurs tab shows the date of each server's root server list (`root.hints`) and can update it, on demand or every month. It comes from [InterNIC](https://www.internic.net/domain/named.root), is checked, then loaded by Unbound; if rejected, the previous one is put back. If `root-hints` is not set, Unbound uses its built-in list and there is nothing to do.

## Prometheus, Grafana and Zabbix

Put a long random value in `JETON_METRIQUES`, then in Prometheus:

```yaml
scrape_configs:
  - job_name: unbound
    scrape_interval: 5m
    static_configs:
      - targets: ["DOCKER_SERVER_IP:8053"]
    authorization:
      credentials: YOUR_TOKEN
```

In Zabbix, use an HTTP agent item on `/metrics` with the header `Authorization: Bearer YOUR_TOKEN`. Values change every `MESURE_MINUTES`.

## Password

Change it in the Serveurs tab. If you forget it, on the Docker server:

```bash
docker compose exec unbound-gui python app.py motdepasse
```

Only a hash (scrypt) is kept, in the `donnees` volume: the password is neither in `.env` nor in the container's environment. Changing it closes all other sessions.

## Screenshots

| Blacklist | Test a name |
|---|---|
| ![Blacklist](docs/screenshots/blacklist.png) | ![Test a name](docs/screenshots/tester.png) |
| **Forwarding** | **Allowed networks** |
| ![Forwarding](docs/screenshots/redirections.png) | ![Allowed networks](docs/screenshots/reseaux.png) |
| **Servers that differ** | **Connecting a server** |
| ![Difference](docs/screenshots/ecart.png) | ![Servers](docs/screenshots/serveurs.png) |

## What is installed on the Unbound servers

| Item | Purpose |
|---|---|
| `/usr/local/sbin/unbound-gui-agent` | reads the statistics and Unbound's log, reads and applies the five files below, and updates `root.hints` on request |
| `unboundgui` account | no password, restricted to the agent |
| `/etc/unbound/a-records.conf` | local names and reverse lookups; left as is if it exists |
| `/etc/unbound/blacklist/gestion-manuel.conf` | manual blocks and exceptions |
| `/etc/unbound/blacklist/gestion-listes.conf` | automatic lists |
| `/etc/unbound/gestion/zones.conf` | zone forwards |
| `/etc/unbound/gestion/reseaux.conf` | allowed networks |
| `/var/backups/unbound-gui/` | the last 20 versions |

The required `include` lines are added at the end of `unbound.conf`; the original is copied to `unbound.conf.avant-gui`. Lines taken over by the interface are commented out there with the prefix `#unbound-gui#`.

## Security

- **Do not expose the interface to the Internet**: whoever gets in controls your DNS. For HTTPS, put it behind a proxy.
- The SSH key allows only three actions: read Unbound's configuration (without keys), read the status, statistics and Unbound's log, and apply a checked change.
- The `donnees` volume holds the private SSH key, and `.env` may hold `JETON_METRIQUES`: do not share them. Whoever administers Docker on that server also controls the interface.

## Troubleshooting

| Message | Fix |
|---|---|
| Clé SSH refusée (SSH key refused) | Run the step 2 command again. Check `AllowUsers` in `sshd_config` and the `IP_DOCKER` value. |
| Connection failure | Allow SSH from the Docker server to the Unbound server, firewalls included. |
| `unbound-control` does not answer | Add the `remote-control` block printed by the script, then restart Unbound. |
| « PAS DE RÉPONSE » (no answer) or REFUSED in Tester un nom | Allow the Docker server's address in the Réseaux autorisés tab. |
| No statistics by type | Add `extended-statistics: yes` to `unbound.conf`. |
| Too many SSH connections in your logs | Raise `MESURE_MINUTES`: each reading opens one connection. |

For other errors: `docker compose logs`.

## Uninstalling

On each Unbound server, as root:

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup.sh | bash -s -- --uninstall
```

Your names, blocks, forwards and networks stay active. On the Docker server: `docker compose down -v` (also deletes the history and the key).
