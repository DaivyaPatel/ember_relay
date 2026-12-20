# Development tools

Keep development commands outside application packages. Deployed handlers must work without this directory.

Use `tools.runner.run` for trusted commands. Pass an argument
list beginning with an absolute executable path and an absolute `cwd`.
The working directory must be writable for the per-run temporary directory.
The child inherits only names listed in `inherit` plus Windows SystemRoot.
TEMP, TMP and TMPDIR always point to fresh scratch space.

Each stream retains the first 65,536 bytes by default. Check its
`truncated` flag before interpreting the text. Supply exact secret values
in `secrets` for UTF-8 masking. Avoid credentials in arguments.
The runner does not sandbox file access.

Set `timeout` in seconds (default 60) or pass a `threading.Event` as
`cancel`. Check `result.reason` for `exited`, `timeout` or `cancelled`
before interpreting the exit code. A pre-cancelled command returns -1
without launching. Elapsed seconds include cleanup. Each invocation ends
its Windows job or POSIX process group, including background children
after normal exit. Avoid commands that detach from their process group.

Use `tools.fixtures.trial("thermal-01", root=tmp_path, mode="test")` as a
context manager in tests. Close SQLite connections before exiting. Each run
creates a fresh pair of databases with matching shift metadata. Pass a
`Clock` to control elapsed time without sleeping. Deployment modes and
Lambda environments reject trials.

The seed above matches the public pass and receipt in `tests/vectors`.
Each uses a separate ephemeral P-256 signer. Only public SPKI keys and signed
messages are retained. Other seeds generate different business IDs without
creating signatures. Never register these public keys as deployed authorities.

## Concurrency trials

Call `tools.race.race(count, operation, snapshot, prepare=setup, timeout=15)`
from a test or a guarded main entry point. Use importable functions or
picklable partials for setup and operation. Both receive a zero-based worker
index. Open connections inside workers. A setup failure breaks the barrier
before any operation starts.

The deadline covers the spawned worker process, including startup. Operations
return an `Outcome` per index. The caller reads final rows through `snapshot`
after all workers stop. Give this read its own database or network timeout.
An operation can commit before timing out. Compare the stored rows with
`report.outcomes` and assert the expected winner count separately.
`report.failed` flags execution failures, while conflicts and duplicates
are ordinary business outcomes.
