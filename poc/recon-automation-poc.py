#!/usr/bin/env python3
# LAB-ONLY: diffable recon over hosts you control (lab brings up two nginx
# containers whose content changes). Never point this at hosts you do not own.
#
# What it proves: recon output is only useful if a later run can diff against
# it. This script snapshots per-host response state (status, server header,
# body hash) into JSON and diffs the current run against the last snapshot,
# printing the churn line by line -- the property a flat scan list lacks.
#
# Expected output shape:
#   [same ] 10.0.0.5:80  unchanged since 2026-12-09T21:00:11Z
#   [churn] 10.0.0.6:80  body-hash changed (was 3f9a.. now b7c1..)
#   [new  ] 10.0.0.9:443 first seen this run
#   [gone ] 10.0.0.7:80  answered last run, silent now

import hashlib
import http.client
import json
import socket
import sys
import time

STATE_FILE = "recon-state.json"


def probe(host, port):
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", "/", headers={"Host": "%s:%d" % (host, port)})
        r = conn.getresponse()
        body = r.read()
        return {"status": r.status,
                "server": r.getheader("Server") or "",
                "hash": hashlib.sha256(body).hexdigest()[:8]}
    except OSError as e:
        return {"status": -1, "server": "", "hash": "ERR:" + str(e)[:20]}
    finally:
        conn.close()


def main():
    targets = []
    if sys.argv[1] == "-i":
        targets = [l.strip() for l in open(sys.argv[2], encoding="ascii") if l.strip()]
    else:
        targets = sys.argv[1:]
    prev = {}
    try:
        with open(STATE_FILE, encoding="ascii") as fh:
            prev = json.load(fh)
    except FileNotFoundError:
        print("[*] no previous state; this run is the baseline")
    now = {}
    for t in targets:
        host, _, port = t.partition(":")
        port = int(port or 80)
        key = "%s:%d" % (host, port)
        # One observation per target per run: the snapshot is deliberately
        # shallow. Depth without diffability produces snapshots, not recon.
        now[key] = probe(host, port)
        old = prev.get(key)
        if old is None:
            print("[new  ] %s first seen this run" % key)
        elif old == now[key]:
            print("[same ] %s unchanged" % key)
        elif old.get("hash") != now[key]["hash"]:
            print("[churn] %s body-hash changed (was %s now %s)"
                  % (key, old.get("hash"), now[key]["hash"]))
        else:
            print("[churn] %s header/status changed (%s -> %s %s)"
                  % (key, old.get("status"), now[key]["status"],
                     now[key]["server"]))
        # gone-check happens after the loop against the previous key set
    for key in prev:
        if key not in now:
            print("[gone ] %s answered last run, silent now" % key)
    now["_ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(STATE_FILE, "w", encoding="ascii") as fh:
        json.dump(now, fh, indent=1, sort_keys=True)
    print("[state] %d targets written to %s" % (len(targets), STATE_FILE))


if __name__ == "__main__":
    main()
