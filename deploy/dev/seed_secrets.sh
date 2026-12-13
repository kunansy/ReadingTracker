#!/bin/sh
# Runs in the secrets-init container of the dev stand, after deploy/openbao/configure.sh:
# gives the tracker the credentials committed in deploy/dev/openbao and its dev secrets.
set -eu

readonly ROLE=auth/approle/role/tracker
readonly CREDENTIALS_DIR="${CREDENTIALS_DIR:-/credentials}"

role_id=$(cat "$CREDENTIALS_DIR/role_id")
secret_id=$(cat "$CREDENTIALS_DIR/secret_id")

bao write "$ROLE/role-id" role_id="$role_id"
# A rerun against a running OpenBao: the secret id is registered already.
if ! bao write auth/approle/login role_id="$role_id" secret_id="$secret_id" >/dev/null 2>&1; then
    bao write "$ROLE/custom-secret-id" secret_id="$secret_id" >/dev/null
fi

bao kv put secret/tracker \
    DB_PASSWORD="$DB_PASSWORD" \
    AUTH_SECRET_KEY="$AUTH_SECRET_KEY" \
    YOUTUBE_API_KEY="$YOUTUBE_API_KEY" >/dev/null
echo "the dev secrets of the tracker are in secret/tracker"
