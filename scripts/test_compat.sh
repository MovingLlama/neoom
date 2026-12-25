#!/usr/bin/env bash
set -euo pipefail
version=$1
install=()
pytest_args=()
case "$version" in
  2024.12.0) ;;
  2026.12.3)
    install+=(--overrides overrides_2026.12.3.txt)
    pytest_args+=(-p scripts.ha_2026_12)
    ;;
  *) exit 2 ;;
esac
venv=$(mktemp -d)
trap 'rm -rf -- "$venv"' EXIT
uv venv --python "$(command -v python)" "$venv"
py="$venv/bin/python"
uv pip install --python "$py" "${install[@]}" -r "constraints_$version.txt"
"$py" -c 'import sys, homeassistant.const as ha; assert ha.__version__ == sys.argv[1]' "$version"
"$py" -m pytest "${pytest_args[@]}" --disable-socket --allow-unix-socket -q
