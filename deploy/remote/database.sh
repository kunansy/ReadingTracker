#!/usr/bin/env bash
# Sourced by apply.sh: moves the database to another major version of PostgreSQL by logical
# replication to a second server, see "Upgrading PostgreSQL" in README.md.
# Every step names its own failure: set -e does not apply inside $( ) and in a condition.
# Expects PROJECT_DIR, the pinned versions and the helpers of apply.sh.

readonly DATABASE_CONTAINER=tracker-db
readonly DATABASE_NEXT_CONTAINER=tracker-db-next
readonly DATABASE_NETWORK=tracker-net
readonly DATABASE_DATA_DIR=/var/lib/postgresql
# The publication, the subscription, its slot and the role of the replication.
readonly DATABASE_UPGRADE_NAME=tracker_upgrade
readonly DATABASE_VOLUME_LABEL=tracker.database-upgrade
# Whoever else is in the network may write to the database and is not reconnected after the switch.
readonly DATABASE_CLIENTS=${DATABASE_CLIENTS:-"tracker-app tracker-backup tracker-search $DATABASE_CONTAINER $DATABASE_NEXT_CONTAINER"}
readonly DATABASE_STATEMENT_TIMEOUT=30s
readonly DATABASE_POLL_SECONDS=${DATABASE_POLL_SECONDS:-0.2}
readonly DATABASE_SYNC_TIMEOUT_SECONDS=${DATABASE_SYNC_TIMEOUT_SECONDS:-600}
readonly DATABASE_START_TIMEOUT_SECONDS=${DATABASE_START_TIMEOUT_SECONDS:-60}
readonly DATABASE_FENCE_TIMEOUT_SECONDS=${DATABASE_FENCE_TIMEOUT_SECONDS:-5}
readonly DATABASE_DRAIN_SECONDS=${DATABASE_DRAIN_SECONDS:-5}
readonly DATABASE_CATCH_UP_SECONDS=${DATABASE_CATCH_UP_SECONDS:-15}
# Longer than the graceful_timeout of gunicorn, 30 s, which an old worker may spend on a long request.
readonly DATABASE_RELOAD_SECONDS=${DATABASE_RELOAD_SECONDS:-40}
readonly DATABASE_MAX_LAG_BYTES=$((16 * 1024 * 1024))
readonly DATABASE_SPARE_DISK_KB=$((1024 * 1024))
# What the source looked like when the replication started.
readonly DATABASE_SCHEMA_FILE="$PROJECT_DIR/database-schema.sha256"
# One record of the last switch: the server `make database-rollback` goes back to, the server
# it left, and the digest of the data both had.
readonly DATABASE_PREVIOUS_FILE="$PROJECT_DIR/database-previous.env"
# The record of the switch before, valid again when the last one is undone.
readonly DATABASE_EARLIER_FILE="$PROJECT_DIR/database-earlier.env"
# The volumes that may have taken writes after a switch, one a line: no script deletes them.
readonly DATABASE_WRITTEN_FILE="$PROJECT_DIR/database-written-volumes"
readonly DATABASE_LOCK_FILE="$PROJECT_DIR/database.lock"
readonly DATABASE_USER_SCHEMAS="n.nspname NOT LIKE 'pg\_%' AND n.nspname <> 'information_schema'"

# wait_until <seconds> <command...>
wait_until() {
    local deadline=$((SECONDS + $1))
    shift

    until "$@"; do
        ((SECONDS <= deadline)) || return 1
        sleep "$DATABASE_POLL_SECONDS"
    done
}

# database_sql <container>: runs the SQL on stdin, prints a row a line.
# It may write to a read-only server, and a failed statement does not get into the server log:
# one of them carries a password.
database_sql() {
    # shellcheck disable=SC2016
    docker exec --interactive \
        --env PGOPTIONS="-c default_transaction_read_only=off -c log_statement=none -c log_min_error_statement=panic -c statement_timeout=$DATABASE_STATEMENT_TIMEOUT" \
        "$1" sh -c 'exec psql --no-psqlrc --quiet --tuples-only --no-align --set ON_ERROR_STOP=1 \
            --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"'
}

# database_query <container> <SQL without a secret>
database_query() {
    database_sql "$1" <<<"$2"
}

# What a client that opens a new connection gets.
server_read_only() {
    # shellcheck disable=SC2016
    docker exec "$1" sh -c 'exec psql --no-psqlrc --tuples-only --no-align \
        --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --command "SHOW default_transaction_read_only"'
}

server_read_only_is() {
    [[ $(server_read_only "$1" 2>/dev/null) == "$2" ]]
}

# set_read_only <container> <on|off>: succeeds once a new connection proves it. The postmaster
# signals the older connections before it serves a new one, so the proof covers them too.
set_read_only() {
    local statement="ALTER SYSTEM SET default_transaction_read_only = on;"

    [[ $2 == on ]] || statement="ALTER SYSTEM RESET default_transaction_read_only;"
    database_query "$1" "$statement" || return 1
    database_query "$1" "SELECT pg_reload_conf();" >/dev/null || return 1
    wait_until "$DATABASE_FENCE_TIMEOUT_SECONDS" server_read_only_is "$1" "$2"
}

server_version() {
    database_query "$1" "SHOW server_version;"
}

major_version() {
    echo "${1%%.*}"
}

# Fails for a container that does not exist.
server_volume() {
    docker inspect --format \
        "{{range .Mounts}}{{if eq .Destination \"$DATABASE_DATA_DIR\"}}{{.Name}}{{end}}{{end}}" "$1"
}

server_runs() {
    [[ $(container_status "$1" 2>/dev/null) == running ]]
}

# Every container that mounts the volume, stopped ones too.
volume_containers() {
    docker ps --all --filter "volume=$1" --format '{{.Names}}'
}

# Compose creates the new container as <id>_tracker-db and renames it once the old one is gone;
# killed in between, it leaves a container that never ran and still holds the volume.
remove_unfinished_containers() {
    local names name

    names=$(docker ps --all --filter status=created --format '{{.Names}}') || return 1
    while IFS= read -r name; do
        [[ $name == *"_$DATABASE_CONTAINER" ]] || continue
        docker rm "$name" >/dev/null || return 1
    done <<<"$names"
}

# compose_database <version> <volume> <service>: the environment overrides versions.env.
compose_database() {
    POSTGRES_VERSION=$1 POSTGRES_VOLUME=$2 compose up --detach --no-build --no-deps "$3"
}

# version_matches <server version> <image tag>: 19.1 matches the tags 19.1 and 19.
version_matches() {
    [[ $1 == "$2" || $1 == "$2".* ]]
}

server_answers() {
    version_matches "$(server_version "$1" 2>/dev/null)" "$2" &&
        docker exec "$1" pg_isready --quiet --host 127.0.0.1
}

# replace_server <version> <volume>: starts tracker-db on another volume.
replace_server() {
    local others

    remove_unfinished_containers || return 1
    others=$(volume_containers "$2") || return 1
    others=$(grep -vxF "$DATABASE_CONTAINER" <<<"$others" || true)
    # Two servers on one data directory destroy it.
    [[ -z $others ]] || {
        echo "error: the volume $2 is mounted by $others" >&2
        return 1
    }
    compose_database "$1" "$2" "$DATABASE_CONTAINER" || return 1
    wait_until "$DATABASE_START_TIMEOUT_SECONDS" server_answers "$DATABASE_CONTAINER" "$1" || {
        docker logs --tail 30 "$DATABASE_CONTAINER" >&2 || true
        echo "error: $DATABASE_CONTAINER does not answer as PostgreSQL $1" >&2
        return 1
    }
}

database_is_locked=false

# Holds until the script ends. macOS, where only the tests run, has no flock.
lock_database() {
    ! $database_is_locked || return 0
    command -v flock >/dev/null || return 0
    exec 9>"$DATABASE_LOCK_FILE"
    flock --nonblock 9 ||
        die "another deploy or database command is still running; the logs of the latter are $PROJECT_DIR/database-*.log"
    database_is_locked=true
}

require_no_database_upgrade() {
    local status=0

    container_exists "$DATABASE_NEXT_CONTAINER" || status=$?
    case $status in
        1) ;;
        0) die "a database upgrade is in progress; finish it with 'make database-switch' or drop it with 'make database-abort'" ;;
        *) die "cannot tell whether a database upgrade is in progress" ;;
    esac
}

# The servers of a minor version share their data; another major version needs the upgrade.
require_same_database() {
    local status=0 version volume

    container_exists "$DATABASE_CONTAINER" || status=$?
    case $status in
        0) ;;
        1) return 0 ;;
        *) die "cannot tell whether $DATABASE_CONTAINER is deployed" ;;
    esac
    # Of the image: a server that is down must still be deployable.
    version=$(database_running_version)
    [[ $(major_version "$version") == "$(major_version "$POSTGRES_VERSION")" ]] ||
        die "$DATABASE_CONTAINER runs PostgreSQL $version and $POSTGRES_VERSION is pinned; upgrade it with 'make database-preflight', 'make database-replicate' and 'make database-switch'"
    volume=$(server_volume "$DATABASE_CONTAINER") || die "cannot read the volume of $DATABASE_CONTAINER"
    [[ $volume == "$POSTGRES_VOLUME" ]] ||
        die "$DATABASE_CONTAINER keeps its data in $volume and POSTGRES_VOLUME is $POSTGRES_VOLUME"
}

database_container_id() {
    docker inspect --format '{{.Id}}' "$DATABASE_CONTAINER" 2>/dev/null || echo absent
}

deploy_database() {
    local before

    lock_database
    require_no_database_upgrade
    require_same_database
    before=$(database_container_id)
    deploy_services "$DATABASE_CONTAINER"
    if [[ $(database_container_id) != "$before" ]] && server_runs tracker-app; then
        reload_tracker || die "$DATABASE_CONTAINER is replaced, but the tracker did not reconnect; run: docker restart tracker-app"
    fi
}

# --- What the upgrade checks ---

database_problems=()

problem() {
    database_problems+=("$*")
}

# expect_none <description> <query of the source>: every row it prints is a problem.
expect_none() {
    local rows

    rows=$(database_query "$DATABASE_CONTAINER" "$2") || die "cannot check: $1"
    [[ -z $rows ]] || problem "$1: $(tr '\n' ' ' <<<"$rows")"
}

# expect_no_relations <description> <condition on pg_class c>
expect_no_relations() {
    expect_none "$1" "SELECT format('%I.%I', n.nspname, c.relname)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE $DATABASE_USER_SCHEMAS AND $2
        ORDER BY 1;"
}

check_versions() {
    local version volume image_version

    version=$(server_version "$DATABASE_CONTAINER") || die "$DATABASE_CONTAINER does not answer"
    volume=$(server_volume "$DATABASE_CONTAINER") || die "cannot read the volume of $DATABASE_CONTAINER"
    image_version=$(database_running_version)
    echo "from PostgreSQL $version in $volume to $POSTGRES_VERSION in $POSTGRES_VOLUME"

    [[ $(major_version "$version") != "$(major_version "$POSTGRES_VERSION")" ]] ||
        problem "$version and $POSTGRES_VERSION are one major version; run: make deploy-database"
    # The way back starts the same image again.
    version_matches "$version" "$image_version" ||
        problem "$DATABASE_CONTAINER runs the image tag $image_version, not $version: pin POSTGRES_VERSION=$(major_version "$version") and run 'make deploy-database' first"
    [[ $volume != "$POSTGRES_VOLUME" ]] ||
        problem "POSTGRES_VOLUME is still the volume of PostgreSQL $version: give the new version its own"
}

check_target_is_free() {
    local state

    state=$(volume_state "$POSTGRES_VOLUME")
    [[ $state == absent ]] ||
        problem "the volume $POSTGRES_VOLUME exists; if an earlier attempt left it, run: make database-abort"
}

check_source_settings() {
    local wal_level version_number value

    server_read_only_is "$DATABASE_CONTAINER" off ||
        problem "$DATABASE_CONTAINER is read-only; if a switch or a rollback was interrupted, run: make database-abort"
    wal_level=$(database_query "$DATABASE_CONTAINER" "SHOW wal_level;") || die "cannot read wal_level"
    version_number=$(database_query "$DATABASE_CONTAINER" "SHOW server_version_num;") || die "cannot read the version"
    # From 19 on a server turns logical decoding on by itself when it gets a logical slot.
    [[ $wal_level == logical || ($wal_level == replica && $version_number -ge 190000) ]] ||
        problem "wal_level is $wal_level: run ALTER SYSTEM SET wal_level = logical and restart $DATABASE_CONTAINER"
    value=$(database_query "$DATABASE_CONTAINER" "SHOW standard_conforming_strings;") ||
        die "cannot read standard_conforming_strings"
    [[ $value == on ]] || problem "standard_conforming_strings is $value"
}

# What logical replication does not carry.
check_source_contents() {
    expect_none "replication slots" "SELECT slot_name FROM pg_replication_slots;"
    expect_none "other databases" "SELECT datname FROM pg_database
        WHERE NOT datistemplate AND datname NOT IN ('postgres', current_database());"
    expect_no_relations "tables without a primary key" "c.relkind = 'r'
        AND NOT EXISTS (SELECT FROM pg_index i WHERE i.indrelid = c.oid AND i.indisprimary)"
    expect_no_relations "tables without a replica identity" "c.relkind = 'r' AND c.relreplident = 'n'"
    expect_no_relations "unlogged tables" "c.relkind IN ('r', 'S') AND c.relpersistence = 'u'"
    expect_no_relations "materialized views and foreign tables" "c.relkind IN ('m', 'f')"
    expect_none "large objects" "SELECT oid FROM pg_largeobject_metadata LIMIT 5;"
}

check_disk_space() {
    local size free needed

    size=$(database_query "$DATABASE_CONTAINER" "SELECT pg_database_size(current_database()) / 1024;") ||
        die "cannot read the size of the database"
    free=$(docker exec "$DATABASE_CONTAINER" df -Pk "$DATABASE_DATA_DIR" | awk 'NR == 2 { print $4 }') ||
        die "cannot read the free space of the volumes"
    needed=$((size * 2 + DATABASE_SPARE_DISK_KB))
    ((free >= needed)) || problem "$((free / 1024)) MB are free on the disk of the volumes, $((needed / 1024)) MB are needed"
}

check_database_clients() {
    local containers name version

    containers=$(docker network inspect --format '{{range .Containers}}{{println .Name}}{{end}}' "$DATABASE_NETWORK") ||
        die "cannot list the containers of $DATABASE_NETWORK"
    while IFS= read -r name; do
        [[ -z $name || " $DATABASE_CLIENTS " == *" $name "* ]] ||
            problem "$name is in $DATABASE_NETWORK and may use the database: stop it for the upgrade"
    done <<<"$containers"

    if version=$(docker exec tracker-backup pg_dump --version 2>/dev/null) &&
        version=$(sed -nE 's/^pg_dump \(PostgreSQL\) ([0-9]+).*/\1/p' <<<"$version") && [[ -n $version ]]; then
        ((version >= $(major_version "$POSTGRES_VERSION"))) ||
            problem "tracker-backup has the client of PostgreSQL $version and cannot dump $POSTGRES_VERSION: run 'make deploy-backup' with a newer one"
    else
        problem "cannot read the version of pg_dump in tracker-backup"
    fi
}

# An image without ReadOnlyException answers 500 to a write while the database is read-only.
check_tracker() {
    docker exec tracker-app grep -q '^class ReadOnlyException' tracker/common/database.py ||
        problem "tracker-app is not deployed or older than the answer 503 of a read-only database: run 'make deploy-tracker'"
    tracker_is_ready 1 || problem "tracker-app is not ready"
}

print_what_is_left_behind() {
    local settings publications privileges

    settings=$(database_query "$DATABASE_CONTAINER" "SELECT name || ' = ' || setting FROM pg_file_settings
        WHERE sourcefile LIKE '%/postgresql.auto.conf' ORDER BY name;") || die "cannot read postgresql.auto.conf"
    if [[ -n $settings ]]; then
        echo "settings of ALTER SYSTEM the new server does not get:"
        printf '  %s\n' "${settings//$'\n'/$'\n'  }"
    fi
    publications=$(database_query "$DATABASE_CONTAINER" "SELECT pubname FROM pg_publication ORDER BY pubname;") ||
        die "cannot read the publications"
    [[ -z $publications ]] || echo "publications the new server does not get: $(tr '\n' ' ' <<<"$publications")"
    settings=$(database_query "$DATABASE_CONTAINER" "SELECT array_to_string(setconfig, ', ') FROM pg_db_role_setting
        WHERE setdatabase <> 0;") || die "cannot read the settings of the database"
    [[ -z $settings ]] || echo "settings of ALTER DATABASE the new server does not get: $settings"
    privileges=$(database_query "$DATABASE_CONTAINER" "SELECT array_to_string(datacl, ', ') FROM pg_database
        WHERE datname = current_database();") || die "cannot read the privileges of the database"
    [[ -z $privileges ]] || echo "privileges of GRANT ON DATABASE the new server does not get: $privileges"
}

# configuration_files <container>: what postgresql.conf and pg_hba.conf say.
configuration_files() {
    database_query "$1" "SELECT name || ' = ' || setting FROM pg_file_settings
        WHERE sourcefile NOT LIKE '%/postgresql.auto.conf' ORDER BY name, seqno;
        SELECT concat_ws(' ', 'pg_hba.conf:', type, database, user_name, address, netmask, auth_method, options)
            FROM pg_hba_file_rules ORDER BY line_number;"
}

# Edits of the files stay behind too; only a fresh server shows what is an edit.
print_configuration_differences() {
    local source next

    source=$(configuration_files "$DATABASE_CONTAINER") || die "cannot read the configuration of $DATABASE_CONTAINER"
    next=$(configuration_files "$DATABASE_NEXT_CONTAINER") || die "cannot read the configuration of $DATABASE_NEXT_CONTAINER"
    [[ $source != "$next" ]] || return 0
    echo "the configuration files differ, < is the database and > the new server:"
    diff <(echo "$source") <(echo "$next") | grep '^[<>]' || true
}

die_of_problems() {
    ((${#database_problems[@]} > 0)) || return 0
    printf 'not possible: %s\n' "${database_problems[@]}" >&2
    die "$1"
}

# Changes nothing.
preflight_database() {
    require_no_database_upgrade
    server_runs "$DATABASE_CONTAINER" || die "$DATABASE_CONTAINER does not run"
    database_problems=()
    check_versions
    check_target_is_free
    check_source_settings
    check_source_contents
    check_disk_space
    check_database_clients
    check_tracker
    print_what_is_left_behind
    die_of_problems "the database cannot be upgraded yet"
    echo "the database can be upgraded"
}

# --- Replication ---

back_up_database() {
    docker exec tracker-app python3 -m tracker.backup.main --backup
}

random_password() {
    local password

    password=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
    [[ ${#password} -eq 64 ]] || die "cannot make a random password"
    echo "$password"
}

create_next_server() {
    local password

    docker volume create --label "$DATABASE_VOLUME_LABEL=$POSTGRES_VERSION" "$POSTGRES_VOLUME" >/dev/null ||
        die "cannot create the volume $POSTGRES_VOLUME"
    forget_written_volume "$POSTGRES_VOLUME"
    # Needed to initialize the volume alone: copy_roles replaces it with the one of the source.
    password=$(random_password) || exit 1
    POSTGRES_INIT_PASSWORD=$password compose_database "$POSTGRES_VERSION" "$POSTGRES_VOLUME" "$DATABASE_NEXT_CONTAINER" ||
        die "$DATABASE_NEXT_CONTAINER does not start"
    wait_until "$DATABASE_START_TIMEOUT_SECONDS" server_answers "$DATABASE_NEXT_CONTAINER" "$POSTGRES_VERSION" || {
        docker logs --tail 30 "$DATABASE_NEXT_CONTAINER" >&2 || true
        die "$DATABASE_NEXT_CONTAINER does not answer as PostgreSQL $POSTGRES_VERSION"
    }
}

server_locale() {
    database_query "$1" "SELECT pg_encoding_to_char(encoding), datlocprovider, datcollate, datctype
        FROM pg_database WHERE datname = current_database();"
}

compare_locales() {
    local source next

    source=$(server_locale "$DATABASE_CONTAINER") || die "cannot read the locale of $DATABASE_CONTAINER"
    next=$(server_locale "$DATABASE_NEXT_CONTAINER") || die "cannot read the locale of $DATABASE_NEXT_CONTAINER"
    [[ $source == "$next" ]] || die "the locale of the new server is $next, the database has $source"
}

# With their password hashes, which go from server to server and are not printed.
copy_roles() {
    local existing

    existing=$(database_query "$DATABASE_CONTAINER" "SELECT format('CREATE ROLE %I;', current_user);") ||
        die "cannot read the role of the database"
    # shellcheck disable=SC2016
    docker exec "$DATABASE_CONTAINER" sh -c 'exec pg_dumpall --roles-only --username "$POSTGRES_USER"' |
        grep -vxF "$existing" |
        database_sql "$DATABASE_NEXT_CONTAINER" >/dev/null || die "the roles are not copied"
}

# dump_schema <file>
dump_schema() {
    # shellcheck disable=SC2016
    docker exec "$DATABASE_CONTAINER" sh -c 'exec pg_dump --schema-only --no-publications --no-subscriptions \
        --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"' >"$1"
}

# schema_fingerprint <file of dump_schema>
schema_fingerprint() {
    local schema tables

    # pg_dump puts a random token into the lines \restrict and \unrestrict.
    schema=$(grep -vE '^\\(un)?restrict ' "$1") || return 1
    # A restore makes the same tables anew, and the replication does not see the old ones go.
    tables=$(database_query "$DATABASE_CONTAINER" "SELECT c.oid, c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE $DATABASE_USER_SCHEMAS AND c.relkind = 'r' ORDER BY c.oid;") || return 1
    printf '%s\n%s\n' "$schema" "$tables" | sha256sum | cut -d' ' -f1
}

copy_schema() {
    local work=$1 fingerprint

    dump_schema "$work/schema.sql" || die "cannot dump the schema"
    fingerprint=$(schema_fingerprint "$work/schema.sql") || die "cannot read the schema"
    echo "$fingerprint" >"$DATABASE_SCHEMA_FILE" || die "cannot write $DATABASE_SCHEMA_FILE"
    database_sql "$DATABASE_NEXT_CONTAINER" <"$work/schema.sql" >/dev/null || die "the schema is not copied"
}

start_replication() {
    local password database

    database=$(database_query "$DATABASE_CONTAINER" "SELECT current_database();") || die "cannot read the name of the database"
    [[ $database =~ ^[A-Za-z0-9_-]+$ ]] || die "the name of the database, $database, does not fit into a connection string"
    password=$(random_password) || exit 1
    # printf and not a here-document, which bash may keep in a file.
    printf '%s\n' \
        "CREATE ROLE $DATABASE_UPGRADE_NAME LOGIN REPLICATION PASSWORD '$password';" \
        "GRANT pg_read_all_data TO $DATABASE_UPGRADE_NAME;" \
        "CREATE PUBLICATION $DATABASE_UPGRADE_NAME FOR ALL TABLES;" |
        database_sql "$DATABASE_CONTAINER" || die "the source does not publish its tables"
    printf '%s\n' "CREATE SUBSCRIPTION $DATABASE_UPGRADE_NAME
        CONNECTION 'host=$DATABASE_CONTAINER dbname=$database user=$DATABASE_UPGRADE_NAME password=$password'
        PUBLICATION $DATABASE_UPGRADE_NAME;" |
        database_sql "$DATABASE_NEXT_CONTAINER" || die "the new server does not subscribe"
}

tables_not_in_sync() {
    database_query "$DATABASE_NEXT_CONTAINER" "SELECT count(*) FROM pg_subscription_rel WHERE srsubstate <> 'r';"
}

tables_are_in_sync() {
    [[ $(tables_not_in_sync) == 0 ]]
}

replicate_steps() {
    local work

    work=$(mktemp -d)
    # shellcheck disable=SC2064
    trap "rm -rf '$work'" EXIT
    create_next_server
    compare_locales
    print_configuration_differences
    copy_roles
    copy_schema "$work"
    start_replication
    echo "copying the tables"
    wait_until "$DATABASE_SYNC_TIMEOUT_SECONDS" tables_are_in_sync || {
        docker logs --tail 30 "$DATABASE_NEXT_CONTAINER" >&2 || true
        die "the tables are not in sync after ${DATABASE_SYNC_TIMEOUT_SECONDS}s"
    }
    # The statistics are not replicated, and without them the first queries get bad plans.
    database_query "$DATABASE_NEXT_CONTAINER" "SET statement_timeout = 0; ANALYZE;" || die "ANALYZE failed on the new server"
}

replicate_database() {
    local status=0

    lock_database
    preflight_database
    install_compose
    compose pull --quiet "$DATABASE_NEXT_CONTAINER"
    back_up_database || die "no fresh backup, nothing is changed"
    set +e
    (
        set -e
        replicate_steps
    )
    status=$?
    set -e
    ((status == 0)) || die "the replication did not start; the database works as before, clean up with: make database-abort"
    echo "PostgreSQL $POSTGRES_VERSION follows the database; go on with: make database-switch"
}

replication_lag() {
    database_query "$DATABASE_CONTAINER" "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)::bigint
        FROM pg_replication_slots WHERE slot_name = '$DATABASE_UPGRADE_NAME' AND active;"
}

# One line for `make deploy-status`.
replication_state() {
    local waiting lag

    if waiting=$(tables_not_in_sync 2>/dev/null) && lag=$(replication_lag 2>/dev/null) && [[ -n $lag ]]; then
        echo "replicating, $waiting tables not in sync, $lag bytes behind"
    else
        echo "not replicating"
    fi
}

# --- Data ---

sql_literal() {
    local quote="'"

    printf "'%s'" "${1//$quote/$quote$quote}"
}

# name|last value|is called, a line for each sequence.
sequence_values() {
    local names name sql=

    names=$(database_query "$1" "SELECT format('%I.%I', schemaname, sequencename) FROM pg_sequences
        ORDER BY format('%I.%I', schemaname, sequencename) COLLATE \"C\";") || return 1
    [[ -n $names ]] || return 0
    while IFS= read -r name; do
        sql+="SELECT $(sql_literal "$name"), last_value, is_called FROM $name;"
    done <<<"$names"
    database_query "$1" "$sql"
}

# Sequences are not replicated.
copy_sequences() {
    local values name last_value is_called sql=

    values=$(sequence_values "$DATABASE_CONTAINER") || return 1
    [[ -n $values ]] || return 0
    while IFS='|' read -r name last_value is_called; do
        sql+="SELECT setval($(sql_literal "$name"), $last_value, '$is_called');"
    done <<<"$values"
    database_query "$DATABASE_NEXT_CONTAINER" "$sql" >/dev/null
}

# name|rows|md5 of the rows for each table, then the sequences. No content of a row is printed.
database_digest() {
    local names name sql

    names=$(database_query "$1" "SELECT format('%I.%I', n.nspname, c.relname)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE $DATABASE_USER_SCHEMAS AND c.relkind = 'r'
        ORDER BY format('%I.%I', n.nspname, c.relname) COLLATE \"C\";") || return 1
    [[ -n $names ]] || return 1
    # The text of a value depends on these, and the servers may differ in them.
    sql="SET timezone = 'UTC'; SET datestyle = 'ISO, YMD'; SET intervalstyle = 'postgres';
        SET extra_float_digits = 1; SET bytea_output = 'hex'; SET search_path = '';"
    while IFS= read -r name; do
        sql+="SELECT $(sql_literal "$name"), count(*),
            md5(string_agg(md5(whole_row::text), '' ORDER BY md5(whole_row::text) COLLATE \"C\"))
            FROM ONLY $name AS whole_row;"
    done <<<"$names"
    database_query "$1" "$sql" || return 1
    sequence_values "$1"
}

earlier_transactions() {
    database_query "$1" "SELECT count(*) FROM pg_stat_activity
        WHERE backend_type = 'client backend' AND pid <> pg_backend_pid() AND xact_start < '$2';"
}

no_earlier_transactions() {
    [[ $(earlier_transactions "$1" "$2") == 0 ]]
}

# close_writes <container>: a transaction that began before the fence may still write.
close_writes() {
    local fenced_at

    set_read_only "$1" on || return 1
    fenced_at=$(database_query "$1" "SELECT clock_timestamp();") || return 1
    wait_until "$DATABASE_DRAIN_SECONDS" no_earlier_transactions "$1" "$fenced_at" && return 0
    echo "terminating the transactions that did not end in ${DATABASE_DRAIN_SECONDS}s"
    # The walsender of the replication is no client backend.
    database_query "$1" "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
        WHERE backend_type = 'client backend' AND pid <> pg_backend_pid() AND xact_start < '$fenced_at';" >/dev/null ||
        return 1
    wait_until "$DATABASE_DRAIN_SECONDS" no_earlier_transactions "$1" "$fenced_at"
}

next_has_confirmed() {
    [[ $(database_query "$DATABASE_CONTAINER" "SELECT confirmed_flush_lsn >= '$1' FROM pg_replication_slots
        WHERE slot_name = '$DATABASE_UPGRADE_NAME';") == t ]]
}

wait_for_next() {
    local lsn

    lsn=$(database_query "$DATABASE_CONTAINER" "SELECT pg_current_wal_lsn();") || return 1
    wait_until "$DATABASE_CATCH_UP_SECONDS" next_has_confirmed "$lsn"
}

# --- The tracker ---

# The gunicorn workers: the children of the main process of the container.
tracker_workers() {
    local main_pid

    main_pid=$(docker inspect --format '{{.State.Pid}}' tracker-app) || return 1
    docker top tracker-app -eo pid,ppid | awk -v main_pid="$main_pid" '$2 == main_pid { print $1 }'
}

# workers_are_replaced <pids of the earlier ones, one a line>
workers_are_replaced() {
    local workers

    workers=$(tracker_workers) || return 1
    [[ -n $workers ]] || return 1
    ! grep -qxFf <(printf '%s\n' "$1") <<<"$workers" &&
        [[ $(wc -l <<<"$workers") -ge $(wc -l <<<"$1") ]]
}

# A worker keeps connections to the server that is gone; SIGHUP makes gunicorn start new workers.
reload_tracker() {
    local workers

    workers=$(tracker_workers) && [[ -n $workers ]] || return 1
    docker kill --signal HUP tracker-app >/dev/null || return 1
    wait_until "$DATABASE_RELOAD_SECONDS" workers_are_replaced "$workers"
}

# tracker_is_ready <requests in a row>
tracker_is_ready() {
    # shellcheck disable=SC2016
    docker exec tracker-app sh -c 'for _ in $(seq "$0"); do
        curl --silent --fail --max-time 5 --output /dev/null http://localhost:8000/readiness || exit 1
    done' "$1"
}

# The kernel picks the worker of a connection: several requests for each make it likely
# that every one has answered.
every_worker_is_ready() {
    local workers

    workers=$(tracker_workers) && [[ -n $workers ]] || return 1
    tracker_is_ready $(($(wc -l <<<"$workers") * 3))
}

# --- Switch and rollback ---

text_sha256() {
    sha256sum <<<"$1" | cut -d' ' -f1
}

forget_written_volume() {
    [[ -f $DATABASE_WRITTEN_FILE ]] || return 0
    grep -vxF "$1" "$DATABASE_WRITTEN_FILE" >"$DATABASE_WRITTEN_FILE.new" || true
    mv "$DATABASE_WRITTEN_FILE.new" "$DATABASE_WRITTEN_FILE"
}

volume_took_writes() {
    [[ -f $DATABASE_WRITTEN_FILE ]] && grep -qxF "$1" "$DATABASE_WRITTEN_FILE"
}

remember_written_volume() {
    volume_took_writes "$1" || echo "$1" >>"$DATABASE_WRITTEN_FILE"
}

# run_to_the_end <log> <function>: a lost ssh connection neither stops it nor breaks its output.
run_to_the_end() {
    local log=$1 status
    shift

    echo "running, the log is $log"
    set +e
    (
        set -e
        trap '' HUP INT TERM
        "$@"
    ) </dev/null >"$log" 2>&1
    status=$?
    set -e
    cat "$log"
    return "$status"
}

check_switch() {
    local work=$1 lag volume

    server_runs "$DATABASE_CONTAINER" || die "$DATABASE_CONTAINER does not run"
    server_runs "$DATABASE_NEXT_CONTAINER" ||
        die "$DATABASE_NEXT_CONTAINER does not run; start with: make database-replicate"
    volume=$(server_volume "$DATABASE_NEXT_CONTAINER") || die "cannot read the volume of $DATABASE_NEXT_CONTAINER"
    [[ $volume == "$POSTGRES_VOLUME" ]] ||
        die "$DATABASE_NEXT_CONTAINER fills $volume and POSTGRES_VOLUME is $POSTGRES_VOLUME"
    server_answers "$DATABASE_NEXT_CONTAINER" "$POSTGRES_VERSION" ||
        die "$DATABASE_NEXT_CONTAINER does not answer as PostgreSQL $POSTGRES_VERSION"

    database_problems=()
    check_versions
    check_database_clients
    check_tracker
    tables_are_in_sync || problem "the new server does not have every table yet"
    lag=$(replication_lag) || die "cannot read the lag of the replication"
    [[ -n $lag && $lag -lt $DATABASE_MAX_LAG_BYTES ]] || problem "the new server does not follow: ${lag:-no active slot}"
    dump_schema "$work/schema.sql" || die "cannot dump the schema"
    [[ $(schema_fingerprint "$work/schema.sql") == "$(cat "$DATABASE_SCHEMA_FILE" 2>/dev/null)" ]] ||
        problem "the schema has changed since the replication started, or a backup was restored: run 'make database-abort' and 'make database-replicate'"
    die_of_problems "the database cannot be switched"
}

# Of the data both servers have, set by move_data for remember_previous.
switched_digest=

# Up to the drop of the subscription a failure leaves the replication as it was.
move_data() {
    local source_digest next_digest

    echo "closing the writes"
    close_writes "$DATABASE_CONTAINER" || die "the writes are not closed"
    wait_for_next || die "the new server did not catch up in ${DATABASE_CATCH_UP_SECONDS}s"
    copy_sequences || die "the sequences are not copied"
    source_digest=$(database_digest "$DATABASE_CONTAINER") || die "cannot read the data of $DATABASE_CONTAINER"
    next_digest=$(database_digest "$DATABASE_NEXT_CONTAINER") || die "cannot read the data of $DATABASE_NEXT_CONTAINER"
    [[ $source_digest == "$next_digest" ]] || {
        diff <(echo "$source_digest") <(echo "$next_digest") || true
        die "the data of the servers differ"
    }
    echo "the data are equal: $(wc -l <<<"$source_digest" | tr -d ' ') tables and sequences"
    switched_digest=$(text_sha256 "$source_digest") || die "cannot make the digest of the data"

    database_query "$DATABASE_NEXT_CONTAINER" "DROP SUBSCRIPTION $DATABASE_UPGRADE_NAME;" ||
        die "the subscription is not dropped"
    drop_replication || die "the source keeps parts of the replication"
}

# remember_previous <version> <volume>: what `make database-rollback` returns to.
remember_previous() {
    if [[ -f $DATABASE_PREVIOUS_FILE ]]; then
        cp "$DATABASE_PREVIOUS_FILE" "$DATABASE_EARLIER_FILE" || return 1
    else
        rm -f "$DATABASE_EARLIER_FILE" || return 1
    fi
    printf '%s\n' "PREVIOUS_VERSION=$1" "PREVIOUS_VOLUME=$2" "UPGRADED_VERSION=$POSTGRES_VERSION" \
        "UPGRADED_VOLUME=$POSTGRES_VOLUME" "SWITCHED_DIGEST=$switched_digest" >"$DATABASE_PREVIOUS_FILE.new" &&
        mv "$DATABASE_PREVIOUS_FILE.new" "$DATABASE_PREVIOUS_FILE"
}

# Every value is empty when there is no switch to go back from.
read_previous() {
    PREVIOUS_VERSION='' PREVIOUS_VOLUME='' UPGRADED_VERSION='' UPGRADED_VOLUME='' SWITCHED_DIGEST=''
    [[ -f $DATABASE_PREVIOUS_FILE ]] || return 0
    # shellcheck source=/dev/null
    . "$DATABASE_PREVIOUS_FILE"
}

# forget_switch <new volume>: the switch to it is undone or never happened.
forget_switch() {
    read_previous
    [[ -n $1 && $UPGRADED_VOLUME == "$1" ]] || return 0
    if [[ -f $DATABASE_EARLIER_FILE ]]; then
        mv "$DATABASE_EARLIER_FILE" "$DATABASE_PREVIOUS_FILE"
    else
        rm -f "$DATABASE_PREVIOUS_FILE"
    fi
}

# The new server takes the name tracker-db read-only: nothing is written before every check.
replace_with_next() {
    set_read_only "$DATABASE_NEXT_CONTAINER" on || die "the new server is not read-only"
    # Makes the shutdowns below short.
    database_query "$DATABASE_NEXT_CONTAINER" "CHECKPOINT;" || die "CHECKPOINT failed on the new server"
    database_query "$DATABASE_CONTAINER" "CHECKPOINT;" || die "CHECKPOINT failed on $DATABASE_CONTAINER"
    remember_previous "$1" "$2" || die "cannot write $DATABASE_PREVIOUS_FILE"
    docker stop -t 60 "$DATABASE_NEXT_CONTAINER" >/dev/null || die "$DATABASE_NEXT_CONTAINER does not stop"
    docker rm "$DATABASE_NEXT_CONTAINER" >/dev/null || die "$DATABASE_NEXT_CONTAINER is not removed"
}

switch_steps() {
    local closed_at=$SECONDS reads_stopped_at

    move_data
    replace_with_next "$1" "$2"
    echo "replacing the server"
    reads_stopped_at=$SECONDS
    replace_server "$POSTGRES_VERSION" "$POSTGRES_VOLUME" || die "the new server does not start as $DATABASE_CONTAINER"
    reload_tracker || die "the workers of the tracker are not replaced"
    wait_until "$DATABASE_RELOAD_SECONDS" every_worker_is_ready || die "the tracker is not ready with the new server"
    echo "reads were interrupted for at most $((SECONDS - reads_stopped_at + 1))s"
    server_read_only_is "$DATABASE_CONTAINER" on || die "the new server is not read-only"
    # The point of no return: from the next line on the new server may hold the only copy of a write.
    remember_written_volume "$POSTGRES_VOLUME" || die "cannot write $DATABASE_WRITTEN_FILE"
    wait_until "$DATABASE_START_TIMEOUT_SECONDS" set_read_only "$DATABASE_CONTAINER" off ||
        die "$DATABASE_CONTAINER is still read-only"
    echo "writes were closed for at most $((SECONDS - closed_at + 1))s"
}

# bring_server_back <version> <volume>: the server a failed switch started from, open for writes.
# It was stopped read-only, so that a client could not reach it writable before this line.
bring_server_back() {
    if ! server_runs "$DATABASE_CONTAINER" || [[ $(server_volume "$DATABASE_CONTAINER") != "$2" ]]; then
        wait_until "$DATABASE_START_TIMEOUT_SECONDS" replace_server "$1" "$2" || return 1
        reload_tracker || echo "warning: the workers of the tracker are not replaced; run: docker restart tracker-app" >&2
    fi
    wait_until "$DATABASE_START_TIMEOUT_SECONDS" set_read_only "$DATABASE_CONTAINER" off
}

perform_switch() {
    local version=$1 volume=$2 status

    set +e
    (
        set -e
        switch_steps "$version" "$volume"
    )
    status=$?
    set -e
    if ((status != 0)); then
        if volume_took_writes "$POSTGRES_VOLUME"; then
            die "PostgreSQL $POSTGRES_VERSION runs, but may refuse writes; go back with 'make database-rollback'"
        fi
        echo "bringing PostgreSQL $version back"
        bring_server_back "$version" "$volume" ||
            die "PostgreSQL $version is NOT back and nothing was written to the new server; its data are in the volume $volume, run: make database-abort"
        forget_switch "$POSTGRES_VOLUME"
        die "the switch failed, PostgreSQL $version serves reads and writes as before; run 'make database-switch' again or 'make database-abort'"
    fi
    rm -f "$DATABASE_SCHEMA_FILE"
    echo "PostgreSQL $POSTGRES_VERSION serves the database; $volume keeps PostgreSQL $version for 'make database-rollback'"
    back_up_database || die "the switch is done, but the backup after it failed; run: make deploy-verify"
}

switch_database() {
    local work version volume

    lock_database
    work=$(mktemp -d)
    # shellcheck disable=SC2064
    trap "rm -rf '$work'" EXIT
    check_switch "$work"
    install_compose
    # The tag of the image, which is on the host: a failed switch must not wait for a pull.
    version=$(database_running_version)
    volume=$(server_volume "$DATABASE_CONTAINER") || die "cannot read the volume of $DATABASE_CONTAINER"
    run_to_the_end "$PROJECT_DIR/database-switch.log" perform_switch "$version" "$volume"
}

# drop_replication: the source as it was before `make database-replicate`.
drop_replication() {
    local slots

    # An interrupted copy of a table leaves a slot of its own.
    slots="slot_name = '$DATABASE_UPGRADE_NAME' OR slot_name LIKE 'pg\_%\_sync\_%'"
    database_query "$DATABASE_CONTAINER" "SELECT pg_terminate_backend(active_pid) FROM pg_replication_slots
        WHERE active AND ($slots);" >/dev/null || return 1
    wait_until "$DATABASE_FENCE_TIMEOUT_SECONDS" database_query "$DATABASE_CONTAINER" \
        "SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE $slots;" >/dev/null || return 1
    database_query "$DATABASE_CONTAINER" "SET client_min_messages = warning;
        DROP PUBLICATION IF EXISTS $DATABASE_UPGRADE_NAME;
        DROP ROLE IF EXISTS $DATABASE_UPGRADE_NAME;"
}

# volume_label <volume>: empty for a volume 'make database-replicate' did not create.
volume_label() {
    docker volume inspect --format "{{index .Labels \"$DATABASE_VOLUME_LABEL\"}}" "$1"
}

remove_upgrade_volume() {
    local volume=$1 state label containers

    state=$(volume_state "$volume")
    [[ $state == present ]] || return 0
    label=$(volume_label "$volume") ||
        die "cannot read the labels of the volume $volume"
    if [[ -z $label ]]; then
        echo "the volume $volume was not created by 'make database-replicate' and stays"
        return 0
    fi
    if volume_took_writes "$volume"; then
        echo "the volume $volume may have served as the database and stays; remove it by hand when its data are not needed"
        return 0
    fi
    remove_unfinished_containers || die "cannot remove what an interrupted start of $DATABASE_CONTAINER left"
    containers=$(volume_containers "$volume") || die "cannot tell who mounts the volume $volume"
    [[ -z $containers ]] || die "the volume $volume is mounted by $containers and stays"
    docker volume rm "$volume" >/dev/null || die "the volume $volume is not removed"
    echo "the volume $volume is removed"
}

# The role goes last in drop_replication.
upgrade_left_traces() {
    server_read_only_is "$DATABASE_CONTAINER" on ||
        [[ $(database_query "$DATABASE_CONTAINER" "SELECT count(*) FROM pg_roles
            WHERE rolname = '$DATABASE_UPGRADE_NAME';") != 0 ]]
}

# A name that was in use before the last switch and is taken again by a new attempt.
is_unused_upgrade_volume() {
    [[ -n $(volume_label "$1" 2>/dev/null) ]] && ! volume_took_writes "$1"
}

# abandoned_volume <volume of tracker-db>: the one an upgrade without a second server was filling.
abandoned_volume() {
    if [[ $1 == "$PREVIOUS_VOLUME" ]]; then
        echo "$UPGRADED_VOLUME"
    elif [[ $POSTGRES_VOLUME == "$1" ]]; then
        return 0
    elif [[ $POSTGRES_VOLUME != "$PREVIOUS_VOLUME" ]] || is_unused_upgrade_volume "$POSTGRES_VOLUME"; then
        echo "$POSTGRES_VOLUME"
    fi
}

# Returns to the server the upgrade started from, whatever an interrupted command left.
# Needs nothing of the new server: it may be gone or not start.
abort_database_upgrade() {
    local status=0 next_status=0 source_version source_volume volume was_read_only=false

    lock_database
    read_previous
    container_exists "$DATABASE_CONTAINER" || status=$?
    container_exists "$DATABASE_NEXT_CONTAINER" || next_status=$?
    ((status <= 1 && next_status <= 1)) || die "cannot tell which servers exist"
    if ((status == 1)); then
        ((next_status == 1)) ||
            die "$DATABASE_CONTAINER is gone and nothing tells its volume: run 'docker rm --force $DATABASE_NEXT_CONTAINER' on the VM, pin the version and the volume of the database and run 'make deploy-database'"
        [[ -z $PREVIOUS_VOLUME ]] || die "$DATABASE_CONTAINER is gone after a switch; run: make database-rollback"
        die "$DATABASE_CONTAINER is gone and there is no upgrade to abort; run: make deploy-database"
    fi

    source_volume=$(server_volume "$DATABASE_CONTAINER") || die "cannot read the volume of $DATABASE_CONTAINER"
    source_version=$(database_running_version)
    # Opened by nobody yet: the way back is the volume before, and rollback checks the data.
    if [[ $source_volume == "$UPGRADED_VOLUME" ]] && ! volume_took_writes "$source_volume"; then
        die "$DATABASE_CONTAINER already runs on the new volume $source_volume; the way back is: make database-rollback"
    fi
    if ((next_status == 0)); then
        volume=$(server_volume "$DATABASE_NEXT_CONTAINER") || die "cannot read the volume of $DATABASE_NEXT_CONTAINER"
        [[ $volume != "$source_volume" ]] || die "$DATABASE_CONTAINER and $DATABASE_NEXT_CONTAINER share the volume $volume"
        docker rm --force "$DATABASE_NEXT_CONTAINER" >/dev/null || die "$DATABASE_NEXT_CONTAINER is not removed"
    else
        volume=$(abandoned_volume "$source_volume")
        if [[ -z $volume ]] && server_runs "$DATABASE_CONTAINER" && ! upgrade_left_traces; then
            die "there is no upgrade to abort; the way back after a switch is: make database-rollback"
        fi
    fi

    ! server_read_only_is "$DATABASE_CONTAINER" on || was_read_only=true
    bring_server_back "$source_version" "$source_volume" ||
        die "$DATABASE_CONTAINER does not serve writes with PostgreSQL $source_version; its data are in the volume $source_volume, see 'docker logs $DATABASE_CONTAINER' and run 'make database-abort' again"
    drop_replication || die "$DATABASE_CONTAINER keeps parts of the replication; run 'make database-abort' again"
    if [[ -n $volume ]]; then
        remove_upgrade_volume "$volume"
        forget_switch "$volume"
    fi
    rm -f "$DATABASE_SCHEMA_FILE"
    # The interrupted command may have replaced the server without a reload.
    if $was_read_only; then
        reload_tracker || echo "warning: the workers of the tracker are not replaced; run: docker restart tracker-app" >&2
    fi
    echo "the upgrade is aborted, $DATABASE_CONTAINER runs PostgreSQL $source_version on $source_volume"
}

# A server that was open stays open when the rollback is refused.
reopen_upgraded_server() {
    ! volume_took_writes "$UPGRADED_VOLUME" || set_read_only "$DATABASE_CONTAINER" off
}

# Leaves the new server read-only when its data may be left behind, and open when they may not.
close_upgraded_server() {
    local digest

    if ! server_runs "$DATABASE_CONTAINER" || ! server_version "$DATABASE_CONTAINER" >/dev/null; then
        # Not opened by the switch: it holds what the previous server holds.
        volume_took_writes "$UPGRADED_VOLUME" || return 0
        [[ ${FORCE:-} == 1 ]] ||
            die "$DATABASE_CONTAINER does not answer, so its data cannot be compared; FORCE=1 leaves them in the volume $UPGRADED_VOLUME"
        echo "warning: $DATABASE_CONTAINER does not answer, no backup is made; its data stay in $UPGRADED_VOLUME" >&2
        return 0
    fi
    # Somebody may have opened it by hand after an interrupted switch.
    server_read_only_is "$DATABASE_CONTAINER" on || remember_written_volume "$UPGRADED_VOLUME" ||
        die "cannot write $DATABASE_WRITTEN_FILE"
    close_writes "$DATABASE_CONTAINER" || {
        reopen_upgraded_server || true
        die "the writes are not closed"
    }
    digest=$(database_digest "$DATABASE_CONTAINER") || {
        reopen_upgraded_server || true
        die "cannot read the data of $DATABASE_CONTAINER, nothing is changed"
    }
    [[ $(text_sha256 "$digest") != "$SWITCHED_DIGEST" ]] || return 0
    remember_written_volume "$UPGRADED_VOLUME" || die "cannot write $DATABASE_WRITTEN_FILE"
    if [[ ${FORCE:-} == 1 ]]; then
        back_up_database && return 0
        reopen_upgraded_server || true
        die "no backup of the data that would be left behind, nothing is changed"
    fi
    reopen_upgraded_server || die "$DATABASE_CONTAINER is still read-only"
    die "the data have changed since the switch and PostgreSQL $PREVIOUS_VERSION does not have the changes; FORCE=1 makes a backup and leaves them behind, a switch to a new volume of $PREVIOUS_VERSION keeps them"
}

perform_rollback() {
    close_upgraded_server
    echo "bringing PostgreSQL $PREVIOUS_VERSION back"
    if ! bring_server_back "$PREVIOUS_VERSION" "$PREVIOUS_VOLUME"; then
        # It may be open already and have confirmed a write: leaving it would lose that.
        if server_answers "$DATABASE_CONTAINER" "$PREVIOUS_VERSION"; then
            die "PostgreSQL $PREVIOUS_VERSION runs, but may refuse writes; run: make database-abort"
        fi
        echo "error: PostgreSQL $PREVIOUS_VERSION does not start, returning to $UPGRADED_VERSION" >&2
        # Writable again only after the switch had opened it, otherwise rollback stays possible.
        replace_server "$UPGRADED_VERSION" "$UPGRADED_VOLUME" || die "no server is running, see: docker logs $DATABASE_CONTAINER"
        reopen_upgraded_server || die "$DATABASE_CONTAINER is still read-only"
        reload_tracker || true
        die "the rollback failed, PostgreSQL $UPGRADED_VERSION serves the database"
    fi
    echo "PostgreSQL $PREVIOUS_VERSION serves the database, the volume $UPGRADED_VOLUME stays"
    forget_switch "$UPGRADED_VOLUME"
    rm -f "$DATABASE_SCHEMA_FILE"
    wait_until "$DATABASE_RELOAD_SECONDS" every_worker_is_ready ||
        die "the tracker is not ready; run: docker restart tracker-app"
}

rollback_database() {
    local status=0 volume=

    lock_database
    require_no_database_upgrade
    [[ -f $DATABASE_PREVIOUS_FILE ]] || die "there is no switch to roll back, $DATABASE_PREVIOUS_FILE is missing"
    read_previous
    container_exists "$DATABASE_CONTAINER" || status=$?
    case $status in
        0) volume=$(server_volume "$DATABASE_CONTAINER") || die "cannot read the volume of $DATABASE_CONTAINER" ;;
        # An interrupted switch has removed it.
        1) ;;
        *) die "cannot tell whether $DATABASE_CONTAINER exists" ;;
    esac
    [[ $volume != "$PREVIOUS_VOLUME" ]] ||
        die "$DATABASE_CONTAINER already runs on $volume; after an interrupted switch run: make database-abort"
    [[ -z $volume || $volume == "$UPGRADED_VOLUME" ]] ||
        die "$DATABASE_CONTAINER runs on $volume, the switch to roll back was to $UPGRADED_VOLUME"
    [[ $(volume_state "$PREVIOUS_VOLUME") == present ]] || die "the volume $PREVIOUS_VOLUME is gone"
    install_compose
    run_to_the_end "$PROJECT_DIR/database-rollback.log" perform_rollback
}
