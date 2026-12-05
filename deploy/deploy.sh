#!/usr/bin/env bash
# Runs on the local machine: uploads the stand description to the VM and applies one component.
set -euo pipefail

readonly REMOTE_DEPLOY_DIR=tracker/deploy

usage() {
    cat >&2 <<'EOF'
usage: deploy.sh <component> [version]

components:
  tracker | frontend | backup | search   deploy the version pinned in deploy/versions.env,
                                         or [version] for this run only
  nginx                                  install the whole nginx config and reload nginx
  all                                    every component, pinned versions
  status                                 pinned versions against what runs on the VM
  bootstrap                              prepare a fresh Ubuntu VM, then deploy all;
                                         needs ENV_FILE, HTPASSWD_FILE and LETSENCRYPT_EMAIL

environment:
  DEPLOY_HOST   ssh host of the VM, "tracker" by default
EOF
    exit 2
}

die() {
    echo "error: $*" >&2
    exit 1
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
    tracker | frontend | backup | search | nginx | all | status | bootstrap) ;;
    *) usage ;;
esac

repo_root=$(cd "$(dirname "$0")/.." && pwd)
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

cp "$repo_root/docker-compose.yml" \
    "$repo_root/deploy/versions.env" \
    "$repo_root/deploy/remote/apply.sh" \
    "$repo_root/deploy/remote/bootstrap.sh" \
    "$stage/"
cp -R "$repo_root/deploy/nginx" "$stage/nginx"

if [[ -n $version ]]; then
    [[ $version =~ ^[0-9A-Za-z._-]+$ ]] || die "invalid version '$version'"
    variable=$(version_variable "$component")
    sed -i.orig -E "s/^${variable}=.*/${variable}=${version}/" "$stage/versions.env"
    rm "$stage/versions.env.orig"
    grep -qx "${variable}=${version}" "$stage/versions.env" || die "$variable is not in versions.env"
fi

bootstrap_args=()
if [[ $component == bootstrap ]]; then
    [[ -f ${ENV_FILE:-} ]] || die "ENV_FILE must point to the .env of the stand"
    [[ -f ${HTPASSWD_FILE:-} ]] || die "HTPASSWD_FILE must point to the nginx basic auth file"
    [[ ${LETSENCRYPT_EMAIL:-} =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || die "LETSENCRYPT_EMAIL must be an email"
    cp "$ENV_FILE" "$stage/env"
    cp "$HTPASSWD_FILE" "$stage/htpasswd"
    bootstrap_args=("$LETSENCRYPT_EMAIL")
fi

COPYFILE_DISABLE=1 tar -C "$stage" -cf - . |
    ssh "$host" "mkdir -p $REMOTE_DEPLOY_DIR && chmod 700 $REMOTE_DEPLOY_DIR \
        && rm -rf $REMOTE_DEPLOY_DIR/nginx && tar -C $REMOTE_DEPLOY_DIR -xf -"

if [[ $component == bootstrap ]]; then
    ssh "$host" "bash $REMOTE_DEPLOY_DIR/bootstrap.sh ${bootstrap_args[*]}"
    # A new session, so that membership in the docker group granted by bootstrap applies.
    component=all
fi

ssh "$host" "bash $REMOTE_DEPLOY_DIR/apply.sh $component"
