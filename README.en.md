<img src="app/static/icone.svg" alt="" width="96" height="96">

# Keabound-GUI

[Français](README.md) · **English**

A web interface to manage your **Unbound** DNS and **Kea** DHCP servers: local names, domain blocking, reservations, network plan and statistics. It works with your existing servers. The interface is available in English and French.

*Formerly Unbound-GUI. The container and the data volume keep the name `unbound-gui`: an existing installation has nothing to change.*

![Home](docs/screenshots/en/accueil.png)

## Contents

- [Features](#features)
- [The six pages](#the-six-pages)
- [Disclaimer](#disclaimer)
- [Installation](#installation)
- [Adding a server](#adding-a-server)
- [Connecting a DHCP server](#connecting-a-dhcp-server)
- [Network plan](#network-plan)
- [Name and HTTPS certificate](#name-and-https-certificate)
- [Blocking](#blocking)
- [Updating](#updating)
- [Backup and restore](#backup-and-restore)
- [Settings](#settings)
- [Requested sites and privacy](#requested-sites-and-privacy)
- [Root servers](#root-servers)
- [Prometheus, Grafana and Zabbix](#prometheus-grafana-and-zabbix)
- [Users and passwords](#users-and-passwords)
- [Screenshots](#screenshots)
- [What is installed on the Unbound servers](#what-is-installed-on-the-unbound-servers)
- [Security](#security)
- [Alerts and banning](#alerts-and-banning)
- [Troubleshooting](#troubleshooting)
- [Uninstalling](#uninstalling)
- [License](#license)

## Features

- **Local names**: search, add, edit and delete entries in `a-records.conf`, grouped by domain. Your comments are kept and likely typos are flagged.
- **Reverse lookups**: find a name from its IPv4 and IPv6 addresses.
- **DHCP** (optional): connect your DHCP server, Kea or ISC dhcpd, to see the devices on the network, name them in the statistics and spot address conflicts. With Kea, you also manage reservations, IPv4 and IPv6 ranges, VLANs and a backup server.
- **Blocking pause**: suspend blocking for 5 minutes to 1 hour to check a site. It resumes by itself.
- **Blocking**: block a domain by hand, pick from well-known lists (HaGeZi, OISD, StevenBlack, red.flag.domains) or give the address of another one, add exceptions. Lists are updated every night.
- **Forwarding**: send an internal domain, or the reverse lookups of a network, to your own DNS servers.
- **DNS access**: choose which networks may query your servers, and spot a forgotten VLAN. The interface refuses to lock everyone out or to open the DNS to the whole Internet.
- **Statistics**: queries, cache, failures, DNSSEC and query types over 24 hours, 7 or 30 days, activity by hour and day of the week, with an endpoint for Prometheus or Zabbix.
- **Requested sites** (off by default): the most requested and most blocked sites, with or without per-device detail, and a world map of the servers.
- **Test a name**: see what each server answers and which rule blocks a name.
- **Search**: a single field, at the top, finds a name, an address, a device or a blocked domain.
- **Sorting**: in lists, click a column title to sort, then click again to reverse the order.
- **Synchronisation**: if the servers differ, the interface shows the difference and asks which version to keep.
- **Restart**: restart Unbound on one server, or on all of them one after the other, once the configuration has been checked. Reload or restart the DHCP server.
- **History**: see who changed what, compare and restore an earlier version.
- **HTTPS**: give the interface a name, with a Let's Encrypt certificate renewed automatically, or your own.
- **Devices and addresses**: every address of your networks, device records, newcomers, detection by ping and wake-up.
- **Automatic names**: each DHCP reservation creates its local name, in a separate list.
- **Languages**: English and French. The interface follows your browser, or the language chosen by an administrator.
- **Backup**: download an encrypted file of the interface, to start again on another machine.
- **New versions**: the interface announces each new version, with the command to run.
- **Server updates**: the interface reports the Unbound and DHCP updates offered by each server's repositories, with the command to run.
- **Users**: several accounts, read-only or read and write, with a choice of pages for each.

Every change goes through `unbound-checkconf`. If Unbound rejects it or fails to reload, the previous version is put back.

![Statistics](docs/screenshots/en/statistiques.png)

## The six pages

| Page | What you do there |
|---|---|
| **Home** | See whether everything works and what needs your attention, pause blocking, test a name |
| **Network** | Devices, addresses, networks and DHCP ranges, and who has access to DNS |
| **Names** | Local and automatic names, reverse lookups, forwarding |
| **Blocking** | Lists, your blocked domains, your exceptions and testing a name |
| **Activity** | Statistics, requested sites, history of changes |
| **Settings** | Servers, users, then the interface: HTTPS, language, version, backup |

Each user only sees the pages they have access to.

![Search](docs/screenshots/en/recherche.png)

## Disclaimer

- **Use at your own risk.** This application is provided as is, without any warranty. It changes the configuration of your DNS servers and can change the networks and reservations of your DHCP server: back them up before installing it, and try it on a test server first.
- **Liability.** The author accepts no liability for any bug, service outage, data loss or other damage related to its use.
- **Independent project.** The author is not affiliated with Unbound or with NLnet Labs, which develops it. This project is neither endorsed nor supported by them. Unbound is named only to identify the software that the application manages.
- **Compatibility.** A major version change of Unbound may stop the application from working. Before updating Unbound, check this project's release notes and try the update on a single server.

## Installation

You need a server with Docker (and Docker Compose), and one or more Unbound servers running Debian or Ubuntu, reachable over SSH.

**1. On the Docker server**

```bash
git clone https://github.com/akoonet-projects/keabound-gui.git
cd keabound-gui
./install.sh
```

The script asks for the addresses of your Unbound servers and a password for the `admin` account, starts the interface, then prints the command for step 2. Its messages, like those of the other scripts, are in French; Settings > Servers shows the same command in English.

**2. On each Unbound server, as root**

Back up the configuration first:

```bash
cp -a /etc/unbound /root/unbound.backup
```

Then paste the command printed by `install.sh`, also shown in Settings > Servers. It looks like this:

```bash
d=$(mktemp -d) && curl -fsSo $d/l.tar http://192.168.1.10:8053/liaison.tar && echo "CHECKSUM  $d/l.tar" | sha256sum -c --quiet && tar -xf $d/l.tar -C $d && bash $d/setup.sh "ssh-ed25519 AAAA... unbound-gui" 192.168.1.10
```

It fetches the scripts from your interface, in the version you installed, and verifies their checksum before running them.

Forwards and networks already in `unbound.conf` are taken over by the interface. The script checks that Unbound applies exactly the same rules before and after; otherwise it puts everything back. Special cases, such as an encrypted (TLS) forward, stay in `unbound.conf`.

If that server cannot reach the interface on port 8053, copy the `server/` folder to it and run `bash server/setup.sh` with the same two arguments.

**3. Open the interface**: `http://DOCKER_SERVER_IP:8053`

## Adding a server

1. Install Unbound and SSH on the new server: `apt install unbound openssh-server curl`.
2. In Settings > Servers, click “Add a server”.
3. Choose its settings, then run the command shown as root:

| Choice | Result |
|---|---|
| **Copy those of…** (an existing server) | For a new server. It receives everything: `unbound.conf`, included files, names, blocks, forwards and networks. Listening addresses are replaced with its own. |
| **Keep those of this server** | For a server that is already configured. Then keep the version of an **existing** server to send it names, blocks, forwards and networks. |

About the copy:

- The previous configuration is saved in `/root/unbound.avant-gui-DATE`. If Unbound rejects the new settings, it is put back.
- The command is valid for 30 minutes and contains a hash that guarantees what is received. The new server must be able to reach the interface.
- Keys and certificates (`*.key`, `*.pem`) are not copied. If your settings use them, install them on the new server first, outside `/etc/unbound` or in the same place.
- The agent of the copied server must be up to date (2026.12.3 or later).

## Connecting a DHCP server

Optional, for IPv4 and IPv6:

- **Kea**: reading, and editing reservations, networks and ranges;
- **ISC dhcpd** (`dhcpd.conf` and `dhcpd6.conf`): reading and restarting, without editing.

If both are installed, the agent picks Kea as soon as it is running. To connect your server:

1. In Settings > Servers, click “Connect a DHCP server” and enter its address.
2. Run the command shown, as root, on the DHCP server.

You get:

- the list of reservations and current leases, with a button to create a local name;
- device names in the statistics;
- the Kea version, in Settings > Servers;
- warnings: a reserved address that is also inside a dynamic range, a local name pointing to a dynamic address, a DNS server announced by DHCP but not managed here, or the reverse.

The device list is read each time it is shown and is not stored by the interface. Secrets in the DHCP configuration are masked before being sent. A device's IPv6 addresses are attached to its IPv4 address through its MAC address, when its DHCPv6 identifier contains it. Devices that pick their own IPv6 address (SLAAC) are not listed.

![DHCP](docs/screenshots/en/dhcp.png)

### Watching range usage

The Network > Networks and ranges page shows, for each range, the addresses in use out of the total: current leases and the reservations inside it. From 85%, a warning is displayed, also on the Home page. Very large IPv6 ranges only show the number of addresses in use.

### Managing Kea reservations

In Network > Devices, click a device: its record holds its current addresses and how it gets them.

| Choice | Effect |
|---|---|
| By DHCP, they may change | Nothing is reserved. If there was a reservation, it is deleted from Kea. |
| By DHCP, always the same | Creates or edits the reservation in Kea. |
| Set on the device itself | Just a note: the addresses are kept in the record, nothing changes in DHCP. |

“Reserve”, in the list, opens the same record with the second choice already selected. “Add a reservation” is for a device that is not connected yet, and offers the first free IPv4 and IPv6 addresses of the chosen network. The address may be inside a dynamic range: Kea will not give it to any other device.

![Reservation](docs/screenshots/en/reservation.png)

- The agent only changes what you ask for, in Kea's configuration file. The rest of the file and your comments are kept.
- Kea checks the new configuration before it replaces the old one, then reloads it without stopping. If Kea did stop, the old one would be put back.
- The last 20 versions are kept on the DHCP server, in `/var/backups/keabound-gui-dhcp`.
- In IPv6, a device is recognised by its DUID, or by its MAC address if it sends it.
- Reservations kept in a database or in an included file (`<?include`) cannot be edited here.

### Managing Kea networks, ranges and VLANs

The Network > Networks and ranges page lists the networks served by Kea. An administrator can add, edit or delete them, in IPv4, IPv6 or both: ranges, gateway, DNS servers, domain and lease time. In IPv6, DHCP does not send the gateway: your router announces it to devices. The interface only records it, so as not to offer that address to a device.

![A VLAN's network](docs/screenshots/en/vlan.png)

For each network, say how device requests reach the server:

- **Through a DHCP relay**: the VLAN's firewall or switch forwards the requests. Enter the DHCP server's address there; the form reminds you of it. In IPv6, the server needs a fixed address.
- **Through one of the server's network cards**: the server has a card in this VLAN, for example `eth0.30`, with an address in this network. The interface does not create that card.

Good to know:

- Creating the VLAN on your switches and firewall, and setting up the relay there, is still up to you.
- Check that no other DHCP server already serves this network.
- In IPv6, the gateway is announced by your router, not by DHCP. The router must also tell devices to use DHCPv6 (the "Managed" flag of router advertisements).
- The interface refuses overlapping networks and ranges, and a range containing the gateway, a DNS server or the DHCP server.
- The address of an existing network cannot be changed: add the new one, then delete the old one. Deleting a network also deletes its reservations.

### Reloading or restarting DHCP

Changes made in the interface take effect by themselves. If you edit the DHCP server's files by hand, two actions apply them, in Settings > Servers, “More” menu of the DHCP server:

- **Reload** (Kea only): Kea reads its configuration again without stopping.
- **Restart** (Kea and ISC dhcpd): the service stops and starts again, within a few seconds. If it was stopped, it is started.

The configuration is checked first: if it contains an error, the error is displayed and the server keeps running with the old one. With a backup server, your changes are then copied to it. Restarting requires systemd.

### Adding a backup DHCP server

A second Kea server can continuously copy the leases of the first one. If the main server stops, the backup answers in its place after 30 seconds, with the same addresses. When the main server returns, it retrieves the leases and takes over again by itself.

![The backup has taken over](docs/screenshots/en/secours.png)

You need a second machine with Kea 2.0 or later:

- the same Kea as on the main server: `apt install kea-dhcp4-server`, and `kea-dhcp6-server` if you hand out IPv6 addresses;
- a fixed IP address, and a network card in the same networks as the main server, whatever its name;
- the same time as the main server (NTP): Kea cuts the link beyond one minute of difference;
- TCP ports 8067 (IPv4) and 8068 (IPv6) open between the two servers, in both directions.

Then:

1. In Settings > Servers, click “Add a backup server”.
2. Run the displayed command on that machine, as root.
3. Click “Activate the backup”. If the link cannot be established, everything is put back as it was.
4. If a firewall or a switch relays DHCP, enter both servers there.

Good to know:

- The backup's networks and reservations are replaced by those of the main server. Changes made in the interface then go to both. If one is missing, or if you edit the main server by hand, the interface says so and offers “Copy again now”.
- Each change interrupts DHCP answers for a few seconds. Devices already connected keep their address.
- Kea hook libraries and databases are not copied. The interface refuses a Kea that keeps its leases or reservations in a database.
- The link is encrypted. Each server has its own key, which never leaves it, and only accepts the other one.
- If the network link between the two servers is cut while both are running, each one answers on its own until the link returns. The interface reports it.
- While the main server is down, reservations and networks cannot be edited. If it is lost, “Make it the main server” gives its place to the backup.
- A removed backup no longer answers devices, so that you do not end up with two separate DHCP servers on the same network.

### Removing the agent from the DHCP server

If there is a backup server, remove it in the interface first.

```bash
rm -f /etc/sudoers.d/keaboundgui-dhcp /usr/local/sbin/keabound-gui-dhcp-agent /usr/local/sbin/keabound-gui-kea
userdel keaboundgui-dhcp
rm -rf /var/lib/keabound-gui-dhcp
```

## Network plan

The Network page gathers what the interface knows about each address: DHCP, local names and what you record yourself.

![Address plan](docs/screenshots/en/plan.png)

![Add a non-DHCP network](docs/screenshots/en/reseau-hors-dhcp.png)

![First free address](docs/screenshots/en/adresse-libre.png)

- **Addresses**: one cell per address. Your DHCP networks are already there; “Add a non-DHCP network” records the others, without changing anything in Kea, with their site and VLAN, in IPv4 (/16 at most), IPv6 or both. A purple frame surrounds the name of networks served by DHCP, an orange frame the others. The DNS column says whether each network may query your Unbound servers; click it to change the rule. In IPv6, only known addresses are listed.
- **First free address** opens the record of an available IPv4 address, with a free IPv6 address from the same place, preferably outside the DHCP ranges. You can record them, reserve them in Kea and name them in one go. IPv6 starts at `::10`, because the very first ones are often used by the router.
- **Detect by ping** shows the IPv4 addresses that answer. Those you do not know appear in orange: click them to record them.
- **Devices**: name, vendor, location, notes, first and last seen. The vendor comes from the public IEEE registry, included in the application. Many phones use a random MAC address, which hides it.
- **New devices**: MAC addresses that your DHCP had never seen. Their number is shown in the menu and on the Home page. On the first reading, every device present is considered known.

![New devices](docs/screenshots/en/plan-nouveaux.png)

The interface reads DHCP every 5 minutes. A device whose address is set on the device itself is not in it: find it by ping, or record it with “Device with a static IP”.

Pings are sent by the Docker server, only when you ask. A device that is off, or that blocks ping, is not detected; a firewall between two networks may also stop it. Beyond 1024 addresses, only the 256 shown are tested. A device without a name, location or notes is forgotten 180 days after it was last seen. At work, tell users about this tracking.

### Waking a device

“Wake” sends a Wake-on-LAN signal. The device must accept it, in its BIOS and its system. The signal is sent by whichever of your Unbound or DHCP servers has a network card in the device's network. If none has, it goes through the router, which often rejects it.

### Automatic names

In Names > Local names, below your own names, “Automatic names” creates a name and a reverse lookup for each DHCP reservation. Choose one domain per network: with `home.lan`, the reservation “nas” gives `nas.home.lan`.

![Automatic names](docs/screenshots/en/noms-automatiques.png)

- The list follows reservations: change of address or name, or deletion.
- A name written by hand always wins. Two reservations with the same name create only one; the list says so.
- If DHCP does not answer, the names stay in place.
- They are written in a separate block at the end of `a-records.conf`. Do not edit this block: it is rewritten.

## Name and HTTPS certificate

The interface can be opened with a full name and over HTTPS, for example `https://dns.example.com`. Everything is set in Settings > Interface, “Name and HTTPS certificate”, with an administrator account.

![HTTPS access](docs/screenshots/en/acces.png)

1. **Give the interface a name.** If it does not exist yet on your Unbound servers, a button creates it.
2. **Install a certificate**, in one of two ways:
   - **Let's Encrypt**: free, and renewed automatically. You need a domain name of your own, and access to your DNS provider's API. The interface creates a temporary record there to prove that the domain is yours, so it does not have to be reachable from the Internet.
   - **Import**: your own certificate, as PEM or PFX, including one from an internal authority. The interface warns you 30 days before it ends.
3. **Open the HTTPS address**, then tick “Always use HTTPS”. The HTTP address then redirects to the secure one.

![Let's Encrypt request](docs/screenshots/en/lets-encrypt.png)

**DNS providers offered**: OVHcloud, Cloudflare, Gandi, Infomaniak, IONOS, Scaleway, Hetzner, DigitalOcean, Plesk, and DNS servers with dynamic updates (RFC 2136). “Other provider” accepts most of [those known to lego](https://go-acme.github.io/lego/dns/), the program used.

Good to know:

- The HTTPS port is `PORT_HTTPS`, in `.env`. `install.sh` picks 443 if it is free, otherwise 8443. To change it, edit `.env`, then run `docker compose up -d`. Open this port in your firewall.
- Use a token limited to managing your DNS zone. It is kept in the Docker volume, readable by the interface only, and is never displayed again.
- The Docker server must be able to reach over HTTPS Let's Encrypt, your provider's API and a public DNS service (1.1.1.1, 8.8.8.8 or 9.9.9.9). Port 53 is not needed: if it is closed or redirected, the interface waits two minutes for the record to be in place instead of checking it. `ACME_ATTENTE`, in `.env`, changes this duration, in seconds.
- Choose the provider that manages the **public** DNS of the domain, which is not necessarily your web host. The interface recognises it when it can, and suggests it.
- The name of the interface appears in public certificate logs, as with any public certificate. A name ending in `.lan` or `.local` cannot get one: import your own instead.
- The commands to run on your servers stay over HTTP. They check the fingerprint of what they download, and carry no secret.
- For an internal authority that supports ACME, such as step-ca, set `ACME_SERVEUR` (its address) and, if needed, `ACME_CA` (its root certificate, to be placed in the Docker volume).

**The page no longer opens?** This command, on the Docker server, makes it available over HTTP again:

```bash
docker compose exec unbound-gui python app.py https --libre
```

## Blocking

### Choosing lists

In Blocking > Lists, “Subscribe to lists” offers about fifteen of them: ads and tracking, security, content to forbid. For ads, one is enough. “Another list” accepts any address in hosts, AdBlock, dnsmasq, Unbound or RPZ format, or with one domain per line.

![Lists offered](docs/screenshots/en/catalogue.png)

- Allow about 40 MB of memory per 100,000 domains on each Unbound server. The dialog gives the estimate for the ticked lists.
- These lists belong to their authors. The interface downloads them from there and does not change them.

### Pausing blocking

A site no longer works? “Pause”, on the Home or Blocking page, suspends all blocking for 5, 15, 30 or 60 minutes, on every server. If the site then works, add an exception for it.

![Blocking paused](docs/screenshots/en/pause.png)

- Blocking resumes by itself, even if the interface restarted in the meantime. If a server does not answer at that moment, the interface keeps trying until it is back.
- Changes made during the pause are kept and apply when blocking resumes.

## Updating

```bash
cd keabound-gui     # or unbound-gui, if you installed it under that name
git pull
./install.sh
```

Administrators see a banner when a new version is published. The Settings > Interface page shows the installed version, lets you check at once and turn off the daily check. The interface only asks GitHub for the latest version number: it sends nothing from your installation and never installs anything by itself.

![New version announced](docs/screenshots/en/nouvelle-version.png)

Your settings (`.env`) and data are kept.

> [!WARNING]
> **The agent has changed since version 2026.12.9.** Then run the command from Settings > Servers again on **each Unbound server**. The agent changed again in 2026.12.11, to fix a security flaw: if you are coming from a version older than that one, run the command again, even if you already did so for 2026.12.9.

The agent changes again with device wake-up, then with the Kea version and server updates. Without the new agent, everything else keeps working.

**After 2026.12.21**, the agents and their SSH accounts take the name `keabound-gui`. Run the command again on each server: the interface switches to the new account without interruption, then removes the old one. If SSH restricts allowed accounts (`AllowUsers` or `AllowGroups`), add `keaboundgui`, or `keaboundgui-dhcp` on the DHCP server. The old account is used until the new one is accepted. Older server backups stay in `/var/backups/unbound-gui` and `/var/backups/unbound-gui-dhcp`.

Since 2026.12.13, you no longer have to remember this: `install.sh` and the interface name the servers whose agent is out of date, with the command to run. The DHCP server is checked too.

### Unbound and Kea

The interface compares the version installed on each server with the one in its `apt` repositories. An update is shown on the Home page and in Settings > Servers; security updates are in red.

![Update available](docs/screenshots/en/mise-a-jour.png)

- The interface only tells you: the agent downloads and installs nothing.
- The result depends on the server's `apt` lists, usually refreshed every day. Beyond 7 days, the interface says that it cannot tell.
- Debian and Ubuntu fix security flaws without changing the main number: a version that looks old may be up to date.
- On Alpine, `apk` does not flag security updates separately, and its lists do not refresh by themselves: plan a daily `apk update`.
- Software installed without `apt` or `apk` is not tracked.

## Backup and restore

In Settings > Interface, “Download a backup” gives you a file encrypted with a password of your choice. Keep the file and this password somewhere other than on the Docker server.

![Backup](docs/screenshots/en/sauvegarde.png)

| In the backup | Not in the backup |
|---|---|
| accounts, servers, settings, list subscriptions | statistics and requested sites |
| history (the oldest versions are left out if the file gets too large) | content of the lists, downloaded again |
| SSH keys, HTTPS certificate and Let's Encrypt credentials | the `.env` file |

**To start again on another machine**:

1. Install the interface with `./install.sh`. The answers you give will be replaced.
2. In Settings > Interface, click “Restore”. The interface restarts, with the accounts and passwords of the backup.
3. If the machine's IP address has changed, run the command from Settings > Servers again on each Unbound and DHCP server: they only accept the old address.

Restoring does not change your DNS and DHCP servers. If one of them has lost its content, take back a version in Activity > History.

**For regular backups**, write the password in a file readable by root only, then add this command to a scheduled task on the Docker server, in the installation folder:

```bash
docker compose exec -T unbound-gui python app.py sauvegarde < /root/backup-password > /path/keabound-gui-$(date +%F).sauvegarde
```

## Settings

In `.env`, then `docker compose up -d` to apply them:

| Setting | Purpose |
|---|---|
| `SERVEURS` | servers at first start; afterwards they are managed in Settings > Servers. `name=address`, separated by commas (`name=address@port` if SSH is not on port 22) |
| `PORT_WEB` | port of the interface, 8053 by default |
| `PORT_HTTPS` | HTTPS port, used once a certificate is installed, 8443 by default |
| `IP_DOCKER` | address of the Docker server, the only one allowed to use the SSH key |
| `HEURE_LISTES` | hour at which lists are updated, 0 to 23 |
| `MESURE_MINUTES` | minutes between two statistics readings, 5 by default, 0 to turn them off |
| `JETON_METRIQUES` | token that enables and protects `/metrics`; empty by default |
| `MEMOIRE` | memory limit of the container, `2g` by default; 1.5 million blocked domains need about 1 GB |
| `HTTPS` | `oui` if access is only over HTTPS, behind your own proxy |
| `COMMANDE_MAJ` | command shown when a new version is announced, if the interface was installed by another project; empty by default |

## Requested sites and privacy

This feature is set in Activity > Requested sites, “Configure” button:

| Mode | What is recorded |
|---|---|
| Off (default) | Nothing. Choosing this mode erases what was recorded. |
| Sites only | Requested sites, without device addresses: these never leave the Unbound server. |
| Sites and devices | Sites requested by each IP address. |

In “Sites and devices” mode, click a site to see which devices requested it and how many times, or click a device to see its sites.

The page also shows:

- **By domain or by site**: all subdomains grouped together, or listed separately.
- **Failed**: names that do not exist and names ending in an error, with the devices requesting them. Useful to find a misconfigured device.
- **List effectiveness**: what each list blocked, and what it was the only one to block.

An option adds the **country of the servers**: the interface asks your DNS for the IPv4 address of each site, then looks up its country in a database downloaded every month ([ip-location-db](https://github.com/sapics/ip-location-db), public domain). No site is sent to a geolocation service. It is the country where the address is registered: large global services often show as the United States even when they answer from elsewhere. A **world map** shows each country's share, with a Europe view. The base map is included in the application (Natural Earth, public domain).

Data is counted per hour and kept for 7 days, adjustable from 1 to 30. Nothing from before activation is read.

The feature relies on Unbound's log, which must contain replies. In the `server:` section of `unbound.conf`:

```
log-replies: yes
```

That log exists on each server independently of the interface: turning the feature off here does not stop it.

**This data shows what people browse.** Tell them and, at work, check your legal obligations (GDPR).

![Requested sites](docs/screenshots/en/sites.png)

![Activity by hour](docs/screenshots/en/activite.png)

## Root servers

The Settings > Servers page shows the date of each server's root server list (`root.hints`) and can update it, on demand or every month. It comes from [InterNIC](https://www.internic.net/domain/named.root), is checked, then loaded by Unbound; if rejected, the previous one is put back. If `root-hints` is not set, Unbound uses its built-in list and there is nothing to do.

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

## Users and passwords

The password chosen at installation belongs to the main account, `admin`. It is always an administrator and cannot be deleted. The Settings > Users page, visible to administrators, creates other accounts:

| Permissions | What the account can do |
|---|---|
| Read only | view the chosen pages |
| Read and write | view and edit the chosen pages |
| Administrator | everything, including users, the list of servers, the DHCP connection and the recording of requested sites |

![A user's permissions](docs/screenshots/en/utilisateur.png)

- Permissions are checked by the server on every request: a page that is not allowed is neither displayed nor sent to the browser. A change applies at once, without waiting for a new login.
- **Requested sites** is separate from **Statistics**, because it shows what people browse. It is not ticked by default.
- **History** lists the changes made on every page. Comparing two versions also requires access to local names, reverse lookups, blocking, forwarding and DNS access; restoring requires being able to edit them.
- Editing a local name also updates its reverse lookup, even without access to the reverse lookups page.
- The history shows who made each change.

Everyone changes their own password by clicking their name at the top of the page. An administrator can give another user a new one. For the `admin` account, if the password is forgotten, on the Docker server:

```bash
docker compose exec unbound-gui python app.py motdepasse
```

Only hashes (scrypt) are kept, in the `donnees` volume: no password is in `.env` or in the container's environment. Changing a password closes that account's other sessions.

## Screenshots

| Local names | My domains |
|---|---|
| ![Local names](docs/screenshots/en/noms-locaux.png) | ![My domains](docs/screenshots/en/domaines.png) |
| **Blocking lists** | **Test a name** |
| ![Blocking lists](docs/screenshots/en/blacklist.png) | ![Test a name](docs/screenshots/en/tester.png) |
| **Forwarding** | **DNS access** |
| ![Forwarding](docs/screenshots/en/redirections.png) | ![DNS access](docs/screenshots/en/reseaux.png) |
| **Servers that differ** | **Servers** |
| ![Difference](docs/screenshots/en/ecart.png) | ![Servers](docs/screenshots/en/serveurs.png) |
| **Users** | **Local names, read-only** |
| ![Users](docs/screenshots/en/utilisateurs.png) | ![Read-only](docs/screenshots/en/lecture-seule.png) |

![Reverse lookups](docs/screenshots/en/inverse.png)

## What is installed on the Unbound servers

| Item | Purpose |
|---|---|
| `/usr/local/sbin/keabound-gui-agent` | reads the statistics and Unbound's log, reads and applies the five files below, updates `root.hints` and restarts Unbound on request |
| `keaboundgui` account | no password, restricted to the agent |
| `/etc/unbound/a-records.conf` | local names and reverse lookups; left as is if it exists |
| `/etc/unbound/blacklist/gestion-manuel.conf` | manual blocks and exceptions |
| `/etc/unbound/blacklist/gestion-listes.conf` | automatic lists |
| `/etc/unbound/gestion/zones.conf` | zone forwards |
| `/etc/unbound/gestion/reseaux.conf` | allowed networks |
| `/var/backups/keabound-gui/` | the last 20 versions |

The required `include` lines are added at the end of `unbound.conf`; the original is copied to `unbound.conf.avant-gui`. Lines taken over by the interface are commented out there with the prefix `#unbound-gui#`.

## Security

- **Do not expose the interface to the Internet**: whoever gets in controls your DNS. Without HTTPS, the password travels in clear text on your network: install a [certificate](#name-and-https-certificate), or put the interface behind your HTTPS proxy and set `HTTPS=oui`.
- The SSH key only allows reading Unbound's configuration (without keys), status, statistics and log, updating `root.hints`, restarting Unbound, and applying a checked change. The agent repeats the check itself: it only accepts the expected directives.
- On the DHCP server, the same key only allows reading the configuration without its passwords, the leases and, with Kea, editing reservations, networks and their ranges, and setting up the backup server. It also allows reloading or restarting DHCP. The backup only accepts networks and reservations from the main server: no library to load, no file to write.
- After 8 rejected passwords from one address, you have to wait 5 minutes. A browser that has already logged in to that account keeps its own attempts, so nobody can lock you out by failing on purpose. A session lasts 7 days at most, and 12 hours without activity; “Log out” really closes it, even if its cookie was copied.
- Python packages are pinned with their hashes (`requirements.txt`), and each version is checked against known vulnerabilities. `./install.sh` also pulls the latest Python image: run it again from time to time, even without a new version.
- A non-administrator account can only subscribe to a list published on the Internet. A list hosted on your network must be added by an administrator: otherwise, that account could use the interface to reach your other machines.
- Logins, rejected passwords and user changes are recorded, including in the container log: `docker compose logs | grep securite`. [Wazuh or fail2ban](#alerts-and-banning) can use them.
- A server's key is remembered on first connection; if it changes later, the interface refuses to connect.
- The `donnees` volume holds the private SSH key, and `.env` may hold `JETON_METRIQUES`: do not share them. Whoever administers Docker on that server also controls the interface.

## Alerts and banning

The interface writes logins, rejected passwords and user changes to `securite.log`, in the `donnees` volume. The `surveillance` folder contains two examples that use it. Nothing is enabled by default: the interface already imposes a 5-minute wait after 8 rejected passwords.

**Wazuh**, to be warned. On the Wazuh server:

```bash
cp surveillance/wazuh/decodeur.xml /var/ossec/etc/decoders/unbound-gui.xml
cp surveillance/wazuh/regles.xml /var/ossec/etc/rules/unbound-gui.xml
chown root:wazuh /var/ossec/etc/{decoders,rules}/unbound-gui.xml
chmod 660 /var/ossec/etc/{decoders,rules}/unbound-gui.xml
systemctl restart wazuh-manager
```

Then add the content of `surveillance/wazuh/agent.xml` to `/var/ossec/etc/ossec.conf` on the Docker server, where the Wazuh agent must be installed, and run `systemctl restart wazuh-agent`.

| Event | Level |
|---|---|
| Successful login | 3 |
| Rejected password | 5 |
| User created, edited or deleted | 8 |
| 5 rejected passwords within 5 minutes from one address | 10 |
| Successful login right after such a series, from the same address | 12 |

**fail2ban**, to ban for an hour after 8 rejections. On the Docker server, first add your computer's address to `ignoreip` in `prison.conf`, then:

```bash
apt install fail2ban iptables
cp surveillance/fail2ban/filtre.conf /etc/fail2ban/filter.d/unbound-gui.conf
cp surveillance/fail2ban/prison.conf /etc/fail2ban/jail.d/unbound-gui.conf
systemctl restart fail2ban
```

A banned address loses access to every container on that server. To release it: `fail2ban-client set unbound-gui unbanip ADDRESS`.

**Do not use this fail2ban example behind a proxy**: the address recorded is the proxy's, and banning it would cut everyone off.

## Troubleshooting

| Message | Fix |
|---|---|
| SSH key rejected | Run the step 2 command again. Check `AllowUsers` in `sshd_config` and the `IP_DOCKER` value. |
| Connection failure | Allow SSH from the Docker server to the Unbound server, firewalls included. |
| `unbound-control` does not answer | Add the `remote-control` block printed by the script, then restart Unbound. |
| “NO ANSWER” or REFUSED in Test a name | Allow the Docker server's address in Network > DNS access. |
| No statistics by type | Add `extended-statistics: yes` to `unbound.conf`. |
| Too many SSH connections in your logs | Raise `MESURE_MINUTES`: each reading opens one connection. |

For other errors: `docker compose logs`.

## Uninstalling

On each Unbound server, as root:

```bash
rm -f /etc/sudoers.d/keabound-gui /usr/local/sbin/keabound-gui-agent
userdel keaboundgui
rm -rf /var/lib/keabound-gui
```

Your names, blocks, forwards and networks stay active. On the Docker server: `docker compose down -v` (also deletes the history and the key).

## License

[MIT + Commons Clause](LICENSE), © 2026 Jérôme Roseau.

- **Allowed**: using the application at home or in your company, modifying it and sharing it free of charge, keeping the license text.
- **Not allowed**: selling it, or selling a service whose value comes mostly from it, including hosting or support.

This summary does not replace the [license text](LICENSE).
