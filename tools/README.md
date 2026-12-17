# Development tools

Keep development commands outside application packages. Deployed handlers must work without this directory.

Use `tools.runner.run` for trusted, terminating commands. Pass an argument
list beginning with an absolute executable path and an absolute `cwd`.
The working directory must be writable for the per-run temporary directory.
The child inherits only names listed in `inherit` plus Windows SystemRoot.
TEMP, TMP and TMPDIR always point to fresh scratch space.

Each stream retains the first 65,536 bytes by default. Check its
`truncated` flag before interpreting the text. Supply exact secret values
in `secrets` for UTF-8 masking. Avoid credentials in arguments.
The runner does not sandbox file access or enforce a deadline.
