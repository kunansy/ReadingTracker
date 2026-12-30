#!/usr/bin/env bash
# Runs on the local machine: uploads the stand description to the VM and applies one component.
# The ssh commands are built here on purpose, from constants and validated arguments.
# shellcheck disable=SC2029
set -euo pipefail

readonly REMOTE_DEPLOY_DIR=tracker/deploy
readonly SITE_URL=https://kunansy.ru
readonly REBOOT_POLL_SECONDS=5
readonly REBOOT_TIMEOUT_SECONDS=300
readonly DEPLOY_TOKEN_SERVICE=tracker-openbao-deploy
# What `security` exits with when the Keychain has no such item.
readonly KEYCHAIN_ITEM_NOT_FOUND=44
# STAND_SEALED_STATUS of deploy/remote/apply.sh: the system deploy is done, OpenBao is sealed.
readonly STAND_SEALED_STATUS=3
# The paths deploy/knock.sh uses: the sequence the VM knows and the one it gets next.
readonly KNOCK_FILE="$HOME/.config/tracker/knock"
readonly KNOCK_NEXT_FILE="$KNOCK_FILE.next"

usage() {
    cat >&2 <<'EOF'
usage: deploy.sh <component> [version]

components:
  tracker | frontend | backup | search   deploy the version pinned in deploy/versions.env,
                                         or [version] for this run only
  database                               deploy PostgreSQL of the same major version
  database-preflight                     check that the database can move to the major version
                                         pinned in deploy/versions.env; changes nothing
  database-replicate                     start the new server and copy the database to it
  database-switch                        make the new server the database; writes are closed
                                         for seconds, a failure brings the old server back
  database-abort                         drop the new server before the switch, or return to the
                                         old one after an interrupted command
  database-rollback                      return to the old server after the switch; refuses when
                                         the data have changed, FORCE=1 leaves the changes behind
  secrets                                start OpenBao, the secret storage; it starts sealed
  secrets-init                           initialize an empty OpenBao: prints the unseal keys
                                         and the root token once
  secrets-unseal                         ask for unseal keys until OpenBao opens, then restart
                                         the tracker, with new credentials after a reboot
  secrets-configure                      write the policies and the AppRoles of deploy/openbao;
                                         asks for an administrator token
  secrets-deploy-token                   issue the token deploys log in with and keep it
                                         in the Keychain; asks for an administrator token
  nginx                                  install the whole nginx config and reload nginx
  firewall                               load the nftables rules; they roll back on their own
                                         unless a new ssh connection and the site still work;
                                         needs a knock sequence, see deploy/knock.sh
  system                                 upgrade the packages of the VM and purge leftovers;
                                         REBOOT=1 reboots when the upgrade requires it
  all                                    tracker, frontend, database, backup, search and nginx, pinned;
                                         a database of another major version stops it;
                                         not firewall, system or secrets
  status                                 pinned versions against what runs on the VM
  verify                                 status, failing unless everything runs its pinned version
  bootstrap                              prepare a fresh Ubuntu VM, start an empty OpenBao and
                                         create the database; safe to rerun;
                                         needs ENV_FILE, BACKUP_ENV_FILE, LETSENCRYPT_EMAIL
                                         and a knock sequence

environment:
  DEPLOY_HOST        ssh host of the VM, "tracker" by default
  BAO_DEPLOY_TOKEN   OpenBao token of the deploy, for tracker, all and secrets-unseal;
                     read from the Keychain when unset
EOF
    exit 2
}

die() {
    echo "error: $*" >&2
    exit 1
}

site_answers() {
    local status

    status=$(curl --silent --max-time 10 --output /dev/null --write-out '%{http_code}' "$SITE_URL") || return 1
    [[ $status == 200 ]]
}

# Runs before anything reaches the VM. Sets deployed_knock_file.
check_knock_setup() {
    local ssh_config file

    # The ssh of the operator would knock another sequence than the one deployed here.
    [[ ${TRACKER_KNOCK_FILE:-$KNOCK_FILE} == "$KNOCK_FILE" ]] ||
        die "TRACKER_KNOCK_FILE points to another file than $KNOCK_FILE; unset it and rerun"
    deployed_knock_file=$KNOCK_FILE
    for file in "$KNOCK_FILE" "$KNOCK_NEXT_FILE"; do
        [[ -e $file || -L $file ]] || continue
        TRACKER_KNOCK_FILE=$file "$repo_root/deploy/knock.sh" check ||
            die "the knock sequence is broken, nothing is changed"
        deployed_knock_file=$file
    done
    [[ -e $deployed_knock_file ]] || die "no knock sequence in $KNOCK_FILE; run: make knock-init"

    ssh_config=$(ssh -G "$host") || die "cannot read the ssh config of $host"
    grep -qE '^proxycommand .*knock\.sh' <<<"$ssh_config" ||
        die "ssh to $host does not knock; add to its Host in ~/.ssh/config: ProxyCommand ~/.config/tracker/knock.sh %h %p (a copy of deploy/knock.sh, see README.md)"
}

# A failed login is no proof: sshd refuses a key on an open port too. Hence the log of the client.
check_ssh_needs_knock() {
    local log

    log=$(ssh -n -v -o ProxyCommand=none -o ControlPath=none -o ConnectTimeout=5 \
        -o ConnectionAttempts=1 -o BatchMode=yes "$host" true 2>&1) || true
    case $log in
        *"Connection established."*)
            die "the ssh of $host answers without a knock; the rules roll back on their own. If another ssh from this network has just knocked, rerun"
            ;;
        *"connect to address "*" timed out"*) ;;
        *) die "cannot probe the ssh of $host without a knock; the rules roll back on their own" ;;
    esac
}

# The connection may break after the VM has confirmed the rules, so the outcome is not known here.
explain_unconfirmed_knock() {
    local next current

    next=$(printf %q "$KNOCK_NEXT_FILE")
    current=$(printf %q "$KNOCK_FILE")
    cat >&2 <<EOF
The new knock sequence stays in $KNOCK_NEXT_FILE, $KNOCK_FILE is not changed.
Unconfirmed rules roll back in 90 seconds. Wait two minutes and run:
  ssh -o ControlPath=none $host true
If it connects, the previous rules are back: fix the error above and rerun.
If it does not, the VM may have kept the new rules; run:
  TRACKER_KNOCK_FILE=$next ssh -o ControlPath=none $host true
and if this one connects, keep the new sequence:
  mv $next $current
EOF
}

on_exit() {
    rm -rf "$stage"
    if $knock_unconfirmed; then
        explain_unconfirmed_knock
    fi
}

promote_knock() {
    knock_unconfirmed=false
    mv -f "$KNOCK_NEXT_FILE" "$KNOCK_FILE" ||
        die "the new firewall rules are confirmed and stay, but ssh to $host fails until you run: mv $(printf %q "$KNOCK_NEXT_FILE") $(printf %q "$KNOCK_FILE"); after that rerun an interrupted bootstrap"
}

# The rules take themselves back unless this proves the VM is still reachable from here.
deploy_firewall() {
    local check_site=$1 confirm_env='' sequence

    sequence=$(cat "$deployed_knock_file") || die "cannot read $deployed_knock_file"
    if [[ $deployed_knock_file == "$KNOCK_NEXT_FILE" ]]; then
        knock_unconfirmed=true
    fi
    # Through stdin: the ports are in no command line on either machine.
    printf '%s\n' "$sequence" | ssh "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh firewall"
    # Before the first knock, which opens the port to this address for a while.
    check_ssh_needs_knock
    export TRACKER_KNOCK_FILE=$deployed_knock_file
    # ControlPath=none: a multiplexed connection would reuse the one opened before the rules.
    ssh -o ControlPath=none -o ConnectTimeout=10 "$host" true ||
        die "no new ssh connection with the new firewall rules; they roll back on their own"
    if $check_site; then
        site_answers || die "$SITE_URL does not answer with the new firewall rules; they roll back on their own"
    else
        # Before the first deploy there is no container to probe from.
        confirm_env="FIREWALL_SKIP_CONTAINER_CHECK=1 "
    fi
    ssh -o ControlPath=none "$host" "${confirm_env}bash $REMOTE_DEPLOY_DIR/apply.sh firewall-confirm"
    if [[ $deployed_knock_file == "$KNOCK_NEXT_FILE" ]]; then
        promote_knock
    fi
    export TRACKER_KNOCK_FILE=$KNOCK_FILE
}

reboot_required() {
    local status=0

    ssh "$host" "test -f /var/run/reboot-required" || status=$?
    case $status in
        0) return 0 ;;
        1) return 1 ;;
        *) die "cannot check whether $host needs a reboot, ssh exited with $status" ;;
    esac
}

boot_id() {
    ssh -o ControlPath=none -o ConnectTimeout=5 "$host" "cat /proc/sys/kernel/random/boot_id"
}

apply() {
    ssh ${apply_ssh_options[@]+"${apply_ssh_options[@]}"} "$host" "${apply_env}bash $REMOTE_DEPLOY_DIR/apply.sh $1"
}

# apply.sh reads the token from stdin: it is in no command line on either machine.
apply_with_token() {
    printf '%s\n' "$2" | apply "$1"
}

# Empty when there is none.
find_deploy_token() {
    local token=${BAO_DEPLOY_TOKEN:-} status=0

    if [[ -z $token ]] && command -v security >/dev/null; then
        token=$(security find-generic-password -s "$DEPLOY_TOKEN_SERVICE" -w 2>/dev/null) || status=$?
        case $status in
            0) ;;
            "$KEYCHAIN_ITEM_NOT_FOUND") token= ;;
            # A locked Keychain must not pass for a missing token: the operator would issue another.
            *) die "cannot read the Keychain item $DEPLOY_TOKEN_SERVICE, security exited with $status" ;;
        esac
    fi
    echo "$token"
}

deploy_token() {
    local token

    token=$(find_deploy_token)
    [[ -n $token ]] ||
        die "no OpenBao token of the deploy: set BAO_DEPLOY_TOKEN or run 'make secrets-deploy-token'"
    echo "$token"
}

# ask_secret <prompt>: read from the terminal without an echo.
ask_secret() {
    local value

    read -rs -p "$1: " value
    echo >&2
    [[ -n $value ]] || die "nothing entered"
    echo "$value"
}

# The token is already issued: when it cannot be stored, it is printed instead of lost.
store_deploy_token() {
    local token=$1 account

    [[ -n $token ]] || die "OpenBao issued no token"
    if ! command -v security >/dev/null; then
        echo "no Keychain here; pass this token to deploys as BAO_DEPLOY_TOKEN:"
        echo "$token"
        return
    fi
    account=${USER:-$(id -un)}
    # Through stdin: an argument would show the token to every process of this machine.
    # The token is quoted into a command of `security`, hence the check of its characters.
    if [[ $token =~ ^[A-Za-z0-9._-]+$ && $account =~ ^[A-Za-z0-9._-]+$ ]] &&
        printf 'add-generic-password -U -a "%s" -s "%s" -w "%s"\n' "$account" "$DEPLOY_TOKEN_SERVICE" "$token" |
        security -i >/dev/null; then
        echo "the token of the deploy is in the Keychain item $DEPLOY_TOKEN_SERVICE"
    else
        echo "the Keychain did not take the token; pass it to deploys as BAO_DEPLOY_TOKEN:" >&2
        echo "$token"
        return 1
    fi
}

# Each run of `bao operator unseal` takes one key share on the terminal.
unseal_secrets() {
    local state

    while true; do
        state=$(apply secrets-state) || die "cannot read the state of OpenBao on $host"
        [[ $state == sealed ]] || break
        ssh -t "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh secrets-unseal-share"
    done
    [[ $state == unsealed ]] || die "OpenBao is '$state', there is nothing to unseal"
}

version_variable() {
    case $1 in
        tracker) echo TRACKER_VERSION ;;
        frontend) echo FRONTEND_VERSION ;;
        backup) echo BACKUP_VERSION ;;
        search) echo SEARCH_VERSION ;;
        database) echo POSTGRES_VERSION ;;
        *) die "component '$1' takes no version" ;;
    esac
}

[[ $# -ge 1 && $# -le 2 ]] || usage
component=$1
version=${2:-}
host=${DEPLOY_HOST:-tracker}

case $component in
    tracker | frontend | backup | search | nginx | system | firewall | all | status | verify | bootstrap) ;;
    secrets | secrets-init | secrets-unseal | secrets-configure | secrets-deploy-token) ;;
    database | database-preflight | database-replicate | database-switch | database-abort | database-rollback) ;;
    *) usage ;;
esac

repo_root=$(cd "$(dirname "$0")/.." && pwd)
case $component in
    firewall | bootstrap) check_knock_setup ;;
esac
knock_unconfirmed=false
stage=$(mktemp -d)
trap on_exit EXIT

cp "$repo_root/docker-compose.yml" \
    "$repo_root/deploy/versions.env" \
    "$repo_root/deploy/remote/apply.sh" \
    "$repo_root/deploy/remote/bootstrap.sh" \
    "$repo_root/deploy/remote/database.sh" \
    "$repo_root/deploy/remote/system.sh" \
    "$stage/"
cp -R "$repo_root/deploy/nginx" "$stage/nginx"
cp -R "$repo_root/deploy/system" "$stage/system"
cp -R "$repo_root/deploy/firewall" "$stage/firewall"
# Only with the components that apply it: any other deploy would leave a config on the VM
# that the next restart of OpenBao picks up unannounced.
uploads_openbao=false
case $component in
    secrets | secrets-configure | bootstrap)
        uploads_openbao=true
        cp -R "$repo_root/deploy/openbao" "$stage/openbao"
        ;;
esac

if [[ -n $version ]]; then
    [[ $version =~ ^[0-9A-Za-z._-]+$ ]] || die "invalid version '$version'"
    variable=$(version_variable "$component")
    sed -i.orig -E "s/^${variable}=.*/${variable}=${version}/" "$stage/versions.env"
    rm "$stage/versions.env.orig"
    grep -qx "${variable}=${version}" "$stage/versions.env" || die "$variable is not in versions.env"
fi

apply_ssh_options=()
apply_env=
if [[ $component == database-rollback && ${FORCE:-} == 1 ]]; then
    apply_env="FORCE=1 "
fi
bootstrap_args=()
apply_status=0
if [[ $component == bootstrap ]]; then
    [[ -f ${ENV_FILE:-} ]] || die "ENV_FILE must point to the .env of the stand"
    [[ -f ${BACKUP_ENV_FILE:-} ]] || die "BACKUP_ENV_FILE must point to the .env.backup of the stand"
    [[ ${LETSENCRYPT_EMAIL:-} =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || die "LETSENCRYPT_EMAIL must be an email"
    cp "$ENV_FILE" "$stage/env"
    cp "$BACKUP_ENV_FILE" "$stage/env.backup"
    bootstrap_args=("$LETSENCRYPT_EMAIL")
fi

# openbao is unpacked as openbao.new: the container of OpenBao mounts openbao itself,
# which apply.sh fills file by file.
COPYFILE_DISABLE=1 tar --no-xattrs -C "$stage" -cf - . |
    ssh "$host" "mkdir -p $REMOTE_DEPLOY_DIR && chmod 700 $REMOTE_DEPLOY_DIR \
        && rm -rf $REMOTE_DEPLOY_DIR/nginx $REMOTE_DEPLOY_DIR/system $REMOTE_DEPLOY_DIR/firewall $REMOTE_DEPLOY_DIR/openbao.new \
        && tar -C $REMOTE_DEPLOY_DIR --transform 's,^\./openbao,./openbao.new,' -xf -"
if [[ $uploads_openbao == true ]]; then
    ssh "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh openbao-install"
fi

if [[ $component == bootstrap ]]; then
    ssh "$host" "bash $REMOTE_DEPLOY_DIR/bootstrap.sh ${bootstrap_args[*]}"
    # The site is not deployed yet, so only ssh is checked.
    deploy_firewall false
    # Membership in the docker group granted by bootstrap applies to a new connection only,
    # and a multiplexed session reuses the one opened before it.
    apply_ssh_options=(-o ControlPath=none)
    apply secrets
    # Asked for only now: a rerun finds the database of the first run, which keeps its password.
    database_state=$(apply database-state) || die "cannot tell whether $host has a database"
    if [[ $database_state == absent ]]; then
        database_password=$(ask_secret "Password for the user of the new database")
        apply_with_token database-init "$database_password"
        echo "The VM is prepared and the database is empty: store the password entered above as DB_PASSWORD."
    else
        echo "The VM is prepared; the database exists and keeps the password it was created with."
    fi
    cat <<'EOF'
The tracker starts only with its secrets in OpenBao: follow "First rollout" in README.md
from 'make secrets-init' on and finish with 'make deploy-all' instead of 'make deploy-tracker'.
EOF
    exit 0
fi

case $component in
    firewall)
        deploy_firewall true
        exit 0
        ;;
    secrets-init)
        ssh -t "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh secrets-init"
        exit 0
        ;;
    secrets-unseal)
        unseal_secrets
        # Needed only when a reboot has dropped the credentials of the tracker.
        token=$(find_deploy_token)
        apply_with_token secrets-restore "$token"
        exit 0
        ;;
    secrets-configure)
        token=$(ask_secret "OpenBao administrator token")
        apply_with_token secrets-configure "$token"
        exit 0
        ;;
    secrets-deploy-token)
        token=$(ask_secret "OpenBao administrator token")
        new_deploy_token=$(apply_with_token secrets-deploy-token "$token")
        store_deploy_token "$new_deploy_token"
        exit 0
        ;;
    tracker | all)
        token=$(deploy_token)
        apply_with_token "$component" "$token"
        ;;
    system)
        # A sealed OpenBao does not stop the reboot below, which would seal it anyway.
        apply system || apply_status=$?
        [[ $apply_status == 0 || $apply_status == "$STAND_SEALED_STATUS" ]] || exit "$apply_status"
        ;;
    *) apply "$component" ;;
esac

if [[ $component == system ]]; then
    # ControlPath=none: a multiplexed connection would not meet the reloaded sshd.
    ssh -o ControlPath=none -o ConnectTimeout=10 "$host" true ||
        die "no new ssh connection to $host after the system deploy"
fi

if [[ $component == system && ${REBOOT:-} == 1 ]] && reboot_required; then
    echo "rebooting $host"
    boot_before=$(boot_id) || die "cannot read the boot id of $host"
    ssh "$host" "sudo systemctl reboot" || true
    deadline=$((SECONDS + REBOOT_TIMEOUT_SECONDS))
    # ssh keeps answering while the VM shuts down; only a new boot id proves it came back.
    until boot_after=$(boot_id 2>/dev/null) && [[ -n $boot_after && $boot_after != "$boot_before" ]]; do
        ((SECONDS < deadline)) || die "$host is not back after ${REBOOT_TIMEOUT_SECONDS}s"
        sleep "$REBOOT_POLL_SECONDS"
    done
    ssh -o ControlPath=none "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh verify-wait"
fi

[[ $apply_status == 0 ]] || die "the system deploy is done, but OpenBao is sealed; run: make secrets-unseal"
