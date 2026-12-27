#!/bin/sh
# Local-only table initialization; never contacts managed AWS.
set -eu

ddb() {
    aws --endpoint-url http://dynamodb-local:8000 --region us-east-1 \
        --cli-connect-timeout 2 --cli-read-timeout 5 dynamodb "$@"
}

echo "Waiting for DynamoDB Local..."
attempt=0
until ddb list-tables >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        echo "DynamoDB Local did not become available." >&2
        ddb list-tables
        exit 1
    fi
    sleep 1
done

table=PaymentLabCharges
if result=$(ddb describe-table --table-name "$table" 2>&1); then
    echo "$table already exists; existing charges preserved."
else
    case "$result" in
        *ResourceNotFoundException*)
            ddb create-table --table-name "$table" \
                --attribute-definitions AttributeName=chargeId,AttributeType=S \
                --key-schema AttributeName=chargeId,KeyType=HASH \
                --billing-mode PAY_PER_REQUEST >/dev/null
            echo "Created $table."
            ;;
        *)
            printf '%s\n' "$result" >&2
            exit 1
            ;;
    esac
fi
ddb wait table-exists --table-name "$table"
echo "Local database ready."
