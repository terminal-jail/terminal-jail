# Terminal-jail ops evidence — 2026-11-29-17-42-30

Tick: terminal-jail-ops-2026-11-29-17-42-30
Lane: terminal-jail-ops
Project: terminal-jail
Row: TJ-DF-069
Canonical checkout: /home/kara/terminal-jail
Evidence worktree: /home/kara/.hermes/cache/scratch/tj-ops-20261129-174230
Stand-in: /home/kara/.hermes/stand-in/pm-lane/terminal-jail (not a Git checkout)
Measured published head: 76010989e2a0084314de4aa87666d45fb060ca89

## Change since the previous audit

The published product tip moved from the previous TJ-DF-069 audit tip (49d20976) to 76010989. The row's bunker-launch precondition was re-measured against the current published tree. The bunker-mvp control path remains unavailable; no install launch was attempted.

## Read-only probes

Command:
```text
git -C /home/kara/terminal-jail fetch origin main
```
Output:
```text
From github.com:terminal-jail/terminal-jail
 * branch              main       -> FETCH_HEAD
```
Exit status: 0.

Command:
```text
git -C /home/kara/terminal-jail rev-parse HEAD
```
Output:
```text
76010989e2a0084314de4aa87666d45fb060ca89
```
Exit status: 0.

Command:
```text
curl -sS -m 5 'http://127.0.0.1:9090/api/v1/ticks?project=terminal-jail'
```
Output:
```text
{"count":0,"ticks":[]}
```
Exit status: 0. No in-flight terminal-jail scheduler tick was observed.

Command:
```text
curl -sS -m 5 -o /dev/null -w 'target=bunker-mvp:8765/health http=%{http_code} rc=%{exitcode}\\n' http://bunker-mvp:8765/health
```
Output:
```text
curl: (7) Failed to connect to bunker-mvp port 8765 after 659 ms: Could not connect to server
target=bunker-mvp:8765/health http=000 rc=7
```
Exit status: 7.

Command:
```text
curl -sS -m 5 -o /dev/null -w 'target=bunker-mvp:10001/health http=%{http_code} rc=%{exitcode}\\n' http://bunker-mvp:10001/health
```
Output:
```text
curl: (7) Failed to connect to bunker-mvp port 10001 after 222 ms: Could not connect to server
target=bunker-mvp:10001/health http=000 rc=7
```
Exit status: 7.

Command:
```text
curl -sS -m 5 -o /dev/null -w 'target=bunker-mvp:10002/health http=%{http_code} rc=%{exitcode}\\n' http://bunker-mvp:10002/health
```
Output:
```text
curl: (7) Failed to connect to bunker-mvp port 10002 after 288 ms: Could not connect to server
target=bunker-mvp:10002/health http=000 rc=7
```
Exit status: 7.

Command:
```text
getent hosts bunker-mvp
```
Output:
```text
100.115.67.116  bunker-mvp.tail448ac.ts.net
```
Exit status: 0. DNS resolves the target; the three refused connections are not a DNS failure.

## Acceptance grading

1. Bunker launch returns an agent id: UNMET/UNMEASURED. The documented control ports did not accept connections, so `bash ~/.hermes/scripts/bunker-qa.sh launch /home/kara/terminal-jail` was deliberately not run.
2. Current-tree install ledger and ancestry: UNMET. No agent was launched and no install ledger was produced.
3. Per-cell installed version and loader-path parity: UNMET. No installation occurred.
4. End-to-end artifact identity: UNMET. No installation occurred; no md5 comparison against an installed agent is claimed.

The evidence establishes the route blocker, not that bunker-mvp itself is down. The documented launch/control endpoint is unavailable from this host. The row remains pending/deferred to dogfood/bunker.

## Deliberately not run or changed

- Did not run `bunker-qa.sh launch` or any install battery because all three documented bunker-mvp ports refused connections.
- Did not restart any service: the fault is identified as an unreachable bunker control route, and restart authority/ownership is not established.
- Did not alter scheduler state, scheduler.db, lanes, hosts, credentials, or another project's repository.
- Did not delete or reclaim any artifacts.

## Next-fire contract

Re-read the published event and TJ-DF-069 at the current tip. Re-probe only the bunker-mvp control ports 8765, 10001, and 10002. When one documented launch route returns an agent id, run the row's literal launch/install acceptance against the current published tree and record the installed HEAD, version, loader path, and md5 identity before considering closure.
