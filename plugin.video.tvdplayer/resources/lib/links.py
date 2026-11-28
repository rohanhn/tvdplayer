# -*- coding: utf-8 -*-
"""Nhận diện link người dùng dán: Google Drive, Fshare, torrent (magnet / .torrent).

Fshare và torrent không tự phát trong addon này mà chuyển sang addon chuyên dụng:
  * Fshare  -> VietmediaF (dùng tài khoản Fshare bạn đã đăng nhập trong VietmediaF)
  * Torrent -> Elementum
"""
import hashlib
import re
import urllib.parse

from resources.lib import gdrive
from resources.lib import tglink as tg  # không asyncio (xem tglink.py)

VMF_ID = "plugin.video.vietmediaF"
ELEMENTUM_ID = "plugin.video.elementum"

_FSHARE = re.compile(r"fshare\.vn/(file|folder)/([A-Za-z0-9]+)", re.I)
_BTIH = re.compile(r"xt=urn:btih:([A-Za-z0-9]+)", re.I)

SOURCE_LABEL = {"gdrive": "Drive", "fshare": "Fshare", "torrent": "Torrent", "telegram": "Telegram"}
NEEDS_ADDON = {"fshare": (VMF_ID, "VietmediaF"), "torrent": (ELEMENTUM_ID, "Elementum")}


def parse_any(text):
    """Trả về dict {src, kind, id, rk, url, name} hoặc None."""
    if not text:
        return None
    text = text.strip().strip('"\'')

    if text.lower().startswith("magnet:?"):
        m = _BTIH.search(text)
        qs = urllib.parse.parse_qs(text[len("magnet:?"):])
        name = (qs.get("dn") or [""])[0]
        tid = m.group(1).lower() if m else hashlib.sha1(text.encode()).hexdigest()
        return {"src": "torrent", "kind": "file", "id": "bt-" + tid, "rk": "", "url": text,
                "name": name or "Torrent " + tid[:8]}

    path_only = urllib.parse.urlparse(text).path if "://" in text else text
    if path_only.lower().endswith(".torrent"):
        name = urllib.parse.unquote(path_only.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
        return {"src": "torrent", "kind": "file", "id": "bt-" + hashlib.sha1(text.encode()).hexdigest()[:20],
                "rk": "", "url": text, "name": name[:-len(".torrent")] or "Torrent"}

    t = tg.parse_link(text)
    if t:
        if t["msg"] is None:  # link cả nhóm/kênh
            return {"src": "telegram", "kind": "folder", "id": tg.thread_id(t["peer"], 0), "rk": "", "url": text,
                    "name": "Telegram %s" % t["peer"], "peer": t["peer"], "topic": 0}
        # 1 số: có thể là video hoặc 1 chủ đề/thread → hỏi Telegram lúc mở (tg_resolve)
        return {"src": "telegram", "kind": "file", "id": t["id"], "rk": "", "url": text,
                "name": "Telegram %s/%d" % (t["peer"], t["msg"]), "peer": t["peer"]}

    m = _FSHARE.search(text)
    if m:
        kind = "folder" if m.group(1).lower() == "folder" else "file"
        code = m.group(2).upper()
        return {"src": "fshare", "kind": kind, "id": "fs-" + code, "rk": "",
                "url": "https://www.fshare.vn/%s/%s" % (m.group(1).lower(), code),
                "name": ("Thư mục Fshare " if kind == "folder" else "Fshare ") + code}

    g = gdrive.parse_link(text)
    if g:
        g = dict(g)
        g.update(src="gdrive", url=text, name="")
        return g
    return None


def source_of(entry):
    return entry.get("src") or "gdrive"


def vmf_url(fshare_url):
    # VietmediaF tự unquote cả URL; truyền link Fshare nguyên dạng như chính VietmediaF làm.
    return "plugin://%s?action=play&url=%s" % (VMF_ID, fshare_url)


def elementum_url(uri):
    return "plugin://%s/play?%s" % (ELEMENTUM_ID, urllib.parse.urlencode({"uri": uri}))


def external_url(entry):
    """plugin:// của addon ngoài cho mục Fshare/torrent, hoặc None nếu là Google Drive."""
    src = source_of(entry)
    if src == "fshare":
        return vmf_url(entry["url"])
    if src == "torrent":
        return elementum_url(entry["url"])
    return None
