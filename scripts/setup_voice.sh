#!/usr/bin/env bash
# Linux/macOS 下准备「离线本地语音」环境（whisper.cpp + piper）。
# 薄包装：实际逻辑在跨平台的 scripts/setup_voice.py。优先用仓库 .venv 的 Python。
# 参数原样透传，例如：bash scripts/setup_voice.sh --whisper-model small --force
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
  PY="$REPO_ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PY="$(command -v python)"
else
  echo "未找到 Python。请先安装 python3 或创建 .venv。" >&2
  exit 1
fi

exec "$PY" "$SCRIPT_DIR/setup_voice.py" "$@"
