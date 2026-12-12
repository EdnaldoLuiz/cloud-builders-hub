# Managed application configuration

Status: Step 6.3.2 implemented and validated locally on 2026-12-12. Live AWS validation remains pending. No managed resources or credentials are needed to validate this change.

Local profile remains the default, uses Products and Orders on DynamoDB Local, dummy credentials and packaged images. The four purchase strategies and API contracts are unchanged. The S3 SDK module is versioned by the existing AWS SDK BOM.

The AWS profile requires explicit opt-in and dedicated table/bucket names; names must match the lab prefix. It is restricted to us-east-1 and loopback HTTP. Managed DynamoDB and S3 signing use explicit regional HTTPS endpoints. The managed SDK clients share an explicitly named application profile or the EC2 instance-profile credential provider. Step 6.3.3a adds a read-only startup guard: verify STS account, exact regional table ARNs, active on-demand schema and Terraform ownership tags before serving purchases. The deployment manager must additionally verify Terraform state and writer isolation; tags and name checks are not a substitute for IAM. Do not start this profile against any existing dataset.

Illustrative configuration for later authorized deployment (not executable setup; resources do not exist yet):

```dotenv
SPRING_PROFILES_ACTIVE=aws
LAB_AWS_ENABLED=true
LAB_AWS_EXPECTED_ACCOUNT_ID=REPLACE_WITH_12_DIGIT_ACCOUNT_ID
LAB_AWS_NAME=drop-lab
LAB_AWS_REGION=us-east-1
LAB_AWS_PRODUCTS_TABLE=drop-lab-products
LAB_AWS_ORDERS_TABLE=drop-lab-orders
LAB_AWS_ASSETS_BUCKET=drop-lab-assets-unique-example
LAB_PURCHASE_STRATEGY=transactional
```

On EC2 use the instance role. For local managed execution the operator will configure a dedicated temporary-credential profile. Do not copy access keys into this file, shell history or the repository. Set LAB_AWS_APP_PROFILE to the dedicated named local application profile. The SDK now includes STS, SSO and SSO OIDC under the existing BOM; the actual local authentication flow will be verified during authorized setup. Leave the app profile empty on EC2 to use the instance-profile credential provider; it does not fall back to ambient environment credentials.

The frontend keeps its existing /images/ URLs. In local mode Spring serves the packaged WebP files. In AWS mode the controller redirects only headphones.webp, smartwatch.webp, keyboard.webp and mouse.webp to five-minute presigned S3 GET URLs. The redirect is not cached; the browser can fetch the private objects without possessing AWS credentials. No upload, public bucket, CloudFront, arbitrary signing endpoint or change to the purchase API. Do not log or publish the URLs. The signature grants temporary access; its lifetime may be shortened by expiration of underlying credentials. No S3 access is made during the offline signing tests.

## Local acceptance

Preserve any generated evidence outside target before Maven clean. With all writers stopped, from the lab directory:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
python3 -B scripts/test_verify_evidence.py
```

Expected 95 Java tests (81 previous + 14 configuration, repository-routing and image tests), seven Python tests, no failures/errors/skips.

### Recorded local validation

Maintainer-supplied terminal output for the implementation branch (reviewed head `4374d432841626aaf1d5b78f3abd76cfe2e4cd12`; the terminal excerpt does not independently record the checkout SHA): Maven reported 95 tests, zero failures, errors or skips, BUILD SUCCESS, executable JAR repackaged, total time 11.253 s, completed 2026-12-12T16:25:05-03:00. The separate Python evidence-auditor suite reported seven tests in 0.047 s, OK. Total: 102 passing automated tests across two suites. No new formal experiment batch, manual browser check or live AWS validation is evidenced by these excerpts. The AWS-related tests use mocks and synthetic signing credentials, not live endpoints. The managed executor, account verification and infrastructure are not implemented in this step. Before formal AWS runs, verify the actual credential chain, least-privilege policies, S3 object delivery, connectivity and cleanup in an explicitly authorized smoke run.

Reference: [AWS SDK for Java 2.x — presigned URLs](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/examples-s3-presign.html), [endpoint configuration](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/endpoint-config.html).
