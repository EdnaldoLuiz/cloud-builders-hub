#!/usr/bin/env bash
# Invoked only through the guarded Lab Manager SSM operation.
set -euo pipefail
umask 077

[[ $# == 6 ]]
account=$1 region=$2 lab=$3 bucket=$4 key=$5 checksum=$6
[[ $account =~ ^[0-9]{12}$ && $region == us-east-1 ]]
[[ $lab =~ ^[a-z][a-z0-9-]{1,29}$ && $lab != *- ]]
[[ $bucket =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ && $bucket == "$lab-assets-"* ]]
[[ $checksum =~ ^[0-9a-f]{64}$ && $key =~ ^artifacts/[0-9a-f]{40}/[0-9a-f]{64}\.jar$ ]]
[[ $key == *"/$checksum.jar" && $(id -u) == 0 ]]
[[ $(uname -m) == aarch64 ]]
export AWS_IGNORE_CONFIGURED_ENDPOINT_URLS=true AWS_PAGER="" AWS_MAX_ATTEMPTS=1
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE AWS_DEFAULT_PROFILE
unset AWS_ENDPOINT_URL AWS_ENDPOINT_URL_S3 AWS_ENDPOINT_URL_STS
actual=$(aws --region "$region" --endpoint-url "https://sts.$region.amazonaws.com" \
  --no-cli-pager sts get-caller-identity --query Account --output text)
[[ $actual == "$account" ]]

# Install only the required runtime, not a full OS upgrade.
dnf -y install java-25-amazon-corretto-headless > /var/log/drop-app-install.log 2>&1
java_path=$(rpm -ql java-25-amazon-corretto-headless | grep '/bin/java$')
[[ -x $java_path ]]
"$java_path" -version
if ! id drop-app >/dev/null 2>&1; then
  useradd --system --user-group --no-create-home --shell /sbin/nologin drop-app
fi
install -d -m 0755 -o root -g root /opt/drop-app
install -d -m 0750 -o root -g drop-app /etc/drop-app
# Initial deployment only: never overwrite a running or existing service.
[[ ! -e /etc/systemd/system/drop-app.service && ! -e /opt/drop-app/app.jar ]]
stage=$(mktemp /opt/drop-app/artifact.XXXXXX)
trap 'rm -f -- "$stage"' EXIT
aws --region "$region" --endpoint-url "https://s3.$region.amazonaws.com" \
  --no-cli-pager s3api get-object --bucket "$bucket" --key "$key" \
  --expected-bucket-owner "$account" "$stage" >/dev/null
printf '%s  %s\n' "$checksum" "$stage" | sha256sum -c -
install -m 0644 -o root -g root "$stage" /opt/drop-app/app.jar
ln -s "$java_path" /opt/drop-app/java
cat > /etc/drop-app/app.env <<EOF
SPRING_PROFILES_ACTIVE=aws
LAB_AWS_ENABLED=true
LAB_AWS_NAME=$lab
LAB_AWS_REGION=$region
LAB_AWS_EXPECTED_ACCOUNT_ID=$account
LAB_AWS_PRODUCTS_TABLE=$lab-products
LAB_AWS_ORDERS_TABLE=$lab-orders
LAB_AWS_ASSETS_BUCKET=$bucket
LAB_PURCHASE_STRATEGY=transactional
EOF
chown root:drop-app /etc/drop-app/app.env
chmod 0640 /etc/drop-app/app.env
cat > /etc/systemd/system/drop-app.service <<'EOF'
[Unit]
Description=DROP inventory experiment
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=drop-app
Group=drop-app
WorkingDirectory=/opt/drop-app
EnvironmentFile=/etc/drop-app/app.env
ExecStart=/opt/drop-app/java -Xms128m -Xmx768m -jar /opt/drop-app/app.jar --server.address=127.0.0.1 --server.port=8080
Restart=no
TimeoutStopSec=30
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 /etc/systemd/system/drop-app.service
systemctl daemon-reload
systemctl enable --now drop-app.service
# Read-only HTTP readiness; no synthetic purchases or inventory changes.
for ((i=0; i<60; i++)); do
  if systemctl is-active --quiet drop-app.service &&
     curl --noproxy '*' -fs --max-time 3 http://127.0.0.1:8080/api/lab/info |
       python3 -c 'import json,sys; assert json.load(sys.stdin)["strategy"] == "transactional"' &&
     curl --noproxy '*' -fsS --max-time 3 http://127.0.0.1:8080/api/products |
       python3 -c 'import json,sys; assert {p["productId"] for p in json.load(sys.stdin)} == {"headphone-001","smartwatch-001","keyboard-001","mouse-001"}'; then
    printf 'DROP_READY sha256=%s\n' "$checksum"
    exit 0
  fi
  sleep 2
done
echo 'DROP application did not become ready; inspect journal privately' >&2
exit 1
