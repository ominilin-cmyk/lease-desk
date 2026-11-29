#!/usr/bin/env bash
set -euo pipefail
umask 077
repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
source "$repo_dir/deploy/instance.sh"
backup_dir=
if (( $# )); then
    if [[ $# != 2 || $1 != --restore || ! -d $2 ]]; then
        echo '用法：bash install.sh，或 bash install.sh --restore "/完整备份目录"' >&2
        exit 2
    fi
    backup_dir=$(cd -- "$2" && pwd -P)
fi
for tool in docker openssl flock curl python3; do
    command -v "$tool" >/dev/null || { echo "请先安装 $tool。" >&2; exit 1; }
done
docker info >/dev/null
docker compose version >/dev/null

mkdir -p -- "$ERP_STATE"
chmod 700 -- "$ERP_STATE"
exec 9>"$ERP_STATE/install.lock"
flock -n 9 || { echo "这个实例已有安装任务运行，请稍后再试。" >&2; exit 1; }
if [[ -n "$backup_dir" ]]; then
    if [[ ! -f "$ERP_STATE/restore-pending" ]] && {
        [[ -e "$ERP_STATE/port" || -e "$ERP_STATE/db-password" || -e "$ERP_STATE/admin-password" ]] ||
        [[ -n $(docker volume ls -q --filter "label=com.docker.compose.project=$project") ]] ||
        [[ -n $(docker ps -aq --filter "label=com.docker.compose.project=$project") ]];
    }; then
        if [[ -f "$ERP_STATE/restore-completed" ]]; then
            echo '这个实例已经导入备份。请用 bash manage.sh start 启动，并用 bash manage.sh status 查看状态。' >&2
        else
            echo '该实例已存在。请在新电脑上直接恢复，或选择新实例名和空闲端口。' >&2
        fi
        exit 1
    fi
    bundle=$(python3 "$repo_dir/deploy/restore.py" inspect "$backup_dir")
    mapfile -t parts <<< "$bundle"
    fingerprint=${parts[0]}
    if [[ -f "$ERP_STATE/restore-pending" && $(<"$ERP_STATE/restore-pending") != "$fingerprint" ]]; then
        echo '这个恢复目标已绑定另一批备份。请使用原备份重试，或选择新实例。' >&2
        exit 1
    fi
    printf '%s\n' "$fingerprint" > "$ERP_STATE/restore-pending.tmp"
    mv -- "$ERP_STATE/restore-pending.tmp" "$ERP_STATE/restore-pending"
elif [[ -e "$ERP_STATE/restore-pending" ]]; then
    echo '恢复尚未完成。请使用上次的 --restore 命令重试。' >&2
    exit 1
fi
if [[ ! -s "$ERP_STATE/port" ]]; then
    python3 - "$ERP_PORT" <<'PY'
import socket
import sys

port = int(sys.argv[1])
with socket.socket() as listener:
    try:
        listener.bind(("127.0.0.1", port))
    except OSError as error:
        sys.exit(f"无法使用本机端口 {port}（{error.strerror}）。请设置 COMMERCIAL_PORT 为未占用端口后重试。")
PY
fi
if [[ ! -s "$ERP_STATE/db-password" || ! -s "$ERP_STATE/admin-password" ]]; then
    if [[ -n $(docker volume ls -q --filter "label=com.docker.compose.project=$project") ]]; then
        echo "检测到已有数据卷，但本机凭据文件不完整。请恢复该实例原来的凭据目录。" >&2
        exit 1
    fi
    for secret in db-password admin-password; do
        if [[ ! -s "$ERP_STATE/$secret" ]]; then
            openssl rand -hex 24 > "$ERP_STATE/$secret.tmp"
            mv -- "$ERP_STATE/$secret.tmp" "$ERP_STATE/$secret"
        fi
    done
fi
# MariaDB reads this single bound file as its unprivileged container user.
# Its containing directory is accessible only to the installing Linux user.
chmod 444 -- "$ERP_STATE/db-password"
printf '%s\n' "$ERP_PORT" > "$ERP_STATE/port"
compose config --quiet

docker build --platform linux/amd64 -t "$ERP_IMAGE" "$repo_dir"
compose up -d backend
if ! compose exec -T backend test -f "sites/$site/site_config.json"; then
    cat -- "$ERP_STATE/db-password" "$ERP_STATE/admin-password" | compose exec -T backend bash -ec '
        read -r db_secret
        read -r admin_secret
        bench new-site "$1" --mariadb-user-host-login-scope="%" \
          --db-root-password "$db_secret" --admin-password "$admin_secret" --set-default
    ' bash "$site"
fi
# During recovery only the database, Redis and the internal backend are running.
if [[ -n "$backup_dir" ]]; then
    stage=$(compose exec -T backend mktemp -d /tmp/lease-recovery.XXXXXXXX)
    [[ $stage =~ ^/tmp/lease-recovery\.[a-zA-Z0-9]+$ ]]
    trap 'compose exec -T backend rm -rf -- "$stage" >/dev/null || true' EXIT
    tar -C "$backup_dir" -cf - -- "${parts[@]:1}" | compose exec -T backend tar -C "$stage" --no-same-owner -xf -
    compose exec -T backend sh -c 'cat > "$1/restore.py"' sh "$stage" < "$repo_dir/deploy/restore.py"
    cat -- "$ERP_STATE/db-password" "$ERP_STATE/admin-password" | compose exec -T backend \
        env/bin/python "$stage/restore.py" apply "$stage" "$site" "$fingerprint"
    compose exec -T backend rm -rf -- "$stage"
    trap - EXIT
fi
# Bench skips installed apps. A retry can resume after an interrupted app install.
compose exec -T backend bench --site "$site" install-app erpnext mall_ops
compose exec -T backend bench --site "$site" migrate
compose exec -T backend bench --site "$site" enable-scheduler
compose exec -T backend bench --site "$site" set-config host_name "http://localhost:$ERP_PORT"
# Seal the imported instance before exposing it, so a retry cannot overwrite real work.
if [[ -n "$backup_dir" ]]; then
    mv -- "$ERP_STATE/restore-pending" "$ERP_STATE/restore-completed"
fi
compose up -d

ready=0
for _ in {1..60}; do
    if curl --noproxy '*' -fsS --max-time 4 "http://127.0.0.1:$ERP_PORT/api/method/frappe.ping" 2>/dev/null | grep -q '"pong"'; then
        ready=1
        break
    fi
    sleep 2
done
if (( ready == 0 )); then
    echo "网页尚未就绪，请运行 bash manage.sh status 查看服务状态。" >&2
    exit 1
fi
if [[ -n "$backup_dir" ]]; then
    echo '恢复完成。请登录后核对合同、收费单及附件。'
fi
printf '安装完成。用浏览器打开 http://localhost:%s/desk/mall-operations/mall-project-select\n' "$ERP_PORT"
echo '登录账号：Administrator。使用 bash manage.sh password 查看本机初始密码。'
