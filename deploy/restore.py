"""Check one Frappe backup batch and import it into a fresh, isolated site."""
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile


def batch(folder):
    dumps = list(folder.glob("*-database*.sql.gz"))
    if len(dumps) != 1:
        sys.exit("请选择只含一个完整备份批次的目录。旧备份若有多批，请把同一时间前缀的四个文件复制到单独的目录。")
    match = re.fullmatch(r"(\d{8}_\d{6}-commercial_local)-database(-enc)?\.sql\.gz", dumps[0].name)
    if not match:
        sys.exit("需要 commercial.local 站点导出的全量数据库备份。")
    prefix, encryption = match.group(1), match.group(2) or ""
    parts = [dumps[0]]
    for kind in ("files", "private-files"):
        matches = [folder / f"{prefix}-{kind}{encryption}.{ext}" for ext in ("tar", "tgz")]
        matches = [p for p in matches if p.is_file()]
        if len(matches) != 1:
            sys.exit(f"该批次的 {kind} 附件包缺失或不唯一。")
        parts.append(matches[0])
    parts.append(folder / f"{prefix}-site_config_backup{encryption}.json")
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in parts):
        sys.exit("备份文件为空、缺失或为符号链接。")
    return parts, bool(encryption)


def digest_files(parts):
    values = {}
    for path in parts:
        with path.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            values[path.name] = digest.hexdigest()
    return values


def canonical(values):
    return json.dumps(values, sort_keys=True, indent=2) + "\n"


def confirm_encryption(parts, site):
    # Frappe may create the backup key after copying the config on the first
    # encrypted backup. Read the site's key without printing it or passing it in argv.
    current = json.loads((Path("sites") / site / "site_config.json").read_text())
    key = current.get("backup_encryption_key")
    if not key:
        sys.exit("源站点缺少备份加密密钥，备份尚未导出。")
    for path in parts[:3]:
        verify = subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                                 "--decrypt", str(path)], input=key + "\n", text=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if verify.returncode:
            sys.exit("文件未通过加密备份验证，备份尚未导出。")
    config = json.loads(parts[3].read_text())
    config["backup_encryption_key"] = key
    parts[3].write_text(canonical(config))


def check_tar(path, kind):
    base = ("commercial.local", kind, "files")
    with tarfile.open(path, "r:*") as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if name.parts[:3] != base or ".." in name.parts or not (member.isfile() or member.isdir()):
                sys.exit("附件包内含非预期的路径或文件类型，恢复已停止。")


def apply(parts, encrypted, site):
    # Parse the original config, retaining only portable encryption keys.
    original = json.loads(parts[3].read_text())
    target = Path("sites") / site / "site_config.json"
    config = json.loads(target.read_text())
    for key in ("encryption_key", "backup_encryption_key"):
        if original.get(key):
            config[key] = original[key]
    pass_db = sys.stdin.readline().strip()
    pass_admin = sys.stdin.readline().strip()
    if not pass_db or not pass_admin:
        sys.exit("未能读取目标实例的本地凭据。")
    if encrypted:
        key = original.get("backup_encryption_key")
        if not key:
            sys.exit("加密备份缺少 backup_encryption_key。请从源站点用当前脚本重新备份。")
        for path in parts[:3]:
            clear = path.with_name("clear-" + path.name)
            subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
                            "--output", str(clear), "--decrypt", str(path)], input=key + "\n", text=True, check=True)
            clear.replace(path)
    with gzip.open(parts[0], "rb") as stream:
        while stream.read(1024 * 1024):
            pass
    check_tar(parts[1], "public")
    check_tar(parts[2], "private")
    tmp = target.with_suffix(".restore-tmp")
    with open(tmp, "w", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        json.dump(config, f, indent=1)
    tmp.replace(target)
    bench = ["bench", "--site", site]
    result = subprocess.run(bench + ["restore", str(parts[0]), "--with-public-files", str(parts[1]),
                                     "--with-private-files", str(parts[2]), "--db-root-password", pass_db])
    if result.returncode:
        sys.exit("Frappe 未完成数据库与附件恢复。请检查上方提示后用原命令重试。")
    if subprocess.run(bench + ["set-admin-password", "--logout-all-sessions", pass_admin]).returncode:
        sys.exit("恢复后的管理员密码未设置成功，请重试。")


def main():
    mode, folder = sys.argv[1], Path(sys.argv[2]).resolve()
    parts, encrypted = batch(folder)
    if mode == "seal":
        if encrypted:
            confirm_encryption(parts, sys.argv[3])
        return
    values = digest_files(parts)
    content = canonical(values)
    fingerprint = hashlib.sha256(content.encode()).hexdigest()
    manifest = folder / "backup-checksums.json"
    if mode == "manifest":
        manifest.write_text(content)
    elif mode == "inspect":
        if manifest.exists() and json.loads(manifest.read_text()) != values:
            sys.exit("备份文件与原始校验清单不符。请重新复制完整备份。")
        print(fingerprint, *(p.name for p in parts), sep="\n")
    elif mode == "apply":
        if fingerprint != sys.argv[4]:
            sys.exit("传输后的文件校验失败。请重新复制完整备份。")
        apply(parts, encrypted, sys.argv[3])
    else:
        sys.exit("未知备份命令。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
        sys.exit(f"无法读取或恢复备份（{type(exc).__name__}）。请核对备份是否完整。")
