#!/usr/bin/env bash
set -euo pipefail
repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
source "$repo_dir/deploy/instance.sh"
if [[ ! -s "$ERP_STATE/port" ]]; then
    echo "未找到这个实例。请以安装时使用的 Linux 用户运行，或先执行 bash install.sh。" >&2
    exit 1
fi
case "${1:-}" in
    start) compose up -d ;;
    stop) compose stop ;;
    status) compose ps -a ;;
    password) cat -- "$ERP_STATE/admin-password" ;;
    backup)
        compose exec -T backend bench --site "$site" backup --with-files
        output="$ERP_STATE/backups/$(date +%Y%m%d-%H%M%S)"
        install -d -m 700 "$output"
        compose cp "backend:/home/frappe/frappe-bench/sites/$site/private/backups/." "$output/"
        chmod -R go-rwx "$output"
        echo "备份位置：$output"
        ;;
    *) echo "用法：bash manage.sh {start|stop|status|password|backup}" >&2; exit 2 ;;
esac
