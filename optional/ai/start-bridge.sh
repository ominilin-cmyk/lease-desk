#!/usr/bin/env bash
# Foreground relay for Windows with WSL2 and a Docker Engine in this distribution.
set -euo pipefail
umask 077
repo_dir=$(cd -- "$(dirname -- "$0")/../.." && pwd)
source "$repo_dir/deploy/instance.sh"
test -s "$ERP_STATE/port" || { echo "请先安装并启动此 ERP 实例。"; exit 1; }
command -v python3 >/dev/null
test -x /mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe || { echo "此转接程序需要 Windows PowerShell 和 WSL。"; exit 1; }
cid=$(compose ps -q backend)
gateway=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{println .Gateway}}{{end}}' "$cid")
if [[ -z "$gateway" ]] || ! ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$gateway"; then
    echo "当前 Ubuntu 需要直接运行此实例的 Docker Engine，才能绑定专用网桥。"
    exit 1
fi
export MALL_BRIDGE_BIND="$gateway"
export MALL_BRIDGE_PORT=11435
export MALL_BRIDGE_TOKEN_FILE="$ERP_STATE/ai-bridge.token"
if [[ ! -s "$MALL_BRIDGE_TOKEN_FILE" ]]; then
    openssl rand -hex 32 > "$MALL_BRIDGE_TOKEN_FILE"
fi
url="http://$gateway:$MALL_BRIDGE_PORT"
compose exec -T backend bash -ec '
    read -r token
    bench --site "$1" set-config mall_ollama_token "$token"
    bench --site "$1" set-config mall_ollama_url "$2"
' bash "$site" "$url" < "$MALL_BRIDGE_TOKEN_FILE"
echo "AI 转接运行中，关闭此终端或按 Ctrl+C 可停止。"
exec python3 "$repo_dir/optional/ai/bridge.py"
