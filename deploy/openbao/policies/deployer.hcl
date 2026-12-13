# Hands a service its AppRole credentials on a deploy. Reads no secret itself.
path "auth/approle/role/+/role-id" {
  capabilities = ["read"]
}

path "auth/approle/role/+/secret-id" {
  capabilities = ["create", "update", "list"]
}

path "auth/approle/role/+/secret-id-accessor/destroy" {
  capabilities = ["create", "update"]
}
