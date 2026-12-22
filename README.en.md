# unbound-gui

[Français](README.md) · **English**

A web interface to manage several Unbound DNS servers at once: local names, reverse lookups and domain blocking. The interface itself is in French.

![Local names](docs/screenshots/noms-locaux.png)

## Features

- **Local names**: search, add, edit and delete entries in `a-records.conf`. Your comments are kept and likely typos are flagged.
- **Reverse lookups**: find a name from an IP address.
- **Blacklist**: block a domain by hand, subscribe to lists updated every night, add exceptions.
- **Test a name**: see what each server answers and which rule blocks a name.
- **Synchronisation**: if the servers differ, the interface shows the difference and asks which version to keep.
- **History**: compare and restore an earlier version.

Every change goes through `unbound-checkconf`. If Unbound rejects it or fails to reload, the previous version is put back.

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

If that server cannot reach GitHub, copy the `server/` folder to it and run `bash server/setup.sh` with the same two arguments.

**3. Open the interface**: `http://DOCKER_SERVER_IP:8053`

## Updating

```bash
cd unbound-gui
git pull
./install.sh
```

Your settings (`.env`) and data are kept. If `server/` has changed, run the step 2 command again too.

## Settings

In `.env`, then `docker compose up -d` to apply them:

| Setting | Purpose |
|---|---|
| `SERVEURS` | `name=address`, separated by commas (`name=address@port` if SSH is not on port 22) |
| `MOT_DE_PASSE` | password, at least 12 characters, in single quotes |
| `PORT_WEB` | port of the interface, 8053 by default |
| `IP_DOCKER` | address of the Docker server, the only one allowed to use the SSH key |
| `HEURE_LISTES` | hour at which lists are updated, 0 to 23 |
| `HTTPS` | `oui` if access is only over HTTPS, behind a proxy |

## Screenshots

| Blacklist | Test a name |
|---|---|
| ![Blacklist](docs/screenshots/blacklist.png) | ![Test a name](docs/screenshots/tester.png) |
| **Servers that differ** | **Connecting a server** |
| ![Difference](docs/screenshots/ecart.png) | ![Servers](docs/screenshots/serveurs.png) |

## What is installed on the Unbound servers

| Item | Purpose |
|---|---|
| `/usr/local/sbin/unbound-gui-agent` | reads and applies the three files below, nothing else |
| `unboundgui` account | no password, restricted to the agent |
| `/etc/unbound/a-records.conf` | local names and reverse lookups; left as is if it exists |
| `/etc/unbound/blacklist/gestion-manuel.conf` | manual blocks and exceptions |
| `/etc/unbound/blacklist/gestion-listes.conf` | automatic lists |
| `/var/backups/unbound-gui/` | the last 20 versions |

The required `include` lines are added at the end of `unbound.conf`; the original is copied to `unbound.conf.avant-gui`.

## Security

- **Do not expose the interface to the Internet**: whoever gets in controls your DNS. For HTTPS, put it behind a proxy.
- The SSH key allows only three actions: read the files, read the status, and apply a checked change.
- The `.env` file and the `donnees` volume hold the password and the SSH key: do not share them.

## Troubleshooting

| Message | Fix |
|---|---|
| Clé SSH refusée (SSH key refused) | Run the step 2 command again. Check `AllowUsers` in `sshd_config` and the `IP_DOCKER` value. |
| Connection failure | Allow SSH from the Docker server to the Unbound server, firewalls included. |
| `unbound-control` does not answer | Add the `remote-control` block printed by the script, then restart Unbound. |
| « PAS DE RÉPONSE » (no answer) in Tester un nom | Allow the Docker server's address in `access-control`. |

For other errors: `docker compose logs`.

## Uninstalling

On each Unbound server, as root:

```bash
curl -fsSL https://raw.githubusercontent.com/akoonet-projects/unbound-gui/main/server/setup.sh | bash -s -- --uninstall
```

Your local names and blocks stay active. On the Docker server: `docker compose down -v` (also deletes the history and the key).
