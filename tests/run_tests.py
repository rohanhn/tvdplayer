"""Chạy addon với các module xbmc giả lập để kiểm tra các luồng chính."""
import importlib
import json
import os
import sys
import tempfile
import types

ADDON_DIR = sys.argv[1]
sys.path.insert(0, ADDON_DIR)
TMP = tempfile.mkdtemp()
LOG = []
INPUTS = []      # hàng đợi trả lời cho Dialog().input
YESNO = []       # hàng đợi trả lời cho Dialog().yesno
SETTINGS = {"api_key": "", "use_api": "true", "subtitles": "true"}


def mod(name):
    m = types.ModuleType(name)
    sys.modules[name] = m
    return m


xbmc = mod("xbmc")
xbmc.LOGWARNING = 2
xbmc.LOGERROR = 3
xbmc.LOGINFO = 1
xbmc.log = lambda m, l=0: LOG.append(("log", m))
xbmc.executebuiltin = lambda c: LOG.append(("builtin", c))
INSTALLED = {"plugin.video.vietmediaF"}
xbmc.getCondVisibility = lambda c: any(a in c for a in INSTALLED)


class Player:
    def play(self, path, li=None):
        LOG.append(("player", path, li.label if li else None))


xbmc.Player = Player


class Monitor:
    def waitForAbort(self, t=0): return False
    def abortRequested(self): return False


xbmc.Monitor = Monitor

xbmcaddon = mod("xbmcaddon")


class Addon:
    def getAddonInfo(self, k):
        return {"name": "TVDPlayer", "profile": TMP}[k]

    def setSetting(self, k, v):
        SETTINGS[k] = v

    def getSetting(self, k):
        return SETTINGS.get(k, "")

    def openSettings(self):
        LOG.append(("settings",))


xbmcaddon.Addon = Addon

xbmcgui = mod("xbmcgui")
xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING = "info", "warn"


class ListItem:
    def __init__(self, label="", path="", offscreen=False):
        self.label, self.path, self.props, self.menu, self.subs = label, path, {}, [], []
        self.mime = None

    def setArt(self, a): pass
    def setInfo(self, t, i): self.info = i
    def setProperty(self, k, v): self.props[k] = v
    def addContextMenuItems(self, m): self.menu = m
    def setMimeType(self, m): self.mime = m
    def setContentLookup(self, b): pass
    def setSubtitles(self, s): self.subs = s
    def getPath(self): return self.path


xbmcgui.ListItem = ListItem
WINPROPS = {}


class Window:
    def __init__(self, wid): pass
    def getProperty(self, k): return WINPROPS.get(k, "")


xbmcgui.Window = Window
class _WD:
    def __init__(self, *a, **k): pass
xbmcgui.WindowDialog = _WD


class Dialog:
    def notification(self, h, m, i=None, t=0): LOG.append(("notify", m))
    def ok(self, h, m): LOG.append(("ok", m))
    def input(self, h, defaultt=""): return INPUTS.pop(0) if INPUTS else defaultt
    def yesno(self, h, m, nolabel="", yeslabel=""): return YESNO.pop(0) if YESNO else False


Dialog.textviewer = lambda self, h, t: LOG.append(("textviewer", t))
BROWSE = []
Dialog.browse = lambda self, t, h, sh, mask='': BROWSE.pop(0) if BROWSE else ''
xbmcgui.Dialog = Dialog


class DialogProgress:
    def create(self, h, m=""): LOG.append(("progress", m))
    def update(self, p, m=""): pass
    def iscanceled(self): return False
    def close(self): pass


xbmcgui.DialogProgress = DialogProgress

xbmcplugin = mod("xbmcplugin")
DIR = []
xbmcplugin.SORT_METHOD_UNSORTED = xbmcplugin.SORT_METHOD_LABEL = 0
xbmcplugin.addDirectoryItem = lambda h, u, li, f=False: DIR.append((u, li, f))
xbmcplugin.endOfDirectory = lambda h, succeeded=True, updateListing=False, cacheToDisc=True: LOG.append(("end", succeeded))
xbmcplugin.setResolvedUrl = lambda h, ok, li: LOG.append(("resolved", ok, li.path, li.mime, li.subs))
for n in ("setContent", "addSortMethod", "setPluginCategory"):
    setattr(xbmcplugin, n, lambda *a, **k: None)

xbmcvfs = mod("xbmcvfs")
xbmcvfs.translatePath = lambda p: p


class VFile:
    def __init__(self, p): self.f = open(p, "r", encoding="utf-8")
    def read(self): return self.f.read()
    def close(self): self.f.close()


xbmcvfs.File = VFile

from resources.lib import gdrive  # noqa: E402

# ---------------- Dữ liệu giả của Google -----------------
API_JSON = json.dumps({"files": [
    {"id": "F" * 20, "name": "Tập 10.mkv", "mimeType": "video/x-matroska", "size": "2500000000",
     "videoMediaMetadata": {"durationMillis": "1500000", "height": 1080}},
    {"id": "G" * 20, "name": "Tập 2.mp4", "mimeType": "video/mp4", "size": "900000000",
     "videoMediaMetadata": {"height": 2160}},
    {"id": "S" * 20, "name": "Tập 2.vi.srt", "mimeType": "application/x-subrip", "size": "1000"},
    {"id": "D" * 20, "name": "Phần 2", "mimeType": "application/vnd.google-apps.folder"},
    {"id": "P" * 20, "name": "poster.jpg", "mimeType": "image/jpeg"},
]})
SCRAPE_HTML = """
<div class="flip-entry" id="entry-AAAAAAAAAAAAAAAAAAAA" tabindex="0" role="link"><div class="flip-entry-info">
<a href="https://drive.google.com/file/d/AAAAAAAAAAAAAAAAAAAA/view?usp=drive_web" target="_blank">
<div class="flip-entry-title">Phim &amp; Bạn.mkv</div></a></div></div>
<div class="flip-entry" id="entry-BBBBBBBBBBBBBBBBBBBB" tabindex="0"><div class="flip-entry-info">
<a href="https://drive.google.com/drive/folders/BBBBBBBBBBBBBBBBBBBB?resourcekey=0-xyz"><div class="flip-entry-title">Season 2</div></a></div></div>
"""


BAD_KEY = {"on": False}


def fake_get_text(url, headers=None):
    LOG.append(("http", url, headers))
    if BAD_KEY["on"] and "googleapis" in url:
        raise gdrive.DriveError(gdrive._api_error_message(403, json.dumps({"error": {"message": "Google Drive API has not been used in project 123 before or it is disabled.", "errors": [{"reason": "accessNotConfigured"}]}})))
    if "embeddedfolderview" in url:
        return SCRAPE_HTML
    if "/files?" in url:
        return API_JSON
    if "/files/" in url:
        return json.dumps({"name": "Phim lẻ 4K.mkv"})
    raise AssertionError(url)


gdrive._get_text = fake_get_text
QUOTA = set()


def fake_probe(fid, rk="", key=""):
    if fid in QUOTA:
        raise gdrive.QuotaError("File đang bị Google khoá tải vì quá nhiều người tải (quota).")
    return gdrive.stream_url(fid, rk, key, bool(key))


gdrive.probe = fake_probe
gdrive._usercontent_url = lambda fid, rk: "https://drive.usercontent.google.com/download?id=%s&confirm=t" % fid
gdrive.download_small = lambda *a: open(a[-1], "w").write("1\n") and a[-1]


def run(query):
    del DIR[:]
    del LOG[:]
    sys.argv = ["plugin://plugin.video.tvdplayer/", "1", query]
    if "main" in sys.modules:
        del sys.modules["main"]
    m = importlib.import_module("main")
    m.router(m.PARAMS)
    return m


ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1
    print("  OK", msg)


# 1. Parse link
print("parse_link")
P = gdrive.parse_link
check(P("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz01234") ==
      {"id": "1AbCdEfGhIjKlMnOpQrStUvWxYz01234", "kind": "folder", "rk": ""}, "link thư mục")
check(P("https://drive.google.com/drive/u/1/folders/abcdefghijk12?resourcekey=0-RK")["rk"] == "0-RK", "folder + resourcekey")
check(P("https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view?usp=sharing") ==
      {"id": "1AbCdEfGhIjKlMn", "kind": "file", "rk": ""}, "file /file/d/")
check(P("https://drive.google.com/open?id=1AbCdEfGhIjKlMn")["kind"] == "file", "open?id=")
check(P("https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMn")["id"] == "1AbCdEfGhIjKlMn", "uc?id=")
check(P("1AbCdEfGhIjKlMnOpQ")["kind"] == "file", "ID trần")
check(P("https://example.com/file/d/1AbCdEfGhIjKlMn") is None, "từ chối domain lạ")
check(P("hello") is None, "từ chối chữ linh tinh")

# 1.6.1: phần giao diện KHÔNG được nạp asyncio (phần C của nó làm Kodi crash trong sub-interpreter)
check("asyncio" not in sys.modules and "_asyncio" not in sys.modules, "plugin không nạp asyncio")

# Bản chia sẻ (plugin.video.tvdplayer) phải cài được song song với bản cá nhân (plugin.video.gdrivelink):
# không được còn tên cũ trong code (Window property, plugin://, thư mục bản sao…)
_old = []
for _base, _dirs, _files in os.walk(ADDON_DIR):
    _dirs[:] = [d for d in _dirs if d not in ("vendor", "__pycache__")]
    for _f in _files:
        if _f.endswith((".py", ".xml")):
            _txt = open(os.path.join(_base, _f), encoding="utf-8").read()
            if "gdrivelink" in _txt or "GDrive Link Player" in _txt:
                _old.append(_f)
check(not _old, "không còn tên/mã addon cũ trong code: %s" % _old)

# 2. Root menu
print("root")
run("")
check(len(DIR) == 8 and "Mở link" in DIR[0][1].label and "Đăng nhập Google" in DIR[3][1].label and "Telegram" in DIR[4][1].label and "Tải trước" in DIR[5][1].label, "menu gốc 8 mục (Google, Telegram, Tải trước)")
check("Bộ nhớ đệm" in DIR[6][1].label and "/ 50 GB" in DIR[6][1].label, "menu gốc có dòng Bộ nhớ đệm")

# 3. Duyệt folder không API key (scrape)
print("folder (scrape)")
run("?action=folder&id=1AbCdEfGhIjKlMnOpQrStUvWxYz01234&name=PhimHoatHinh")
labels = [d[1].label for d in DIR]
check("Lưu thư mục này" in labels[0], "có nút lưu thư mục")
check("[B]Season 2[/B]" in labels[1] and DIR[1][2] is True, "thư mục con trước")
check(DIR[1][0].find("rk=0-xyz") > 0, "resourcekey thư mục con được giữ")
check(labels[2].startswith("Phim & Bạn.mkv") and DIR[2][1].props.get("IsPlayable") == "true", "file mkv phát được, unescape tên")
check(any("Thêm vào Yêu thích" in m[0] for m in DIR[2][1].menu), "context menu Yêu thích")

# 4. Duyệt folder có API key
print("folder (API)")
SETTINGS["api_key"] = "KEY123"
run("?action=folder&id=1AbCdEfGhIjKlMnOpQrStUvWxYz01234&name=PhimHoatHinh")
labels = [d[1].label for d in DIR]
check(len(DIR) == 4, "lọc bỏ poster.jpg và .srt (1 nút lưu + 1 folder + 2 video)")
check("Tập 2.mp4" in labels[2] and "Tập 10.mkv" in labels[3], "sắp xếp tự nhiên: Tập 2 trước Tập 10")
check("4K" in labels[2] and "1080p" in labels[3] and "2.33 GB" in labels[3], "nhãn chất lượng + dung lượng")
check("sub=" + "S" * 20 in DIR[2][0], "phụ đề Tập 2.vi.srt gắn vào Tập 2.mp4")
api_call = [l for l in LOG if l[0] == "http"][0][1]
check("key=KEY123" in api_call and "in+parents" in api_call, "gọi Drive API files.list")

# 5. Phát file (API)
print("play")
run("?action=play&id=%s&name=T%%E1%%BA%%ADp+2.mp4&sub=%s&subext=srt" % ("G" * 20, "S" * 20))
r = [l for l in LOG if l[0] == "resolved"][0]
check(r[1] and "googleapis.com/drive/v3/files/" + "G" * 20 in r[2] and "alt=media" in r[2], "URL alt=media")
check("|User-Agent=" in r[2], "header kiểu Kodi")
check(r[3] == "video/mp4" and r[4] and r[4][0].endswith(".srt"), "mime + phụ đề")

# 6. Phát file (không API) + resource key
SETTINGS["api_key"] = ""
run("?action=play&id=%s&rk=0-abc&name=a.mkv" % ("G" * 20))
r = [l for l in LOG if l[0] == "resolved"][0]
check("drive.usercontent.google.com" in r[2] and r[3] == "video/x-matroska", "không API → usercontent")
url, h = gdrive.stream_url("X" * 20, "0-abc", "K", True)
check(h == {"X-Goog-Drive-Resource-Keys": "XXXXXXXXXXXXXXXXXXXX/0-abc"}, "header resource key")

# 6b. Có proxy đang chạy → phát qua 127.0.0.1
WINPROPS["tvdplayer.proxy_port"] = "51234"
run("?action=play&id=%s&rk=0-abc&name=a.mkv" % ("G" * 20))
r = [l for l in LOG if l[0] == "resolved"][0]
check(r[2] == "http://127.0.0.1:51234/stream/%s/video.mkv?rk=0-abc&n=a.mkv" % ("G" * 20), "phát qua proxy nội bộ")
SETTINGS["use_proxy"] = "false"
run("?action=play&id=%s&name=a.mkv" % ("G" * 20))
check("usercontent" in [l for l in LOG if l[0] == "resolved"][0][2], "tắt proxy trong Cài đặt → phát trực tiếp")
SETTINGS["use_proxy"] = "true"
WINPROPS.clear()

# 6c. API key lỗi (chưa bật Drive API) → báo rõ + tự phát không key / liệt kê không key
SETTINGS["api_key"] = "BADKEY"
BAD_KEY["on"] = True
run("?action=play&id=%s&name=a.mkv" % ("G" * 20))
r = [l for l in LOG if l[0] == "resolved"][0]
check(r[1] and "usercontent" in r[2], "key lỗi → vẫn phát qua đường không key")
check(any(l[0] == "notify" and "Chưa bật Google Drive API" in l[1] for l in LOG), "thông báo rõ: chưa bật Drive API")
run("?action=folder&id=1AbCdEfGhIjKlMnOpQrStUvWxYz01234&name=PhimHoatHinh")
check(any("Season 2" in d[1].label for d in DIR), "key lỗi → liệt kê thư mục bằng chế độ không key")
BAD_KEY["on"] = False
SETTINGS["api_key"] = ""

# 7. Mở link file → hỏi lưu → phát ngay
print("open_link")
SETTINGS["api_key"] = "KEY123"
INPUTS[:] = ["https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view?usp=sharing", "Phim của tôi"]
YESNO[:] = [True]
run("?action=open_link")
check(any(l[0] == "player" and "alt=media" in l[1] for l in LOG), "file: phát trực tiếp")
saved = json.load(open(os.path.join(TMP, "saved.json")))
check(saved[0]["name"] == "Phim của tôi" and saved[0]["kind"] == "file", "file đã lưu với tên tuỳ chọn")

# 8. Mở link folder, không lưu → chuyển vào duyệt
INPUTS[:] = ["https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz01234"]
YESNO[:] = [False]
run("?action=open_link")
check(any(l[0] == "builtin" and "Container.Update" in l[1] and "action=folder" in l[1] for l in LOG), "folder: mở trình duyệt")
check(len(json.load(open(os.path.join(TMP, "saved.json")))) == 1, "không lưu khi chọn Không")

# 9. Yêu thích + danh sách
print("favourites / saved")
run("?action=fav_add&id=%s&kind=file&name=T%%E1%%BA%%ADp+2.mp4" % ("G" * 20))
run("?action=fav_add&id=%s&kind=folder&name=Ph%%E1%%BA%%A7n+2" % ("D" * 20))
run("?action=fav_add&id=%s&kind=folder&name=Ph%%E1%%BA%%A7n+2" % ("D" * 20))
check(any("Đã có" in l[1] for l in LOG if l[0] == "notify"), "không trùng lặp")
run("?action=favs")
check(len(DIR) == 2 and DIR[0][2] is True and DIR[1][1].props.get("IsPlayable") == "true", "Yêu thích: 1 folder + 1 file")
check(any("Xoá" in m[0] for m in DIR[0][1].menu), "có Xoá trong Yêu thích")
run("?action=save&id=1AbCdEfGhIjKlMnOpQrStUvWxYz01234&kind=folder&name=PhimHoatHinh")
run("?action=saved")
check(len(DIR) == 2, "Danh sách đã lưu: file + folder")
INPUTS[:] = ["Phim hoạt hình"]
run("?action=rename&store=saved&id=1AbCdEfGhIjKlMnOpQrStUvWxYz01234")
YESNO[:] = [True]
run("?action=remove&store=favs&id=" + "D" * 20)
check(len(json.load(open(os.path.join(TMP, "favourites.json")))) == 1, "xoá khỏi Yêu thích")
check(json.load(open(os.path.join(TMP, "saved.json")))[0]["name"] == "Phim hoạt hình", "đổi tên")

# 10. Trang xác nhận tải của Google
page = ('<form id="download-form" action="https://drive.usercontent.google.com/download" method="get">'
        '<input type="hidden" name="id" value="ABC"><input type="hidden" name="export" value="download">'
        '<input type="hidden" name="confirm" value="t"><input type="hidden" name="uuid" value="u-1"></form>')
check(gdrive._url_from_confirm_page(page, "x").endswith("id=ABC&export=download&confirm=t&uuid=u-1"), "đọc form xác nhận virus-scan")
try:
    gdrive._url_from_confirm_page("Too many users have viewed or downloaded this file", "x")
    check(False, "quota")
except gdrive.DriveError:
    check(True, "báo lỗi quota rõ ràng")

# 11. Fshare + torrent (v1.3)
print("fshare / torrent")
from resources.lib import links  # noqa: E402
L = links.parse_any
f = L("https://www.fshare.vn/file/ABCDEF123XYZ?token=1700000000&des=x")
check(f["src"] == "fshare" and f["kind"] == "file" and f["url"] == "https://www.fshare.vn/file/ABCDEF123XYZ", "nhận link file Fshare (bỏ ?token)")
check(L("fshare.vn/folder/zxcv1234")["kind"] == "folder" and L("fshare.vn/folder/zxcv1234")["url"].endswith("/folder/ZXCV1234"), "nhận link thư mục Fshare")
m = L("magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01&dn=Phim+Hay+2160p&tr=udp%3A%2F%2Ftracker")
check(m["src"] == "torrent" and m["name"] == "Phim Hay 2160p" and m["id"] == "bt-abcdef0123456789abcdef0123456789abcdef01", "nhận magnet + tên dn")
t = L("https://example.org/files/Ubuntu%2024.04.torrent")
check(t["src"] == "torrent" and t["name"] == "Ubuntu 24.04", "nhận link .torrent")
check(L("C:\\Users\\me\\Downloads\\abc.torrent")["src"] == "torrent", "nhận file .torrent trên máy")
check(L("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz01234")["src"] == "gdrive", "Google Drive vẫn như cũ")
check(L("xin chào") is None, "từ chối chữ linh tinh")
check(links.vmf_url(f["url"]) == "plugin://plugin.video.vietmediaF?action=play&url=https://www.fshare.vn/file/ABCDEF123XYZ", "URL gọi VietmediaF đúng cú pháp của VietmediaF")
check(links.elementum_url(m["url"]).startswith("plugin://plugin.video.elementum/play?uri=magnet%3A%3Fxt%3Durn%3Abtih%3A"), "URL gọi Elementum (uri đã mã hoá)")

SETTINGS["api_key"] = ""
INPUTS[:] = ["https://www.fshare.vn/file/ABCDEF123XYZ", "Phim Fshare 4K"]
YESNO[:] = [True]
run("?action=open_link")
check(any(l[0] == "builtin" and l[1] == "PlayMedia(plugin://plugin.video.vietmediaF?action=play&url=https://www.fshare.vn/file/ABCDEF123XYZ)" for l in LOG), "mở link Fshare → phát qua VietmediaF")
sv = json.load(open(os.path.join(TMP, "saved.json")))
check(sv[0]["src"] == "fshare" and sv[0]["name"] == "Phim Fshare 4K", "lưu link Fshare vào danh sách")
INPUTS[:] = ["https://www.fshare.vn/folder/ZXCV1234"]
YESNO[:] = [False]
run("?action=open_link")
check(any(l[0] == "builtin" and l[1] == "Container.Update(plugin://plugin.video.vietmediaF?action=play&url=https://www.fshare.vn/folder/ZXCV1234)" for l in LOG), "mở thư mục Fshare → duyệt trong VietmediaF")

INPUTS[:] = ["magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01&dn=Phim"]
YESNO[:] = [True]
run("?action=open_link")
check(any(l[0] == "builtin" and l[1] == "InstallAddon(plugin.video.elementum)" for l in LOG) and not any("PlayMedia" in str(l) for l in LOG),
      "torrent khi chưa có Elementum → đề nghị cài, không phát")
INSTALLED.add("plugin.video.elementum")
INPUTS[:] = ["magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01&dn=Phim"]
YESNO[:] = [False]
run("?action=open_link")
check(any(l[0] == "builtin" and l[1].startswith("PlayMedia(plugin://plugin.video.elementum/play?uri=magnet") for l in LOG), "torrent → phát qua Elementum")

run("?action=fav_add&id=fs-ZXCV1234&kind=folder&name=TM&src=fshare&url=https%3A%2F%2Fwww.fshare.vn%2Ffolder%2FZXCV1234")
run("?action=favs")
fsrow = [d for d in DIR if "[Fshare]" in d[1].label][0]
check(fsrow[2] is True and fsrow[0].startswith("plugin://plugin.video.vietmediaF"), "Yêu thích: thư mục Fshare mở thẳng trong VietmediaF")
run("?action=saved")
row = [d for d in DIR if "Phim Fshare 4K" in d[1].label][0]
check(row[1].props.get("IsPlayable") == "true" and row[2] is False and any("Yêu thích" in m[0] for m in row[1].menu),
      "Danh sách đã lưu: file Fshare phát được, có menu Yêu thích")

print("\n%d kiểm tra đều đạt." % ok)
