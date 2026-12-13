# Lab Manager operational commands (6.3.4b3)

Status: implemented and offline validation passed on 2026-12-12. No live calls authorized. Live commands require explicit acknowledgment after [integration and operator permission review](aws-live-readiness.md). Do not invoke these commands against AWS yet.

All operations resolve exact state-owned instance IDs, verify operator STS identity, table schema/tags, bucket name/owner/controls and EC2 ownership/tags, then require a completed deployment record matching both instances, artifact SHA-256 and transactional strategy. No rebuild, upload, seed, reset or purchases. Stop/start require exact account:region:lab confirmation and --writers-stopped, both local app ports free, no active SSM sessions for either instance, and a uniform source state. Refuse mixed/partial states. Stop disables and stops systemd on both hosts, checks inactive/MainPID=0, disabled unit and free remote port, then requests EC2 stop and waits for both stopped. Start requests start, waits for both running and SSM online, verifies deployed artifact and service user before enabling/starting systemd, then verifies transactional strategy and four catalog IDs using read-only GET. The service is enabled again after start. No data resets. Storage charges can continue when stopped.

Both mutations hold the same exclusive lifecycle.lock as matrix/fixture preparation and preserve a state backup before and after. Durable lifecycle-in-progress marker retained on partial failure/timeout; only success clears it. A successful operation records last-operation.json. No automatic retry/rollback. No force-stop or EC2 termination. Other machines or direct AWS Console actions bypass the local lock; operator must ensure exclusive control. The SSM session check is not a distributed lock. A direct external start could bypass service checks.

Connect selects app-01 -> local 8080 or app-02 -> local 8081, remote loopback 8080 on the chosen EC2, explicit profile and AWS-StartPortForwardingSession only. Require Session Manager plugin, running instance, online SSM and free selected local port. Foreground command holds a shared lifecycle lock so two terminals can connect concurrently; exclusive plan, stop/start, deploy, matrix and fixture operations are blocked while either tunnel is open. Ctrl-C closes the local process group, max session lifetime one hour; verify AWS session termination before further operations. An externally created session or abrupt process kill may leave a remote session; stop/start also check active sessions. The local plugin's actual binding behavior needs authorized live verification.

Default status uses a shared lock and reports verified bucket/tables, instance states, SSM online status and recorded artifact identity, but does not claim current HTTP readiness. Explicit status --probe uses an exclusive lock, invokes an SSM read-only shell health check on both running hosts and records the command ID; it does not restart services. It is refused during recovery. No-state status never claims cloud absence. Partial state inspection/recovery passed offline validation; see [cleanup](aws-cleanup.md).

Future usage (not authorized yet):
```bash
bash scripts/aws-lab.sh stop --confirm <account>:us-east-1:<lab> --writers-stopped
bash scripts/aws-lab.sh start --confirm <account>:us-east-1:<lab> --writers-stopped
bash scripts/aws-lab.sh connect --confirm <account>:us-east-1:<lab> --instance app-01
bash scripts/aws-lab.sh connect --confirm <account>:us-east-1:<lab> --instance app-02
bash scripts/aws-lab.sh status
bash scripts/aws-lab.sh status --probe
```

Additional operator permissions: ec2:StartInstances and StopInstances on the two verified hosts, ssm:DescribeSessions, StartSession scoped to those hosts and AWS-StartPortForwardingSession, session termination scoped to own sessions, plus existing SSM command/read permissions. Complete policy and live integration are pending. References: [EC2 stop/start](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Stop_Start.html), [SSM port forwarding](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html), [DescribeSessions](https://docs.aws.amazon.com/systems-manager/latest/APIReference/API_DescribeSessions.html).

## Offline validation

```bash
bash -n scripts/aws-lab.sh && bash -n infrastructure/bootstrap-app.sh
python3 -B scripts/test_aws_lab_operations.py
python3 -B scripts/test_aws_lab_deploy.py
python3 -B scripts/test_aws_lab.py
python3 -B scripts/test_aws_matrix.py
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 16 new tests plus 67 existing Python tests. No real AWS/SSM session, Terraform plan/apply or EC2 mutation. The shared lock test uses a temporary local directory only. Do not run operational commands until the live validation gate.

## Recorded offline validation

Maintainer-supplied terminal output on 2026-12-12 confirms checkout of `feat/black-friday-lab-manager-operations` (already up to date; reviewed PR head `2d0796959520f21bbe8c579edefaaf8a6b6736c8`, not independently printed by the terminal). Both Bash syntax checks succeeded, followed by all 16 operational tests in 0.031 s, 14 deployment tests in 0.052 s, 17 Lab Manager tests in 0.023 s, 12 managed matrix tests in 0.033 s, 17 managed preparation tests in 0.004 s and seven local auditor tests in 0.027 s. Total: 83 passing Python tests. The previous 105 Java and three Terraform mock tests were not rerun; those components were unchanged. Cumulative validated automated tests: 191. These tests use simulated dependencies and a real local filesystem lock test. No actual AWS API calls, Terraform plan/apply, SSM sessions, EC2 transitions, cloud resource creation or managed workload execution are evidenced by this output. Deploy remains disabled pending teardown, recovery and operator permissions. Real service integration still requires authorized validation.
