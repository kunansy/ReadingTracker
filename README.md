# ReadingTracker
![Tests status](https://github.com/kunansy/ReadingTracker/actions/workflows/linters.yml/badge.svg)
![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/kunansy/ReadingTracker/python-coverage-comment-action-data/endpoint.json)
![Build Status](https://github.com/kunansy/ReadingTracker/actions/workflows/buildx-docker-image.yml/badge.svg)
![Stable Version](https://img.shields.io/github/v/tag/kunansy/ReadingTracker)
![Latest Release](https://img.shields.io/github/v/release/kunansy/ReadingTracker?color=%233D9970)

## Contents
- [What is this?](#what-is-this)
- [Installation](#installation)
- [Architecture rules](#architecture-rules)
- [Structure](#structure)
  - [Queue](#queue)
  - [Reading](#reading)
  - [Completed](#completed)
  - [Repeat](#repeat)
  - [Rereading](#rereading)
  - [Reading log](#reading-log)
  - [Notes](#notes)
    - [Notes graph](#notes-graph)
    - [Note context menu](#note-context-menu)
    - [Show the note](#show-the-note)
    - [Edit the note](#edit-the-note)
  - [System](#system)
    - [Analytics](#analytics)

## What is this?
ReadingTracker helps you manage your reading workflow:
1. Keep a queue of books/articles/courses you want to read.
2. Track what you’re currently reading and what you’ve finished.
3. Collect reading statistics (pages, streaks, etc.).
4. Maintain a reading log.
5. Take notes and connect them with tags and links (Zettelkasten-style).

## Installation
### Prerequisites
- Docker + Docker Compose (`docker compose`).
- A Google Drive service account is optional (only needed by the `tracker-backup` service).

### Steps
1. Clone the repo: `git clone https://github.com/kunansy/ReadingTracker`
2. Start the stand: `make dev`
3. Open http://127.0.0.1:8001 and log in as `dev` with the password `1qaz2wsx3edc`

Every start adds the user `dev` unless it already exists; `make dev-user NAME=<username>` adds another one.

The stand is described in `docker-compose.dev.yml` and runs entirely in Docker, built from the checkout:
PostgreSQL, Manticore, OpenBao, the backend and the Vite dev server. It needs no `.env`; a `YOUTUBE_API_KEY` set there is picked up.
The backend reads its secrets from OpenBao, as it does when deployed; here OpenBao runs in dev mode,
unsealed and in memory, and every start stores the dev secrets in it again.
Every start migrates the database and rebuilds the search index. Changes in `tracker/` reload the backend,
changes in `frontend/` reach the browser through HMR; a changed `uv.lock` needs `make dev` again.
There is no backup service, so backup and restore answer 503.

| Command | What it does |
|---|---|
| `make dev` | build and start the stand: frontend on `:8001`, API on `:8000`, PostgreSQL on `:7433` |
| `make dev-logs` | follow the logs of every service |
| `make dev-down` | stop the stand, keeping its data |
| `make dev-reset` | stop the stand and drop its database, search index and `node_modules` |

`DEV_API_PORT`, `DEV_DB_PORT` and `DEV_SECRETS_PORT` move the API, PostgreSQL and OpenBao to other host ports.

A run outside Docker (`make run`, `make init`, `make gen-api`) needs OpenBao too: `make dev-secrets` starts
only that part of the stand, and the `SECRETS_*` values of `env.template` point to it.

### Tests and linters
They run on the host and need [uv](https://docs.astral.sh/uv/getting-started/installation/), 0.14.0 or later.
Every `make` target runs its tool through `uv run`, which creates `.venv` and keeps it in step with `uv.lock`:
there is nothing to install or activate first.

| Command | What it does |
|---|---|
| `make lint` | ruff and mypy; `make fmt` formats and fixes |
| `make test-unit` | the unit tests, without Docker |
| `make test-integration` | the integration tests, needs a running Docker daemon |
| `make cov` | every test with the coverage gate |
| `uv run pytest <path>` | one file or test |
| `uv add <package>`, `uv add --dev <package>` | add a dependency and update `uv.lock` |

### Deployment
The stand is described in this repo: `docker-compose.yml`, the pinned versions in `deploy/versions.env`
and the nginx config in `deploy/nginx/`. nginx on the VM serves the frontend bundle and proxies `/api` to the tracker.
A pushed tag builds the tracker image and attaches the frontend bundle to the GitHub release of that tag.

A merge into master that changes what the image or the bundle is built from is tagged on its own: `.github/workflows/tag.yml`
lists the paths, runs `make patch` and pushes the version commit with its tag. It pushes with a deploy key, the private half
of which is the secret `RELEASE_DEPLOY_KEY`; deploy keys are on the bypass list of the rules of master.
The deploy itself stays manual: `git pull`, wait for `make build-status` to report success, then `make deploy-*`.

Each component is deployed on its own from the local machine, over ssh to the host `tracker` (`DEPLOY_HOST` overrides it):

| Command | Deploys |
|---|---|
| `make deploy-tracker` | the tracker image: `tracker-app` |
| `make deploy-frontend` | the frontend bundle, switched atomically |
| `make deploy-backup` | the fastbackup image, pinned as `BACKUP_VERSION` |
| `make deploy-search` | the official Manticore image, pinned as `SEARCH_VERSION` |
| `make deploy-database` | the latest minor version of PostgreSQL within the major one pinned as `POSTGRES_VERSION`; when there is a new image, the site is down for a few seconds |
| `make deploy-secrets` | the latest patch version of OpenBao within the minor one pinned as `OPENBAO_VERSION`, and its config; a restarted OpenBao is sealed, see [Secrets](#secrets) |
| `make deploy-nginx` | the whole nginx config, tested before the reload |
| `make deploy-firewall` | the nftables rules of the VM: http, https and ping in, ssh after a [knock](#port-knocking), the rest dropped |
| `make deploy-system` | package upgrades of the VM (apt, and snap for certbot), purge of leftovers; `REBOOT=1` reboots when required |
| `make deploy-all` | tracker, frontend, database, backup, search and nginx; not `deploy-firewall`, `deploy-system` or `deploy-secrets` |
| `make deploy-status` | pinned versions against what runs on the VM |
| `make deploy-verify` | the same, failing unless every component runs its pinned version and nginx serves the site |
| `make database-*` | another major version of PostgreSQL, see [Upgrading PostgreSQL](#upgrading-postgresql) |

`VERSION=<version>` deploys another version for one run, which is also the rollback: `make deploy-frontend VERSION=291`.
A tracker rollback does not downgrade the database schema.
The settings of gunicorn come with the image, in `gunicorn.conf.py`. The images up to 312 have none there, so
`make deploy-tracker` refuses them; roll back to one from its own tag: `git switch --detach 312`, then `make deploy-tracker`.
The frontend up to 312 also needs the nginx config of that tag, which allows its CDNs: run `make deploy-nginx` there too.

The tracker rebuilds the search index from PostgreSQL on its start, and recreates the table when its schema is another.
So a release that changes the notes table of Manticore is deployed as `make deploy-search` and then `make deploy-tracker`.
An older Manticore does not read the tables of a newer one: a search rollback across its major versions needs
an empty `manticore-data` volume.

Frontend bundles are published from version 291 on: 290 and older have none, so they can be neither deployed nor
rolled back to. The first rollout is therefore `make patch`, a push of the tag, a finished `Build docker image` run
and then `make deploy-all`.

nginx must be 1.31 or newer and comes from the nginx.org mainline repository; security updates of the
distribution and of nginx are installed automatically by unattended-upgrades, without a reboot.

The site speaks TLS 1.3 only and prefers the post-quantum hybrid group `X25519MLKEM768`, which needs
OpenSSL 3.5 on the VM; a client without it falls back to a classical group. sshd accepts only the hybrid
key exchanges `mlkem768x25519-sha256` and `sntrup761x25519-sha512`, so the ssh client must be OpenSSH 8.5
or newer.

`make deploy-firewall` returns to the previous rules after 90 seconds unless port 22 is silent without a
[knock](#port-knocking), and a new ssh connection with it and the site answer. Before it uploads anything it checks the
knock sequence and the `ProxyCommand` of the host. A lost sequence does lock you out; the way back is the console of the provider.
`make test-firewall` checks the rules in containers. The rules live in their own nftables table
next to the tables of Docker; the distribution `nftables.service` must stay disabled, it flushes them all.

No container may open the ssh of the VM, with a knock or without; a firewall deploy probes that from `tracker-app` and rolls back otherwise.
Every container drops all capabilities, runs as neither root nor the user id 1000, which is `ubuntu` on the VM,
and has limits of memory and processes. `make test-compose-policy` checks `docker-compose.yml`, and
`make deploy-verify` the running containers, with the users their images choose. The ssh key of `ubuntu` still equals root: its `sudo` asks for
no password. The rules for a change of the stand are in `.claude/rules/infrastructure-security.md`.

A fresh Ubuntu VM is prepared with
`make bootstrap DEPLOY_HOST=<host> ENV_FILE=<.env> BACKUP_ENV_FILE=<.env.backup> LETSENCRYPT_EMAIL=<email>`;
the DNS record of the domain must already point to the VM. It loads the firewall too, so `<host>` needs steps 1-4 of the
[first setup](#first-setup) of the knock. An existing `~/.config/tracker/knock` is reused: skip `make knock-init` then.
Until the firewall is loaded ssh answers without a knock. The command starts an empty OpenBao, asks for the password
of the new database and creates it. The tracker is deployed after the
[first rollout of OpenBao](#first-rollout), with that password stored as `DB_PASSWORD`.
The command can be rerun: a database that exists is left alone and keeps its password.

### Port knocking
Port 22 of the VM stays silent until an address sends one datagram to each of four secret UDP ports in the right order.
Then that address may open new ssh connections for 30 seconds; an open session lives on. `deploy/knock.sh` does it as the
`ProxyCommand` of ssh, so `ssh tracker` and every `make deploy-*` work as before, about a second slower to connect.
Only IPv4 can knock: over IPv6 port 22 is always closed.

It hides sshd from scanners and password guessing, and from an attack on sshd before the login. It does not replace the ssh key:
- the ports travel in the clear, so whoever sees the traffic can repeat them;
- everyone behind the same NAT reaches port 22 for the same 30 seconds.

The ports are a secret: never put them in git, a command line or a log. They live in two places:
- on the client in `~/.config/tracker/knock`, one line with mode 0600; `knock.next` beside it is a new sequence, not confirmed yet;
- on the VM in `/etc/tracker/firewall.nft`, readable by root alone. `nft list ruleset` prints them too.

#### First setup
1. Log in as `ubuntu` in the console of the provider; `sudo passwd ubuntu` sets a password for it, ssh still accepts none.
   Without a working console stop here: it is the only way back when the ports are lost.
2. Let UDP 10000-65535 into the VM in the security group of the provider, next to TCP 22, 80 and 443 and UDP 443. The rules of
   the VM drop everything there but the knock. With the firewall already loaded, a datagram to a random port of the range,
   `echo | nc -u -w1 <address> <port>`, appears in `sudo journalctl -k` on the VM as `tracker-firewall drop`. The log takes six
   lines a minute, so repeat it a few times, and from every network you work from.
3. Copy the script out of the repository, or ssh stops working on a branch or a tag without it:
   `mkdir -p -m 700 ~/.config/tracker && install -m 755 deploy/knock.sh ~/.config/tracker/knock.sh`. Repeat the copy when the script changes.
   Then add the knock to the host in `~/.ssh/config`; `HostName` must be an IPv4 address:
   ```
   Host tracker
       HostName <IPv4 of the VM>
       User ubuntu
       ProxyCommand ~/.config/tracker/knock.sh %h %p
   ```
   `ssh tracker` must still work. It warns that there is no knock file and connects without a knock.
4. `make knock-init` writes a random sequence to `~/.config/tracker/knock.next` and prints no ports. Save the line in a password manager.
5. Keep a second ssh session open and run `make deploy-firewall`. When the new rules are confirmed, it renames `knock.next` to `knock`.
   Until then `make deploy-verify` fails on a VM without a firewall or with an old one that lets everyone in to port 22.
6. `make deploy-verify`. More than 30 seconds after the last knock `nc -vz -w 5 <address> 22` must fail and `ssh tracker` must connect.

#### Another computer
Copy `knock.sh` and `knock` from `~/.config/tracker` to the same directory there, the latter with mode 0600 and over a private channel,
and add the same `Host`. The script needs only bash and `nc`. It also needs an ssh key the VM accepts:
the knock alone lets nobody in.

#### Rotation
Run `make knock-init` and `make deploy-firewall`, then replace `knock` on the other computers and in the password manager:
the old sequence stops working at once. If the deploy fails before the rules are confirmed, `knock` is not changed and the VM
returns to the confirmed rules after 90 seconds or a reboot. Wait two minutes before a rerun: until then the VM may still
expect the new sequence, while ssh knocks the old one. A connection lost during the confirmation leaves it unclear which sequence the VM has;
the deploy prints how to find out.
There is one sequence for every host: with a second VM, a rotation on one leaves the other with the old ports.

#### Lost sequence
In the console of the provider `sudo head -n 4 /etc/tracker/firewall.nft` shows the ports, first to last. Write them
to `~/.config/tracker/knock` as one line, separated by single spaces, and give the file mode 0600.

When that does not help, start over:
1. In the console: `sudo nft delete table inet tracker_firewall`. Port 22 is open to everyone now, still by key only, and the
   VM has no firewall until step 3. A reboot loads the old rules again.
2. Remove a broken `knock` and an unused `knock.next` from `~/.config/tracker`, then `make knock-init`.
3. `make deploy-firewall`, and copy the new `knock` to the other computers.

### Upgrading PostgreSQL
A server does not open the data of another major version, so `make deploy-database` and `make deploy-all` refuse
one. The database moves by logical replication to a second server, `tracker-db-next`, with a docker volume of its own.
No client is stopped. During the switch the database is read-only for a few seconds: the tracker reads and answers
503 to a write. Reads stop only while the container is replaced, for a second or two; a request that is still running
then holds the switch until it ends, for 30 seconds at most.
Set `POSTGRES_VERSION` and a new `POSTGRES_VOLUME` in `deploy/versions.env`, `tracker_database-<major version>`, then:

| Command | Does |
|---|---|
| `make database-preflight` | checks that the upgrade is possible and names every obstacle; changes nothing |
| `make database-replicate` | makes a backup, starts `tracker-db-next` and copies the roles, the schema and the rows; from then on the new server follows the database |
| `make database-switch` | closes the writes, waits for the last of them, compares every table and sequence, and puts the new server in the place of the old one. Any failure brings the old server back, open for writes |
| `make database-abort` | before the switch, and after an interrupted command: opens the server the upgrade started from, starts it when it is down, and drops the new server with the volume `database-replicate` created for it |
| `make database-rollback` | after the switch: returns to the old server, unless the data have changed since |
| `make test-database-upgrade` | the whole procedure on throwaway servers, with failures in it; `DUMP=<file .pgdump>` rehearses it on the data of a backup |

1. Stop every other client of the database: a container the scripts do not know in `tracker-net` fails the preflight.
2. `wal_level` must be `logical`; from 19 on `replica` is enough. `ALTER SYSTEM SET wal_level = logical;` needs a restart of `tracker-db`.
3. The client of `tracker-backup` must not be older than the new server: `make deploy-backup` comes first.
4. Rehearse: `make test-database-upgrade DUMP=<a fresh backup>`, on a machine without the stand.
5. `make database-preflight`, `make database-replicate`, `make database-switch`, one after another. Until the switch
   restore no backup and change no schema: the switch finds out and refuses. Deploys of the tracker, the backup
   and the database are refused meanwhile, and while another of these commands runs.
6. `make deploy-verify`. Remove the old volume by hand when nobody will need it: `docker volume rm <volume>`.

The new server does not get the settings of `ALTER SYSTEM` and `ALTER DATABASE`, the publications and the privileges
of `GRANT ... ON DATABASE`; the preflight prints them. Nor does it get edits of `postgresql.conf` and `pg_hba.conf`;
`make database-replicate` prints how the files of the servers differ.

**The point of no return** is the last step of the switch, which opens the new server for writes: from then on only it
has the new data. There are two ways back:
- `make database-rollback` returns to the old volume. When the data have changed since the switch it refuses;
  `FORCE=1` makes a backup and leaves the changes behind, in that backup and in the volume of the new server.
- The same procedure in the other direction keeps every change: pin the old version and a volume name that is not in use.

The tracker after version 311 needs PostgreSQL 19: on 18 it adds no material and no note (`500`). Before either way
back to 18 deploy the older one from its tag: `git switch --detach 311`, then `make deploy-tracker`.

The switch survives a lost ssh connection; its output is in `~/tracker/database-switch.log` on the VM.
When it was killed, by a reboot for example, `tracker-db` is read-only and `make deploy-status` says so. Run
`make database-abort`: it returns to the old server, or answers that the new one is already in place and that the
command is `make database-rollback`. The same holds for a rollback that was killed.
The old volume stays read-only on purpose: a server started from it by hand takes no writes until
`ALTER SYSTEM RESET default_transaction_read_only; SELECT pg_reload_conf();`. `make database-rollback` does that itself.

### Secrets
The tracker keeps no secret in `.env`. `DB_PASSWORD`, `AUTH_SECRET_KEY` and `YOUTUBE_API_KEY` live in
[OpenBao](https://openbao.org) (`tracker-secrets` in `docker-compose.yml`), in the KV secret `secret/tracker`,
encrypted on the disk. Every tracker process logs in with the AppRole `tracker` when it starts, reads them
once and keeps them in memory: importing `tracker.common.settings` makes that request, and a process
that gets no secrets does not start. The VM must have no swap, or an encrypted one (`swapon --show`).
OpenBao speaks no TLS and listens only inside the docker network `tracker-secrets-net`, which has no route
to the outside and which only the tracker joins. The AppRoles log in from the subnet of that network alone.
It publishes no port to the VM: `8200/tcp` without an arrow in `docker ps` is the port the image declares,
`docker port tracker-secrets` prints nothing, and `make deploy-verify` fails if it ever does.
It writes every request to its audit log: `docker logs tracker-secrets`, the lines that are JSON; docker keeps the last 300 MB.

fastbackup does not use OpenBao: `tracker-backup` reads `DB_PASSWORD` and `DRIVE_CREDS` from
`~/tracker/.env.backup` (see `env.backup.template`), which no other container gets. `.env` holds no secret.

| What | Where it lives |
|---|---|
| Unseal keys: 3 shares, any 2 open the seal | with the operator, never on the VM |
| Root token | revoked after the first rollout |
| Token of the deploy: may only issue and destroy secret ids of the AppRole `tracker`, but an id it issues logs in as the tracker, so it reaches the secrets of the tracker. OpenBao accepts it only from inside its own container, where the deploy uses it | Keychain of the local machine, item `tracker-openbao-deploy`; or `BAO_DEPLOY_TOKEN`. Every deploy of the tracker renews it; it expires after 90 days without one, and a year after it was issued whatever happens: a deploy warns during the last 30 days, and `make secrets-deploy-token` issues another |
| AppRole credentials of the tracker | `/run/tracker-secrets/tracker` on the VM, a tmpfs; issued by every `make deploy-tracker`, which destroys the previous ones |

| Command | Does |
|---|---|
| `make deploy-secrets` | starts OpenBao or applies its latest patch version or a new `config.hcl`, either of which restarts it sealed; only this command, `make secrets-configure` and `make bootstrap` upload `deploy/openbao/` |
| `make secrets-init` | initializes an empty OpenBao; prints the unseal keys and the root token once |
| `make secrets-unseal` | asks for unseal keys until the seal opens, then brings the tracker back |
| `make secrets-configure` | writes the policies and AppRoles of `deploy/openbao/`; asks for an administrator token |
| `make secrets-deploy-token` | issues the token of the deploy and stores it in the Keychain; asks for an administrator token |
| `make test-secrets` | checks in a throwaway container what each policy allows |
| `make test-apply` | checks the steps of a deploy against stubs, without docker |
| `make test-compose-policy` | checks the isolation of the containers in `docker-compose.yml` |

#### Sealed OpenBao
OpenBao starts sealed after every restart of its container: a reboot of the VM, or a `make deploy-secrets`
that brings a new version or a new `config.hcl`. `OPENBAO_VERSION` names no patch version, so any
`make deploy-secrets`, and a rerun of `make bootstrap`, may bring one: have the unseal keys at hand. To go back to an earlier patch version,
pin it in full, `OPENBAO_VERSION=2.7.3` for example, and run `make deploy-secrets` again.

A tracker process that is running keeps working, it holds its secrets in memory; but none can start,
so after a reboot the site is down. `make deploy-status` and `make deploy-verify` show the seal.

`make secrets-unseal` opens it and restarts the tracker. After a reboot the credentials of the tracker
are gone with the tmpfs, so the command also issues new ones.

A restart of the Docker daemon seals nothing: `live-restore` in the `daemon.json`
of Docker, installed by `make deploy-system`, keeps the containers running through it. An upgrade of Docker
may still restart them: `make deploy-system` then fails at its end and tells to run `make secrets-unseal`.

Docker must be the docker-ce package, which `make bootstrap` installs. The unit of the docker snap stops
every container with its daemon, so `live-restore` does nothing there, and its AppArmor profile refuses
`no-new-privileges`, which every container runs with.

#### Changing a secret
On the VM, in a shell of the container, which keeps no history: `docker exec -it tracker-secrets sh`.
There `read -rs BAO_TOKEN && export BAO_TOKEN` takes a token that may write the secret without showing it,
and `bao kv patch secret/tracker -` reads the new values as JSON from the terminal, `{"AUTH_SECRET_KEY": "<value>"}`,
until Ctrl-D: an argument of `bao` would show the value to every process of the VM.
Then `make deploy-tracker`: a running tracker keeps the value it started with.
A new `DB_PASSWORD` also needs `ALTER USER` in PostgreSQL and the same value in `.env.backup` for `tracker-backup`.

#### Adding a service
Add `deploy/openbao/policies/<service>.hcl`, then `make deploy-secrets` and `make secrets-configure`:
every policy file but `deployer.hcl` gets an AppRole of its name. The service joins the docker network
`tracker-secrets-net`, reaches OpenBao at `http://tracker-secrets:8200` and reads `secret/<service>`.
The token of the deploy issues credentials for the tracker alone: a service that a deploy hands
its credentials to also gets its paths in `deployer.hcl`.

#### First rollout
0. On the VM, move `DB_PASSWORD` and `DRIVE_CREDS` to `~/tracker/.env.backup`, mode 600; leave `DB_PASSWORD`
   in `.env` too until step 8. Then `make deploy-system`, which turns `live-restore` of Docker on,
   and `make deploy-backup`. `make deploy-system` replaces the `daemon.json` of Docker as a whole:
   settings the VM has there go to `deploy/system/etc/docker/daemon.json` first.
   Turn the swap off unless it is encrypted: `sudo swapoff --all`, and remove it from `/etc/fstab`.
1. `make deploy-secrets`.
2. `make secrets-init`; keep the three unseal keys in different places and the root token for the next steps.
3. `make secrets-unseal`, with two of the keys.
4. `make secrets-configure`, then `make secrets-deploy-token`, both with the root token.
5. Store the secrets, on the VM: `docker exec -it tracker-secrets sh`, then `read -rs BAO_TOKEN && export BAO_TOKEN`
   with the root token and `bao kv put secret/tracker -`, which reads JSON from the terminal until Ctrl-D:
   `{"DB_PASSWORD": "...", "AUTH_SECRET_KEY": "...", "YOUTUBE_API_KEY": "..."}`.
   Store new values, not the ones of `.env`. A new `AUTH_SECRET_KEY` is `openssl rand -hex 32` and
   logs everyone out; a new `YOUTUBE_API_KEY` is issued in the Google Cloud console, where the old one is deleted.
   A new `DB_PASSWORD` is set in PostgreSQL right before step 7, see [Changing a secret](#changing-a-secret):
   the tracker that still runs keeps its open connections, but opens no new one until it is deployed.
   Keep a copy of the three values in a password manager, apart from the unseal keys.
6. Revoke the root token: `bao token revoke -self` in the same shell.
   A new one is made with the unseal keys: `bao operator generate-root`.
7. `make deploy-tracker`, with `TRACKER_VERSION` in `deploy/versions.env` pinned to an image built
   from this version or a later one (`make patch`, then `make build-status`): an earlier image
   still reads `.env`, and the deploy refuses it. From this version on the tracker reads OpenBao
   and ignores the secrets of `.env`.
   The first `make deploy-all` after it recreates `tracker-db`, whose `POSTGRES_PASSWORD` has left
   `docker-compose.yml`: the database restarts once and the site is down for those seconds.
8. Remove `DB_PASSWORD`, `AUTH_SECRET_KEY` and `YOUTUBE_API_KEY` from `~/tracker/.env`.

A stand whose `tracker-secrets-net` was created before it had a fixed subnet needs the network made anew,
once: stop `tracker-app` and `tracker-secrets`, `docker network rm tracker-secrets-net`,
then `make deploy-secrets`, `make secrets-unseal`, `make secrets-configure` and `make deploy-tracker`.

Steps 1-6 do not touch a running tracker, but for the new `DB_PASSWORD`. A volume of OpenBao that is lost
takes the three secrets with it and nothing else: initialize a new one and store them again from the copy
in the password manager.

### Authentication
The backend authenticates every request itself: without a session cookie it answers 401 to everything
except `/liveness`, `/readiness`, the login and the logout. nginx asks for no credentials.

Users live in the database and are managed on the VM:
`docker exec -it tracker-app python3 -m tracker.auth.cli create|set-password <username>`

A user created with `create --read-only` can read everything and change nothing: the backend answers 403 to its
writes. `set-access <username> read-only|read-write` changes that for an existing user at once.

A login lasts `AUTH_SESSION_TTL` (30 days by default) and is a cookie signed with `AUTH_SECRET_KEY`;
the cookie also carries the session counter of its user, which every request compares with the database.
Logging out or changing a password raises the counter, which closes every session of that user,
on every device; removing the user does the same. A new `AUTH_SECRET_KEY` (`openssl rand -hex 32`)
[stored in OpenBao](#changing-a-secret) followed by `make deploy-tracker` closes the sessions of everyone.

Restoring a backup restores the users as they were when it was taken, including the passwords
and the session counters: change the password after restoring a backup older than the last change.

The login is guarded by a request rate limit in nginx and by fail2ban, which bans an address for an hour
after 10 refused logins in 10 minutes. To lift a ban: `sudo fail2ban-client set tracker-login unbanip <ip>`.

A stand that still runs behind nginx basic auth moves to this scheme in this order:
1. store `AUTH_SECRET_KEY` in OpenBao, see [Secrets](#secrets);
2. `make deploy-tracker`, then create a user with the command above;
3. `make deploy-frontend`, `make deploy-nginx` and `make deploy-system`, the last one installs the fail2ban jail;
4. make a backup, so that the latest one holds the users, then `make deploy-verify`.

`make deploy-nginx` refuses to drop basic auth in front of a tracker that does not authenticate.
Rolling the tracker back to 291 or older afterwards would publish the whole API:
restore the basic auth in nginx before such a rollback.

Restoring a backup also restores the users and password hashes it holds.

### Optional: backup/restore
Backups are made and restored by the separate fastbackup service (`tracker-backup` in `docker-compose.yml`),
which stores them in Google Drive. The tracker reaches it over gRPC at `BACKUP_HOST:BACKUP_PORT`.
Create a Google Drive service account and put its JSON credentials into `DRIVE_CREDS` in your `.env`.
The guide below is a good starting point (use the first steps about service accounts):
`https://labnol.org/google-api-service-account-220404`

The same operations are available from the command line:
`docker exec -it tracker-app python3 -m tracker.backup.main --backup|--restore|--get-last-dump`

A restore from the System page (`POST /api/v1/system/restore`) restarts the tracker workers itself, so none of them keeps
connections to the replaced tables. Run `docker compose restart tracker-app` after `--restore` from the command line, and
after any restore of a backup made by an older version: the migrations run only when the container starts.

A backup made before the migration 0021 does not restore over a newer schema: `pg_restore` stops with
`column "note_number" of relation "notes" is an identity column` and changes nothing. That includes a new VM,
whose empty database is already migrated. Take the schema back first, restore, then migrate again:
```shell
docker exec -it tracker-app alembic downgrade 0020
docker exec -it tracker-app python3 -m tracker.backup.main --restore
docker compose restart tracker-app
```
Do not restart the tracker between the first two commands: a start migrates the database to the latest revision.
A restore takes the latest backup, so make a new one right after the deploy that brings the migration 0021.

### Optional: MCP server
`tracker_mcp` lets an MCP client such as Claude Code read and write the tracker: the queue, the reading log,
the notes, the cards and the statistics. Backups and restores are not exposed.

It is a local stdio process that calls the same `/api/v1` as the frontend, so the tracker publishes nothing new.
It logs in with a user of its own, whose sessions are closed separately from yours. Create that user read-only:
the tracker then answers `403` to every request of it that would change something.
```shell
# on the VM; on the debugging stand: docker compose -f docker-compose.dev.yml exec app <the same command>
docker exec -it tracker-app python3 -m tracker.auth.cli create claude --read-only
# change it later; it takes effect at once and keeps the sessions
docker exec -it tracker-app python3 -m tracker.auth.cli set-access claude read-write
```

Keep the password in the macOS Keychain and register the server; `uv` installs its dependencies on the first start:
```shell
security add-generic-password -s tracker-mcp -a claude -w

claude mcp add tracker --scope user \
  -e TRACKER_URL=https://<your-domain> -e TRACKER_USERNAME=claude -- \
  sh -c 'TRACKER_PASSWORD=$(security find-generic-password -s tracker-mcp -w) \
         exec uv run --directory /path/to/ReadingTracker --frozen --only-group mcp python -m tracker_mcp'
```

The server is read-only unless told otherwise: it offers only the tools that read. To let the client write, give the
user `read-write` access and add `-e TRACKER_READ_ONLY=false` to the registration. The two settings are separate:
the variable decides which tools the client sees, the access of the user decides what the tracker accepts.

`TRACKER_URL` must be `https://`, plain `http://` is accepted only for a loopback host such as the debugging stand.
Over `http://` the tracker must run with `AUTH_COOKIE_SECURE=false`, as the debugging stand does: a `Secure` cookie
is never sent back over plain HTTP.
The server logs in on its first call and keeps the session cookie in memory. After a refused login it does not
send the credentials again until it is restarted, so a wrong password costs one attempt towards the fail2ban limit.

### Optional: Obscura browser
[Obscura](https://github.com/h4ckf0r0day/obscura) is a headless browser for AI agents. Install it on your computer
if you work on this repository with an agent such as Claude Code: the agent can then read pages that JavaScript
builds, search sites without an API and collect data from public pages. The tracker itself does not need it.

On macOS with [Homebrew](https://brew.sh); for other systems take a binary from
[Releases](https://github.com/h4ckf0r0day/obscura/releases):
```shell
brew install obscura
# prints "Example Domain"
obscura fetch https://example.com --eval "document.title"

claude mcp add --scope user obscura -- obscura mcp --slim
```

Restart Claude Code and check with `/mcp` that `obscura` is connected. To remove the server, run
`claude mcp remove --scope user obscura`.

Obscura has no window, so it does not replace your own browser. Do not log in to personal accounts through it.
It blocks `localhost` and private networks by default; keep it so. When an agent should use it, and when another tool
fits better, is written in [`.claude/rules/web-browsing.md`](.claude/rules/web-browsing.md).

## Architecture rules
The backend keeps every store behind one module. `tests/unit/test_architecture.py` checks the rules.

- A PostgreSQL table is read and written only by the `db.py` of its domain (`tracker/notes/db.py` owns `notes`).
  No other module reaches into the table.
- Sessions, transactions and SQL live only in `db.py`.
- `tracker/common/manticoresearch.py` talks only to Manticore: it does not import the database, the models or SQLAlchemy.
- `tracker/main.py` and `tracker/api/` are controllers: they call `db.py` and services, and hold no SQL.
- Code that joins several stores lives in a service module of the domain: `tracker/notes/search.py` copies
  the notes of PostgreSQL to Manticore.
- A model follows its role. The result of a query lives in `db.py`, next to the query. A request or a response
  of the API lives in `schemas.py`, and a controller takes its response schema only from there.
  A structure that only a calculation uses may stay in the module of the calculation
  (`TimeSpan` in `tracker/system/analytics.py`).
- A route that answers with a body declares its schema as the return annotation. The routes without a schema
  (204, a file, a probe) are listed in the test.
- `schemas.py` imports no `db.py` and no service module. A module of pure functions over the text of a request
  (`tracker/notes/text.py`) is neither: it imports nothing of the tracker. A response that mirrors a model of the database
  copies its fields; a test compares the two sets of fields.
- The database is a storage, the logic lives in the code. A query answers one question: no window functions,
  no scalar subqueries, no CTE built on another CTE. A calculation over the rows (a streak, a pace)
  is a pure function of a service module.
- The clock is read in the controller: a read or a calculation of "the last days" takes `today` as an argument.
- `GET /materials/reading/progress` is not paginated on purpose. It returns the progress of every material being
  read in one answer: only a few are read at a time, and the page joins the progress to its cards by `material_id`.
- Imports are absolute (ruff checks it): the rules above are checked by the dotted names of the imports.

The code style rules:

- Python code has no ternary operator: write an `if` or an early `return`. The ternaries written before
  the rule are listed in the test. The frontend may render conditionally.
- A model is created from ready values. A comprehension, a conversion or a calculation gets a name
  on its own line before the constructor call.
- Python code does not import the standard `json`, the tests included: use `orjson`. Ruff checks it.

`tracker/common/database.py` and `tracker/common/pagination.py` are the database infrastructure.

A session of the application works in UTC. PostgreSQL cancels a statement after `DB_STATEMENT_TIMEOUT` seconds,
30 by default, and ends a transaction that idles for `DB_IDLE_IN_TRANSACTION_TIMEOUT` seconds, 300 by default.
The migrations have no such limits, but they wait for a lock no longer than 10 seconds.

`alembic check` finds no difference between the models and the migrated schema; a test keeps it so. A constraint
or an index declared without a name gets it from the `naming_convention` of `tracker/models/models.py`.

## Structure
### Queue
This page contains books/articles/courses you plan to read. Every material shows your mean pace for its type,
and the duration and the completion date to expect if you start it today. The materials do not affect each other,
and a type you have never read, or whose mean rounds to zero, shows `n/a`.

A material with a link is unique by the link, one without a link by its type, authors and title.
A link to a YouTube video is stored as `https://youtube.com/watch?v=<id>`, and one to a Habr article
as `https://habr.com/<language>/articles/<id>/`, whatever its original form.

The title of a note is unique too, a deleted note included; notes without a title do not conflict.
`POST /materials/` and `POST /notes/add` answer a duplicate with `409`, and `existing_id` in the body
is the id of the stored record. An update into a duplicate is a `409` without the id.

![Queue](docs/queue.png)

## Reading
This page contains materials you are currently reading. The progress loads next to the list, which does not wait
for it. The `Analytics` strip of a material loads its statistics when it is opened.
![Reading](docs/reading.png)

## Completed
This page contains materials you’ve finished. The `Analytics` strip of a material loads its statistics when it is
opened; on the page of a single material it is open from the start.
![Completed](docs/completed.png)

## Repeat
This page contains materials you want to reread (typically a month later or more).
The priority equals the number of months since the material was last read/repeated.
![Repeat](docs/repeat.png)

## Rereading
A completed material can be read, watched or listened to once more. `Re-read` in the menu of a completed
material opens a reread, and this page lists the materials with an open one and its progress.
A material has one open reread at most, and a reread starts no earlier than the material was completed
or its previous reread ended.

While the reread is open, the reading log takes records for the material again, up to its size.
The record that reads the material to the end completes the reread. The analytics of the material
count the completed rereads, each of them read to the end: "Re-read 2 times".

A reread is completed by the same rule as a material: only when the pages read in it equal the pages
of the material.

- A reread without a record is cancelled with `Cancel reread`: it is removed and not counted.
- A reread that read exactly the pages the material has now is completed with `Complete`. It is still open
  only when the pages of the material were reduced after its last record.
- A partly read reread is not completed by hand, so it has no button to end it. It stays open until
  its last page is logged; a record of the reading log is not deleted.
- A reread that read more pages than the material has now (its pages were reduced since) is not
  completed either, as a material in that state, and has no button.

`POST /materials/{material_id}/rereads/complete` answers `200` with
`{"is_deleted": bool, "completed_at": date | null}`: `is_deleted` is `true` and `completed_at` is
`null` for a cancelled reread, and `completed_at` is the completion date of a closed one. A refusal
is `400` with the reason, and `409` when the material has no open reread or when a record was added
to the reread while it was being cancelled.

What a record of a reread changes:

| Counts the record | Does not count it |
|---|---|
| Pages per day, totals, streaks, achievements | Analytics of the material: pages, days, mean, percent stay as the first reading left them |
| Mean of a day by material type, the forecasts that use it | Lost days of the material being read |
| The material read now, offered in the reading log form | Notes per 100 pages |

The material read now is the one of the last record, a first reading before a reread on the same day.
When no material of the first readings is current, the material started last is offered instead of
the open reread, if it was started on the day of the last record of the reread or later: an abandoned
reread does not hide a new material that has no records yet.

The repeat queue above does not depend on the rereads.

## Reading log
This page shows your reading log. A day is red if you read fewer pages than your average,
and green if you read more. A record of a [reread](#rereading) is marked.
A material has one record a day, whether of the first reading or of a reread.
![Reading log](docs/reading_log.png)

## Notes
This page contains your notes (key ideas from what you read).
You can full-text search via Manticoresearch and filter notes by material or tags.
The words a note is found by are marked in its text; code, formulas and addresses are shown without the marks.
A phrase in quotes finds the notes with the whole phrase, but each of its words is marked everywhere in the text.

#### Format
A note and a card are Markdown, with formulas between `$…$` or `$$…$$`.
HTML is not a format: any tag is shown as text, so `<ip>` and `vector<int>` need no escaping.
A line break is shown as it is typed.
A poem or a dialogue is a quote: start its lines with `> `.

The tracker trims the spaces and line breaks around a note and a card when it saves them, the indentation of the first
line included. It changes two more things in a note:
* the first character is capitalized, so a note that starts with `**`, `"` or `> ` stays as it is, and so does
  one that starts with a link, `https://…` or `www.…`;
* repeated spaces become one, except in the indentation of a line and after the list marker it starts with. A formula is
  not an exception.

Code is saved as it is: a block between ` ``` ` or `~~~`, and a span between backticks. Code without backticks is text,
on the page too: an indented line is not a block of code.
A block is highlighted when its language is `python`, `rust`, `cpp` (or `c++`) or `latex`. A block in another language,
without a language or a very long one is shown plain.

Formulas are LaTeX, rendered with [KaTeX](https://katex.org/docs/supported) to MathML: `$…$` stays in the line, `$$…$$`
takes its own. Upper and lower indexes are formulas too: `$10^{25}$`, `$\mathrm{H_2O}$`; `x^2` and `\inf` outside
a formula are plain text. The source is shown instead of a formula when:
* KaTeX can not read it;
* it defines macros (`\def`, `\newcommand`, `\let`) or holds links, images or HTML (`\href`, `\url`,
  `\includegraphics`, `\htmlClass`), `\raisebox` or `\verb`;
* it is very long or nested very deep, or the note holds hundreds of formulas before it.

Known limits: `\cancel`, `\tag`, `\phase` and the lines of tables are drawn incompletely. A formula does not
wrap: one wider than the note scrolls. For several lines use `\begin{aligned}` or `\begin{gathered}`.

In the forms of notes and cards Alt+Up writes an upper index and Alt+Down a lower one: `1025` with `25` selected becomes
`$10^{25}$`. Without a selection the word before the cursor is the base; inside a formula only `^{…}` or `_{…}` is added.

The typography belongs to the display, the stored note keeps the typed characters:

| Typed | Shown |
|---|---|
| `"a"` | «a»; a quote without a pair stays |
| ` -> `, ` <- `, ` <-> ` | →, ←, ↔ |
| ` -- `, ` – ` | — |

Code, links and formulas are shown without the typography. To keep a character elsewhere, put the text in backticks or a
backslash before the character: `\"` is a straight quote. A backslash works before ASCII punctuation only: put `–` in backticks.

A label of the notes graph shows the text without the typography and without the marks of emphasis, quotes and code
and without the `#` of headings; a link `[text](address)` is shown as its text. An entity such as `&amp;` is shown as
its character. Formulas, list markers and tables stay as they are typed: `$10^{9}$` is shown with its dollars.
The tooltip of the graph shows the note as its page does.

#### Search by meaning
A note is also found by what it is about, when its words are not remembered. Manticore embeds the content of
every note with the model `MANTICORE_EMBEDDING_MODEL` and keeps the vector in the index.

| `mode` of `/api/v1/notes/search` | Finds | Result |
|---|---|---|
| `fulltext` (default) | the notes with the words of the query | the listing order, pages, the count, the chapters, typos fixed |
| `semantic` | the notes closest to the query by meaning | the `page_size` best notes, the closest first |
| `hybrid` | both, fused by Reciprocal Rank Fusion | the `page_size` best notes, the matched words highlighted |

The chapters are listed only for a search with `material_id`. The parameter `chapter` leaves the notes of one of
them, an empty value the notes without a chapter; it needs `material_id` and works in every mode.

`semantic` and `hybrid` need a query and have no next page. `/api/v1/notes/similar` lists the notes closest to
a note. The MCP tools are `search_notes` (argument `mode`) and `list_similar_notes`.

The model is one of the two of the table below, or `Xenova/all-MiniLM-L6-v2`, the small English one of the tests.
An empty `MANTICORE_EMBEDDING_MODEL` turns the search by meaning off: the index keeps no vectors and the two
modes answer 501. Measured on 3358 notes:

| Model | Disk | Memory of `tracker-search` | Embedding every note, 4 CPU | A query, 4 CPU |
|---|---|---|---|---|
| `BAAI/bge-m3` (default) | 2.2 GB | 2.8 GiB | 7 min | 51 ms |
| `Xenova/paraphrase-multilingual-MiniLM-L12-v2` | 0.5 GB | 0.9 GiB | 40 s | 12 ms |

`BAAI/bge-m3` puts the note of a paraphrased query first in 53% of the queries, the MiniLM model in 20%.
It needs 4 CPU and 4 GiB of memory for `tracker-search`.

Manticore downloads the model from Hugging Face when the table is created and keeps it in the `manticore-data`
volume. A change of the model, or the first start with one, recreates the table: the tracker serves meanwhile
and embeds the notes in the background, so the search finds only a part of them for these minutes.
![Notes](docs/notes.png)

Guidelines:
* Create small notes with one idea in each note.
* Add _tags_ to group related ideas: `#health`, `#history`, `#linguistics`, etc.
* Add _links_ to help connect notes together using [Zettelkasten method](https://writingcooperative.com/zettelkasten-how-one-german-scholar-was-so-freakishly-productive-997e4e0ca125).
* Link notes together using the note ID format: `[[c2ed0ac7-fe4f-4a23-a00c-8f61d16398ea]]`

### Notes graph
This section shows a graph of all notes. An arrow goes from a note to the note it links to; the more notes link
to a note, the bigger it is.
![Notes graph](docs/all_notes_graph.png)

There is also a graph for a selected material. The linked notes of other materials are hollow.
![Notes graph](docs/material_notes_graph.png)

* Mouse: hover a note to read it, click to open it. Drag the graph to move it, turn the wheel to zoom.
* Touch: tap a note to read it, tap it again to open it. One finger scrolls the page, two move and zoom the graph.
* Keyboard: Tab goes to the notes, the arrows, Home and End go through them, Enter opens one, Escape hides its text.

The legend names the material of every colour and shape; a click on a material lights its notes. There are 25 pairs
of a colour and a shape, the materials with the most notes get them first, then they repeat.

### Note context menu
Open the menu of a note with a right click, a long press or the "Actions" button.
In the list you can open a note, edit it, delete it, add a card to it, or open its cards if it has any.
The page of a note has the same menu without "Open", and the item that opens the notes of its material.

A deleted note leaves the list, but its page stays: from there you can restore the note.
Until then it cannot be edited and gets no new cards.

A right click on a link opens the menu of the browser, as anywhere else.

![Note context menu](docs/note_context_menu.png)

### Show the note
Use the arrows to iterate through linked notes.
![Open note](docs/open_note.png)

This graph shows links for the current note.
![Note links](docs/note_links.png)

### Edit the note
When editing a note you can:
* Use speech recognition and enter text using a voice (buttons `Start`, `Stop`);
* Select suggested tags (sorted so tags used in this material’s notes come first);
* Add a link to another note (candidates are notes with similar tags, ordered by tag overlap).

Tag and link lists can be scrolled left/right.
![Edit note](docs/edit_note.png)

## System
This page includes the analytics and system tools (including backup/restore via the fastbackup service).

### Analytics
The analytics show what was done and the next step, never what was missed: there are no empty days,
minimums or lost pages on the page.

The overview on top is always loaded: the reading and the notes streaks, today, the current month and
the next steps — a note that starts or extends a streak, the finished materials that already have notes,
the best month for notes, and the pages the rest of the month brings at the usual pace
(the median of an active day × the share of active days in the last 30 days, or since the first
record when that is shorter, × the days left).
The all-time totals are loaded when they are opened.

The charts are grouped, and a group is a carousel: flip it with a swipe, the arrows, the tabs or the
arrow keys. Only the chart on screen is drawn; the slides next to it are fetched in advance, so a flip
shows its data at once.
The chart and the period (a week, a month, a quarter, a year) are kept in the address, so a chart can
be linked to.

![System](docs/system.png)

| Group | Chart | What it shows |
|---|---|---|
| Reading | Pages per day | Bars by day (by week or month on a long span), the typical day, the days a material was completed on |
| Reading | Total read by type | A line for every material type: the growth in the period, or the all-time total on a logarithmic scale |
| Reading | Reading progress | The total completed of one material by day against its size, the first reading only |
| Reading | Activity calendar | The last year by weeks: the more pages, the darker the day; a dot marks a day with a note |
| Notes | Notes per day | Bars by day |
| Notes | Knowledge base growth | Notes, linked notes and cards added in the period |
| Notes | Notes per 100 pages | By month, the best month marked, and by material type |
| Notes | Almost outlined | Finished materials without an outline, the ones with notes first, with a link to add a note |
| Materials | Completed, Repeated, Outlined | Bars by day |
| Materials | Outline share | The outlined share of the completed materials, by type |

Every chart can be read with the keyboard and opened as a table.
