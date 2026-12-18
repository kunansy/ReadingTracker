# The single node of the stand. No TLS: only the tracker shares its docker network,
# tracker-secrets-net, which has no route to the outside.
ui = false

api_addr     = "http://tracker-secrets:8200"
cluster_addr = "http://tracker-secrets:8201"

storage "raft" {
  path    = "/openbao/file"
  node_id = "tracker-secrets"
}

listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
}

# To the log of the container, which docker rotates: OpenBao answers no request it cannot
# audit, so a file that fills the disk would stop every login.
audit "file" "stdout" {
  description = "Every request and response, with the secret values hashed."
  options {
    file_path = "stdout"
  }
}
