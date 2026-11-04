#!/usr/bin/env bash
# Starts a Home Assistant 2026.10.4 test instance in WSL with this integration.
# Open http://localhost:8123 in the Windows browser. Stop with Ctrl-C.
# Config and data: ~/ha-dev/config (delete the folder to start over with onboarding).
set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="$HOME/ha-dev/config"
PY="$HOME/ha-test/.venv/bin/python"

mkdir -p "$CONFIG/custom_components"
# the integration is linked, not copied: after code changes restart this script
ln -sfn "$REPO/custom_components/vitocal_optolink" "$CONFIG/custom_components/vitocal_optolink"

if [ ! -f "$CONFIG/configuration.yaml" ]; then
  cat > "$CONFIG/configuration.yaml" <<'YAML'
# Test instance for vitocal_optolink, created by scripts/dev_ha.sh
homeassistant:
  name: Vitocal Test
  unit_system: metric
  time_zone: Europe/Berlin
  country: DE
  language: de
  currency: EUR

frontend:
config:
onboarding:
history:
logbook:
energy:
diagnostics:
system_health:

logger:
  default: warning
  logs:
    custom_components.vitocal_optolink: debug
YAML
fi

exec "$PY" -m homeassistant --config "$CONFIG"
