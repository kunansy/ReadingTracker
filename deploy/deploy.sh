#!/usr/bin/env bash
# Runs on the local machine: uploads the stand description to the VM and applies one component.
# The ssh commands are built here on purpose, from constants and validated arguments.
# shellcheck disable=SC2029
set -euo pipefail

readonly REMOTE_DEPLOY_DIR=tracker/deploy
readonly SITE_URL=https://kunansy.ru
readonly REBOOT_POLL_SECONDS=5
readonly REBOOT_TIMEOUT_SECONDS=300

usage() {
    cat >&2 <<'EOF'
usage: deploy.sh <component> [version]

components:
  tracker | frontend | backup | search   deploy the version pinned in deploy/versions.env,
                                         or [version] for this run only
  nginx                                  install the whole nginx config and reload nginx
  firewall                               load the nftables rules; they roll back on their own
                                         unless a new ssh connection and the site still work
  system                                 upgrade the packages of the VM and purge leftovers;
                                         REBOOT=1 reboots when the upgrade requires it
  all                                    tracker, frontend, backup, search and nginx, pinned versions;
                                         not firewall or system
  status                                 pinned versions against what runs on the VM
  verify                                 status, failing unless everything runs its pinned version
  bootstrap                              prepare a fresh Ubuntu VM, then deploy all;
                                         needs ENV_FILE and LETSENCRYPT_EMAIL

environment:
  DEPLOY_HOST   ssh host of the VM, "tracker" by default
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

# The rules take themselves back unless this proves the VM is still reachable from here.
deploy_firewall() {
    local check_site=$1 confirm_env=

    ssh "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh firewall"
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

version_variable() {
    case $1 in
        tracker) echo TRACKER_VERSION ;;
        frontend) echo FRONTEND_VERSION ;;
        backup) echo BACKUP_VERSION ;;
        search) echo SEARCH_VERSION ;;
        *) die "component '$1' takes no version" ;;
    esac
}

[[ $# -ge 1 && $# -le 2 ]] || usage
component=$1
version=${2:-}
host=${DEPLOY_HOST:-tracker}

case $component in
    tracker | frontend | backup | search | nginx | system | firewall | all | status | verify | bootstrap) ;;
    *) usage ;;
esac

repo_root=$(cd "$(dirname "$0")/.." && pwd)
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

cp "$repo_root/docker-compose.yml" \
    "$repo_root/deploy/versions.env" \
    "$repo_root/deploy/remote/apply.sh" \
    "$repo_root/deploy/remote/bootstrap.sh" \
    "$repo_root/deploy/remote/system.sh" \
    "$stage/"
cp -R "$repo_root/deploy/nginx" "$stage/nginx"
cp -R "$repo_root/deploy/system" "$stage/system"
cp -R "$repo_root/deploy/firewall" "$stage/firewall"

if [[ -n $version ]]; then
    [[ $version =~ ^[0-9A-Za-z._-]+$ ]] || die "invalid version '$version'"
    variable=$(version_variable "$component")
    sed -i.orig -E "s/^${variable}=.*/${variable}=${version}/" "$stage/versions.env"
    rm "$stage/versions.env.orig"
    grep -qx "${variable}=${version}" "$stage/versions.env" || die "$variable is not in versions.env"
fi

apply_ssh_options=()
bootstrap_args=()
if [[ $component == bootstrap ]]; then
    [[ -f ${ENV_FILE:-} ]] || die "ENV_FILE must point to the .env of the stand"
    [[ ${LETSENCRYPT_EMAIL:-} =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || die "LETSENCRYPT_EMAIL must be an email"
    cp "$ENV_FILE" "$stage/env"
    bootstrap_args=("$LETSENCRYPT_EMAIL")
fi

COPYFILE_DISABLE=1 tar --no-xattrs -C "$stage" -cf - . |
    ssh "$host" "mkdir -p $REMOTE_DEPLOY_DIR && chmod 700 $REMOTE_DEPLOY_DIR \
        && rm -rf $REMOTE_DEPLOY_DIR/nginx $REMOTE_DEPLOY_DIR/system $REMOTE_DEPLOY_DIR/firewall && tar -C $REMOTE_DEPLOY_DIR -xf -"

if [[ $component == bootstrap ]]; then
    ssh "$host" "bash $REMOTE_DEPLOY_DIR/bootstrap.sh ${bootstrap_args[*]}"
    # The site is not deployed yet, so only ssh is checked.
    deploy_firewall false
    # Membership in the docker group granted by bootstrap applies to a new connection only,
    # and a multiplexed session reuses the one opened before it.
    apply_ssh_options=(-o ControlPath=none)
    component=all
fi

if [[ $component == firewall ]]; then
    deploy_firewall true
    exit 0
fi

ssh ${apply_ssh_options[@]+"${apply_ssh_options[@]}"} "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh $component"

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
