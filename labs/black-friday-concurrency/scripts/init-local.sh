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

seed_product() {
    product_id="$1"
    product_name="$2"
    initial_stock="$3"
    item=$(printf '{"productId":{"S":"%s"},"name":{"S":"%s"},"stock":{"N":"%s"}}' \
        "$product_id" "$product_name" "$initial_stock")

    if result=$(ddb put-item --table-name Products --item "$item" \
        --condition-expression 'attribute_not_exists(productId)' 2>&1); then
        echo "Seeded $product_id with stock $initial_stock."
    else
        case "$result" in
            *ConditionalCheckFailedException*)
                echo "$product_id already exists; inventory preserved."
                ;;
            *)
                printf '%s\n' "$result" >&2
                return 1
                ;;
        esac
    fi
}

seed_product headphone-001 "Headphones" 1
seed_product smartwatch-001 "Smartwatch" 15
seed_product keyboard-001 "Mechanical Keyboard" 20
seed_product mouse-001 "Wireless Mouse" 30

ddb scan --table-name Products --consistent-read
echo "Local database setup completed."
