# Hands a service its AppRole credentials on a deploy. No path of a secret is open to it,
# but a secret id it issues logs in as the service: whoever holds this token reaches every secret.
path "auth/approle/role/+/role-id" {
  capabilities = ["read"]
}

path "auth/approle/role/+/secret-id" {
  capabilities = ["create", "update", "list"]
}

path "auth/approle/role/+/secret-id-accessor/destroy" {
  capabilities = ["create", "update"]
}
