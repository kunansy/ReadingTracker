#!/bin/sh
# Run by a transient timer when a firewall deploy was not confirmed over a new connection:
# back to the confirmed rules, or to none.
set -eu

rules=/etc/tracker/firewall.nft
unconfirmed=/run/tracker-firewall.unconfirmed.nft

# First: confirm_firewall takes a missing file for a rollback.
rm -f "$unconfirmed"
nft delete table inet tracker_firewall 2>/dev/null || true
if [ -f "$rules" ]; then
    nft -f "$rules"
fi
