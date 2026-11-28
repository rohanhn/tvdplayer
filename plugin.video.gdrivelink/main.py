# -*- coding: utf-8 -*-
"""TVDPlayer – xem phim từ link Google Drive, Telegram, Fshare, torrent trên Kodi 19+."""
import json
import os
import re
import sys
import time
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from resources.lib import gdrive
from resources.lib import cleanup
from resources.lib import diskcache
from resources.lib import links
from resources.lib import tglink as tg  # không asyncio (xem tglink.py)
from resources.lib import oauth as gauth
from resources.lib.storage import Store

ADDON = xbmcaddon.Addon()
ADDON_NAME = ADDON.getAddonInfo("name")
BASE = sys.argv[0]
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
PARAMS = dict(urllib.parse.parse_qsl(sys.argv[2][1:])) if len(sys.argv) > 2 else {}

PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
SAVED = Store(os.path.join(PROFILE, "saved.json"))
FAVS = Store(os.path.join(PROFILE, "favourites.json"))
COPIES = Store(os.path.join(PROFILE, "copies.json"))
QUOTA = Store(os.path.join(PROFILE, "quota.json"))  # file gốc vừa bị Google khoá tải (nhớ 24 giờ)  # bản gốc -> bản sao trong Drive của bạn
STORES = {"saved": SAVED, "favs": FAVS}


# ----------------------------------------------------------------------------
# Tiện ích
# ----------------------------------------------------------------------------
def url_for(**kw):
    return BASE + "?" + urllib.parse.urlencode({k: v for k, v in kw.items() if v not in (None, "")})


_TOKEN_CACHE = {}


def api_key():
    """Thông tin xác thực cho Drive API: tài khoản Google đã đăng nhập (ưu tiên)
    hoặc API key trong Nâng cao. Rỗng = dùng đường không chính thức."""
    if "v" not in _TOKEN_CACHE:
        _TOKEN_CACHE["v"] = ""
        oa = get_oauth()
        if oa.configured() and oa.logged_in():
            try:
                _TOKEN_CACHE["v"] = "Bearer " + fresh_token(oa)
            except gauth.AuthError as e:
                notify("Google: %s" % e, xbmcgui.NOTIFICATION_WARNING, 8000)
    return _TOKEN_CACHE["v"] or (ADDON.getSetting("api_key") or "").strip()


def use_api():
    return ADDON.getSetting("use_api") != "false"


def notify(msg, icon=xbmcgui.NOTIFICATION_INFO, ms=4000):
    xbmcgui.Dialog().notification(ADDON_NAME, msg, icon, ms)


def error(msg):
    xbmc.log("[%s] %s" % (ADDON_NAME, msg), xbmc.LOGWARNING)
    xbmcgui.Dialog().ok(ADDON_NAME, msg)


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def set_video_info(li, title, duration=0):
    try:  # Kodi 20+
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
        tag.setMediaType("video")
        if duration:
            tag.setDuration(int(duration))
    except AttributeError:  # Kodi 19
        info = {"title": title, "mediatype": "video"}
        if duration:
            info["duration"] = int(duration)
        li.setInfo("video", info)


def quality_tag(height):
    if not height:
        return ""
    if height >= 2000:
        return "4K"
    if height >= 1400:
        return "1440p"
    if height >= 1000:
        return "1080p"
    if height >= 700:
        return "720p"
    return "%dp" % height


def item_context(entry, in_store=None):
    """Menu chuột phải cho một mục file/thư mục."""
    q = {"id": entry["id"], "kind": entry["kind"], "rk": entry.get("rk", ""),
         "name": entry.get("name", ""), "src": entry.get("src", ""), "url": entry.get("url", "")}
    menu = []
    if in_store != "favs":
        menu.append(("Thêm vào Yêu thích (GDrive)", "RunPlugin(%s)" % url_for(action="fav_add", **q)))
    if in_store != "saved":
        menu.append(("Lưu vào danh sách xem lại", "RunPlugin(%s)" % url_for(action="save", **q)))
    if entry.get("kind") == "file" and links.source_of(entry) in ("gdrive", "telegram") and cache_enabled():
        menu.append(("Tải trước vào máy (xem mượt khi mạng chậm)",
                     "RunPlugin(%s)" % url_for(action="prefetch", id=entry["id"], rk=entry.get("rk", ""),
                                               name=entry.get("name", ""))))
    if in_store:
        menu.append(("Đổi tên", "RunPlugin(%s)" % url_for(action="rename", store=in_store, id=entry["id"])))
        menu.append(("Xoá khỏi danh sách", "RunPlugin(%s)" % url_for(action="remove", store=in_store, id=entry["id"])))
    return menu


def add_entry(entry, in_store=None, sub=None):
    """Thêm một mục (file hoặc thư mục) vào listing hiện tại."""
    name = entry.get("name") or entry["id"]
    ext = links.external_url(entry)
    if ext:  # Fshare -> VietmediaF, torrent -> Elementum
        tag = "[COLOR orange][%s][/COLOR] " % links.SOURCE_LABEL[links.source_of(entry)]
        is_folder = entry["kind"] == "folder"
        li = xbmcgui.ListItem(tag + ("[B]%s[/B]" % name if is_folder else name), offscreen=True)
        icon = "DefaultFolder.png" if is_folder else "DefaultVideo.png"
        li.setArt({"icon": icon, "thumb": icon})
        if not is_folder:
            set_video_info(li, name)
            li.setProperty("IsPlayable", "true")
        li.addContextMenuItems(item_context(entry, in_store))
        xbmcplugin.addDirectoryItem(HANDLE, ext, li, is_folder)
        return
    if entry["kind"] == "folder" and str(entry.get("id", "")).startswith("tgt_"):
        li = xbmcgui.ListItem("[COLOR deepskyblue][Telegram][/COLOR] [B]%s[/B]" % name, offscreen=True)
        li.setArt({"icon": "DefaultFolder.png", "thumb": "DefaultFolder.png"})
        u = url_for(action="tg_list", id=entry["id"], name=name)
        is_folder = True
    elif entry["kind"] == "folder":
        li = xbmcgui.ListItem("[B]%s[/B]" % name, offscreen=True)
        li.setArt({"icon": "DefaultFolder.png", "thumb": "DefaultFolder.png"})
        u = url_for(action="folder", id=entry["id"], rk=entry.get("rk", ""), name=name)
        is_folder = True
    else:
        extra = [t for t in (quality_tag(entry.get("height", 0)),
                             gdrive.human_size(entry.get("size")) if entry.get("size") else "") if t]
        label = name + ("  [COLOR gray]%s[/COLOR]" % " · ".join(extra) if extra else "")
        if links.source_of(entry) == "telegram":
            label = "[COLOR deepskyblue][Telegram][/COLOR] " + label
        label += cache_tag(entry["id"])
        if in_store != "copies" and COPIES.get(entry["id"]):
            label += "  [COLOR lime][đã có bản sao][/COLOR]"
        li = xbmcgui.ListItem(label, offscreen=True)
        li.setArt({"icon": "DefaultVideo.png", "thumb": "DefaultVideo.png"})
        set_video_info(li, name, entry.get("duration", 0))
        li.setProperty("IsPlayable", "true")
        sub = sub or {}
        u = url_for(action="play", id=entry["id"], rk=entry.get("rk", ""), name=name,
                    sub=sub.get("id"), subrk=sub.get("rk"), subext=gdrive.ext_of(sub.get("name", "")))
        is_folder = False
    li.addContextMenuItems(item_context(entry, in_store))
    xbmcplugin.addDirectoryItem(HANDLE, u, li, is_folder)


def action_item(label, icon, **kw):
    li = xbmcgui.ListItem(label, offscreen=True)
    li.setArt({"icon": icon, "thumb": icon})
    xbmcplugin.addDirectoryItem(HANDLE, url_for(**kw), li, kw.get("action") in ("saved", "favs", "prefetch_list"))


# ----------------------------------------------------------------------------
# Màn hình
# ----------------------------------------------------------------------------
def root():
    action_item("[COLOR yellow]+ Mở link (Google Drive / Fshare / Telegram / Torrent)[/COLOR]",
                "DefaultAddSource.png", action="open_link")
    action_item("Danh sách đã lưu (%d)" % len(SAVED.load()), "DefaultPlaylist.png", action="saved")
    action_item("Yêu thích (%d)" % len(FAVS.load()), "DefaultFavourites.png", action="favs")
    oa = get_oauth()
    if oa.logged_in():
        action_item("Bản sao trong Drive của tôi (%d)" % len(COPIES.load()), "DefaultHardDisk.png", action="copies")
        left = oa.days_left()
        who = oa.email() or "đã đăng nhập"
        if left is not None and left <= 1:
            action_item("Tài khoản Google: %s [COLOR orange](%s – bấm để đăng nhập lại)[/COLOR]" % (
                who, "đã hết hạn" if left <= 0 else "còn dưới 1 ngày"), "DefaultUser.png", action="login")
        else:
            extra = " [COLOR gray](còn %d ngày)[/COLOR]" % int(left) if left is not None else ""
            action_item("Tài khoản Google: [COLOR lime]%s[/COLOR]%s" % (who, extra), "DefaultUser.png",
                        action="settings")
        mode = "luôn tạo bản sao khi xem" if copy_mode_always() else "chỉ tạo bản sao khi phim gốc bị khoá tải"
        action_item("Chế độ: [COLOR yellow]%s[/COLOR] [COLOR gray](đổi trong Cài đặt)[/COLOR]" % mode,
                    "DefaultAddonProgram.png", action="settings")
    else:
        action_item("Đăng nhập Google [COLOR gray](tự sao phim bị khoá tải vào Drive của bạn)[/COLOR]",
                    "DefaultUser.png", action="login")
    tu = tg_user()
    if tu:
        action_item("Telegram: [COLOR lime]%s[/COLOR] [COLOR gray](thử nghiệm)[/COLOR]" % (
            tu.get("name") or tu.get("username") or tu.get("phone")), "DefaultUser.png", action="settings")
    else:
        action_item("Đăng nhập Telegram [COLOR gray](xem video từ link t.me – thử nghiệm)[/COLOR]",
                    "DefaultUser.png", action="tg_login")
    if cache_enabled():
        action_item("Tải trước vào máy [COLOR gray](tiến độ, xem phim đã tải)[/COLOR]", "DefaultAddonsUpdates.png",
                    action="prefetch_list")
        used = xbmcgui.Window(10000).getProperty("gdrivelink.cache_used")
        used = diskcache.gb(int(used)) if used.isdigit() else "?"
        action_item("Bộ nhớ đệm trên máy: %s / %d GB [COLOR gray](bấm để xoá)[/COLOR]" % (used, cache_gb()),
                    "DefaultHardDisk.png", action="cache_clear")
    action_item("Cài đặt", "DefaultAddonProgram.png", action="settings")
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def show_store(key):
    items = STORES[key].load()
    if not items:
        li = xbmcgui.ListItem("[I]Chưa có mục nào[/I]", offscreen=True)
        xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
    for entry in items:
        add_entry(entry, in_store=key)
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def show_folder(folder_id, rk, name):
    xbmcplugin.setPluginCategory(HANDLE, name or folder_id)
    key = api_key()
    try:
        try:
            entries = gdrive.list_folder(folder_id, rk, key)
        except gdrive.DriveError as e:
            if not key:
                raise
            xbmc.log("[%s] Drive API lỗi khi liệt kê thư mục: %s" % (ADDON_NAME, e), xbmc.LOGWARNING)
            notify("Drive API lỗi: %s → dùng chế độ không đăng nhập" % e, xbmcgui.NOTIFICATION_WARNING, 8000)
            entries = gdrive.list_folder(folder_id, rk, "")
    except gdrive.DriveError as e:
        error(str(e))
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return
    except Exception as e:  # lỗi bất ngờ: ghi log đầy đủ thay vì im lặng
        import traceback
        xbmc.log("[%s] lỗi liệt kê thư mục: %s" % (ADDON_NAME, traceback.format_exc()), xbmc.LOGERROR)
        error("Lỗi không mong muốn: %s" % e)
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return

    folders = [e for e in entries if e["kind"] == "folder"]
    videos = [e for e in entries if e["kind"] == "file" and gdrive.is_video(e["name"], e["mime"])]
    subs = {}
    if ADDON.getSetting("subtitles") != "false":
        for e in entries:
            if e["kind"] == "file" and gdrive.ext_of(e["name"]) in gdrive.SUB_EXT:
                base = e["name"].rsplit(".", 1)[0].lower()
                subs.setdefault(base, e)
                # cho phép "Phim.vi.srt" khớp với "Phim.mkv"
                subs.setdefault(base.rsplit(".", 1)[0], e)

    if not SAVED.has(folder_id):
        li = xbmcgui.ListItem("[COLOR yellow]★ Lưu thư mục này vào danh sách xem lại[/COLOR]", offscreen=True)
        li.setArt({"icon": "DefaultAddSource.png"})
        xbmcplugin.addDirectoryItem(HANDLE, url_for(action="save", id=folder_id, kind="folder", rk=rk, name=name), li, False)

    for e in sorted(folders, key=lambda x: natural_key(x["name"])):
        add_entry(e)
    for e in sorted(videos, key=lambda x: natural_key(x["name"])):
        add_entry(e, sub=subs.get(e["name"].rsplit(".", 1)[0].lower()))

    if not folders and not videos:
        li = xbmcgui.ListItem("[I]Không có video mp4/mkv nào trong thư mục này[/I]", offscreen=True)
        xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
        if not api_key():
            notify("Nếu thư mục có file mà không hiện, hãy Đăng nhập Google ở menu chính.",
                   xbmcgui.NOTIFICATION_WARNING, 6000)

    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_UNSORTED)
    xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_LABEL)
    xbmcplugin.endOfDirectory(HANDLE)


def show_tg_list(p):
    """Danh sách video trong 1 thread/chủ đề Telegram, hoặc danh sách chủ đề của nhóm."""
    tid = p.get("id", "")
    name = p.get("name", "")
    xbmcplugin.setPluginCategory(HANDLE, name or tid)
    try:
        peer, topic = tg.split_thread_id(tid)
        r = run_with_progress("Đang lấy danh sách video từ Telegram...",
                              lambda: tg_api("tg_list", timeout=200, peer=peer, topic=topic,
                                             refresh="1" if p.get("refresh") else ""))
    except (TgError, gdrive.DriveError, ValueError) as e:
        error("Telegram: %s" % e)
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return
    if not SAVED.has(tid):
        li = xbmcgui.ListItem("[COLOR yellow]★ Lưu %s này vào danh sách xem lại[/COLOR]" % (
            "nhóm" if "topics" in r else "thread"), offscreen=True)
        li.setArt({"icon": "DefaultAddSource.png"})
        xbmcplugin.addDirectoryItem(HANDLE, url_for(action="save", id=tid, kind="folder", src="telegram",
                                                    name=name or r.get("title")), li, False)
    if "topics" in r:
        for t in sorted(r["topics"], key=lambda x: (not x.get("pinned"), natural_key(x["title"]))):
            add_entry({"id": tg.thread_id(peer, t["topic"]), "kind": "folder", "src": "telegram",
                       "name": t["title"]})
        if not r["topics"]:
            li = xbmcgui.ListItem("[I]Nhóm này không có chủ đề nào[/I]", offscreen=True)
            xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
    else:
        for it in r.get("items", []):
            add_entry({"id": it["id"], "kind": "file", "src": "telegram", "name": it["name"],
                       "size": it.get("size"), "duration": it.get("duration", 0), "height": it.get("height", 0)})
        if not r.get("items"):
            li = xbmcgui.ListItem("[I]Không thấy video nào trong thread này[/I]", offscreen=True)
            xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
        else:
            notify("%d video" % len(r["items"]), ms=2000)
    li = xbmcgui.ListItem("[COLOR gray]↻ Tải lại danh sách (lấy video mới đăng)[/COLOR]", offscreen=True)
    xbmcplugin.addDirectoryItem(HANDLE, url_for(action="tg_list", id=tid, name=name, refresh="1"), li, True)
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_UNSORTED)
    xbmcplugin.addSortMethod(HANDLE, xbmcplugin.SORT_METHOD_LABEL)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False, updateListing=bool(p.get("refresh")))


# ----------------------------------------------------------------------------
# Phát video
# ----------------------------------------------------------------------------
def cache_enabled():
    return ADDON.getSetting("cache_enabled") != "false" and ADDON.getSetting("use_proxy") != "false"


def cache_gb():
    return max(1, _int_setting("cache_gb", 50))


def local_cache():
    path = (ADDON.getSetting("cache_path") or "").strip()
    root = xbmcvfs.translatePath(path) if path else os.path.join(PROFILE, "cache")
    return diskcache.DiskCache(root, cache_gb() * diskcache.GB, _int_setting("cache_days", 7))


def fully_cached(file_id):
    if not cache_enabled():
        return False
    try:
        return local_cache().complete(file_id)
    except (OSError, ValueError):
        return False


def cache_tag(file_id):
    """Nhãn cho biết phim đã có bao nhiêu trên máy."""
    if not cache_enabled():
        return ""
    try:
        frac = local_cache().progress(file_id)
    except Exception:  # noqa: BLE001
        return ""
    if frac >= 0.999:
        return "  [COLOR lime][đã có trên máy][/COLOR]"
    if frac >= 0.05:
        return "  [COLOR khaki][trên máy %d%%][/COLOR]" % int(frac * 100)
    return ""


def prefetch(p):
    try:
        r = tg_api("prefetch_start", id=p.get("id", ""), rk=p.get("rk", ""), name=p.get("name", ""))
    except TgError as e:
        error("Tải trước: %s" % e)
        return
    notify("Đang tải trước (%d%% đã có): %s" % (r.get("percent", 0), p.get("name") or p.get("id")), ms=5000)


def prefetch_list(p):
    if p.get("cancel"):
        if xbmcgui.Dialog().yesno(ADDON_NAME, "Dừng tải trước phim này?\n%s\n(Phần đã tải vẫn giữ trên máy)"
                                  % p.get("name", "")):
            try:
                tg_api("prefetch_cancel", id=p["cancel"])
            except TgError:
                pass
            xbmc.executebuiltin("Container.Refresh")
        return
    try:
        jobs = tg_api("prefetch_list", timeout=10).get("jobs", [])
    except TgError as e:
        error(str(e))
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return
    state = {"queued": "chờ", "running": "đang tải", "done": "xong", "error": "lỗi", "cancelled": "đã dừng"}
    for j in jobs:
        extra = " – %.1f MB/s" % (j["speed"] / 1048576.0) if j["state"] == "running" else ""
        if j["state"] == "error":
            extra = " – %s" % j.get("error", "")[:80]
        label = "%s  [COLOR khaki]%d%% %s%s[/COLOR]" % (j["name"], j["percent"], state.get(j["state"], ""), extra)
        li = xbmcgui.ListItem(label, offscreen=True)
        li.setArt({"icon": "DefaultVideo.png"})
        if j["state"] in ("done", "running") or j["percent"] > 0:
            li.setProperty("IsPlayable", "true")
            set_video_info(li, j["name"])
            li.addContextMenuItems([("Dừng tải trước", "RunPlugin(%s)" % url_for(
                action="prefetch_list", cancel=j["id"], name=j["name"]))])
            xbmcplugin.addDirectoryItem(HANDLE, url_for(action="play", id=j["id"], rk=j.get("rk", ""),
                                                        name=j["name"]), li, False)
        else:
            xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
    if not jobs:
        li = xbmcgui.ListItem("[I]Chưa tải trước phim nào. Chuột phải vào 1 tập → Tải trước vào máy[/I]",
                              offscreen=True)
        xbmcplugin.addDirectoryItem(HANDLE, "", li, False)
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def cache_clear():
    if not cache_enabled():
        notify("Bộ nhớ đệm đang tắt (Cài đặt → Bộ nhớ đệm).")
        return
    c = local_cache()
    used = c.used()
    if not xbmcgui.Dialog().yesno(ADDON_NAME, "Xoá toàn bộ bộ nhớ đệm trên máy (%s)?\n%s\n"
                                  "Phim đang phát (nếu có) được giữ lại. Phim trên Google Drive không bị ảnh hưởng."
                                  % (diskcache.gb(used), c.root)):
        return
    playing = ""
    try:
        if xbmc.Player().isPlaying():
            playing = xbmc.Player().getPlayingFile() or ""
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"/stream/([-\w]+)/", playing)
    if m:
        c._active[m.group(1)] = 1
    n = run_with_progress("Đang xoá bộ nhớ đệm...", c.clear)
    xbmcgui.Window(10000).setProperty("gdrivelink.cache_rescan", "1")
    notify("Đã xoá %d phim khỏi bộ nhớ đệm (giải phóng %s)" % (n, diskcache.gb(used - c.used())))
    xbmc.executebuiltin("Container.Refresh")


# ----------------------------------------------------------------------------
# Telegram (thử nghiệm) – mọi việc làm trong service, plugin chỉ gửi lệnh qua /api/
# ----------------------------------------------------------------------------
TG_USER = os.path.join(PROFILE, "tg_user.json")


class TgError(Exception):
    pass


def tg_api(action, timeout=90, **q):
    win = xbmcgui.Window(10000)
    port, token = win.getProperty("gdrivelink.proxy_port"), win.getProperty("gdrivelink.api_token")
    if not port or not token:
        raise TgError("Service của addon chưa chạy. Khởi động lại Kodi.")
    import urllib.request
    url = "http://127.0.0.1:%s/api/%s?%s" % (port, action, urllib.parse.urlencode(q))
    req = urllib.request.Request(url, headers={"X-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise TgError("Không gọi được service: %s" % e)
    if out.get("error"):
        raise TgError(out["error"])
    return out


def tg_user():
    try:
        with open(TG_USER) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def tg_configured():
    return bool(ADDON.getSetting("tg_api_id").strip() and ADDON.getSetting("tg_api_hash").strip())


def tg_login():
    if not tg_configured():
        xbmcgui.Dialog().ok(ADDON_NAME, "Cần api_id và api_hash của Telegram (1 lần):\n"
                            "1. Vào my.telegram.org trên trình duyệt, đăng nhập bằng số điện thoại.\n"
                            "2. Chọn API development tools → tạo app (tên tuỳ ý).\n"
                            "3. Chép api_id và api_hash vào Cài đặt → Telegram.")
        ADDON.openSettings()
        return False
    dlg = xbmcgui.Dialog()
    try:
        run_with_progress("Đang kết nối Telegram...", lambda: tg_api("tg_restart", timeout=120))
        st = tg_api("tg_status")
        if st.get("logged_in"):
            _save_tg_user(st)
            notify("Telegram đã đăng nhập: %s" % (st.get("name") or st.get("username")))
            return True
        way = dlg.select("Đăng nhập Telegram", [
            "Quét mã QR bằng app Telegram trên điện thoại (khuyên dùng)",
            "Nhập số điện thoại + mã xác nhận"])
        if way < 0:
            return False
        r = _tg_login_qr(dlg) if way == 0 else _tg_login_phone(dlg)
        if not r:
            return False
        if r.get("need_password"):
            pw = dlg.input("Tài khoản có mật khẩu 2 lớp – nhập mật khẩu", option=xbmcgui.ALPHANUM_HIDE_INPUT)
            if not pw:
                return False
            r = tg_api("tg_password", password=pw)
    except (TgError, gdrive.DriveError) as e:
        error("Đăng nhập Telegram lỗi: %s" % e)
        return False
    _save_tg_user(r)
    notify("Đã đăng nhập Telegram: %s" % (r.get("name") or r.get("username")))
    xbmc.executebuiltin("Container.Refresh")
    return True


def _tg_login_phone(dlg):
    phone = dlg.input("Số điện thoại Telegram (dạng +84912345678)")
    if not phone:
        return None
    phone = phone.replace(" ", "")
    if not phone.startswith("+"):
        phone = "+84" + phone.lstrip("0")
    sent = run_with_progress("Đang xin mã xác nhận...", lambda: tg_api("tg_send_code", phone=phone))
    code = ""
    for _ in range(4):
        if sent.get("email_setup"):
            dlg.ok(ADDON_NAME, "Telegram yêu cầu tài khoản có EMAIL ĐĂNG NHẬP trước khi đăng nhập ở thiết bị mới.\n"
                   "Hãy thêm email đăng nhập trong app Telegram chính thức (mục Quyền riêng tư và bảo mật),\n"
                   "rồi đăng nhập lại ở đây.")
            return None
        hint = "Telegram đã gửi mã %s." % sent.get("where", "")
        if sent.get("next"):
            hint += "\nKhông thấy mã? Bỏ trống rồi chọn Gửi lại → lần sau gửi bằng %s%s." % (
                sent["next"], (" (sau %d giây)" % sent["timeout"]) if sent.get("timeout") else "")
        else:
            hint += "\nKhông thấy mã? Bỏ trống rồi chọn Gửi lại."
        dlg.ok(ADDON_NAME, hint)
        numeric = sent.get("type") not in ("SentCodeTypeSmsWord", "SentCodeTypeSmsPhrase")
        code = dlg.input("Nhập mã Telegram (%s)" % sent.get("where", "")[:60],
                         type=xbmcgui.INPUT_NUMERIC if numeric else xbmcgui.INPUT_ALPHANUM)
        if code:
            break
        if not dlg.yesno(ADDON_NAME, "Chưa nhập mã. Xin Telegram gửi lại mã?", nolabel="Thôi", yeslabel="Gửi lại"):
            return None
        sent = run_with_progress("Đang xin gửi lại mã...", lambda: tg_api("tg_resend"))
    if not code:
        return None
    return tg_api("tg_sign_in", code=code)


class _QrWindow(xbmcgui.WindowDialog):
    """Cửa sổ hiện mã QR đăng nhập Telegram. Bấm Back/Esc để huỷ."""

    def __init__(self, bg):
        super(_QrWindow, self).__init__()
        self.closed = False
        self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, bg, colorDiffuse="EE000000"))
        self.title = xbmcgui.ControlLabel(140, 40, 1000, 40, "", font="font14", textColor="0xFFFFFFFF",
                                          alignment=0x00000002)
        self.addControl(self.title)
        self.img = xbmcgui.ControlImage(440, 100, 400, 400, "", aspectRatio=2)
        self.addControl(self.img)
        self.help = xbmcgui.ControlTextBox(140, 520, 1000, 190, font="font13", textColor="0xFFDDDDDD")
        self.addControl(self.help)

    def update(self, image, title, text):
        self.img.setImage(image, False)
        self.title.setLabel(title)
        self.help.setText(text)

    def onAction(self, action):
        if action.getId() in (9, 10, 13, 92, 110):  # back / esc / stop
            self.closed = True
            self.close()


QR_HELP = ("Trên điện thoại: mở Telegram → Cài đặt → Thiết bị → Liên kết thiết bị máy tính "
           "(có bản ghi là Thêm thiết bị / Link Desktop Device) → quét mã này.\n"
           "Mã tự đổi khoảng 30 giây một lần. Bấm Back để huỷ.")


def _tg_login_qr(dlg):
    bg = os.path.join(PROFILE, "tg_qr_bg.png")
    if not os.path.exists(bg):
        _solid_png(bg)
    win = _QrWindow(bg)
    monitor = xbmc.Monitor()
    deadline = time.time() + 180
    try:
        r = tg_api("tg_qr_start")
        if r.get("state") == "ok":
            return r
        win.update(r["image"], "Quét mã QR để đăng nhập Telegram", QR_HELP)
        win.show()
        n = 1
        while not win.closed and time.time() < deadline:
            if monitor.waitForAbort(1):
                break
            st = tg_api("tg_qr_poll", timeout=15)
            state = st.get("state")
            if state == "ok":
                return st
            if state == "need_password":
                return {"need_password": True}
            if state == "error":
                raise TgError(st.get("error") or "lỗi không rõ")
            if state == "expired":
                n += 1
                r = tg_api("tg_qr_start")
                if r.get("state") == "ok":
                    return r
                win.update(r["image"], "Quét mã QR để đăng nhập Telegram (mã mới #%d)" % n, QR_HELP)
        if not win.closed:
            dlg.ok(ADDON_NAME, "Hết 3 phút chờ mà chưa quét mã. Thử lại khi sẵn sàng.")
        return None
    finally:
        try:
            win.close()
        except Exception:  # noqa: BLE001
            pass
        del win
        try:
            tg_api("tg_qr_cancel", timeout=10)
        except TgError:
            pass


def _solid_png(path):
    """Ảnh PNG 8x8 màu trắng (làm nền, tô màu bằng colorDiffuse)."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * 8 for _ in range(8))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    if not os.path.isdir(PROFILE):
        os.makedirs(PROFILE)
    with open(path, "wb") as f:
        f.write(png)


def _save_tg_user(st):
    if not os.path.isdir(PROFILE):
        os.makedirs(PROFILE)
    with open(TG_USER, "w") as f:
        json.dump({k: st.get(k, "") for k in ("name", "username", "phone")}, f)


def tg_logout():
    if not xbmcgui.Dialog().yesno(ADDON_NAME, "Đăng xuất Telegram khỏi addon?"):
        return
    try:
        tg_api("tg_logout")
    except TgError as e:
        xbmc.log("[%s] tg logout: %s" % (ADDON_NAME, e), xbmc.LOGWARNING)
    try:
        os.remove(TG_USER)
    except OSError:
        pass
    notify("Đã đăng xuất Telegram")
    xbmc.executebuiltin("Container.Refresh")


def tg_ready():
    """True nếu dùng được Telegram (hỏi đăng nhập nếu chưa)."""
    if tg_user():
        return True
    if xbmcgui.Dialog().yesno(ADDON_NAME, "Link Telegram cần đăng nhập tài khoản Telegram của bạn (1 lần).\n"
                              "Đăng nhập ngay?", nolabel="Để sau", yeslabel="Đăng nhập"):
        return tg_login()
    return False


def proxy_url(file_id, rk, name, auth=False):
    """Link qua proxy nội bộ (service.py). Trả về None nếu proxy không chạy."""
    if ADDON.getSetting("use_proxy") == "false":
        return None
    port = xbmcgui.Window(10000).getProperty("gdrivelink.proxy_port")
    if not port:
        xbmc.log("[%s] proxy chưa chạy, phát trực tiếp" % ADDON_NAME, xbmc.LOGWARNING)
        return None
    ext = gdrive.ext_of(name or "") or "mkv"
    params = {}
    if rk:
        params["rk"] = rk
    if auth:
        params["a"] = "1"
    elif name:
        params["n"] = name  # để service biết tên phim nếu phải tự tạo bản sao
    q = "?" + urllib.parse.urlencode(params) if params else ""
    return "http://127.0.0.1:%s/stream/%s/video.%s%s" % (port, file_id, ext, q)


_CLIENT = {}


def get_oauth():
    return gauth.OAuth(os.path.join(PROFILE, "token.json"),
                       _CLIENT.get("id") or ADDON.getSetting("client_id"),
                       _CLIENT.get("secret") or ADDON.getSetting("client_secret"))


def fresh_token(oa):
    """access token; nếu phiên đã hết hạn (7 ngày ở chế độ Testing) thì hỏi đăng nhập lại ngay."""
    try:
        return oa.access_token()
    except gauth.AuthExpired:
        if _TOKEN_CACHE.get("declined"):
            raise
        if xbmcgui.Dialog().yesno(ADDON_NAME, "Phiên đăng nhập Google đã hết hạn (Google giới hạn 7 ngày "
                                  "cho app ở chế độ Testing).\nĐăng nhập lại ngay? Chỉ mất vài giây.",
                                  nolabel="Để sau", yeslabel="Đăng nhập lại"):
            if login(refresh_list=False):
                return get_oauth().access_token()
        _TOKEN_CACHE["declined"] = True
        raise


def import_client():
    """Chọn file client_secret_....json tải từ Google Cloud → tự điền Client ID/secret."""
    path = xbmcgui.Dialog().browse(1, "Chọn file client_secret...json (tải từ Google Cloud)", "files", ".json")
    if not path:
        xbmc.log("[%s] chưa chọn file client_secret.json" % ADDON_NAME, xbmc.LOGINFO)
        return False
    try:
        f = xbmcvfs.File(path)
        raw = f.read()
        f.close()
        data = json.loads(raw if isinstance(raw, str) else raw.decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        error("Không đọc được file JSON: %s" % e)
        return False
    info = data.get("installed")
    if not info:
        error("File này không phải OAuth client loại 'Desktop app'.\n"
              "Trong Google Cloud hãy tạo client với Application type = Desktop app rồi tải JSON.")
        return False
    cid, sec = info.get("client_id", ""), info.get("client_secret", "")
    if not (cid and sec):
        error("File JSON thiếu client_id / client_secret.")
        return False
    ADDON.setSetting("client_id", cid)
    ADDON.setSetting("client_secret", sec)
    _CLIENT.update(id=cid, secret=sec)
    notify("Đã nhập OAuth client.")
    xbmc.log("[%s] đã nhập OAuth client từ %s" % (ADDON_NAME, os.path.basename(path)), xbmc.LOGINFO)
    return True


def copy_mode_always():
    return ADDON.getSetting("copy_mode") == "1"


def _int_setting(key, default):
    try:
        return int(float(ADDON.getSetting(key) or default))
    except ValueError:
        return default


def limit_bytes():
    return max(1, _int_setting("copy_limit_gb", 500)) * cleanup.GB


def keep_days():
    return _int_setting("copy_days", 7) if ADDON.getSetting("auto_clean") != "false" else 0


def forget_deleted(deleted_ids):
    deleted_ids = set(deleted_ids)
    for c in COPIES.load():
        if c.get("copy_id") in deleted_ids:
            COPIES.remove(c["id"])


def run_with_progress(message, fn):
    """Chạy fn() trong luồng phụ, hiện hộp chờ. Trả về kết quả hoặc ném lại lỗi."""
    import threading
    box = {}

    def work():
        try:
            box["value"] = fn()
        except Exception as e:  # noqa: BLE001
            box["error"] = e

    t = threading.Thread(target=work)
    t.daemon = True
    t.start()
    dlg = xbmcgui.DialogProgress()
    dlg.create(ADDON_NAME, message)
    monitor = xbmc.Monitor()
    waited = 0
    while t.is_alive():
        if dlg.iscanceled():
            dlg.close()
            raise gdrive.DriveError("Đã huỷ chờ. (Google có thể vẫn đang tạo bản sao; "
                                    "bấm xem lại sau ít phút.)")
        waited += 1
        dlg.update(min(95, waited), message)
        if monitor.waitForAbort(0.5):
            break
    dlg.close()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def make_copy(oa, file_id, rk, name):
    """Sao đúng phim đang bấm xem vào thư mục riêng trong My Drive."""
    xbmc.log("[%s] bắt đầu tạo bản sao cho %s (%s)" % (ADDON_NAME, name or file_id, file_id), xbmc.LOGINFO)
    token = fresh_token(oa)
    folder_name = (ADDON.getSetting("copy_folder") or "GDrive Link Player").strip()
    limit = limit_bytes()
    incoming = int(gdrive.get_metadata(file_id, rk, api_key()).get("size") or 0)
    if incoming > limit:
        raise gdrive.DriveError("Phim này (%s) lớn hơn giới hạn bản sao %s trong Cài đặt."
                                % (gdrive.human_size(incoming), cleanup.human_gb(limit)))
    result = {}

    def work():
        # Dọn trước: bản sao quá hạn + bản cũ nhất nếu thêm phim này sẽ vượt giới hạn.
        n, freed, total, deleted = cleanup.run(gdrive, token, folder_name, keep_days(), limit,
                                               incoming=incoming, log=lambda m: xbmc.log(
                                                   "[%s] %s" % (ADDON_NAME, m), xbmc.LOGINFO))
        result.update(n=n, freed=freed, deleted=deleted)
        folder_id = gdrive.ensure_folder(token, folder_name)
        xbmc.log("[%s] tạo bản sao: gọi files.copy %s -> thư mục %s" % (ADDON_NAME, file_id, folder_id), xbmc.LOGINFO)
        try:
            return gdrive.copy_file(token, file_id, rk, name or file_id, folder_id)
        except gdrive.QuotaError as e:
            xbmc.log("[%s] Google TỪ CHỐI tạo bản sao (files.copy): %s" % (ADDON_NAME, e), xbmc.LOGWARNING)
            raise gdrive.QuotaError(
                "Google từ chối tạo bản sao vì phim này đang bị khoá tải (quota).\n"
                "Thử lại sau (thường tối đa 24 giờ), hoặc mở link trên trình duyệt web → "
                "chuột phải → Tạo bản sao.")

    info = run_with_progress("Đang tạo bản sao vào Drive của bạn:\n%s\nFile lớn có thể mất một lúc." % (name or file_id), work)
    if result.get("n"):
        forget_deleted(result["deleted"])
        notify("Đã dọn %d bản sao cũ (giải phóng %s)" % (result["n"], gdrive.human_size(result["freed"])))
    COPIES.add({"id": file_id, "kind": "file", "rk": rk, "copy_id": info["id"], "created": int(time.time()),
                "name": info.get("name") or name or file_id, "size": int(info.get("size") or incoming or 0)})
    xbmc.log("[%s] đã tạo bản sao %s -> %s" % (ADDON_NAME, file_id, info["id"]), xbmc.LOGINFO)
    notify("Đã sao vào Drive của bạn: %s" % (name or file_id))
    return {"id": info["id"], "rk": "", "auth": True, "mode": "new_copy"}


def resolve_source(file_id, rk, name):
    """Quyết định phát từ đâu: bản sao có sẵn, bản gốc, hay tạo bản sao mới.

    Trả về dict {id, rk, auth, url, headers}. Ném DriveError (đã có lời giải thích).
    """
    if fully_cached(file_id) and proxy_url(file_id, rk, name):
        # Cả phim đã nằm trên máy: không cần hỏi Google, phát được kể cả khi bị khoá tải.
        return {"id": file_id, "rk": rk, "auth": False, "mode": "cache"}
    oa = get_oauth()
    logged = oa.configured() and oa.logged_in()
    try:
        if logged:
            c = COPIES.get(file_id)
            if c and c.get("copy_id"):
                if gdrive.file_alive(fresh_token(oa), c["copy_id"]):
                    return {"id": c["copy_id"], "rk": "", "auth": True, "mode": "copy"}
                COPIES.remove(file_id)  # bản sao đã bị xoá trên Drive
            if copy_mode_always():
                return make_copy(oa, file_id, rk, name)
    except gauth.AuthError as e:
        notify("Google: %s" % e, xbmcgui.NOTIFICATION_WARNING, 8000)
        logged = False

    hit = QUOTA.get(file_id)
    if hit and time.time() - hit.get("added", 0) < 86400:
        xbmc.log("[%s] %s vừa bị khoá tải (đã ghi nhận) → bỏ qua bản gốc" % (ADDON_NAME, file_id), xbmc.LOGINFO)
        if logged:
            return make_copy(oa, file_id, rk, name)
        raise gdrive.QuotaError("File đang bị Google khoá tải vì quá nhiều người tải (quota). "
                                "Đăng nhập Google để addon tự tạo bản sao.")

    key = api_key() if use_api() else ""
    quota = None
    if key:
        # Kiểm tra API key trước (chỉ đọc thông tin file, không tải); lỗi thì báo rõ lý do.
        try:
            gdrive.check_api(file_id, rk, key)
        except gdrive.QuotaError as e:
            quota = e
        except gdrive.DriveError as e:
            xbmc.log("[%s] Drive API lỗi: %s" % (ADDON_NAME, e), xbmc.LOGWARNING)
            notify("Drive API lỗi: %s → phát qua đường dự phòng" % e, xbmcgui.NOTIFICATION_WARNING, 8000)
            key = ""
    via = "account" if key.startswith("Bearer ") else ("apikey" if key else "public")
    if quota is None and proxy_url(file_id, rk, name):
        # 1.4: không đọc thử trước nữa (đỡ 1 lượt tải). Nếu bị khoá, proxy sẽ báo
        # và service tự tạo bản sao (đã đăng nhập) hoặc thông báo.
        return {"id": file_id, "rk": rk, "auth": False, "mode": "original", "via": via}
    try:
        if quota is not None:
            raise quota
        url, headers = gdrive.probe(file_id, rk, key)
        return {"id": file_id, "rk": rk, "auth": False, "url": url, "headers": headers, "mode": "original", "via": via}
    except gdrive.QuotaError as e:
        xbmc.log("[%s] %s bị khoá tải: %s" % (ADDON_NAME, file_id, e), xbmc.LOGWARNING)
        QUOTA.add({"id": file_id})
        if logged:
            return make_copy(oa, file_id, rk, name)
        if xbmcgui.Dialog().yesno(
                ADDON_NAME,
                "Phim này đang bị Google khoá tải vì quá nhiều người tải.\n"
                "Đăng nhập Google để addon sao phim này vào Drive của bạn rồi phát?",
                nolabel="Để sau", yeslabel="Đăng nhập"):
            if login():
                return make_copy(get_oauth(), file_id, rk, name)
        raise


def build_play_item(src, name, sub_id="", sub_rk="", sub_ext=""):
    if src.get("auth"):
        path = proxy_url(src["id"], "", name, auth=True)
        if not path:  # không có proxy: gắn token thẳng (hết hạn sau ~1 giờ)
            path = gdrive.kodi_url(*gdrive.stream_url_authed(src["id"], get_oauth().access_token()))
    else:
        path = proxy_url(src["id"], src.get("rk", ""), name) or gdrive.kodi_url(src["url"], src["headers"])
    li = xbmcgui.ListItem(name or src["id"], path=path, offscreen=True)
    set_video_info(li, name or src["id"])
    mime = gdrive.MIME_BY_EXT.get(gdrive.ext_of(name or ""))
    if mime:
        li.setMimeType(mime)
        li.setContentLookup(False)  # bỏ bước Kodi dò HEAD, vào phim nhanh hơn
    if sub_id:
        try:
            sub_dir = os.path.join(PROFILE, "subs")
            if not os.path.isdir(sub_dir):
                os.makedirs(sub_dir)
            base = re.sub(r'[\\/:*?"<>|]', "_", (name or src["id"]).rsplit(".", 1)[0])
            spath = os.path.join(sub_dir, "%s.%s" % (base, sub_ext or "srt"))
            gdrive.download_small(sub_id, sub_rk, api_key(), use_api(), spath)
            li.setSubtitles([spath])
        except Exception as e:  # phụ đề lỗi không được làm hỏng việc xem phim
            xbmc.log("[%s] subtitle failed: %s" % (ADDON_NAME, e), xbmc.LOGWARNING)
    return li


MODE_TEXT = {
    "original": "Phát bản gốc",
    "copy": "Phát bản sao trong Drive của bạn",
    "new_copy": "Phát bản sao vừa tạo trong Drive của bạn",
    "cache": "Phát từ bộ nhớ đệm trên máy (không tải lại từ Google)",
    "telegram": "Phát từ Telegram (thử nghiệm)",
}
VIA_TEXT = {"account": "qua tài khoản Google", "apikey": "qua API key", "public": "không đăng nhập"}


def describe(src):
    text = MODE_TEXT.get(src.get("mode"), "Phát")
    if src.get("mode") == "original":
        text += " (%s)" % VIA_TEXT.get(src.get("via"), "")
    return text


def prepare(file_id, rk, name, sub_id="", sub_rk="", sub_ext=""):
    """Trả về ListItem để phát, hoặc None (đã báo lỗi cho người dùng)."""
    try:
        if file_id.startswith("tg_"):
            if not proxy_url(file_id, "", name):
                raise gdrive.DriveError("Link Telegram cần bật 'Phát qua proxy nội bộ' (Cài đặt → Nâng cao).")
            src = {"id": file_id, "rk": "", "auth": False, "mode": "telegram"}
        else:
            src = resolve_source(file_id, rk, name)
        text = describe(src)
        xbmc.log("[%s] %s: %s [%s]" % (ADDON_NAME, text, name or file_id, src["id"]), xbmc.LOGINFO)
        notify(text, ms=3000)
        return build_play_item(src, name, sub_id, sub_rk, sub_ext)
    except (gdrive.DriveError, gauth.AuthError) as e:
        error(str(e))
    except Exception as e:  # noqa: BLE001
        import traceback
        xbmc.log("[%s] lỗi phát: %s" % (ADDON_NAME, traceback.format_exc()), xbmc.LOGERROR)
        error("Lỗi không mong muốn: %s" % e)
    return None


def copy_play(p):
    """Gọi từ service khi bản gốc bị khoá giữa chừng: tạo bản sao rồi phát lại."""
    file_id, rk, name = p.get("id"), p.get("rk", ""), p.get("name", "")
    QUOTA.add({"id": file_id})
    oa = get_oauth()
    if not (oa.configured() and oa.logged_in()):
        return
    xbmc.sleep(800)  # chờ Kodi đóng hộp lỗi phát
    li = prepare(file_id, rk, name)
    if li is not None:
        xbmc.Player().play(li.getPath(), li)


def play(p):
    li = prepare(p.get("id"), p.get("rk", ""), p.get("name", ""),
                 p.get("sub", ""), p.get("subrk", ""), p.get("subext", ""))
    if li is None:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return
    xbmcplugin.setResolvedUrl(HANDLE, True, li)


# ----------------------------------------------------------------------------
# Tài khoản Google & bản sao
# ----------------------------------------------------------------------------
def login(refresh_list=True):
    oa = get_oauth()
    if not oa.configured():
        xbmcgui.Dialog().ok(ADDON_NAME, "Bước 1 lần duy nhất: chọn file client_secret...json bạn đã tải "
                            "từ Google Cloud (OAuth client loại Desktop app – xem README).")
        if not import_client():
            return False
        oa = get_oauth()
    import secrets
    verifier, challenge = gauth.pkce_pair()
    state = secrets.token_urlsafe(16)
    srv = gauth.LoopbackServer(state)
    redirect = "http://127.0.0.1:%d" % srv.port
    url = oa.auth_url(redirect, state, challenge)
    opened = False
    try:
        import webbrowser
        opened = bool(webbrowser.open(url))
    except Exception:  # noqa: BLE001
        opened = False
    msg = ("Trình duyệt đã mở trang đăng nhập Google. Chọn tài khoản và bấm Cho phép, rồi quay lại đây."
           if opened else "Không tự mở được trình duyệt. Bấm Huỷ để xem link đăng nhập.")
    dlg = xbmcgui.DialogProgress()
    dlg.create(ADDON_NAME, msg)
    monitor = xbmc.Monitor()
    for i in range(600):  # tối đa 5 phút
        if srv.result or dlg.iscanceled() or monitor.waitForAbort(0.5):
            break
        dlg.update(int(i / 6), msg)
    dlg.close()
    srv.close()
    if srv.result.get("error"):
        error("Bạn đã từ chối quyền truy cập Google Drive.")
        return False
    code = srv.result.get("code")
    if not code:
        xbmc.log("[%s] đăng nhập: chưa nhận được mã từ trình duyệt" % ADDON_NAME, xbmc.LOGINFO)
        if not xbmcgui.Dialog().yesno(ADDON_NAME, "Chưa nhận được xác nhận. Đăng nhập trên thiết bị khác "
                                      "rồi dán lại địa chỉ trang lỗi 127.0.0.1?", nolabel="Huỷ", yeslabel="Nhập tay"):
            return False
        xbmcgui.Dialog().textviewer("Mở link này trên trình duyệt", url)
        code = gauth.code_from_text(xbmcgui.Dialog().input(
            "Dán địa chỉ trang 127.0.0.1... sau khi bấm Cho phép (hoặc mã code)"))
        if not code:
            return False
    try:
        oa.exchange(code, redirect, verifier)
        email = gdrive.about_email(oa.access_token())
        oa.set_email(email)
    except (gauth.AuthError, gdrive.DriveError) as e:
        error("Đăng nhập thất bại: %s" % e)
        return False
    notify("Đã đăng nhập Google: %s" % email)
    xbmc.log("[%s] đã đăng nhập Google: %s" % (ADDON_NAME, email), xbmc.LOGINFO)
    _TOKEN_CACHE.pop("declined", None)
    if refresh_list:
        xbmc.executebuiltin("Container.Refresh")
    return True


def logout():
    oa = get_oauth()
    if not oa.logged_in():
        notify("Chưa đăng nhập Google.")
        return
    if xbmcgui.Dialog().yesno(ADDON_NAME, "Đăng xuất Google %s?\n(Các bản sao vẫn còn trong Drive của bạn.)"
                              % oa.email()):
        oa.logout()
        notify("Đã đăng xuất Google.")
        xbmc.executebuiltin("Container.Refresh")


def show_copies():
    items = COPIES.load()
    total = sum(int(i.get("size") or 0) for i in items)
    xbmcplugin.setPluginCategory(HANDLE, "Bản sao – %s / %s" % (gdrive.human_size(total) or "0 B",
                                                              cleanup.human_gb(limit_bytes())))
    days = keep_days()
    head = xbmcgui.ListItem("[COLOR yellow]Dọn dẹp ngay[/COLOR] [COLOR gray](%s, tối đa %s)[/COLOR]" % (
        "giữ %d ngày" % days if days else "không giới hạn ngày", cleanup.human_gb(limit_bytes())), offscreen=True)
    xbmcplugin.addDirectoryItem(HANDLE, url_for(action="cleanup"), head, False)
    if not items:
        xbmcplugin.addDirectoryItem(HANDLE, "", xbmcgui.ListItem("[I]Chưa có bản sao nào[/I]", offscreen=True), False)
    for c in items:
        age = ""
        if c.get("created"):
            age = "%d ngày" % int((time.time() - c["created"]) // 86400)
        extra = " · ".join(t for t in (gdrive.human_size(c["size"]) if c.get("size") else "", age) if t)
        label = c.get("name", c["id"]) + ("  [COLOR gray]%s[/COLOR]" % extra if extra else "")
        li = xbmcgui.ListItem(label, offscreen=True)
        li.setArt({"icon": "DefaultVideo.png", "thumb": "DefaultVideo.png"})
        set_video_info(li, c.get("name", c["id"]))
        li.setProperty("IsPlayable", "true")
        li.addContextMenuItems([("Xoá vĩnh viễn bản sao khỏi Drive",
                                 "RunPlugin(%s)" % url_for(action="copy_delete", id=c["id"]))])
        xbmcplugin.addDirectoryItem(HANDLE, url_for(action="play", id=c["id"], rk=c.get("rk", ""),
                                                    name=c.get("name", "")), li, False)
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def run_cleanup():
    oa = get_oauth()
    if not oa.logged_in():
        notify("Chưa đăng nhập Google.")
        return
    folder_name = (ADDON.getSetting("copy_folder") or "GDrive Link Player").strip()
    try:
        token = oa.access_token()
        n, freed, total, deleted = run_with_progress(
            "Đang dọn bản sao trong thư mục '%s'..." % folder_name,
            lambda: cleanup.run(gdrive, token, folder_name, keep_days(), limit_bytes(),
                                log=lambda m: xbmc.log("[%s] %s" % (ADDON_NAME, m), xbmc.LOGINFO)))
    except (gdrive.DriveError, gauth.AuthError) as e:
        error("Dọn dẹp lỗi: %s" % e)
        return
    forget_deleted(deleted)
    xbmcgui.Dialog().ok(ADDON_NAME, "Đã xoá %d bản sao, giải phóng %s.\nĐang dùng: %s / %s."
                        % (n, gdrive.human_size(freed) or "0 B", gdrive.human_size(total) or "0 B",
                           cleanup.human_gb(limit_bytes())))
    xbmc.executebuiltin("Container.Refresh")


def copy_delete(p):
    c = COPIES.get(p["id"])
    if not c:
        return
    if not xbmcgui.Dialog().yesno(ADDON_NAME, "Xoá VĨNH VIỄN bản sao này khỏi Google Drive của bạn?\n%s\n"
                                  "(Không khôi phục được. File gốc không bị ảnh hưởng.)" % c.get("name", "")):
        return
    try:
        gdrive.delete_file(get_oauth().access_token(), c["copy_id"])
    except (gdrive.DriveError, gauth.AuthError) as e:
        if "404" not in str(e) and "Không tìm thấy" not in str(e):
            error("Không xoá được: %s" % e)
            return
    COPIES.remove(p["id"])
    notify("Đã xoá bản sao: %s" % c.get("name", ""))
    xbmc.executebuiltin("Container.Refresh")


# ----------------------------------------------------------------------------
# Hành động
# ----------------------------------------------------------------------------
def guess_name(link):
    meta = gdrive.get_metadata(link["id"], link["rk"], api_key())
    if meta.get("name"):
        return meta["name"]
    return ("Thư mục " if link["kind"] == "folder" else "Phim ") + link["id"][:8]


def ensure_addon(src):
    """Fshare cần VietmediaF, torrent cần Elementum. Trả về True nếu dùng được."""
    need = links.NEEDS_ADDON.get(src)
    if not need:
        return True
    addon_id, label = need
    if xbmc.getCondVisibility("System.HasAddon(%s)" % addon_id):
        return True
    if src == "torrent":
        if xbmcgui.Dialog().yesno(ADDON_NAME, "Link torrent cần addon Elementum để phát, máy chưa cài.\n"
                                  "Cài Elementum ngay? (lấy từ repository Elementum đã có trên máy)",
                                  nolabel="Để sau", yeslabel="Cài ngay"):
            xbmc.executebuiltin("InstallAddon(%s)" % addon_id)
    else:
        xbmcgui.Dialog().ok(ADDON_NAME, "Link Fshare được phát qua addon VietmediaF (dùng tài khoản Fshare "
                            "bạn đăng nhập trong VietmediaF), nhưng máy chưa cài VietmediaF.")
    xbmc.log("[%s] thiếu addon %s cho link %s" % (ADDON_NAME, addon_id, src), xbmc.LOGWARNING)
    return False


def open_link():
    text = xbmcgui.Dialog().input("Dán link Google Drive, Fshare, Telegram (video / thread / nhóm), magnet, .torrent")
    if not text:
        return
    link = links.parse_any(text)
    if not link:
        error("Link không hợp lệ. Hỗ trợ:\n"
              "drive.google.com/file/d/… hoặc /drive/folders/…\n"
              "fshare.vn/file/… hoặc fshare.vn/folder/…\n"
              "t.me/nhom, t.me/nhom/<thread>, t.me/nhom/<thread>/<video>, t.me/c/…\n"
              "magnet:?xt=urn:btih:… hoặc link .torrent")
        return
    src = link["src"]
    if not ensure_addon(src):
        return
    if src == "telegram":
        if not tg_ready():
            return
        try:
            info = run_with_progress("Đang đọc link Telegram...", lambda: tg_api("tg_resolve", link=text))
        except (TgError, gdrive.DriveError) as e:
            error("Telegram: %s" % e)
            return
        if info.get("kind") in ("thread", "chat"):
            link.update(kind="folder", id=tg.thread_id(info["peer"], info.get("topic") or 0),
                        name=info.get("title") or link["name"])
            xbmc.log("[%s] Telegram thread %s: %s" % (ADDON_NAME, link["id"], link["name"]), xbmc.LOGINFO)
        else:
            link["name"] = info.get("name") or link["name"]
            link["id"] = info.get("id") or link["id"]
            xbmc.log("[%s] Telegram %s: %s (%s)" % (ADDON_NAME, info.get("id"), link["name"],
                                                    gdrive.human_size(info.get("size"))), xbmc.LOGINFO)
    name = guess_name(link) if src == "gdrive" else link["name"]

    if xbmcgui.Dialog().yesno(ADDON_NAME, "Lưu link này vào danh sách để xem lại?",
                              nolabel="Không, chỉ xem", yeslabel="Lưu"):
        name = xbmcgui.Dialog().input("Tên hiển thị", defaultt=name) or name
        entry = {"id": link["id"], "kind": link["kind"], "rk": link["rk"], "name": name, "link": text}
        if src != "gdrive":
            entry.update(src=src, url=link["url"])
        SAVED.add(entry)
        notify("Đã lưu: %s" % name)

    ext = links.external_url(link)
    if ext:
        xbmc.log("[%s] chuyển link %s sang %s: %s" % (ADDON_NAME, src, links.NEEDS_ADDON[src][1], name),
                 xbmc.LOGINFO)
        if link["kind"] == "folder":
            xbmc.executebuiltin("Container.Update(%s)" % ext)
        else:
            notify("Phát qua %s" % links.NEEDS_ADDON[src][1], ms=3000)
            xbmc.executebuiltin("PlayMedia(%s)" % ext)
        return
    if link["kind"] == "folder" and src == "telegram":
        xbmc.executebuiltin("Container.Update(%s)" % url_for(action="tg_list", id=link["id"], name=name))
    elif link["kind"] == "folder":
        xbmc.executebuiltin("Container.Update(%s)" % url_for(action="folder", id=link["id"], rk=link["rk"], name=name))
    else:
        li = prepare(link["id"], link["rk"], name)  # Telegram cũng đi đường này (qua proxy)
        if li is not None:
            xbmc.Player().play(li.getPath(), li)


def save_to(key, p, label):
    entry = {"id": p["id"], "kind": p.get("kind", "file"), "rk": p.get("rk", ""),
             "name": p.get("name") or p["id"]}
    if p.get("src") and p["src"] != "gdrive":
        entry.update(src=p["src"], url=p.get("url", ""))
    is_new = STORES[key].add(entry)
    notify(("Đã thêm vào %s: %s" if is_new else "Đã có trong %s: %s") % (label, entry["name"]))
    xbmc.executebuiltin("Container.Refresh")


def remove(p):
    store = STORES.get(p.get("store"))
    if store and xbmcgui.Dialog().yesno(ADDON_NAME, "Xoá mục này khỏi danh sách?"):
        store.remove(p["id"])
        xbmc.executebuiltin("Container.Refresh")


def rename(p):
    store = STORES.get(p.get("store"))
    if not store:
        return
    current = next((i.get("name", "") for i in store.load() if i.get("id") == p["id"]), "")
    new = xbmcgui.Dialog().input("Tên mới", defaultt=current)
    if new:
        store.rename(p["id"], new)
        xbmc.executebuiltin("Container.Refresh")


def router(p):
    a = p.get("action")
    if not a:
        root()
    elif a == "open_link":
        open_link()
    elif a == "saved":
        show_store("saved")
    elif a == "favs":
        show_store("favs")
    elif a == "folder":
        show_folder(p["id"], p.get("rk", ""), p.get("name", ""))
    elif a == "play":
        play(p)
    elif a == "save":
        save_to("saved", p, "danh sách")
    elif a == "fav_add":
        save_to("favs", p, "Yêu thích")
    elif a == "remove":
        remove(p)
    elif a == "rename":
        rename(p)
    elif a == "settings":
        ADDON.openSettings()
    elif a == "login":
        login()
    elif a == "logout":
        logout()
    elif a == "copies":
        show_copies()
    elif a == "copy_delete":
        copy_delete(p)
    elif a == "cleanup":
        run_cleanup()
    elif a == "copy_play":
        copy_play(p)
    elif a == "cache_clear":
        cache_clear()
    elif a == "tg_login":
        tg_login()
    elif a == "tg_list":
        show_tg_list(p)
    elif a == "prefetch":
        prefetch(p)
    elif a == "prefetch_list":
        prefetch_list(p)
    elif a == "tg_logout":
        tg_logout()
    elif a == "import_client":
        if import_client() and xbmcgui.Dialog().yesno(ADDON_NAME, "Đăng nhập Google ngay?"):
            login()


if __name__ == "__main__":
    router(PARAMS)
