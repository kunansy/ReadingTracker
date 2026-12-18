#!/usr/bin/env bash
# Sourced by apply.sh and bootstrap.sh: the packages and the settings of the VM itself.
# Expects DEPLOY_DIR and die() from the caller.

readonly NGINX_MIN_VERSION=1.31
readonly FAIL2BAN_READY_SECONDS=30
readonly FAIL2BAN_LOGIN_LOG=/var/log/nginx/kunansy.auth.log
readonly KEYRINGS_DIR=/etc/apt/keyrings
# deploy/system mirrors the layout of /.
readonly SYSTEM_SOURCE_DIR="$DEPLOY_DIR/system"
readonly SSH_HARDENING_CONFIG=/etc/ssh/sshd_config.d/10-tracker-hardening.conf
readonly SYSTEM_BACKUP_DIR=/var/backups/tracker
# Docker of the VM is the docker-ce package or the snap, which has a config and a unit of its own.
readonly DOCKER_PACKAGE_CONFIG=${DOCKER_PACKAGE_CONFIG:-/etc/docker/daemon.json}
readonly DOCKER_SNAP_CONFIG_DIR=${DOCKER_SNAP_CONFIG_DIR:-/var/snap/docker/current/config}
readonly DOCKER_CONFIG_SOURCE="$SYSTEM_SOURCE_DIR/etc/docker/daemon.json"
readonly DOCKER_RELOAD_SECONDS=${DOCKER_RELOAD_SECONDS:-10}
# Removed packages whose leftover config is safe to purge; anything else may own data.
readonly LEGACY_NGINX_PACKAGES='^(nginx-common|libnginx-mod-.*)$'
readonly PURGEABLE_PACKAGES='^(linux-(image|modules|modules-extra|headers)-.*|lib.*|nginx-common|python[0-9.]+-minimal|modemmanager|usb-modeswitch|tcl[0-9.]+)(:.*)?$'

apt_get() {
    sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get --yes --quiet \
        -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"
}

os_codename() {
    # shellcheck source=/dev/null
    (. /etc/os-release && echo "$VERSION_CODENAME")
}

add_apt_repository() {
    local name=$1 key_url=$2 repository=$3

    sudo install -m 0755 -d "$KEYRINGS_DIR"
    sudo curl --fail --silent --show-error --location --output "$KEYRINGS_DIR/$name.asc" "$key_url"
    sudo chmod a+r "$KEYRINGS_DIR/$name.asc"
    echo "deb [arch=$(dpkg --print-architecture) signed-by=$KEYRINGS_DIR/$name.asc] $repository" |
        sudo tee "/etc/apt/sources.list.d/$name.list" >/dev/null
    # A release upgrade disables third-party repositories by renaming them.
    sudo rm -f "/etc/apt/sources.list.d/$name.list.distUpgrade"
}

install_system_files() {
    local path mode
    local -a files

    mapfile -t files < <(cd "$SYSTEM_SOURCE_DIR" && find . -type f -printf '%P\n' | sort)
    for path in "${files[@]}"; do
        # configure_docker installs it, where docker of this VM reads it.
        [[ $SYSTEM_SOURCE_DIR/$path != "$DOCKER_CONFIG_SOURCE" ]] || continue
        mode=644
        if [[ -x $SYSTEM_SOURCE_DIR/$path ]]; then
            mode=755
        fi
        sudo install -D -m "$mode" "$SYSTEM_SOURCE_DIR/$path" "/$path"
    done
}

installed_nginx_version() {
    if ! command -v nginx >/dev/null; then
        echo absent
        return
    fi
    nginx -v 2>&1 | sed -E 's|.*nginx/([0-9.]+).*|\1|'
}

require_nginx_version() {
    local version

    version=$(installed_nginx_version)
    [[ $version != absent ]] || die "nginx is not installed"
    dpkg --compare-versions "$version" ge "$NGINX_MIN_VERSION" ||
        die "nginx $version is installed, $NGINX_MIN_VERSION or newer is required"
}

configure_repositories() {
    add_apt_repository nginx https://nginx.org/keys/nginx_signing.key \
        "https://nginx.org/packages/mainline/ubuntu $(os_codename) nginx"
    install_system_files
    apt_get update
}

# The jail reads the nginx logs, so nginx must be installed first.
configure_fail2ban() {
    apt_get install fail2ban unattended-upgrades
    # A jail whose log is missing does not start, and nginx creates the file only with the site config.
    sudo test -e "$FAIL2BAN_LOGIN_LOG" ||
        sudo install -m 640 -o root -g adm /dev/null "$FAIL2BAN_LOGIN_LOG"
    sudo systemctl enable --quiet --now fail2ban
    # A reload fails until the server that has just started opens its socket.
    local deadline=$((SECONDS + FAIL2BAN_READY_SECONDS))
    until sudo fail2ban-client ping >/dev/null 2>&1; do
        ((SECONDS < deadline)) || die "fail2ban did not start in ${FAIL2BAN_READY_SECONDS}s"
        sleep 1
    done
    sudo systemctl reload fail2ban
}

# The settings of the hardening file, spelled the way sshd -T prints them.
ssh_hardening_settings() {
    awk '!/^#/ && NF { $1 = tolower($1); print }' "$SYSTEM_SOURCE_DIR$SSH_HARDENING_CONFIG"
}

# install_system_files has already put the hardening file in place.
configure_ssh() {
    local effective setting

    # A file sshd refuses must not stay: the next start of sshd would fail and lock the VM.
    if ! sudo sshd -t; then
        sudo rm -f "$SSH_HARDENING_CONFIG"
        die "sshd refuses its config with $SSH_HARDENING_CONFIG, the file is removed"
    fi
    # sshd keeps the first value it reads, so an earlier file silently wins.
    effective=$(sudo sshd -T) || die "cannot read the effective sshd config"
    while IFS= read -r setting; do
        grep -qixF "$setting" <<<"$effective" ||
            die "sshd does not apply '$setting', another file overrides $SSH_HARDENING_CONFIG"
    done < <(ssh_hardening_settings)
    sudo systemctl reload ssh || die "sshd did not reload"
}

docker_is_snap() {
    [[ -d $DOCKER_SNAP_CONFIG_DIR ]]
}

docker_daemon_config() {
    if docker_is_snap; then
        echo "$DOCKER_SNAP_CONFIG_DIR/daemon.json"
    else
        echo "$DOCKER_PACKAGE_CONFIG"
    fi
}

docker_unit() {
    if docker_is_snap; then
        echo snap.docker.dockerd.service
    else
        echo docker.service
    fi
}

# SIGHUP makes dockerd read its config again without a restart; the unit of the snap has no reload.
reload_docker() {
    sudo systemctl kill --signal=HUP --kill-whom=main "$(docker_unit)"
}

docker_keeps_containers() {
    [[ $(sudo docker info --format '{{.LiveRestoreEnabled}}' 2>/dev/null) == true ]]
}

wait_for_live_restore() {
    local deadline=$((SECONDS + DOCKER_RELOAD_SECONDS))

    until docker_keeps_containers; do
        ((SECONDS < deadline)) || return 1
        sleep 1
    done
}

docker_snap_is_held() {
    snap list docker 2>/dev/null | awk 'NR == 2 { print $NF }' | grep -q held
}

# live-restore keeps the containers running while the daemon restarts:
# a restarted OpenBao would be sealed, and the tracker down until an operator opens it.
# Not under the snap: its unit stops the containers with the daemon, see README.md.
configure_docker() {
    local config previous

    config=$(docker_daemon_config)
    previous=$config.previous
    sudo rm -f "$previous"
    if sudo test -f "$config"; then
        sudo cp -p "$config" "$previous"
    fi
    sudo install -D -m 644 "$DOCKER_CONFIG_SOURCE" "$config"

    if ! reload_docker || ! wait_for_live_restore; then
        # A config dockerd refuses must not stay: the next start of the daemon would fail.
        if sudo test -f "$previous"; then
            sudo mv "$previous" "$config"
        else
            sudo rm -f "$config"
        fi
        reload_docker || true
        die "docker did not turn live-restore on, $config is as it was"
    fi
    sudo rm -f "$previous"

    # snapd refreshes a snap on its own and restarts every container with it:
    # held, docker is refreshed by upgrade_system alone.
    if docker_is_snap; then
        sudo snap refresh --hold docker >/dev/null || die "cannot hold the docker snap"
    fi
}

configure_system() {
    configure_repositories
    configure_ssh
    configure_docker
    configure_fail2ban
}

purge_removed_packages() {
    local backup path package
    local -a removed purgeable=() kept=() existing=() conffiles

    mapfile -t removed < <(
        dpkg-query -W -f='${db:Status-Abbrev} ${binary:Package}\n' | awk '$1 == "rc" { print $2 }'
    )
    for package in "${removed[@]}"; do
        if [[ $package =~ $PURGEABLE_PACKAGES ]]; then
            purgeable+=("$package")
        else
            kept+=("$package")
        fi
    done
    if [[ ${#kept[@]} -gt 0 ]]; then
        echo "removed packages left for a manual purge: ${kept[*]}"
    fi
    [[ ${#purgeable[@]} -gt 0 ]] || return 0

    for path in etc/nginx etc/logrotate.d/nginx etc/default/nginx; do
        if [[ -e /$path ]]; then
            existing+=("$path")
        fi
    done
    if [[ ${#existing[@]} -eq 0 ]]; then
        apt_get purge "${purgeable[@]}"
        return 0
    fi
    # Only the newest archive is kept.
    backup="$SYSTEM_BACKUP_DIR/nginx-$(timestamp).tar.gz"
    sudo install -d -m 700 "$SYSTEM_BACKUP_DIR"
    sudo find "$SYSTEM_BACKUP_DIR" -maxdepth 1 -name 'nginx-*.tar.gz' -delete
    sudo sh -c 'umask 077 && tar -czf "$0" -C / "$@"' "$backup" "${existing[@]}"

    # The purge script of the distribution nginx deletes /etc/nginx and /var/log/nginx,
    # which belong to the installed nginx by now.
    for package in "${purgeable[@]}"; do
        if [[ $package =~ $LEGACY_NGINX_PACKAGES ]]; then
            sudo rm -f "/var/lib/dpkg/info/$package.postrm"
        fi
    done
    apt_get purge "${purgeable[@]}"

    # nginx-common, removed long ago, still lists config files of the installed nginx as its own.
    mapfile -t conffiles < <(dpkg-query -W -f='${Conffiles}\n' nginx | awk 'NF { print $1 }')
    for path in "${conffiles[@]}"; do
        if [[ ! -e $path ]] && sudo tar -tzf "$backup" "${path#/}" >/dev/null 2>&1; then
            sudo tar -xzf "$backup" -C / "${path#/}"
            echo "restored $path, which the purge removed"
        fi
    done
    sudo find /etc/nginx/modules-enabled -name '*.removed' -delete 2>/dev/null || true

    if ! sudo nginx -t; then
        sudo tar -xzf "$backup" -C /
        die "nginx config broke after the purge, /etc/nginx is restored from $backup"
    fi
}

upgrade_system() {
    apt_get update
    apt_get dist-upgrade
    apt_get autoremove --purge
    purge_removed_packages
    apt_get clean
    sudo snap refresh
    # Held by configure_docker, so the refresh above skips it.
    if docker_is_snap; then
        refresh_docker_snap
    fi
}

docker_snap_revision() {
    snap list docker | awk 'NR == 2 { print $3 }'
}

refresh_docker_snap() {
    local before after

    before=$(docker_snap_revision)
    sudo snap refresh docker
    after=$(docker_snap_revision)
    if [[ $after != "$before" ]]; then
        echo "warning: the docker snap went from revision $before to $after, which restarted every container" >&2
    fi
}

report_reboot() {
    if [[ -f /var/run/reboot-required ]]; then
        echo "reboot required by: $(sort -u /var/run/reboot-required.pkgs 2>/dev/null | tr '\n' ' ')"
        return 0
    fi
    echo "no reboot required"
    return 1
}
