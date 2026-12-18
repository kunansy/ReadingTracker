#!/bin/sh
# Runs inside the OpenBao container with BAO_TOKEN of an administrator and SERVICE_CIDR. Safe to rerun.
# Every policy file but deployer.hcl describes a service and gets an AppRole of its name.
set -eu

readonly POLICY_DIR="${POLICY_DIR:-/openbao/setup/policies}"
readonly DEPLOYER=deployer
# The deploy renews its token on every use; it expires after this long without one.
readonly DEPLOYER_TOKEN_PERIOD=2160h
# No renewal carries the token past this.
readonly DEPLOYER_TOKEN_MAX_TTL=8760h
# The deploy talks to OpenBao with `docker exec`, from inside the container:
# the token is refused from every other address.
readonly DEPLOYER_TOKEN_CIDR=127.0.0.1/32
# A process logs in, reads its secrets once and drops the token.
readonly SERVICE_TOKEN_TTL=60s
# The docker network of the services: a secret id and its token work from no other address.
readonly SERVICE_CIDR="${SERVICE_CIDR:?SERVICE_CIDR is not set}"

export BAO_ADDR="${BAO_ADDR:-http://127.0.0.1:8200}"

enabled() {
    bao "$1" list -format=json | grep -q "\"$2/\""
}

enabled secrets secret || bao secrets enable -path=secret -version=2 kv
enabled auth approle || bao auth enable approle

for file in "$POLICY_DIR"/*.hcl; do
    name=$(basename "$file" .hcl)
    bao policy write "$name" "$file"
    if [ "$name" = "$DEPLOYER" ]; then
        continue
    fi
    # batch: such a token is not stored, so the hourly logins leave nothing behind.
    bao write "auth/approle/role/$name" \
        token_policies="$name" token_type=batch token_ttl="$SERVICE_TOKEN_TTL" \
        secret_id_ttl=0 secret_id_num_uses=0 \
        secret_id_bound_cidrs="$SERVICE_CIDR" token_bound_cidrs="$SERVICE_CIDR"
done

# A lifetime longer than the maximum lease of the mount is silently cut down to it.
bao auth tune -max-lease-ttl="$DEPLOYER_TOKEN_MAX_TTL" token/
bao write "auth/token/roles/$DEPLOYER" \
    allowed_policies="$DEPLOYER" orphan=true renewable=true token_period="$DEPLOYER_TOKEN_PERIOD" \
    token_explicit_max_ttl="$DEPLOYER_TOKEN_MAX_TTL" token_bound_cidrs="$DEPLOYER_TOKEN_CIDR"
