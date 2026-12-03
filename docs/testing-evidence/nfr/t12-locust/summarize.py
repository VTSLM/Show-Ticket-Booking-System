#!/usr/bin/env python3
"""Summarise t12-requests.csv per stage (5, 10, 25 users) and per request."""
import csv, sys, statistics
from collections import defaultdict
path = sys.argv[1] if len(sys.argv) > 1 else "t12-requests.csv"
rows = [r for r in csv.DictReader(open(path)) if int(r["users"]) > 0]
g = defaultdict(list)
for r in rows:
    g[(int(r["users"]), r["name"])].append(r)
    g[(int(r["users"]), "ALL REQUESTS")].append(r)
def pct(v, p):
    v = sorted(v); return v[min(len(v) - 1, max(0, int(round(p / 100 * len(v) + 0.5)) - 1))]
print(f"Source: {path}, {len(rows)} requests")
print(f"{'Users':>5}  {'Request':36} {'n':>5} {'err%':>6} {'avg':>6} {'p50':>6} {'p90':>6} {'p95':>6} {'max':>6} {'req/s':>6}")
for (u, name) in sorted(g, key=lambda k: (k[0], k[1] == "ALL REQUESTS", k[1])):
    x = g[(u, name)]; ms = [int(r["ms"]) for r in x]; err = sum(r["ok"] != "True" for r in x)
    ts = [float(r["time"]) for r in x]; span = max(1.0, max(ts) - min(ts))
    print(f"{u:5}  {name[:36]:36} {len(x):5} {100*err/len(x):6.1f} {statistics.mean(ms):6.0f} {pct(ms,50):6} {pct(ms,90):6} {pct(ms,95):6} {max(ms):6} {len(x)/span:6.2f}")
