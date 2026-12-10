#!/bin/sh
# Local-only fixture administration. Run with all purchase writers stopped.
set -eu

product_id=headphone-001
product_key='{"productId":{"S":"headphone-001"}}'
product_values='{":product":{"S":"headphone-001"}}'
collision_id=experiment-collision-headphone-001
collision_key='{"orderId":{"S":"experiment-collision-headphone-001"}}'
collision_time=2026-01-01T00:00:00Z

ddb() {
    aws --endpoint-url http://dynamodb-local:8000 --region us-east-1 \
        --cli-connect-timeout 2 --cli-read-timeout 5 dynamodb "$@"
}

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

usage() {
    printf '%s\n' 'Usage: experiment-data inspect | A --confirm-reset | B --confirm-reset | C --confirm-reset' >&2
    printf '%s\n' 'A: stock 1, no orders; B: stock 10, no orders; C: stock 1, one existing collision order.' >&2
    exit 2
}

inspect() {
    echo "Product (consistent read):"
    ddb get-item --table-name Products --key "$product_key" --consistent-read \
        --query 'Item' --output json
    echo "Orders for $product_id (consistent, paginated scan):"
    ddb scan --table-name Orders --consistent-read --page-size 25 \
        --filter-expression 'productId = :product' \
        --expression-attribute-values "$product_values" \
        --query 'Items' --output json
}

if [ "$#" -eq 1 ] && [ "$1" = inspect ]; then
    inspect
    exit 0
fi

[ "$#" -eq 2 ] && [ "$2" = --confirm-reset ] || usage
scenario="$1"
case "$scenario" in
    A|C) initial_stock=1 ;;
    B) initial_stock=10 ;;
    *) usage ;;
esac

# Do not implicitly create a table or a missing product.
ddb describe-table --table-name Products >/dev/null
ddb describe-table --table-name Orders >/dev/null
existing_product=$(ddb get-item --table-name Products --key "$product_key" \
    --consistent-read --query 'Item.productId.S' --output text)
[ "$existing_product" = "$product_id" ] || fail "Missing seed product; run normal local setup first."

# Refuse a reserved fixture ID owned by another product before mutating anything.
if [ "$scenario" = C ]; then
    existing_collision=$(ddb get-item --table-name Orders --key "$collision_key" \
        --consistent-read --query 'Item.orderId.S' --output text)
    if [ "$existing_collision" = "$collision_id" ]; then
        collision_owner=$(ddb get-item --table-name Orders --key "$collision_key" \
            --consistent-read --query 'Item.productId.S' --output text)
        [ "$collision_owner" = "$product_id" ] || fail "Collision fixture ID is owned by a different product."
    fi
fi

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
trap 'exit 1' HUP INT TERM

list_order_ids() {
    # A list of one-element rows gives one ID per line. AWS CLI automatically
    # follows every scan page; page-size limits the service call, not the result.
    ddb scan --table-name Orders --consistent-read --page-size 25 \
        --filter-expression 'productId = :product' \
        --expression-attribute-values "$product_values" \
        --projection-expression 'orderId' \
        --query 'Items[].[orderId.S]' --output text
}

list_order_ids > "$workdir/before"
# Validate every key before deleting anything. Generated lab IDs are safe ASCII.
# Refuse unsupported keys instead of constructing potentially invalid JSON.
while IFS= read -r order_id; do
    case "$order_id" in
        ''|*[!a-zA-Z0-9._-]*) fail "Unsupported order ID; no reset performed." ;;
    esac
done < "$workdir/before"

echo "Preparing local scenario $scenario for $product_id."
echo "All purchase writers must be stopped. Other products and orders are not reset."
while IFS= read -r order_id; do
    key=$(printf '{"orderId":{"S":"%s"}}' "$order_id")
    ddb delete-item --table-name Orders --key "$key" \
        --condition-expression 'productId = :product' \
        --expression-attribute-values "$product_values" >/dev/null
done < "$workdir/before"

stock_values=$(printf '{":stock":{"N":"%s"}}' "$initial_stock")
ddb update-item --table-name Products --key "$product_key" \
    --condition-expression 'attribute_exists(productId)' \
    --update-expression 'SET #stock = :stock' \
    --expression-attribute-names '{"#stock":"stock"}' \
    --expression-attribute-values "$stock_values" >/dev/null

if [ "$scenario" = C ]; then
    fixture=$(printf '{"orderId":{"S":"%s"},"productId":{"S":"%s"},"createdAt":{"S":"%s"}}' \
        "$collision_id" "$product_id" "$collision_time")
    ddb put-item --table-name Orders --item "$fixture" \
        --condition-expression 'attribute_not_exists(orderId)' >/dev/null
fi

# Verify the exact fixture before reporting success. Separate reads require
# a quiescent dataset; reset is deliberately not a database transaction.
actual_stock=$(ddb get-item --table-name Products --key "$product_key" \
    --consistent-read --query 'Item.stock.N' --output text)
[ "$actual_stock" = "$initial_stock" ] || fail "Stock verification failed."
list_order_ids > "$workdir/after"
if [ "$scenario" = C ]; then
    [ "$(cat "$workdir/after")" = "$collision_id" ] || fail "Collision fixture verification failed."
    actual_time=$(ddb get-item --table-name Orders --key "$collision_key" \
        --consistent-read --query 'Item.createdAt.S' --output text)
    [ "$actual_time" = "$collision_time" ] || fail "Collision fixture timestamp verification failed."
    echo "Existing collision order: $collision_id (excluded from new-order counts)."
else
    [ ! -s "$workdir/after" ] || fail "Unexpected orders remain for the tested product."
fi

inspect
echo "Scenario $scenario prepared and verified. Initial stock: $initial_stock."
