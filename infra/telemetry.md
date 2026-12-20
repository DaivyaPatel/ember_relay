# AWS receiver for E1

This optional SAM stack provisions a public HTTPS origin and a dedicated table. The phone can post without AWS credentials. Each packet must verify against one pinned P-256 public key. The receiver has no list or export route. Anyone with a valid QR can submit it again and see its values. Use non-sensitive test data and review AWS charges before deployment. Throttling does not cap total spend.

Use Python 3.13. From the repository root prepare a clean directory with the locked x86-64 Linux wheels for cryptography, cffi and pycparser. The following commands use a POSIX shell.

```sh
mkdir -p .runtime/receiver
grep -E '^(cryptography|cffi|pycparser)==' requirements/core.lock > .runtime/receiver/deps.txt
python -m pip download --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 --only-binary=:all: --implementation cp --python-version 313 --abi cp313 --no-deps --require-hashes -r .runtime/receiver/deps.txt -d .runtime/receiver
python -m tools.optical_build --linux .runtime/receiver
sam validate --lint --region ap-south-1 -t infra/telemetry.yaml
```

Encode the trusted public file with `openssl base64 -A -in desk.der`. Use only the public DER. Run `sam deploy --guided --template-file infra/telemetry.yaml --stack-name ember-telemetry --region ap-south-1`, set NodePublic to the encoded value and inspect the change set before execution. Use the Origin output as the capture destination. Scan twice and check that the second response preserves the original time. The local history command reads SQLite only.

Use a disposable stack for demonstrations. Deleting the stack deletes its frame table. Export any needed measurements first.
