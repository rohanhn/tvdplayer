# -*- coding: utf-8 -*-
"""Đọc link Telegram – KHÔNG dùng asyncio.

Tách riêng để phần giao diện (main.py) không phải nạp asyncio: phần C của asyncio
(_asyncio.pyd) không chạy được an toàn trong các sub-interpreter của Kodi và làm Kodi crash.
"""
import re

_USER = r"[A-Za-z][A-Za-z0-9_]{3,31}"
_LINK = re.compile(
    r"(?:https?://)?(?:t|telegram)\.me/(?:s/)?(?:(c)/(\d+)|(" + _USER + r"))((?:/\d+){0,2})/?(?:\?.*)?$", re.I)
VIDEO_EXT = (".mkv", ".mp4", ".avi", ".ts", ".m2ts", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg")


def parse_link(text):
    """t.me/<nhóm>[/<chủ đề>][/<tin>], t.me/c/<số>/[...]
    → {"peer", "nums": [..], "msg": số cuối | None, "topic": số đầu khi có 2 số | None,
       "id": "tg_<peer>_<msg>" (nếu có tin)} hoặc None."""
    m = _LINK.search((text or "").strip())
    if not m:
        return None
    if m.group(3) and m.group(3).lower() in ("joinchat", "addstickers", "share", "proxy", "socks", "s", "c",
                                              "addlist", "boost", "iv", "login"):
        return None
    peer = ("-" + m.group(2)) if m.group(1) else m.group(3)  # "-" = nhóm riêng (tên thật không có "-")
    nums = [int(x) for x in m.group(4).strip("/").split("/") if x]
    out = {"peer": peer, "nums": nums, "msg": nums[-1] if nums else None,
           "topic": nums[0] if len(nums) == 2 else None}
    out["id"] = "tg_%s_%d" % (peer, out["msg"]) if nums else ""
    return out


def thread_id(peer, topic):
    """Mã cho 1 thread/nhóm để lưu vào danh sách: tgt_<peer>_<topic> (topic 0 = cả nhóm)."""
    return "tgt_%s_%d" % (peer, int(topic or 0))


def split_thread_id(tid):
    peer, topic = tid[4:].rsplit("_", 1)
    return peer, int(topic)


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s or "")]


def _is_video(f):
    name = (getattr(f, "name", None) or "").lower()
    mime = (getattr(f, "mime_type", None) or "").lower()
    return mime.startswith("video/") or name.endswith(VIDEO_EXT) or mime == "application/x-matroska"


def split_id(file_id):
    """'tg_examplegrp_39759' → ('examplegrp', 39759)."""
    if not file_id.startswith("tg_"):
        raise ValueError(file_id)
    peer, msg = file_id[3:].rsplit("_", 1)
    return peer, int(msg)


def parse_proxy_link(text):
    """Link proxy dán từ Telegram: tg://proxy?server=..&port=..&secret=.. (hoặc t.me/proxy?…, t.me/socks?…)
    → {"type", "host", "port", "secret", "user", "pass"} hoặc None."""
    import urllib.parse
    text = (text or "").strip()
    m = re.match(r"^(?:tg://|(?:https?://)?(?:t|telegram)\.me/)(proxy|socks)\?(.*)$", text, re.I)
    if not m:
        return None
    q = dict(urllib.parse.parse_qsl(m.group(2)))
    if not q.get("server") or not str(q.get("port", "")).isdigit():
        return None
    return {"type": "mtproxy" if m.group(1).lower() == "proxy" else "socks5", "host": q["server"],
            "port": int(q["port"]), "secret": q.get("secret", ""), "user": q.get("user", ""),
            "pass": q.get("pass", "")}


