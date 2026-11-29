#!/usr/bin/env bash
set -euo pipefail
umask 077
repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
source "$repo_dir/deploy/instance.sh"
if [[ ! -s "$ERP_STATE/port" ]]; then
    echo "未找到这个实例。请以安装时使用的 Linux 用户运行，或先执行 bash install.sh。" >&2
    exit 1
fi
case "${1:-}" in
    start)
        [[ ! -e "$ERP_STATE/restore-pending" ]] || { echo "恢复尚未完成，请继续上次的恢复命令。"; exit 1; }
        compose up -d ;;
    stop) compose stop ;;
    status) compose ps -a ;;
    password) cat -- "$ERP_STATE/admin-password" ;;
    backup)
        exec 9>"$ERP_STATE/install.lock"
        flock -n 9 || { echo "实例正在安装、备份或恢复，请稍后重试。"; exit 1; }
        [[ ! -e "$ERP_STATE/restore-pending" ]] || { echo "恢复尚未完成。"; exit 1; }
        stage=$(compose exec -T backend mktemp -d /tmp/lease-backup.XXXXXXXX)
        [[ $stage =~ ^/tmp/lease-backup\.[a-zA-Z0-9]+$ ]]
        trap 'compose exec -T backend rm -rf -- "$stage" >/dev/null || true' EXIT
        compose exec -T backend bench --site "$site" backup --with-files --ignore-backup-conf --backup-path "$stage"
        compose exec -T backend python3 - seal "$stage" "$site" < "$repo_dir/deploy/restore.py"
        install -d -m 700 "$ERP_STATE/backups"
        pending=$(mktemp -d "$ERP_STATE/backups/.partial-XXXXXXXX")
        compose cp "backend:$stage/." "$pending/"
        chmod -R go-rwx "$pending"
        python3 "$repo_dir/deploy/restore.py" manifest "$pending"
        output="$ERP_STATE/backups/$(date +%Y%m%d-%H%M%S)-${pending##*-}"
        mv -T -- "$pending" "$output"
        echo "备份位置：$output"
        if command -v wslpath >/dev/null && windows_path=$(wslpath -w "$output"); then
            printf 'Windows 资源管理器地址：%s\n' "$windows_path"
        fi
        ;;
    *) echo "用法：bash manage.sh {start|stop|status|password|backup}" >&2; exit 2 ;;
esac
