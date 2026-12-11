#!/usr/bin/env bash
# Explicit local-only matrix. Run from a clean checkout with every other writer stopped.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ $# != 2 || "$1" != --confirm-reset || ! "$2" =~ ^(1|3)$ ]]; then
    echo "Usage: bash scripts/run-experiment-matrix.sh --confirm-reset 1|3" >&2
    exit 2
fi
repetitions=$2
phase=smoke
[[ "$repetitions" == 1 ]] || phase=formal
command -v ss >/dev/null || { echo 'Linux ss command required.' >&2; exit 1; }
if [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
    echo "Use a clean checkout for traceable evidence." >&2
    exit 1
fi
commit=$(git rev-parse HEAD)
if ! java -version 2>&1 | grep -Eq 'version "25([.+-]|")'; then
    echo "Java 25 must be active." >&2
    exit 1
fi
mkdir -p target/experiment-evidence
batch=$(mktemp -d "$(pwd)/target/experiment-evidence/${phase}-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
printf 'IN_PROGRESS\n' > "$batch/status.txt"
trap 'rc=$?; if (( rc != 0 )); then printf "FAILED (exit %s)\n" "$rc" > "$batch/status.txt"; echo "Stopped: $batch; reconcile before reset." >&2; fi' EXIT
echo "EVIDENCE_BATCH $batch"
{
    printf 'phase=%s\ncommit=%s\nrepetitions=%s\nstarted_at_utc=%s\n' "$phase" "$commit" "$repetitions" "$(date -u +%FT%TZ)"
    printf 'environment=local\nproduct=headphone-001\nregion=us-east-1\n'
    printf 'configured_sdk_bom=%s\n' "$(sed -n 's:.*<aws-sdk.version>\(.*\)</aws-sdk.version>.*:\1:p' pom.xml)"
    printf 'configured_dynamodb_image=amazon/dynamodb-local:3.3.1\nconfigured_cli_image=amazon/aws-cli:2.31.0\n'
    docker --version
    docker compose version
    java -version 2>&1
    uname -sm
    printf 'maven_wrapper_config='
    grep '^distributionUrl=' .mvn/wrapper/maven-wrapper.properties
} > "$batch/environment.txt"
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli > "$batch/setup.log" 2>&1
container=$(docker compose ps -q dynamodb-local)
printf 'running_dynamodb_image_id=%s\n' "$(docker inspect --format '{{.Image}}' "$container")" >> "$batch/environment.txt"
printf 'cli_image_id=%s\n' "$(docker image inspect --format '{{.Id}}' amazon/aws-cli:2.31.0)" >> "$batch/environment.txt"
for ((rep=1; rep<=repetitions; rep++)); do
    for experiment in EXP01 EXP02 EXP03 EXP04a EXP04b EXP05a EXP05b EXP05c; do
        case "$experiment" in
            EXP05b) scenario=B ;;
            EXP04b|EXP05c) scenario=C ;;
            *) scenario=A ;;
        esac
        dir="$batch/${experiment}-r${rep}"
        mkdir "$dir"
        printf 'IN_PROGRESS\n' > "$dir/status.txt"
        echo "=== $experiment repetition $rep/$repetitions ==="
        # Refuse occupied app ports before any destructive reset.
        listeners=$(ss -H -ltn '( sport = :8080 or sport = :8081 )')
        if [[ -n "$listeners" ]]; then
            printf 'FAILED: app port occupied\n' > "$dir/status.txt"
            exit 1
        fi
        if ! docker compose run --rm -T --no-deps experiment-data "$scenario" --confirm-reset 2>&1 | tee "$dir/prepare.log"; then
            printf 'FAILED: preparation\n' > "$dir/status.txt"
            exit 1
        fi
        if ! ./mvnw -Dtest=ControlledInterleavingRun -Dlab.controlled.confirm=true \
            -Dlab.controlled.experiment="$experiment" -Dlab.evidence.dir="$dir" \
            -Dlab.evidence.repetition="$rep" -Dlab.evidence.phase="$phase" -Dlab.evidence.commit="$commit" \
            -Djdk.httpclient.enableAllMethodRetry=false -Djdk.httpclient.disableRetryConnect=true test 2>&1 | tee "$dir/run.log"; then
            printf 'FAILED: workload or verification\n' > "$dir/status.txt"
            exit 1
        fi
        test -s "$dir/summary.csv"
        if [[ ! -f "$batch/summary.csv" ]]; then
            cat "$dir/summary.csv" > "$batch/summary.csv"
        else
            tail -n +2 "$dir/summary.csv" >> "$batch/summary.csv"
        fi
        printf 'COMPLETE\n' > "$dir/status.txt"
    done
done
printf 'COMPLETE\n' > "$batch/status.txt"
echo "MATRIX_COMPLETE $batch"
cat "$batch/summary.csv"
