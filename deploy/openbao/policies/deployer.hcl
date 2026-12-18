# Hands the tracker its AppRole credentials on a deploy. No path of a secret is open to it,
# but a secret id it issues logs in as the tracker: whoever holds this token reaches its secrets.
# Another service that a deploy issues credentials for gets its three paths here.
path "auth/approle/role/tracker/role-id" {
  capabilities = ["read"]
}

path "auth/approle/role/tracker/secret-id" {
  capabilities = ["create", "update", "list"]
}

path "auth/approle/role/tracker/secret-id-accessor/destroy" {
  capabilities = ["create", "update"]
}
