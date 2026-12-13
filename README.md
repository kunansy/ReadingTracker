# ReadingTracker
![Tests status](https://github.com/kunansy/ReadingTracker/actions/workflows/linters.yml/badge.svg)
![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/kunansy/ReadingTracker/python-coverage-comment-action-data/endpoint.json)
![Build Status](https://github.com/kunansy/ReadingTracker/actions/workflows/buildx-docker-image.yml/badge.svg)
![Stable Version](https://img.shields.io/github/v/tag/kunansy/ReadingTracker)
![Latest Release](https://img.shields.io/github/v/release/kunansy/ReadingTracker?color=%233D9970)

## Contents
- [What is this?](#what-is-this)
- [Installation](#installation)
- [Structure](#structure)
  - [Queue](#queue)
  - [Reading](#reading)
  - [Completed](#completed)
  - [Repeat](#repeat)
  - [Reading log](#reading-log)
  - [Notes](#notes)
    - [Notes graph](#notes-graph)
    - [Note context menu](#note-context-menu)
    - [Show the note](#show-the-note)
    - [Edit the note](#edit-the-note)
  - [System](#system)
    - [Material reading graphic](#material-reading-graphic)
    - [Tracker statistics](#tracker-statistics)
    - [Read pages statistics](#read-pages-statistics)
    - [Inserted notes statistics](#inserted-notes-statistics)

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
PostgreSQL, Manticore, the backend and the Vite dev server. It needs no `.env`; a `YOUTUBE_API_KEY` set there is picked up.
Every start migrates the database and rebuilds the search index. Changes in `tracker/` reload the backend,
changes in `frontend/` reach the browser through HMR; a changed `poetry.lock` needs `make dev` again.
There is no backup service, so backup and restore answer 503.

| Command | What it does |
|---|---|
| `make dev` | build and start the stand: frontend on `:8001`, API on `:8000`, PostgreSQL on `:7433` |
| `make dev-logs` | follow the logs of every service |
| `make dev-down` | stop the stand, keeping its data |
| `make dev-reset` | stop the stand and drop its database, search index and `node_modules` |

`DEV_API_PORT` and `DEV_DB_PORT` move the API and PostgreSQL to other host ports.

### Deployment
The stand is described in this repo: `docker-compose.yml`, the pinned versions in `deploy/versions.env`
and the nginx config in `deploy/nginx/`. nginx on the VM serves the frontend bundle and proxies `/api` to the tracker.
A pushed tag builds the tracker image and attaches the frontend bundle to the GitHub release of that tag.

Each component is deployed on its own from the local machine, over ssh to the host `tracker` (`DEPLOY_HOST` overrides it):

| Command | Deploys |
|---|---|
| `make deploy-tracker` | the tracker image: `tracker-app` and `tracker-matview-refresher` |
| `make deploy-frontend` | the frontend bundle, switched atomically |
| `make deploy-backup` | the fastbackup image, pinned as `BACKUP_VERSION` |
| `make deploy-search` | the Manticore image |
| `make deploy-nginx` | the whole nginx config, tested before the reload |
| `make deploy-firewall` | the nftables rules of the VM: ssh, http, https and ping in, the rest dropped |
| `make deploy-system` | package upgrades of the VM (apt, snap), purge of leftovers; `REBOOT=1` reboots when required |
| `make deploy-all` | tracker, frontend, backup, search and nginx; not `deploy-firewall` or `deploy-system` |
| `make deploy-status` | pinned versions against what runs on the VM |
| `make deploy-verify` | the same, failing unless every component runs its pinned version and nginx serves the site |

`VERSION=<version>` deploys another version for one run, which is also the rollback: `make deploy-frontend VERSION=291`.
A tracker rollback does not downgrade the database schema.

Frontend bundles are published from version 291 on: 290 and older have none, so they can be neither deployed nor
rolled back to. The first rollout is therefore `make patch`, a push of the tag, a finished `Build docker image` run
and then `make deploy-all`.

nginx must be 1.31 or newer and comes from the nginx.org mainline repository; security updates of the
distribution and of nginx are installed automatically by unattended-upgrades, without a reboot.

`make deploy-firewall` cannot lock the VM out: the rules remove themselves after 90 seconds unless
a new ssh connection and the site answer with them loaded. The rules live in their own nftables table
next to the tables of Docker; the distribution `nftables.service` must stay disabled, it flushes them all.

A fresh Ubuntu VM is prepared and fully deployed with
`make bootstrap DEPLOY_HOST=<host> ENV_FILE=<.env> LETSENCRYPT_EMAIL=<email>`;
the DNS record of the domain must already point to the VM.

### Authentication
The backend authenticates every request itself: without a session cookie it answers 401 to everything
except `/liveness`, `/readiness`, the login and the logout. nginx asks for no credentials.

Users live in the database and are managed on the VM:
`docker exec -it tracker-app python3 -m tracker.auth.cli create|set-password <username>`

A login lasts `AUTH_SESSION_TTL` (30 days by default) and is a cookie signed with `AUTH_SECRET_KEY`;
the cookie also carries the session counter of its user, which every request compares with the database.
Logging out or changing a password raises the counter, which closes every session of that user,
on every device; removing the user does the same. A new `AUTH_SECRET_KEY` (`openssl rand -hex 32`)
in `~/tracker/.env` followed by `make deploy-tracker` closes the sessions of everyone.

Restoring a backup restores the users as they were when it was taken, including the passwords
and the session counters: change the password after restoring a backup older than the last change.

The login is guarded by a request rate limit in nginx and by fail2ban, which bans an address for an hour
after 10 refused logins in 10 minutes. To lift a ban: `sudo fail2ban-client set tracker-login unbanip <ip>`.

A stand that still runs behind nginx basic auth moves to this scheme in this order:
1. add `AUTH_SECRET_KEY` to `~/tracker/.env` on the VM;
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
connections to the replaced tables. After `--restore` from the command line, run `docker compose restart tracker-app`.

## Structure
### Queue
This page contains books/articles/courses you plan to read, with basic analytics (for example,
an estimated reading time based on your average pace).
![Queue](docs/queue.png)

## Reading
This page contains materials you are currently reading.
![Reading](docs/reading.png)

## Completed
This page contains materials you’ve finished.
![Completed](docs/completed.png)

## Repeat
This page contains materials you want to reread (typically a month later or more).
The priority equals the number of months since the material was last read/repeated.
![Repeat](docs/repeat.png)

## Reading log
This page shows your reading log. A day is red if you read fewer pages than your average,
and green if you read more.
![Reading log](docs/reading_log.png)

## Notes
This page contains your notes (key ideas from what you read).
You can full-text search via Manticoresearch and filter notes by material or tags.
![Notes](docs/notes.png)

Guidelines:
* Create small notes with one idea in each note.
* Add _tags_ to group related ideas: `#health`, `#history`, `#linguistics`, etc.
* Add _links_ to help connect notes together using [Zettelkasten method](https://writingcooperative.com/zettelkasten-how-one-german-scholar-was-so-freakishly-productive-997e4e0ca125).
* Link notes together using the note ID format: `[[c2ed0ac7-fe4f-4a23-a00c-8f61d16398ea]]`

### Notes graph
This section shows a graph of all notes.
![Notes graph](docs/all_notes_graph.png)

There is also a graph for a selected material.
![Notes graph](docs/material_notes_graph.png)

### Note context menu
You can open a note from the context menu, edit it, or delete it.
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
This page includes charts and system tools (including backup/restore via the fastbackup service).

All charts show statistics for the selected time span (a week by default).
![System](docs/system.png)

### Material reading graphic
How the material was read over time:
![Reading material graphic](docs/reading_material.png)

### Tracker statistics
![Tracker statistics](docs/tracker_statistics.png)

### Read pages statistics
Read pages statistics for the selected time span.

* `Would be total` — how many pages would be read if there were no empty days;
* A day when a material was completed is marked in green.
![Read pages](docs/read_pages.png)

### Inserted notes statistics
Inserted notes statistics for the selected time span.

![Inserted notes](docs/inserted_notes.png)
