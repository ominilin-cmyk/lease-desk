# SPDX-FileCopyrightText: 2026 ominilin-cmyk
# SPDX-License-Identifier: AGPL-3.0-only
"""Retrieve an issued ERP notice only within the originating, allowlisted chat."""
import base64
import hashlib
import importlib
import json
import re
import sqlite3
import tempfile
from urllib.parse import quote, urlsplit
from contextlib import closing
from pathlib import Path

import aiohttp
import botpy.message
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register

NAME = "astrbot_plugin_mall_notices"
HELP = ("查当前绑定项目已出具的通知单：收费单 YYYY-MM 商户名称（可省略商户）。\n"
        "取收费通知单：收费单 通知单编号。新单以 PDF 发回当前聊天。")


def parse(text, prefixes=()):
    body = (text or "").strip()
    for prefix in sorted((p for p in prefixes if isinstance(p, str) and p and p != "/"), key=len, reverse=True):
        if body.startswith(prefix):
            body = body[len(prefix):].lstrip(" ，,：:")
            break
    match = re.fullmatch(r"/?收费单(?:\s+([^\r\n]*))?", body)
    if not match:
        return None
    tail = (match.group(1) or "").strip()
    if re.fullmatch(r"MPN-[0-9]{4}-[0-9]{5,}", tail, re.I):
        return "attachment", {"notice": tail.upper()}
    month = re.fullmatch(r"(20[0-9]{2}-(?:0[1-9]|1[0-2]))(?:\s+(.{1,100}))?", tail)
    if month:
        return "search", {"month": month.group(1), "merchant": (month.group(2) or "").strip()}
    return "help", {}


def allowed(config, platform_id, native_account, sender, group):
    if not sender or not platform_id or platform_id != config.get("platform_id"):
        return False
    if native_account != (config.get("native_account") or ""):
        return False
    entries = config.get("groups" if group else "private_users")
    return isinstance(entries, list) and (group or sender) in entries


def identity(event):
    kind = event.get_platform_name()
    if kind == "wechat_native":
        support = importlib.import_module("data.plugins.astrbot_plugin_wechat_native.tool_support")
        ctx = support.context(event, send=True)
        group = ctx.thread if ctx.thread.endswith("@chatroom") else ""
        if not group and ctx.thread != ctx.sender:
            raise PermissionError
        return event.get_platform_id(), ctx.account, ctx.sender, group, ctx.message_id
    if kind == "qq_official":
        raw = event.message_obj.raw_message
        sender = event.get_sender_id()
        group = event.get_group_id() or ""
        message = str(event.message_obj.message_id or "")
        if (not message or str(raw.id or "") != message or not sender or
                (group and (not isinstance(raw, botpy.message.GroupMessage) or raw.group_openid != group
                            or raw.author.member_openid != sender or event.is_private_chat())) or
                (not group and (not isinstance(raw, botpy.message.C2CMessage) or not event.is_private_chat()
                                or raw.author.user_openid != sender))):
            raise PermissionError
        return event.get_platform_id(), "", sender, group, message
    raise PermissionError


@register(NAME, "商业运营", "按私聊和群聊白名单领取指定项目已出具的收费通知单", "1.2.0")
class MallNotices(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.root = StarTools.get_data_dir(NAME)
        with closing(sqlite3.connect(self.root / "delivery.sqlite3")) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS delivery (id TEXT PRIMARY KEY, status TEXT NOT NULL, "
                       "notice TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP)")

    async def initialize(self):
        adapter = self.context.get_platform_inst(self.config.get("platform_id") or "")
        if adapter and adapter.meta().name == "qq_official":
            sockets = getattr(adapter.client, "_active_websockets", ())
            connected = any(getattr(ws, "_conn", None) is not None and not ws._conn.closed
                            and bool(getattr(ws, "_session", {}).get("session_id")) for ws in sockets)
            logger.info("[商场收费单] 插件加载时 QQ 已认证网关连接=%s", connected)

    async def erp(self, action, params):
        project = (self.config.get("commercial_project") or "").strip()
        base = (self.config.get("erp_url") or "").strip().rstrip("/")
        endpoint = urlsplit(base)
        if (not project or not endpoint.hostname or endpoint.username or endpoint.password
                or endpoint.query or endpoint.fragment or endpoint.path
                or not (endpoint.scheme == "https" or (endpoint.scheme == "http"
                        and endpoint.hostname in {"localhost", "127.0.0.1", "::1"}))):
            raise ValueError("Set a project and a local or HTTPS ERP URL")
        credential = (self.root / "erp.token").read_text(encoding="ascii").strip()
        headers = {"Authorization": "token " + credential, "Accept": "application/json", "X-Mall-Project": quote(project, safe="")}
        timeout = aiohttp.ClientTimeout(total=35)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as client:
            async with client.post(base + "/api/method/mall_ops.astrbot_notices." + action, json=params, headers=headers, allow_redirects=False) as response:
                if response.status != 200 or response.content_type != "application/json":
                    raise ValueError("ERP request unavailable")
                result = (await response.json())["message"]
                if not isinstance(result, dict) or result.get("commercial_project") != project:
                    raise PermissionError("Project binding changed")
                return result

    def authorize(self, event, original=None):
        scope = identity(event)
        if not allowed(self.config, *scope[:4]) or (original is not None and scope != original):
            raise PermissionError
        star = self.context.get_registered_star("bot_blocklist")
        if star and getattr(star, "star_cls", None):
            blocklist = importlib.import_module(type(star.star_cls).__module__).load_conf()
            if scope[2] in blocklist.get("blocked", []):
                raise PermissionError
        return scope

    def claim(self, key, notice):
        with closing(sqlite3.connect(self.root / "delivery.sqlite3")) as db, db:
            return bool(db.execute("INSERT OR IGNORE INTO delivery(id,status,notice) VALUES (?, 'pending', ?)",
                                   (key, notice)).rowcount)

    def record(self, key, status):
        with closing(sqlite3.connect(self.root / "delivery.sqlite3")) as db, db:
            db.execute("UPDATE delivery SET status=?, updated=CURRENT_TIMESTAMP WHERE id=?", (status, key))

    async def deliver(self, event, scope, notice):
        attachment = await self.erp("attachment", {"notice": notice})
        self.authorize(event, scope)
        name, digest = attachment["filename"], attachment["sha256"]
        data = base64.b64decode(attachment["data"], validate=True)
        kind = attachment.get("format")
        suffix = {"pdf": ".pdf", "legacy-docx": ".docx"}.get(kind)
        if (not suffix or attachment["notice"] != notice or not isinstance(name, str) or not name.endswith(suffix)
                or not name.startswith(notice + "-") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
                or not 0 < len(data) <= 20 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest):
            raise ValueError("Invalid notice attachment")
        if kind == "pdf" and not (data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")):
            raise ValueError("Invalid notice PDF")
        if kind == "legacy-docx" and not data.startswith(b"PK\x03\x04"):
            raise ValueError("Invalid legacy Word")

        async def validate():
            self.authorize(event, scope)
            current = await self.erp("attachment", {"notice": notice, "expected_sha256": digest})
            if (current["notice"] != notice or current["sha256"] != digest or current.get("format") != kind
                    or current["filename"] != name):
                raise ValueError("Notice changed")
            self.authorize(event, scope)

        key = hashlib.sha256(json.dumps([*scope, notice], ensure_ascii=True).encode()).hexdigest()
        if not self.claim(key, notice):
            with closing(sqlite3.connect(self.root / "delivery.sqlite3")) as db:
                status = db.execute("SELECT status FROM delivery WHERE id=?", (key,)).fetchone()[0]
            return {"status": status, "duplicate": True}
        try:
            platform_id, account, sender, group, message = scope
            if account:
                transport = importlib.import_module("data.plugins.wechat_business_materials.transport")

                def recheck(a, room, peer):
                    return ((a, room, peer) == (account, group or sender, sender)
                            and allowed(self.config, platform_id, a, peer, group))

                result = await transport.send_file(event, notice, name, data, recheck, validate, unicode_filename=True)
                if result.get("status") != "accepted":
                    raise RuntimeError("Missing verified WeChat receipt")
            else:
                target = {"group_openid": group} if group else {"openid": sender}
                with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                    path = Path(tmp) / name
                    path.write_bytes(data)
                    await validate()
                    media = await event.upload_group_and_c2c_media(str(path), 4, file_name=name, **target)
                    if not isinstance(media, dict) or not media.get("file_info"):
                        raise RuntimeError("Missing QQ file receipt")
                    await validate()
                    payload = {"msg_id": message, "msg_seq": 1, "msg_type": 7, "media": media}
                    if group:
                        receipt = await event.bot.api.post_group_message(group_openid=group, **payload)
                    else:
                        receipt = await event.post_c2c_message(openid=sender, **payload)
                    receipt_id = receipt.get("id") if isinstance(receipt, dict) else getattr(receipt, "id", None)
                    if not receipt_id:
                        raise RuntimeError("Missing QQ message receipt")
            self.record(key, "accepted")
            return {"status": "accepted", "duplicate": False}
        except BaseException:
            self.record(key, "unconfirmed")
            raise

    @filter.event_message_type(filter.EventMessageType.ALL, priority=260000)
    async def command(self, event: AstrMessageEvent):
        command = parse(event.get_message_str(), self.context.get_config().get("wake_prefix", []))
        if command is None:
            return
        scope = None
        try:
            scope = self.authorize(event)
            action, params = command
            if action == "attachment":
                await self.deliver(event, scope, params["notice"])
                return
            reply = HELP
            if action == "search":
                result = await self.erp(action, params)
                rows = result["items"]
                lines = []
                for row in rows:
                    due = ("截止" + row["due_date"]) if row.get("due_date") else row.get("due_terms") or "付款期限见通知单"
                    label = "历史 Word" if row.get("format") == "legacy-docx" else "PDF"
                    lines.append(f'{row["name"]}  {row["merchant_name"]}  {due}  {label}')
                reply = "\n".join(lines)
                if result["more"]:
                    reply += "\n还有更多单据，请加商户名称缩小范围。"
                if rows:
                    reply += "\n回复「收费单 通知单编号」领取原件。"
                else:
                    reply = "所选收费月和商户没有已出具的有效通知单。"
            self.authorize(event, scope)
            await event.send(event.plain_result(reply))
        except PermissionError:
            pass
        except Exception as exc:
            logger.warning("[商场收费单] 处理未确认 %s", type(exc).__name__)
            if scope:
                try:
                    self.authorize(event, scope)
                    await event.send(event.plain_result("本次未能确认结果。请核对通知单编号及 ERP 中的出具状态。"))
                except Exception:
                    pass
        finally:
            event.stop_event()
