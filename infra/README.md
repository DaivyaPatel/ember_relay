# Infrastructure

Package the cloud application with its protocol dependency for Lambda. Keep local desk assets and device keys out of deployment artifacts.

## Read-only account check

Use AWS CLI v2 with Free Tier support, SAM CLI and a trusted, authenticated
profile. Set `AWS_PROFILE` for the intended operator. Use the IAM user or
role ARN, including its path, even for a temporary role session.

For an identity and plan check before granting any deployment permissions,
run `python -m tools.aws_check --live --account-only --principal "$DEPLOYER_ARN"`.
This requires AWS CLI and `freetier:GetAccountPlanState`. A successful
account check leaves deployment permissions unverified. Omit
`--account-only` to run the full baseline below.

```sh
python -m tools.aws_check --live --principal "$DEPLOYER_ARN" --owner "$TEARDOWN_OWNER"
```

The command checks the caller in Mumbai, queries the account plan and
positive USD credit balance, then simulates CloudFormation change set and
stack deletion permissions for `ember-relay` and KMS key creation.
Free Tier and IAM queries use us-east-1. The owner is a required operator
declaration. Record it separately in the deployment inventory.

Missing data, permission denials and timeouts stop the check. A zero exit
code covers this baseline only. IAM simulation can miss session restrictions,
organization controls and resource policies. Conditional permissions can
also need context the simulation lacks. Investigate gaps without widening
access just to pass a check.

Before a separate, explicitly approved deployment, verify the template's
resource permissions, credit eligibility, budget alerts and cleanup owner.
This command cannot create resources. The intended signer uses an asymmetric
KMS P-256 key. If unavailable, stop. Label any separately approved local
alternative as a software demo signer.

## Build the smoke stack

From the repository root with Python 3.13 and SAM CLI on PATH, run

```sh
sam validate --lint --template-file infra/template.json --region ap-south-1
sam build --template-file infra/template.json --build-dir .aws-sam/build --region ap-south-1
python -m tools.smoke_stack
sam validate --lint --template-file dist/ember-relay.json --region ap-south-1
```

The console file embeds only the built standard-library probe. Rebuild after
any source change. The builder refuses a stale handler. No command above
deploys. The cloud and protocol packages are for subsequent business handlers.

An authorized deployment operator can upload `dist/ember-relay.json` to
CloudFormation in Mumbai as stack `ember-relay`. Review the change set and
IAM capabilities before creating resources. Record the template's S3 object,
stack outputs and cleanup owner. The stack creates a DynamoDB table, a P-256
signing key, four Lambda roles, a log group and a single HTTP API route with
its probe function. Only the log writer is attached to a function. The other
roles reserve separate signing, receipt update and read permissions.

## Verify a deployed stack

Give the test identity only `execute-api:Invoke` on the exact
`HealthInvokeArn` output for this probe. Use the first hostname label of
`HealthUrl` as the API ID. Check the output against the intended stack
before sending a signed request. Use an authenticated `ember-relay` profile.
In an isolated Windows x64 Python 3.13 environment, run

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements/smoke-windows.lock
python -m tools.smoke_http --api-id API_ID
```

The test expects HTTP 403 without credentials, then HTTP 200 with the
exact liveness response using SigV4. It never follows redirects. This
checks the gateway and Lambda path only. Remove the test invocation grant
afterward. When deleting the stack, verify key deletion scheduling and
check for leftover template objects in the CloudFormation bucket.
