#!/bin/sh
# Run by a transient timer when a firewall deploy was not confirmed over a new connection:
# back to the rules that were loaded before it, or to none.
set -eu

rules=/etc/tracker/firewall.nft
previous=/run/tracker-firewall.previous.nft

nft delete table inet tracker_firewall 2>/dev/null || true
if [ -f "$previous" ]; then
    cp "$previous" "$rules"
    nft -f "$rules"
else
    rm -f "$rules"
fi
