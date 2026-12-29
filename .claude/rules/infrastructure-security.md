---
paths:
  - "deploy/**"
  - "docker-compose*.yml"
  - "Dockerfile"
  - "Makefile"
  - ".github/workflows/**"
---

# Infrastructure security rules

Guarantees every change must keep:

1. From the internet only TCP 22, 80 and 443 and UDP 443 (HTTP/3) answer.
2. A compromised container gains no rights on the host and cannot reach its ssh.
3. A compromised container reads only its own secrets and cannot exhaust the VM.

The ssh key of `ubuntu` equals root (`NOPASSWD`, group `docker`). This risk is accepted,
so nothing may open a new path to that user.

## Containers

- Every production service has `cap_drop: ALL`, `no-new-privileges`, `mem_limit` and `pids_limit`.
- Every process runs with a UID other than 0 and 1000: 1000 is `ubuntu` on the host.
- Never use `privileged`, `cap_add`, `devices`, the host network, PID or IPC namespace, or an
  unconfined seccomp or AppArmor profile.
- Never mount `docker.sock`, `/`, `/etc`, `/proc`, `/sys`, `/root` or a home directory.
  Mount the narrowest path, read-only unless the service writes to it, and add it to the
  allowed paths of `deploy/tests/compose-policy.sh`.
- Use `read_only: true` with a `tmpfs` where the image allows it.
- The sum of the memory limits, `tracker-db-next` included, stays below the memory of the VM:
  it has no swap.

## Network

- Publish a port on `127.0.0.1` only. A public service goes through nginx.
- A new public port needs approval, a firewall rule and an update of guarantee 1.
- Containers may open TCP 80 and 443 and UDP 443 of the host and nothing else there.
- `tracker-secrets` publishes no port and stays in its internal network alone.
- A service joins only the networks it needs. An unrelated project gets its own network.
- Change the firewall only through `make deploy-firewall`, which rolls back on its own.
  Never run `nft flush ruleset`.

## Secrets

- Secrets of the tracker live in OpenBao, never in git, an image, a build argument or a log.
- A service gets only the secrets it reads. `.env` is shared: put no secret in it.
- An OpenBao policy names exact paths, without wildcards. Credential files have mode 0400.
- Remove a secret in the change that removes its last reader, and revoke it at its issuer.

## Host

- Root login and passwords stay disabled in ssh. A new key, user, sudo rule or member of
  `docker` or `sudo` needs approval.
- Change the VM through the files in `deploy/`. Copy an urgent manual fix to the repository
  the same day.
- Remove a retired service completely: container, nginx site, certificate, secrets, packages.
- After an upgrade of openssh, nginx or fail2ban check that every jail still matches real refusals.

## Supply chain

- Pin image versions in `deploy/versions.env` and GitHub Actions by commit hash.
- Install packages only from the distribution or a signed repository. Never pipe curl into a shell.
- Workflows get the least `permissions`. A pull request job gets no deploy secrets.

## Exceptions

An exception needs the user's approval. Record it below: what, why, the compensating control and
when to review it. Never weaken a check to make a deploy pass.

None at the moment.

## Before a change is done

1. A new guarantee has a check, in `deploy/tests/compose-policy.sh` or `verify_stand`, and the
   check was seen failing.
2. The smoke tests for the changed parts and `make lint-shell` pass.
3. After the deploy `make deploy-verify` passes. A changed option works only after the container is
   recreated: check it with `docker inspect`, not in the compose file.
4. After a change of ports, networks or the firewall, scan the VM from outside, probe port 22
   of the host from a container and request the site over HTTP/3: a TCP scan does not see UDP 443.
