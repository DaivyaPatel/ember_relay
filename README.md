# Basera Relay

Basera Relay is a winter shelter handoff prototype. The Python packages currently expose a protocol version and process liveness handlers. These handlers do not check inventory or connectivity.

| Directory | Public interface or responsibility |
| --- | --- |
| apps/cloud | Lambda entry point `basera_cloud.handlers.health` |
| apps/desk | Local callable `basera_desk.handlers.health` |
| packages/protocol | Shared `basera_protocol.PROTOCOL_VERSION` |
| apps/web | Browser client |
| infra | Deployment configuration |
| tools | Development commands |
| tests | Package boundaries and isolated wheel checks |

Each application depends on the protocol package. Applications cannot import one another. Camera and desk server dependencies belong only in the desk environment.

## Local checks

Use Python 3.13 in an activated virtual environment. Run from the repository root.

```sh
python -m pip install ruff mypy pytest packaging "setuptools>=77" wheel
python -m ruff check .
python -m ruff format --check .
python -m mypy apps packages tests
python -m pytest
```

Build the local wheels without downloading dependencies. Keep one version per package in `dist`. Each smoke check loads just one application and the shared contract with Python socket access blocked.

```sh
python -m pip wheel --no-index --no-build-isolation --no-deps -w dist packages/protocol apps/cloud apps/desk
python -I -S tests/check_wheel.py cloud
python -I -S tests/check_wheel.py desk
```
