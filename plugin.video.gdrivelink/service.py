# -*- coding: utf-8 -*-
"""Service chạy nền: bật proxy nội bộ khi Kodi khởi động, tắt khi Kodi thoát."""
import os
import sys

# Kodi chạy mỗi addon trong 1 sub-interpreter; phần C của asyncio (_asyncio.pyd) không an toàn
# trong môi trường đó và làm Kodi crash (EXCEPTION_ACCESS_VIOLATION trong _asyncio.pyd).
# Chặn nó để asyncio dùng bản viết thuần Python. Phải đặt TRƯỚC mọi import asyncio.
if "_asyncio" not in sys.modules:
    sys.modules["_asyncio"] = None

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib", "vendor"))

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

import re
import time

from resources.lib import cleanup, diskcache, gdrive, tg
from resources.lib.prefetch import Prefetcher
from resources.lib.oauth import OAuth
from resources.lib.storage import Store
from resources.lib.proxy import StreamProxy

PROP = "gdrivelink.proxy_port"
PROP_CACHE = "gdrivelink.cache_used"      # service báo dung lượng cache cho menu
PROP_RESCAN = "gdrivelink.cache_rescan"   # main đặt khi vừa xoá cache
PROP_TOKEN = "gdrivelink.api_token"       # mã để plugin gọi lệnh nội bộ (/api/...)

TG = {"svc": None}
PF = {"p": None}
NAME = "TVDPlayer"


def log(msg, warn=False):
    xbmc.log("[%s] %s" % (NAME, msg), xbmc.LOGWARNING if warn else xbmc.LOGINFO)


def make_oauth(addon):
    profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    return OAuth(os.path.join(profile, "token.json"),
                 addon.getSetting("client_id"), addon.getSetting("client_secret"))


def resolver(file_id, rk, auth=False, force=False):
    if file_id.startswith("tg_"):
        return "tg:" + file_id, {}
    addon = xbmcaddon.Addon()  # đọc lại mỗi lần để nhận cài đặt mới nhất
    if auth:  # bản sao trong Drive của người dùng
        token = make_oauth(addon).access_token(force=force)
        return gdrive.stream_url_authed(file_id, token)
    key = (addon.getSetting("api_key") or "").strip()
    oa = make_oauth(addon)
    if oa.configured() and oa.logged_in():  # đã đăng nhập: dùng tài khoản, không cần API key
        try:
            key = "Bearer " + oa.access_token(force=force)
        except Exception as e:  # noqa: BLE001
            log("không lấy được token Google: %s" % e, True)
    use_api = addon.getSetting("use_api") != "false"
    return gdrive.stream_url(file_id, rk, key, use_api)


CLEAN_EVERY = 6 * 3600   # kiểm tra 6 giờ/lần → không bản sao nào bị giữ quá hạn
FIRST_CLEAN = 120        # lần đầu: 2 phút sau khi Kodi khởi động


def _int(addon, key, default):
    try:
        return int(float(addon.getSetting(key) or default))
    except ValueError:
        return default


def periodic_cleanup():
    """Xoá bản sao quá hạn + giữ tổng dưới giới hạn. Bỏ qua phim đang phát."""
    addon = xbmcaddon.Addon()
    oa = make_oauth(addon)
    if not (oa.configured() and oa.logged_in()):
        return
    days = _int(addon, "copy_days", 7) if addon.getSetting("auto_clean") != "false" else 0
    limit = max(1, _int(addon, "copy_limit_gb", 500)) * cleanup.GB
    keep = set()
    try:
        playing = xbmc.Player().getPlayingFile() if xbmc.Player().isPlaying() else ""
        m = re.search(r"/stream/([-\w]+)/", playing or "")
        if m:
            keep.add(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    folder = (addon.getSetting("copy_folder") or "GDrive Link Player").strip()
    try:
        n, freed, total, deleted = cleanup.run(gdrive, oa.access_token(), folder, days, limit,
                                               keep_ids=keep, log=log)
    except Exception as e:  # noqa: BLE001
        log("dọn dẹp định kỳ lỗi: %s" % e, True)
        return
    if deleted:
        profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
        copies = Store(os.path.join(profile, "copies.json"))
        gone = set(deleted)
        copies.save([c for c in copies.load() if c.get("copy_id") not in gone])
        log("dọn dẹp định kỳ: xoá %d bản sao, giải phóng %s, còn %s"
            % (n, gdrive.human_size(freed), gdrive.human_size(total) or "0 B"))


def cache_root(addon):
    """Thư mục cache: theo Cài đặt, để trống = <profile>/cache."""
    path = (addon.getSetting("cache_path") or "").strip()
    if path:
        path = xbmcvfs.translatePath(path)
    else:
        path = os.path.join(xbmcvfs.translatePath(addon.getAddonInfo("profile")), "cache")
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def make_cache(addon):
    if addon.getSetting("cache_enabled") == "false":
        return None
    try:
        root = cache_root(addon)
    except OSError as e:
        log("không tạo được thư mục cache: %s → tắt cache" % e, True)
        return None
    c = diskcache.DiskCache(root, log=log)
    apply_cache_settings(c, addon)
    log("cache: %s (giới hạn %d GB, giữ %d ngày)" % (root, c.limit // diskcache.GB, c.max_days))
    return c


def apply_cache_settings(c, addon):
    c.limit = max(1, _int(addon, "cache_gb", 50)) * diskcache.GB
    c.max_days = _int(addon, "cache_days", 7)


def periodic_cache_clean(c):
    apply_cache_settings(c, xbmcaddon.Addon())
    n, freed = c.evict()
    if n:
        log("dọn cache: xoá %d phim, giải phóng %s, còn %s" % (n, diskcache.gb(freed), diskcache.gb(c.used())))


_LAST_RESCUE = {}
_LAST_NOTICE = {}


def on_fail(file_id, rk, auth, qs, message):
    if file_id.startswith("tg_"):
        xbmcgui.Dialog().notification(NAME, "Telegram: %s" % message[:150], xbmcgui.NOTIFICATION_WARNING, 8000)
        return
    if auth:
        return  # bản sao cũng lỗi → không lặp vô hạn
    low = message.lower()
    if "quota" not in low and "giới hạn tải" not in low and "khoá tải" not in low:
        return
    addon = xbmcaddon.Addon()
    try:  # ghi nhớ 24 giờ để lần sau khỏi thử bản gốc
        profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
        Store(os.path.join(profile, "quota.json")).add({"id": file_id})
    except Exception:  # noqa: BLE001
        pass
    oa = make_oauth(addon)
    if not (oa.configured() and oa.logged_in()):
        if time.time() - _LAST_NOTICE.get(file_id, 0) > 600:
            _LAST_NOTICE[file_id] = time.time()
            xbmcgui.Dialog().notification(
                NAME, "Google đang khoá tải phim này (quá nhiều người tải). Thường mở lại sau khoảng 24 giờ.",
                xbmcgui.NOTIFICATION_WARNING, 10000)
        return
    if time.time() - _LAST_RESCUE.get(file_id, 0) < 600:
        return
    _LAST_RESCUE[file_id] = time.time()
    import urllib.parse
    url = "plugin://plugin.video.gdrivelink/?" + urllib.parse.urlencode(
        {"action": "copy_play", "id": file_id, "rk": rk, "name": qs.get("n", "")})
    log("bản gốc %s bị khoá tải → tự tạo bản sao và phát lại" % file_id, True)
    xbmc.executebuiltin("RunPlugin(%s)" % url)


def opener(url, headers, timeout):
    if url.startswith("tg:"):
        svc = TG["svc"]
        if svc is None:
            raise IOError("Telegram chưa bật (Cài đặt → Telegram)")
        return svc.open_stream(url[3:], headers.get("Range"))
    return gdrive._request(url, headers, timeout=timeout)


def fallback(file_id, rk):
    if file_id.startswith("tg_"):
        return "tg:" + file_id, {}
    return gdrive.stream_url(file_id, rk, "", False)


def _tg_config(addon):
    return (addon.getSetting("tg_api_id").strip(), addon.getSetting("tg_api_hash").strip(),
            repr(tg_proxy(addon)), addon.getSetting("tg_parallel"))


def start_telegram(only_if_changed=False):
    addon = xbmcaddon.Addon()
    old = TG["svc"]
    cfg = _tg_config(addon)
    if only_if_changed and old is not None and TG.get("cfg") == cfg and old.client is not None:
        return  # cấu hình không đổi: giữ kết nối cũ
    TG["cfg"] = cfg
    if old is not None:
        old.stop()
        TG["svc"] = None
    api_id, api_hash = addon.getSetting("tg_api_id"), addon.getSetting("tg_api_hash")
    if not (api_id.strip() and api_hash.strip()):
        return
    profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    svc = tg.TgService(os.path.join(profile, "telegram.session"), api_id, api_hash, log, proxy=tg_proxy(addon),
                       parallel=_int(addon, "tg_parallel", 4))
    try:
        ok = svc.start()
    except Exception as e:  # noqa: BLE001 – Telegram lỗi không được làm hỏng phần Google Drive
        log("telegram: lỗi khởi động: %s" % e, True)
        ok = False
    TG["svc"] = svc  # giữ lại cả khi lỗi để báo lý do cho plugin
    import asyncio.futures as _af
    log("telegram: %s (asyncio %s, %d luồng tải)" % (
        "đã kết nối" if ok else "không kết nối được: %s" % svc.start_error,
        "thuần Python" if _af.Future is _af._PyFuture else "bản C – CÓ THỂ CRASH", svc.parallel))


def tg_proxy(addon):
    kind = addon.getSetting("tg_proxy")  # 0 = không, 1 = MTProxy, 2 = SOCKS5
    if kind not in ("1", "2"):
        return None
    host = (addon.getSetting("tg_proxy_host") or "").strip()
    link = tg.parse_proxy_link(host)  # cho phép dán nguyên link tg://proxy?... vào ô máy chủ
    if link:
        return link
    port = _int(addon, "tg_proxy_port", 0)
    if not host or not port:
        return None
    return {"type": "mtproxy" if kind == "1" else "socks5", "host": host, "port": port,
            "secret": (addon.getSetting("tg_proxy_secret") or "").strip(),
            "user": (addon.getSetting("tg_proxy_user") or "").strip(),
            "pass": addon.getSetting("tg_proxy_pass") or ""}


def api(action, q):
    if action.startswith("prefetch_"):
        pf = PF["p"]
        if pf is None:
            return {"error": "Cần bật Bộ nhớ đệm (Cài đặt → Bộ nhớ đệm) để tải trước"}
        if action == "prefetch_start":
            return pf.start(q.get("id", ""), q.get("name", ""), q.get("rk", ""), q.get("auth") == "1")
        if action == "prefetch_cancel":
            return pf.cancel(q.get("id", ""))
        if action == "prefetch_list":
            return {"jobs": pf.status()}
    if action == "tg_restart":
        start_telegram(only_if_changed=q.get("force") != "1")
        return {"ok": True}
    if action.startswith("tg_"):
        svc = TG["svc"]
        if svc is None:
            return {"error": "Chưa nhập api_id / api_hash (Cài đặt → Telegram)"}
        try:
            return svc.api(action[3:], q)
        except tg.TgError as e:
            return {"error": str(e)}
    return {"error": "lệnh lạ"}


def main():
    monitor = xbmc.Monitor()
    window = xbmcgui.Window(10000)
    cache = make_cache(xbmcaddon.Addon())
    proxy = StreamProxy(resolver, opener, log, gdrive._url_from_confirm_page,
                        fallback_resolver=fallback,
                        error_reason=gdrive.http_error_reason, on_fail=on_fail, cache=cache)
    try:
        port = proxy.start(0)
    except OSError as e:
        log("không khởi động được proxy: %s" % e, True)
        return
    if cache is not None:
        pf = Prefetcher(cache, proxy.open_upstream, log,
                        notify=lambda m: xbmcgui.Dialog().notification(NAME, m, xbmcgui.NOTIFICATION_INFO, 5000))
        PF["p"] = pf
        proxy.waiter = pf.wait_block
    import binascii
    proxy.api_token = binascii.hexlify(os.urandom(16)).decode()
    proxy.api_handler = api
    window.setProperty(PROP_TOKEN, proxy.api_token)
    window.setProperty(PROP, str(port))
    log("proxy chạy tại 127.0.0.1:%d" % port)
    try:
        start_telegram()
    except Exception as e:  # noqa: BLE001
        log("telegram: %s" % e, True)
    next_clean = time.time() + FIRST_CLEAN
    last_used = None
    try:
        while not monitor.abortRequested():
            if monitor.waitForAbort(1):
                break
            if cache is not None:
                if window.getProperty(PROP_RESCAN):
                    window.clearProperty(PROP_RESCAN)
                    cache.rescan()
                used = cache.used()
                if used != last_used:
                    last_used = used
                    window.setProperty(PROP_CACHE, str(used))
            if time.time() >= next_clean:
                next_clean = time.time() + CLEAN_EVERY
                if cache is not None:
                    try:
                        periodic_cache_clean(cache)
                    except Exception as e:  # noqa: BLE001
                        log("dọn cache lỗi: %s" % e, True)
                periodic_cleanup()
    finally:
        window.clearProperty(PROP)
        window.clearProperty(PROP_CACHE)
        window.clearProperty(PROP_TOKEN)
        if PF["p"] is not None:
            PF["p"].stop_all()
        if TG["svc"] is not None:
            TG["svc"].stop()
        proxy.stop()
        log("proxy đã dừng")


if __name__ == "__main__":
    main()
