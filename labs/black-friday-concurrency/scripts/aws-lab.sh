#!/usr/bin/env bash
# Only explicit subcommands; no shell sourcing of local operator configuration.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 -B "$root/scripts/aws_lab.py" "$@"
