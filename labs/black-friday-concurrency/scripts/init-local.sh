#!/bin/sh
# Local-only administration: no AWS credentials or managed endpoints.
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

ensure_table() {
    table="$1"
    key="$2"
    if result=$(ddb describe-table --table-name "$table" 2>&1); then
        echo "$table already exists."
    else
        case "$result" in
            *ResourceNotFoundException*)
                ddb create-table --table-name "$table" \
                    --attribute-definitions "AttributeName=$key,AttributeType=S" \
                    --key-schema "AttributeName=$key,KeyType=HASH" \
                    --billing-mode PAY_PER_REQUEST >/dev/null
                echo "Created $table."
                ;;
            *)
                printf '%s\n' "$result" >&2
                return 1
                ;;
        esac
    fi
    ddb wait table-exists --table-name "$table"
}

ensure_table Products productId
ensure_table Orders orderId

if result=$(ddb put-item --table-name Products \
    --item '{"productId":{"S":"headphone-001"},"name":{"S":"Headphones"},"stock":{"N":"1"}}' \
    --condition-expression 'attribute_not_exists(productId)' 2>&1); then
    echo "Seeded headphone-001 with stock 1."
else
    case "$result" in
        *ConditionalCheckFailedException*)
            echo "Product already exists; inventory preserved."
            ;;
        *)
            printf '%s\n' "$result" >&2
            exit 1
            ;;
    esac
fi

ddb get-item --table-name Products --key '{"productId":{"S":"headphone-001"}}' --consistent-read
echo "Local database setup completed."
