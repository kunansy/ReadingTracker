#!/usr/bin/env bash
# Upgrades a real PostgreSQL with deploy/remote/apply.sh and docker-compose.yml, goes back and
# breaks it on the way, while one container keeps writing and another one keeps reading.
# DUMP=<file .pgdump> takes the data of a backup instead of the test schema.
# Starts containers named as those of the stand, so it refuses to run next to one.
# apply.sh is sourced in subshells on purpose; its variables of the same names are not these.
# shellcheck disable=SC2030,SC2031
set -euo pipefail

readonly OLD_VERSION=18
readonly NEW_VERSION=19
readonly NETWORK=tracker-net
readonly DATABASE_USER=smoke
readonly DATABASE_NAME=smoke
# Of throwaway servers.
readonly DATABASE_PASSWORD=smoke-password
readonly STAND_CONTAINERS=(tracker-db tracker-db-next tracker-app tracker-backup)
readonly WAIT_SECONDS=60
readonly MAX_WRITE_GAP_SECONDS=30
readonly MAX_READ_GAP_SECONDS=15
# TITLE_SIMILARITY_THRESHOLD of tracker/materials/db.py.
readonly TITLE_SIMILARITY_THRESHOLD=0.4

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
readonly suffix=$$
readonly old_volume=tracker-upgrade-smoke-$suffix-old
readonly new_volume=tracker-upgrade-smoke-$suffix-new
readonly back_volume=tracker-upgrade-smoke-$suffix-back
readonly writer=tracker-upgrade-smoke-$suffix-writer
readonly reader=tracker-upgrade-smoke-$suffix-reader
readonly slow_writer=tracker-upgrade-smoke-$suffix-slow-writer
work=$(mktemp -d)
readonly home=$work/home
readonly project_dir=$home/tracker
readonly control=$work/control
readonly stdout=$work/stdout
readonly stderr=$work/stderr
created_network=false
owns_containers=false
failures=0
status=0

die() {
    echo "error: $*" >&2
    exit 1
}

cleanup() {
    # --volumes: the anonymous one of the image, a named volume stays.
    docker rm --force --volumes "$writer" "$reader" "$slow_writer" >/dev/null 2>&1 || true
    if $owns_containers; then
        docker rm --force --volumes "${STAND_CONTAINERS[@]}" 0123456789ab_tracker-db >/dev/null 2>&1 || true
    fi
    docker volume rm "$old_volume" "$new_volume" "$back_volume" >/dev/null 2>&1 || true
    if $created_network; then
        docker network rm "$NETWORK" >/dev/null 2>&1 || true
    fi
    rm -rf "$work"
}

for container in "${STAND_CONTAINERS[@]}"; do
    [[ -z $(docker ps --all --quiet --filter "name=^/$container\$") ]] ||
        die "a container named $container exists: this test would replace it"
done
[[ -z ${DUMP:-} || -r $DUMP ]] || die "cannot read the dump $DUMP"
trap cleanup EXIT
owns_containers=true

check() {
    local description=$1
    shift

    if "$@" >"$work/output" 2>&1; then
        echo "ok: $description"
    else
        echo "FAILED: $description" >&2
        tail -n 40 "$work/output" "$stdout" "$stderr" | sed 's/^/    /' >&2
        failures=$((failures + 1))
    fi
}

# --- The stand ---

# pin <version> <volume>: what a commit to deploy/versions.env does.
pin() {
    sed -E "s/^POSTGRES_VERSION=.*/POSTGRES_VERSION=$1/; s/^POSTGRES_VOLUME=.*/POSTGRES_VOLUME=$2/" \
        "$repo_root/deploy/versions.env" >"$project_dir/deploy/versions.env"
}

# with_apply <function> [arguments...]: runs it with the functions of apply.sh in scope.
# In a new shell on the VM; here in a subshell, so that a function of this file can be passed.
with_apply() {
    (
        set -e
        # The plugins and the context of docker live in the real home directory.
        export DOCKER_CONFIG=${DOCKER_CONFIG:-$HOME/.docker} HOME=$home
        export COMPOSE_PROJECT_NAME=tracker-upgrade-smoke-$suffix
        DATABASE_CLIENTS="$allowed_clients"
        # The stand-in of the tracker has no long requests to wait for.
        export DATABASE_RELOAD_SECONDS=15
        # shellcheck source=deploy/remote/apply.sh
        . "$repo_root/deploy/remote/apply.sh"
        # shellcheck source=deploy/versions.env
        . "$project_dir/deploy/versions.env"
        # Both look at nginx, systemd and the other services too.
        # shellcheck disable=SC2329
        show_status() { echo "tracker-db: $(database_health)"; }
        # shellcheck disable=SC2329
        verify_stand() { :; }
        "$@"
    )
}

# Not in a condition: set -e must work as it does on the VM.
run() {
    set +e
    with_apply "$@" >"$stdout" 2>"$stderr"
    status=$?
    set -e
}

apply() {
    run main "$@"
}

succeeded() {
    [[ $status -eq 0 ]]
}

failed_with() {
    [[ $status -ne 0 ]] && grep -qF -- "$1" "$stdout" "$stderr"
}

mentions() {
    local text

    for text in "$@"; do
        grep -qF -- "$text" "$stdout" "$stderr" || {
            echo "no '$text'"
            return 1
        }
    done
}

# sql <container> <SQL>
sql() {
    docker exec --interactive "$1" psql --no-psqlrc --quiet --tuples-only --no-align --set ON_ERROR_STOP=1 \
        --username "$DATABASE_USER" --dbname "$DATABASE_NAME" <<<"$2"
}

server_is() {
    [[ $(sql tracker-db "SHOW server_version;") == "$1".* ]] &&
        [[ $(sql tracker-db "SHOW default_transaction_read_only;") == off ]] &&
        [[ $(docker inspect --format '{{range .Mounts}}{{.Name}}{{end}}' tracker-db) == "$2" ]]
}

is_read_only() {
    [[ $(sql tracker-db "SHOW default_transaction_read_only;") == on ]]
}

volume_exists() {
    docker volume inspect "$1" >/dev/null 2>&1
}

volume_is_gone() {
    ! volume_exists "$1"
}

nothing_of_the_replication_is_left() {
    [[ -z $(docker ps --all --quiet --filter 'name=^/tracker-db-next$') ]] &&
        [[ $(sql tracker-db "SELECT count(*) FROM pg_replication_slots;") == 0 ]] &&
        [[ $(sql tracker-db "SELECT count(*) FROM pg_publication WHERE pubname = 'tracker_upgrade';") == 0 ]] &&
        [[ $(sql tracker-db "SELECT count(*) FROM pg_roles WHERE rolname = 'tracker_upgrade';") == 0 ]]
}

no_password_is_logged() {
    local container

    for container in tracker-db tracker-db-next; do
        ! docker logs "$container" 2>&1 | grep -iE "password[ =]+'?[0-9a-f]{64}|SCRAM-SHA-256\\$" || return 1
    done
    ! grep -rqiE "SCRAM-SHA-256\\$" "$project_dir"
}

# --- The clients ---

# The stand-in of the tracker: gunicorn replaces its workers on SIGHUP in the same way.
write_scripts() {
    mkdir -p "$work/bin" "$work/app/tracker/common" "$control"
    echo 'class ReadOnlyException(DatabaseException):' >"$work/app/tracker/common/database.py"
    cat >"$work/bin/app" <<'SCRIPT'
#!/bin/sh
start_workers() {
    earlier=${workers:-}
    sleep 100000 &
    workers=$!
    sleep 100000 &
    workers="$workers $!"
    [ -z "$earlier" ] || kill $earlier
}
trap 'start_workers' HUP
start_workers
while :; do wait; done
SCRIPT
    # Both the readiness of the tracker and its backup.
    # /control/fail-on names the version the tracker is not ready with.
    cat >"$work/bin/python3" <<'SCRIPT'
#!/bin/sh
case "$*" in
    -c*http://localhost:8000/readiness*)
        version=$(psql --no-psqlrc --tuples-only --no-align --command 'SHOW server_version') || exit 1
        [ "${version%%.*}" != "$(cat /control/fail-on 2>/dev/null)" ]
        exit
        ;;
esac
[ "$*" = "-m tracker.backup.main --backup" ] || exit 2
pg_dump --format=custom >/dev/null && echo backup >>/control/backups
SCRIPT
    cat >"$work/bin/write" <<'SCRIPT'
#!/bin/sh
value=0
while :; do
    while [ -e /control/pause ]; do touch /control/paused; sleep 0.1; done
    value=$((value + 1))
    if psql --no-psqlrc --quiet --command "INSERT INTO upgrade_probe (value) VALUES ($value)" 2>/dev/null; then
        result=ok
    else
        result=failed
    fi
    echo "$(cut -d' ' -f1 /proc/uptime) $result $value" >>/control/writes
done
SCRIPT
    cat >"$work/bin/read" <<'SCRIPT'
#!/bin/sh
while :; do
    if psql --no-psqlrc --quiet --command "SELECT count(*) FROM upgrade_probe" >/dev/null 2>&1; then
        result=ok
    else
        result=failed
    fi
    echo "$(cut -d' ' -f1 /proc/uptime) $result" >>/control/reads
done
SCRIPT
    chmod -R a+rwX "$work/app" "$control"
    chmod -R a+rx "$work/bin"
}

# start_client <container> <command...>
start_client() {
    local name=$1
    shift

    docker run --detach --init=false --name "$name" --network "$NETWORK" --workdir /app \
        --env PATH=/smoke:/usr/local/bin:/usr/bin:/bin --env PGHOST=tracker-db --env PGCONNECT_TIMEOUT=2 \
        --env PGUSER="$DATABASE_USER" --env PGDATABASE="$DATABASE_NAME" --env PGPASSWORD="$DATABASE_PASSWORD" \
        --volume "$work/bin:/smoke:ro" --volume "$work/app:/app:ro" --volume "$control:/control" \
        --entrypoint "$1" "postgres:$NEW_VERSION-alpine" "${@:2}" >/dev/null
}

# wait_for <description> <command...>
wait_for() {
    local description=$1 deadline=$((SECONDS + WAIT_SECONDS))
    shift

    until "$@"; do
        ((SECONDS < deadline)) || die "timed out waiting for $description"
        sleep 0.2
    done
}

lines() {
    cat "$control/$1" 2>/dev/null | wc -l | tr -d ' '
}

# has_success_after <log> <number of lines>
has_success_after() {
    grep -q ' ok' < <(tail -n "+$(($2 + 1))" "$control/$1" 2>/dev/null)
}

writes_go_on() {
    wait_for "a write" has_success_after writes "$(lines writes)"
}

pause_writer() {
    rm -f "$control/paused"
    touch "$control/pause"
    wait_for "the writer to pause" test -e "$control/paused"
}

resume_writer() {
    rm -f "$control/pause"
}

# longest_gap <log> <line to start from>: seconds between two successes in a row.
longest_gap() {
    tail -n "+$2" "$control/$1" |
        awk '$2 == "ok" { if (previous && $1 - previous > gap) gap = $1 - previous; previous = $1 }
            END { printf "%.2f", gap }'
}

is_less() {
    awk -v value="$1" -v limit="$2" 'BEGIN { exit !(value < limit) }'
}

# reads_stop_once <line to start from>
reads_stop_once() {
    [[ $(tail -n "+$1" "$control/reads" |
        awk '$2 == "failed" && previous != "failed" { runs++ } { previous = $2 } END { print runs + 0 }') -le 1 ]]
}

every_confirmed_write_is_there() {
    local missing

    awk '$2 == "ok" { print $3 }' "$control/writes" | sort >"$work/confirmed"
    sql tracker-db "SELECT value FROM upgrade_probe;" | sort >"$work/stored"
    missing=$(comm -23 "$work/confirmed" "$work/stored")
    [[ -s $work/confirmed && -z $missing ]] || {
        echo "missing: $missing"
        return 1
    }
}

numbers_go_on() {
    local last_number next_number

    last_number=$(sql tracker-db "SELECT max(number) FROM upgrade_probe;")
    next_number=$(sql tracker-db "SELECT nextval('upgrade_probe_number_seq');")
    [[ $next_number -gt $last_number && $next_number -le $((last_number + 50)) ]]
}

# --- The data ---

create_test_data() {
    sql tracker-db "
        CREATE EXTENSION pg_trgm;
        CREATE TYPE material_type AS ENUM ('book', 'article');
        CREATE TABLE materials (
            material_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            title varchar(256) NOT NULL,
            kind material_type NOT NULL DEFAULT 'book',
            added_at timestamp NOT NULL DEFAULT now(),
            seen_at timestamptz DEFAULT now(),
            rating double precision DEFAULT random(),
            cover bytea DEFAULT '\\x00ff',
            tags jsonb
        );
        INSERT INTO materials (title, tags)
            SELECT 'Чистая архитектура, том ' || n || n % 7 || ' - Clean Code & Refactoring', jsonb_build_object('n', n)
            FROM generate_series(1, 500) AS n;
        CREATE TABLE \"Odd \"\"name's\" (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, body text);
        INSERT INTO \"Odd \"\"name's\" (body) VALUES (E'a|b\\nc'), (NULL);
        CREATE TABLE never_filled (id serial PRIMARY KEY);
        CREATE ROLE smoke_reader LOGIN PASSWORD 'smoke';
        GRANT SELECT ON materials TO smoke_reader;"
}

restore_dump() {
    docker exec --interactive tracker-db pg_restore --exit-on-error --no-owner --no-privileges \
        --username "$DATABASE_USER" --dbname "$DATABASE_NAME" <"$DUMP"
    # The migrations 0015 and 0017: a backup from before them differs from the stand.
    sql tracker-db "SET client_min_messages = warning;
        DROP MATERIALIZED VIEW IF EXISTS mvw_repeat_notes;
        CREATE EXTENSION IF NOT EXISTS pg_trgm;"
}

create_database() {
    pin "$OLD_VERSION" "$old_volume"
    run main_database_init
    succeeded || {
        cat "$stderr" >&2
        die "the database is not created"
    }
    sql tracker-db "ALTER SYSTEM SET wal_level = logical;"
    # What a new server does not get.
    sql tracker-db "GRANT CONNECT ON DATABASE $DATABASE_NAME TO pg_monitor;"
    # shellcheck disable=SC2016
    docker exec tracker-db sh -c 'echo "local all pg_monitor reject" >>"$PGDATA/pg_hba.conf"'
    docker restart tracker-db >/dev/null
    wait_for "tracker-db" sql_answers
    if [[ -n ${DUMP:-} ]]; then
        restore_dump
    else
        create_test_data
    fi
    sql tracker-db "CREATE TABLE upgrade_probe (
        probe_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        number integer GENERATED BY DEFAULT AS IDENTITY UNIQUE,
        value integer NOT NULL);"
}

# shellcheck disable=SC2329
main_database_init() {
    init_database <<<"$DATABASE_PASSWORD"
}

sql_answers() {
    docker exec tracker-db pg_isready --quiet --host 127.0.0.1
}

# The titles are searched by every word of a title and by the word without its second letter.
title_search_digest() {
    sql "$1" "
        CREATE TEMPORARY TABLE title_words AS
            SELECT DISTINCT regexp_split_to_table(title, '\\s+') AS word FROM materials;
        CREATE TEMPORARY TABLE queries AS
            SELECT word FROM title_words WHERE length(word) > 3
            UNION
            SELECT overlay(word placing '' from 2 for 1) FROM title_words WHERE length(word) > 3;
        SELECT count(*), md5(string_agg(word || title || word_similarity(word, title), ''
                ORDER BY word COLLATE \"C\", title COLLATE \"C\", material_id))
            FROM queries CROSS JOIN materials
            WHERE word_similarity(word, title) >= $TITLE_SIMILARITY_THRESHOLD;"
}

titles_are_found_alike() {
    local current next

    title_search_digest tracker-db >"$work/current-titles" &
    next=$(title_search_digest tracker-db-next)
    wait $! || return 1
    current=$(cat "$work/current-titles")
    echo "$current and $next"
    [[ ${current%%|*} -gt 0 && $current == "$next" ]] && title_matches=${current%%|*}
}

replicate() {
    apply database-replicate
    check "$1: the replication starts" succeeded
}

# The state a killed switch leaves: its steps without the function that brings the server back.
# shellcheck disable=SC2329
killed_after_moving_the_data() {
    move_data
}

# shellcheck disable=SC2329
killed_after_replacing_the_server_with() {
    move_data
    replace_with_next "$1" "$2"
    replace_server "$POSTGRES_VERSION" "$POSTGRES_VOLUME"
    reload_tracker
}

# measured_switch <description>
measured_switch() {
    local description=$1 first_write first_read write_gap read_gap

    first_write=$(($(lines writes) + 1))
    first_read=$(($(lines reads) + 1))
    apply database-switch
    check "$description: the switch succeeds" succeeded
    writes_go_on
    write_gap=$(longest_gap writes "$first_write")
    read_gap=$(longest_gap reads "$first_read")
    check "$description: writes stop for less than ${MAX_WRITE_GAP_SECONDS}s, measured ${write_gap}s" \
        is_less "$write_gap" "$MAX_WRITE_GAP_SECONDS"
    check "$description: reads stop for less than ${MAX_READ_GAP_SECONDS}s, measured ${read_gap}s" \
        is_less "$read_gap" "$MAX_READ_GAP_SECONDS"
    check "$description: reads work while the writes are closed and the data are compared" is_less "$read_gap" "$write_gap"
    check "$description: reads stop once, while the server is replaced" reads_stop_once "$first_read"
    check "$description: every confirmed write is there" every_confirmed_write_is_there
    check "$description: the sequences go on" numbers_go_on
    grep -E '^(writes|reads) were' "$stdout" | sed 's/^/    the script: /' || true
}

mkdir -p "$project_dir/deploy"
cp "$repo_root/docker-compose.yml" "$project_dir/deploy/docker-compose.yml"
cat >"$project_dir/.env" <<ENV
DB_USERNAME=$DATABASE_USER
DB_NAME=$DATABASE_NAME
DB_PORT=0
BACKUP_PORT=0
API_PORT=0
API_ASGI_WORKERS=1
LOGGER_LEVEL=info
ENV
touch "$project_dir/.env.backup"
write_scripts
if ! docker network inspect "$NETWORK" >/dev/null 2>&1; then
    docker network create "$NETWORK" >/dev/null
    created_network=true
fi
allowed_clients="${STAND_CONTAINERS[*]} $writer $reader $slow_writer"
# Whoever is in a network this test did not create.
allowed_clients+=" $(docker network inspect --format '{{range .Containers}}{{.Name}} {{end}}' "$NETWORK")"
docker pull --quiet "postgres:$OLD_VERSION-alpine" >/dev/null
docker pull --quiet "postgres:$NEW_VERSION-alpine" >/dev/null

create_database
check "a new database is created in the external volume" server_is "$OLD_VERSION" "$old_volume"
start_client tracker-app app
start_client tracker-backup sleep 100000
start_client "$writer" write
start_client "$reader" read
wait_for "the first write" has_success_after writes 0

pin "$OLD_VERSION" "$old_volume"
container_before=$(docker inspect --format '{{.Id}}' tracker-db)
apply database
check "a deploy of the same version succeeds" succeeded
check "a deploy of the same version keeps the container" \
    test "$(docker inspect --format '{{.Id}}' tracker-db)" == "$container_before"
run compose up --detach --no-build --no-deps tracker-db
check "compose takes the external volume without a question" server_is "$OLD_VERSION" "$old_volume"

pin "$NEW_VERSION" "$new_volume"
compose_plans_the_tracker() {
    with_apply compose up --dry-run --no-build --no-deps tracker-app
}
check "compose starts the tracker while the volume of the new server does not exist" compose_plans_the_tracker
apply database
check "a deploy of another major version is refused" failed_with "make database-replicate"
check "a refused deploy changes nothing" server_is "$OLD_VERSION" "$old_volume"

sql tracker-db "SELECT pg_create_logical_replication_slot('forgotten', 'pgoutput');" >/dev/null
sql tracker-db "CREATE DATABASE another;"
sql tracker-db "CREATE TABLE no_key (id integer); CREATE UNLOGGED TABLE no_wal (id integer PRIMARY KEY);
    CREATE MATERIALIZED VIEW a_view AS SELECT 1 AS id; SELECT lo_create(4242);" >/dev/null
all_clients=$allowed_clients
allowed_clients="${STAND_CONTAINERS[*]}"
apply database-preflight
check "the preflight names everything the replication would lose" \
    mentions forgotten another public.no_key public.no_wal public.a_view 4242 "$writer"
check "the preflight names what stays behind" mentions "wal_level = logical" "pg_monitor=c/$DATABASE_USER"
check "a refused preflight fails" failed_with "the database cannot be upgraded yet"
allowed_clients=$all_clients
sql tracker-db "SELECT pg_drop_replication_slot('forgotten');" >/dev/null
sql tracker-db "DROP DATABASE another;"
sql tracker-db "DROP TABLE no_key, no_wal; DROP MATERIALIZED VIEW a_view; SELECT lo_unlink(4242);" >/dev/null
apply database-preflight
check "the preflight passes" succeeded
check "the preflight creates nothing" volume_is_gone "$new_volume"

replicate "first attempt"
check "an edit of pg_hba.conf that stays behind is named" mentions "< pg_hba.conf: local {all} {pg_monitor} reject"
check "a backup is made before the replication" test "$(lines backups)" == 1
title_matches=0
check "the title search finds the same on both servers" titles_are_found_alike
echo "    $title_matches matches are compared"
check "no password gets into a log or a file" no_password_is_logged
apply database
check "a deploy of the database is refused during an upgrade" failed_with "a database upgrade is in progress"

sql tracker-db-next "UPDATE upgrade_probe SET value = -1 WHERE number = 1;"
apply database-switch
check "a corrupted row stops the switch" failed_with "the data of the servers differ"
check "a stopped switch leaves the old server open" server_is "$OLD_VERSION" "$old_volume"
check "a stopped switch lets the writes go on" writes_go_on
sql tracker-db "CREATE TABLE made_during_the_upgrade (id integer PRIMARY KEY);"
apply database-switch
check "a changed schema stops the switch" failed_with "the schema has changed"
sql tracker-db "DROP TABLE made_during_the_upgrade;"
sql tracker-db-next "UPDATE upgrade_probe SET value = 1 WHERE number = 1;"
run killed_after_moving_the_data
check "a killed switch leaves the old server read-only" is_read_only
apply database-abort
check "an abort after a killed switch succeeds" succeeded
check "an abort opens the old server" server_is "$OLD_VERSION" "$old_volume"
check "an abort leaves nothing of the replication" nothing_of_the_replication_is_left
check "an abort removes the new volume" volume_is_gone "$new_volume"

replicate "second attempt"
run killed_after_replacing_the_server_with "$OLD_VERSION" "$old_volume"
check "the server is replaced" succeeded
check "a replaced server is read-only until the last check" is_read_only
pin "$OLD_VERSION" "$old_volume"
apply database-abort
check "an abort with the old version pinned is refused too" failed_with "make database-rollback"
check "a refused abort does not open the new server" is_read_only
pin "$NEW_VERSION" "$new_volume"
apply database-abort
check "an abort never touches the volume of tracker-db" failed_with "make database-rollback"
check "the volume of tracker-db is still there" volume_exists "$new_volume"
apply database-rollback
check "a rollback after a killed switch succeeds" succeeded
check "a rollback after a killed switch opens the old server" server_is "$OLD_VERSION" "$old_volume"
apply database-abort
check "an abort after that rollback removes the new volume" volume_is_gone "$new_volume"

replicate "an attempt whose database goes down"
# What compose leaves when it is killed while it replaces tracker-db.
docker create --name "0123456789ab_tracker-db" --volume "$new_volume:/var/lib/postgresql" \
    "postgres:$NEW_VERSION-alpine" >/dev/null
docker stop tracker-db >/dev/null
apply database-abort
check "an abort starts a database that is down" succeeded
check "an abort starts it as it was" server_is "$OLD_VERSION" "$old_volume"
check "an abort of a database that was down leaves nothing" nothing_of_the_replication_is_left
check "an abort of a database that was down removes the new volume" volume_is_gone "$new_volume"
writes_go_on

replicate "third attempt"
echo "$NEW_VERSION" >"$control/fail-on"
apply database-switch
check "a tracker that is not ready fails the switch" failed_with "the tracker is not ready with the new server"
check "a failed switch brings the old server back" server_is "$OLD_VERSION" "$old_volume"
check "a failed switch lets the writes go on" writes_go_on
check "a failed switch loses no write" every_confirmed_write_is_there
rm "$control/fail-on"
apply database-abort
check "an abort after a failed switch removes the new volume" volume_is_gone "$new_volume"

replicate "$OLD_VERSION to $NEW_VERSION"
measured_switch "$OLD_VERSION to $NEW_VERSION"
check "the new server is open" server_is "$NEW_VERSION" "$new_volume"
check "the old volume stays" volume_exists "$old_volume"
check "nothing of the replication is left" nothing_of_the_replication_is_left
apply database
check "a deploy of the new version succeeds" succeeded

apply database-rollback
check "a rollback refuses to lose new writes" failed_with "the data have changed since the switch"
check "a refused rollback leaves the new server open" server_is "$NEW_VERSION" "$new_volume"
check "a refused rollback lets the writes go on" writes_go_on

pin "$OLD_VERSION" "$back_volume"
replicate "a killed switch after a successful one"
run killed_after_moving_the_data
apply database-abort
check "an abort of the second switch succeeds" succeeded
check "an abort of the second switch opens the server of the first" server_is "$NEW_VERSION" "$new_volume"
apply database-rollback
check "a killed second switch does not hide the writes since the first" \
    failed_with "the data have changed since the switch"
check "that refused rollback leaves the server open" server_is "$NEW_VERSION" "$new_volume"

replicate "a server opened by hand"
run killed_after_replacing_the_server_with "$NEW_VERSION" "$new_volume"
sql tracker-db "ALTER SYSTEM RESET default_transaction_read_only;"
sql tracker-db "SELECT pg_reload_conf();" >/dev/null
writes_go_on
apply database-rollback
check "a rollback sees the writes of a server opened by hand" failed_with "the data have changed since the switch"
export FORCE=1
apply database-rollback
unset FORCE
check "a forced rollback from a server opened by hand succeeds" succeeded
apply database-abort
check "the volume of a server opened by hand is never removed" volume_exists "$back_volume"
docker volume rm "$back_volume" >/dev/null
# The rows that were left behind on purpose.
rm "$control/writes"
writes_go_on

pause_writer
replicate "back to $OLD_VERSION"
apply database-switch
check "back to $OLD_VERSION: the switch succeeds" succeeded
check "back to $OLD_VERSION: the server is open" server_is "$OLD_VERSION" "$back_volume"
apply database-rollback
check "a rollback without new writes succeeds" succeeded
check "a rollback without new writes returns to the server before" server_is "$NEW_VERSION" "$new_volume"
apply database-abort
check "a volume that was open for writes is never removed" volume_exists "$back_volume"
docker volume rm "$back_volume" >/dev/null
resume_writer
writes_go_on

replicate "back to $OLD_VERSION again"
start_client "$slow_writer" sh -c "
    psql --quiet --command 'BEGIN' --command 'INSERT INTO upgrade_probe (value) VALUES (-7)' \
        --command 'SELECT pg_sleep(6)' --command 'COMMIT' >/dev/null && echo '0 ok -7' >>/control/writes &
    psql --quiet --command 'BEGIN' --command 'INSERT INTO upgrade_probe (value) VALUES (-9)' \
        --command 'SELECT pg_sleep(100)' --command 'COMMIT' >/dev/null
    touch /control/slow-writer-ended"
rm -f "$project_dir/database-switch.log"
# A process group of its own that gets SIGHUP, and an output nobody reads any more.
mkfifo "$work/ssh"
cat "$work/ssh" >/dev/null &
ssh_pid=$!
set +e
set -m
with_apply main database-switch >"$work/ssh" 2>&1 &
switch_pid=$!
set +m
wait_for "the critical part of the switch" grep -qs "closing the writes" "$project_dir/database-switch.log"
lines_before=$(lines backups)
kill "$ssh_pid"
kill -HUP -- "-$switch_pid"
wait "$switch_pid" 2>/dev/null
set -e
more_backups_than() {
    [[ $(lines backups) -gt $1 ]]
}
switch_is_over() {
    grep -qE "serves the database|the switch failed" "$project_dir/database-switch.log"
}
wait_for "the switch without its ssh connection" switch_is_over
check "a lost ssh connection does not stop the switch" server_is "$OLD_VERSION" "$back_volume"
check "a transaction that outlives the fence is terminated" test -e "$control/slow-writer-ended"
check "a terminated transaction is not stored" \
    test "$(sql tracker-db 'SELECT count(*) FROM upgrade_probe WHERE value = -9;')" == 0
wait_for "the backup after the switch" more_backups_than "$lines_before"
writes_go_on
check "back to $OLD_VERSION again: every confirmed write is there" every_confirmed_write_is_there

backups_before=$(lines backups)
apply database-rollback
check "a rollback with new writes is refused" failed_with "FORCE=1"
export FORCE=1
apply database-rollback
unset FORCE
check "a forced rollback succeeds" succeeded
check "a forced rollback makes a backup first" more_backups_than "$backups_before"
check "a forced rollback returns to the server before" server_is "$NEW_VERSION" "$new_volume"
check "a forced rollback keeps the data it leaves" volume_exists "$back_volume"
check "a forced rollback lets the writes go on" writes_go_on

if ((failures > 0)); then
    echo "error: $failures check(s) failed" >&2
    exit 1
fi
echo "every check passed"
