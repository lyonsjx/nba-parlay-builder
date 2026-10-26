# Parlay Lab input transfer repair

The deployed worker's short, repeated `communicate()` calls can strand a large
input on Python 3.12. After the first call times out, the next call passes `None`;
that runtime stops registering stdin for writing even when input remains. Node
waits for EOF and the parent eventually reports a timeout without a checkpoint.
Black-Box's Python 3.14 resumes pending input, which concealed this platform
difference in the earlier tests.

The worker now uses nonblocking pipes and a selector to send all input while
draining stdout and stderr. Its explicit offset survives any number of polling
intervals. Cancellation, wall/CPU/memory budgets, output limits, checkpoint
validation and failure handling remain enforced. No runtime upgrade is needed.

Lab also uses the existing interactive schedule loader, which reads the shared
current schedule cache. The separate research snapshot can lag a completed cache
refresh until its next tick. Lab still rejects stale schedules; it does not change
the scheduler's snapshot, cadence, lease or collection policy.

Local reproduction on Python 3.12 used 247 captured offers with their original
timestamps and a fixed observation clock. A controlled 300 ms reader startup
delay caused three baseline timeouts at a two-second wall limit. Three repaired
runs completed in 0.52–0.56 seconds, with identical tickets and threshold results
to the successful ordinary replay. Every returned ticket passed the independent
validator. This small local experiment identifies the transfer fault, not a
production latency guarantee or a model-quality claim.

Regression coverage includes delayed readers, simultaneous large output, input
hash/length equality, cancellation with unread input, incomplete checkpoints,
child crashes, malformed/oversized output, stale schedules and current schedule
recovery. A dedicated Linux CI job runs the worker and Lab tests on Python 3.12
alongside the existing Python 3.14 suite. Existing search/constraint tests remain unchanged. Historical protection
records are preserved through `docs/lab-transfer-source-hashes.json`.

This repair changes transport and schedule-cache consumption only. No selection
objective, forecast, model, price age, wager, preference or database schema changes.
The existing release guards and a separate production verification still apply.
