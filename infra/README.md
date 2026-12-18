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
stack deletion permissions for `basera-relay` and KMS key creation.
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
