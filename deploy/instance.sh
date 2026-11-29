# Shared by the installer and the management commands.
project="${COMMERCIAL_INSTANCE:-commercial-erp-blank}"
if [[ ! $project =~ ^commercial-erp-[a-z0-9][a-z0-9-]*$ ]]; then
    echo "实例名称必须以 commercial-erp- 开头，后面使用小写字母、数字或短横线。" >&2
    exit 1
fi
export ERP_STATE="${XDG_STATE_HOME:-$HOME/.local/state}/commercial-erp/$project"
export ERP_IMAGE="$project:local"
export ERP_PORT="${COMMERCIAL_PORT:-18181}"
if [[ -f "$ERP_STATE/port" ]]; then
    saved_port=$(<"$ERP_STATE/port")
    if [[ -n ${COMMERCIAL_PORT:-} && $saved_port != "$COMMERCIAL_PORT" ]]; then
        echo "这个实例原先使用 $saved_port。请使用相同端口重新运行。" >&2
        exit 1
    fi
    ERP_PORT=$saved_port
fi
if [[ ! $ERP_PORT =~ ^[1-9][0-9]{0,4}$ ]] || (( ERP_PORT > 65535 )); then
    echo "端口号须为 1–65535 之间的整数。" >&2
    exit 1
fi
compose() {
    docker compose --project-name "$project" --file "$repo_dir/compose.yaml" "$@"
}
site=commercial.local
