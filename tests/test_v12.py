"""Test bản 1.2: đăng nhập Google, tạo bản sao khi bấm xem, giới hạn 500 GB, dọn 7 ngày."""
import importlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request

ADDON_DIR = sys.argv[1]
sys.path.insert(0, ADDON_DIR)
TMP = tempfile.mkdtemp()
LOG, DIR, INPUTS, YESNO = [], [], [], []
SELECTS = []
SETTINGS = {"api_key": "KEY", "use_api": "true", "use_proxy": "true", "subtitles": "true",
            "client_id": "cid", "client_secret": "csec", "copy_mode": "0",
            "copy_folder": "GDrive Link Player", "copy_limit_gb": "500", "auto_clean": "true", "copy_days": "7"}
WINPROPS = {"gdrivelink.proxy_port": "50000"}


def mod(n):
    m = types.ModuleType(n)
    sys.modules[n] = m
    return m


xbmc = mod("xbmc")
xbmc.LOGWARNING, xbmc.LOGERROR, xbmc.LOGINFO = 2, 3, 1
xbmc.log = lambda m, l=0: LOG.append(("log", m))
xbmc.executebuiltin = lambda c: LOG.append(("builtin", c))


class Player:
    def play(self, path, li=None): LOG.append(("player", path))
    def isPlaying(self): return False


xbmc.Player = Player


class Monitor:
    def waitForAbort(self, t=0):
        time.sleep(0.01)
        return False

    def abortRequested(self): return False


xbmc.Monitor = Monitor
xa = mod("xbmcaddon")


class Addon:
    def getAddonInfo(self, k): return {"name": "GDrive Link Player", "profile": TMP}[k]
    def setSetting(self, k, v):
        SETTINGS[k] = v

    def getSetting(self, k): return SETTINGS.get(k, "")
    def openSettings(self): LOG.append(("settings",))


xa.Addon = Addon
xg = mod("xbmcgui")
xg.NOTIFICATION_INFO = xg.NOTIFICATION_WARNING = "i"
xg.INPUT_NUMERIC, xg.INPUT_ALPHANUM, xg.ALPHANUM_HIDE_INPUT = 1, 0, 2
class _Ctl:
    def __init__(self, *a, **k): self.a = a
    def setImage(self, p, cache=True): LOG.append(("qrimg", p))
    def setLabel(self, t): LOG.append(("qrtitle", t))
    def setText(self, t): LOG.append(("qrhelp", t))
xg.ControlImage = xg.ControlLabel = xg.ControlTextBox = _Ctl
class _WD:
    def __init__(self): pass
    def addControl(self, c): pass
    def show(self): LOG.append(("qrshow", ""))
    def close(self): LOG.append(("qrclose", ""))
xg.WindowDialog = _WD


class ListItem:
    def __init__(self, label="", path="", offscreen=False):
        self.label, self.path, self.props, self.menu, self.subs, self.mime = label, path, {}, [], [], None

    def setArt(self, a): pass
    def setInfo(self, t, i): pass
    def setProperty(self, k, v): self.props[k] = v
    def addContextMenuItems(self, m): self.menu = m
    def setMimeType(self, m): self.mime = m
    def setContentLookup(self, b): pass
    def setSubtitles(self, s): self.subs = s
    def getPath(self): return self.path


xg.ListItem = ListItem


class Dialog:
    def notification(self, h, m, i=None, t=0): LOG.append(("notify", m))
    def ok(self, h, m): LOG.append(("ok", m))
    def select(self, h, items, *a, **k):
        LOG.append(("select", h))
        return SELECTS.pop(0) if SELECTS else -1

    def input(self, h, defaultt="", type=0, option=0):
        LOG.append(("input", h))
        return INPUTS.pop(0) if INPUTS else defaultt
    def yesno(self, h, m, nolabel="", yeslabel=""):
        LOG.append(("yesno", m))
        return YESNO.pop(0) if YESNO else False
    def textviewer(self, h, t): LOG.append(("textviewer", t))


BROWSE = []
Dialog.browse = lambda self, t, h, sh, mask='': BROWSE.pop(0) if BROWSE else ''
xg.Dialog = Dialog


class DialogProgress:
    def create(self, h, m=""): LOG.append(("progress", m))
    def update(self, p, m=""): pass
    def iscanceled(self): return False
    def close(self): pass


xg.DialogProgress = DialogProgress


class Window:
    def __init__(self, w): pass
    def getProperty(self, k): return WINPROPS.get(k, "")


xg.Window = Window
xp = mod("xbmcplugin")
xp.SORT_METHOD_UNSORTED = xp.SORT_METHOD_LABEL = 0
xp.addDirectoryItem = lambda h, u, li, f=False: DIR.append((u, li, f))
xp.endOfDirectory = lambda h, succeeded=True, updateListing=False, cacheToDisc=True: LOG.append(("end", succeeded))
xp.setResolvedUrl = lambda h, ok, li: LOG.append(("resolved", ok, li.path))
for n in ("setContent", "addSortMethod", "setPluginCategory"):
    setattr(xp, n, lambda *a, **k: None)
vfs = mod("xbmcvfs")
vfs.translatePath = lambda p: p


class VFile:
    def __init__(self, p): self.f = open(p, "r", encoding="utf-8")
    def read(self): return self.f.read()
    def close(self): self.f.close()


vfs.File = VFile

from resources.lib import cleanup, gdrive, oauth  # noqa: E402

ok = 0


def check(c, m):
    global ok
    assert c, m
    ok += 1
    print("  OK", m)


GB = cleanup.GB
NOW = time.time()


def iso(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW - days_ago * 86400))


# ------------------------------------------------------------------ cleanup.plan
print("dọn dẹp (plan)")
files = [{"id": "a", "name": "A", "size": str(100 * GB), "createdTime": iso(8)},
         {"id": "b", "name": "B", "size": str(200 * GB), "createdTime": iso(5)},
         {"id": "c", "name": "C", "size": str(150 * GB), "createdTime": iso(3)},
         {"id": "d", "name": "D", "size": str(100 * GB), "createdTime": iso(1)}]
dele, total = cleanup.plan(files, NOW, 7, 500 * GB)
check([f["id"] for f in dele] == ["a"] and total == 450 * GB, "xoá bản sao >= 7 ngày, giữ phần còn lại 450 GB")
dele, total = cleanup.plan(files, NOW, 7, 500 * GB, incoming=120 * GB)
check([f["id"] for f in dele] == ["a", "b"] and total == 250 * GB, "thêm phim 120 GB → vượt 500 GB → xoá bản cũ nhất (B)")
dele, total = cleanup.plan(files, NOW, 0, 500 * GB)
check([f["id"] for f in dele] == ["a"] and total == 450 * GB, "550 GB > 500 GB → xoá bản cũ nhất A")
dele, _ = cleanup.plan(files, NOW, 7, 300 * GB, keep_ids={"b"})
check("b" not in [f["id"] for f in dele] and "c" in [f["id"] for f in dele], "không xoá phim đang phát (keep_ids)")
check(cleanup.parse_time("2026-11-18T13:05:01Z") == cleanup.parse_time("2026-11-18T13:05:01.999Z") > 0, "đọc createdTime")

# ------------------------------------------------------------------ oauth
print("đăng nhập Google (oauth)")
check(oauth.code_from_text("http://127.0.0.1:5555/?state=x&code=4%2F0Abc&scope=drive") == "4/0Abc", "đọc code từ URL trang lỗi")
check(oauth.code_from_text("4/0Abc") == "4/0Abc", "nhận mã code trần")
v, c = oauth.pkce_pair()
check(len(v) >= 43 and "=" not in c, "PKCE verifier/challenge")

CALLS = []


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def fake_token_opener(req, timeout=20):
    body = dict(urllib.parse.parse_qsl(req.data.decode()))
    CALLS.append(body)
    if body.get("grant_type") == "authorization_code":
        return Resp(json.dumps({"access_token": "AT1", "refresh_token": "RT", "expires_in": 3600}).encode())
    if body.get("grant_type") == "refresh_token":
        if body["refresh_token"] == "DEAD":
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error":"invalid_grant"}'))
        return Resp(json.dumps({"access_token": "AT%d" % len(CALLS), "expires_in": 3600}).encode())
    return Resp(b"{}")


import urllib.parse  # noqa: E402

tp = os.path.join(TMP, "token.json")
oa = oauth.OAuth(tp, "cid", "csec", opener=fake_token_opener)
url = oa.auth_url("http://127.0.0.1:1234", "st", c)
check("access_type=offline" in url and "code_challenge_method=S256" in url and "auth%2Fdrive" in url, "auth URL đúng tham số")
oa.exchange("CODE", "http://127.0.0.1:1234", v)
check(CALLS[-1]["code_verifier"] == v and oa.logged_in(), "đổi code lấy token (kèm PKCE)")
check(oa.access_token() == "AT1", "dùng lại access token còn hạn")
check(oa.access_token(force=True).startswith("AT") and CALLS[-1]["grant_type"] == "refresh_token", "làm mới token")
d = json.load(open(tp))
d["refresh_token"] = "DEAD"
json.dump(d, open(tp, "w"))
try:
    oa.access_token(force=True)
    check(False, "x")
except oauth.AuthError as e:
    check("hết hạn" in str(e) and "7 ngày" in str(e), "token hết hạn → báo rõ (kể cả lưu ý Testing 7 ngày)")
os.remove(tp)

oa.exchange("CODE", "http://127.0.0.1:1234", v)
check(6.9 < oa.days_left() <= 7, "đếm ngày còn lại (Testing 7 ngày)")
d = json.load(open(tp))
d["login_at"] = time.time() - 8 * 86400
d["expiry"] = 0
json.dump(d, open(tp, "w"))
oa.access_token()
check(oa.days_left() is None, "vẫn làm mới được sau 7 ngày → app không ở Testing, thôi đếm ngày")
os.remove(tp)

srv = oauth.LoopbackServer("st")
urllib.request.urlopen("http://127.0.0.1:%d/?state=st&code=XYZ" % srv.port, timeout=5).read()
srv.close()
check(srv.result.get("code") == "XYZ", "máy chủ 127.0.0.1 nhận mã sau khi bấm Cho phép")
srv = oauth.LoopbackServer("st")
urllib.request.urlopen("http://127.0.0.1:%d/?state=WRONG&code=EVIL" % srv.port, timeout=5).read()
srv.close()
check("code" not in srv.result, "bỏ qua phản hồi sai state")

# ------------------------------------------------------------------ main: tạo bản sao khi bấm xem
print("tạo bản sao khi bấm xem")
DRIVE = {"files": {}, "copies": 0, "deleted": [], "quota": set()}


EXPIRED = {"on": False}


class FakeOAuth(oauth.OAuth):
    def access_token(self, force=False):
        if not self.logged_in():
            raise oauth.AuthError("Chưa đăng nhập Google.")
        if EXPIRED["on"]:
            raise oauth.AuthExpired("Phiên đăng nhập Google đã hết hạn")
        return "TOKEN"


def fake_find_folder(token, name):
    return DRIVE.get("folder")


def fake_ensure_folder(token, name):
    DRIVE["folder"] = DRIVE.get("folder") or "FOLDER1"
    return DRIVE["folder"]


def fake_copy(token, fid, rk, name, folder):
    DRIVE["copies"] += 1
    cid = "COPY%d" % DRIVE["copies"]
    DRIVE["files"][cid] = {"id": cid, "name": name, "size": str(DRIVE["size"].get(fid, 10 * GB)), "createdTime": iso(0)}
    return {"id": cid, "name": name, "size": DRIVE["files"][cid]["size"]}


def fake_delete(token, fid):
    DRIVE["deleted"].append(fid)
    DRIVE["files"].pop(fid, None)


def fake_probe(fid, rk="", key=""):
    if fid in DRIVE["quota"]:
        raise gdrive.QuotaError("File đang bị Google khoá tải vì quá nhiều người tải (quota).")
    return gdrive.stream_url(fid, rk, key, bool(key))


DRIVE["size"] = {}
gdrive.find_folder = fake_find_folder
gdrive.ensure_folder = fake_ensure_folder
gdrive.copy_file = fake_copy
gdrive.delete_file = fake_delete
gdrive.list_copies = lambda t, f: list(DRIVE["files"].values())
gdrive.file_alive = lambda t, fid: fid in DRIVE["files"]
gdrive.probe = fake_probe
PROBES = []
_orig_probe = fake_probe
def fake_probe(fid, rk="", key=""):
    PROBES.append(fid)
    return _orig_probe(fid, rk, key)
gdrive.probe = fake_probe


def fake_check_api(fid, rk, key):
    # mô phỏng: phim đã bị phát hiện khoá (Google báo / proxy ghi nhớ)
    if fid in DRIVE["quota"]:
        raise gdrive.QuotaError("File đang bị Google khoá tải vì quá nhiều người tải (quota).")
gdrive.check_api = fake_check_api
gdrive.get_metadata = lambda fid, rk, key: {"size": str(DRIVE["size"].get(fid, 10 * GB))}
gdrive.about_email = lambda t: "ban@gmail.com"


LOGINS = []
TG_FAKE = {}


def run(query):
    del DIR[:]
    del LOG[:]
    sys.argv = ["plugin://plugin.video.gdrivelink/", "1", query]
    sys.modules.pop("main", None)
    m = importlib.import_module("main")
    m.gauth.OAuth = FakeOAuth

    def fake_login(refresh_list=True):
        LOGINS.append(1)
        EXPIRED["on"] = False
        return True

    m.login = fake_login
    if TG_FAKE.get("api"):
        m.tg_api = TG_FAKE["api"]
    m.router(m.PARAMS)
    return m


def resolved():
    r = [l for l in LOG if l[0] == "resolved"]
    return r[0] if r else None


def login_fake():
    json.dump({"refresh_token": "RT", "email": "ban@gmail.com"}, open(tp, "w"))


# 0. đăng nhập rồi thì Drive API dùng tài khoản (Bearer), không cần API key
u, h = gdrive.stream_url("F1", "0-r", "Bearer TT", True)
check("key=" not in u and h.get("Authorization") == "Bearer TT" and h.get("X-Goog-Drive-Resource-Keys") == "F1/0-r",
      "đã đăng nhập: phát gốc bằng tài khoản, không cần API key")
u, h = gdrive.stream_url("F1", "", "AIzaKEY", True)
check("key=AIzaKEY" in u and "Authorization" not in h, "chưa đăng nhập: vẫn dùng được API key cũ")

# 0b. nhập file client_secret.json (Desktop app) → tự điền Client ID/secret
jpath = os.path.join(TMP, "client_secret_123.json")
json.dump({"installed": {"client_id": "NEWID.apps.googleusercontent.com", "client_secret": "GOCSPX-x",
                         "redirect_uris": ["http://localhost"]}}, open(jpath, "w"))
BROWSE[:] = [jpath]
YESNO[:] = [False]
run("?action=import_client")
check(SETTINGS["client_id"].startswith("NEWID") and SETTINGS["client_secret"] == "GOCSPX-x", "chọn file JSON → tự điền client")
wpath = os.path.join(TMP, "client_web.json")
json.dump({"web": {"client_id": "W", "client_secret": "S"}}, open(wpath, "w"))
BROWSE[:] = [wpath]
run("?action=import_client")
check(any(l[0] == "ok" and "Desktop app" in l[1] for l in LOG) and SETTINGS["client_id"].startswith("NEWID"),
      "chọn nhầm client loại Web → báo rõ, không ghi đè")

# 1. chưa đăng nhập + file bị khoá → hỏi đăng nhập, chọn Để sau → báo lỗi, không tạo bản sao
DRIVE["quota"] = {"ORIG1"}
YESNO[:] = [False]
run("?action=play&id=ORIG1&name=Tap1.mkv")
check(any(l[0] == "yesno" and "khoá tải" in l[1] for l in LOG) and resolved()[1] is False and DRIVE["copies"] == 0,
      "chưa đăng nhập: hỏi đăng nhập, không tự sao")

# 1b. 1.4: phim chưa biết bị khoá + có proxy → phát luôn, KHÔNG đọc thử (đỡ 1 lượt tải)
del PROBES[:]
run("?action=play&id=FREE0&name=Tap0.mkv")
check(resolved()[1] and "/stream/FREE0/" in resolved()[2] and not PROBES, "1.4: có proxy → không probe trước")
SETTINGS["use_proxy"] = "false"
run("?action=play&id=FREE0&name=Tap0.mkv")
check(resolved()[1] and PROBES == ["FREE0"], "tắt proxy → vẫn probe như cũ")
SETTINGS["use_proxy"] = "true"

# 2. đăng nhập rồi + file KHÔNG bị khoá + chế độ mặc định → phát bản gốc, không sao
login_fake()
run("?action=play&id=FREE1&name=Tap2.mkv")
check(resolved()[1] and "/stream/FREE1/" in resolved()[2] and "a=1" not in resolved()[2] and DRIVE["copies"] == 0,
      "file không bị khoá → phát bản gốc, không tốn dung lượng")

check(any(l[0] == "notify" and l[1] == "Phát bản gốc (qua tài khoản Google)" for l in LOG)
      and any(l[0] == "log" and "Phát bản gốc" in l[1] for l in LOG), "báo + ghi log: đang phát bản gốc qua tài khoản")

# 3. file bị khoá → tự sao đúng phim đó rồi phát bản sao (proxy, a=1)
run("?action=play&id=ORIG1&name=Tap1.mkv")
check(DRIVE["copies"] == 1 and resolved()[1] and "/stream/COPY1/video.mkv?a=1" in resolved()[2],
      "file bị khoá → sao phim vừa bấm vào Drive và phát bản sao")
check(any(l[0] == "progress" and "Tap1.mkv" in l[1] for l in LOG), "hiện hộp chờ khi đang sao")

check(any(l[0] == "notify" and "bản sao vừa tạo" in l[1] for l in LOG), "báo: phát bản sao vừa tạo")

# 4. bấm xem lại → dùng lại bản sao cũ, không sao lần 2
run("?action=play&id=ORIG1&name=Tap1.mkv")
check(DRIVE["copies"] == 1 and "COPY1" in resolved()[2], "xem lại → dùng bản sao có sẵn")
check(any(l[0] == "notify" and l[1] == "Phát bản sao trong Drive của bạn" for l in LOG), "báo: phát bản sao có sẵn")

# 5. bản sao bị xoá trên Drive → tự sao lại
DRIVE["files"].pop("COPY1")
run("?action=play&id=ORIG1&name=Tap1.mkv")
check(DRIVE["copies"] == 2 and "COPY2" in resolved()[2], "bản sao mất → tự tạo lại")

# 6. chế độ 'luôn tạo bản sao'
SETTINGS["copy_mode"] = "1"
run("?action=play&id=FREE1&name=Tap2.mkv")
check(DRIVE["copies"] == 3 and "COPY3" in resolved()[2], "chế độ luôn sao: sao cả phim không bị khoá")
SETTINGS["copy_mode"] = "0"

# 7. giới hạn 500 GB: đang có ~ (10+10) GB; thêm nhiều phim lớn → xoá bản cũ nhất trước
DRIVE["files"]["COPY2"]["createdTime"] = iso(3)
DRIVE["files"]["COPY3"]["createdTime"] = iso(2)
DRIVE["files"]["OLDBIG"] = {"id": "OLDBIG", "name": "Cu.mkv", "size": str(470 * GB), "createdTime": iso(4)}
DRIVE["quota"].add("BIG")
DRIVE["size"]["BIG"] = 40 * GB
run("?action=play&id=BIG&name=Moi.mkv")
check(DRIVE["deleted"] == ["OLDBIG"], "490 GB + 40 GB > 500 GB → xoá bản cũ nhất (OLDBIG) trước khi sao")
check(any(l[0] == "notify" and "Đã dọn 1 bản sao" in l[1] for l in LOG), "thông báo đã dọn")

# 8. bản sao >= 7 ngày bị dọn khi tạo bản sao mới
DRIVE["deleted"] = []
DRIVE["files"]["COPY2"]["createdTime"] = iso(7.5)
DRIVE["quota"].add("NEW2")
run("?action=play&id=NEW2&name=Tap9.mkv")
check("COPY2" in DRIVE["deleted"], "bản sao quá 7 ngày bị xoá")
copies = json.load(open(os.path.join(TMP, "copies.json")))
check(all(c["copy_id"] != "COPY2" for c in copies), "danh sách bản sao trong addon được cập nhật")

# 9. phim lớn hơn giới hạn → báo lỗi, không sao
SETTINGS["copy_limit_gb"] = "30"
DRIVE["quota"].add("HUGE")
DRIVE["size"]["HUGE"] = 60 * GB
n_before = DRIVE["copies"]
run("?action=play&id=HUGE&name=Huge.mkv")
check(DRIVE["copies"] == n_before and any(l[0] == "ok" and "lớn hơn giới hạn" in l[1] for l in LOG),
      "phim lớn hơn giới hạn → không sao, báo rõ")
SETTINGS["copy_limit_gb"] = "500"

# 10. menu Bản sao + dọn dẹp ngay + xoá tay
run("?action=copies")
check("Dọn dẹp ngay" in DIR[0][1].label and any("Moi.mkv" in d[1].label for d in DIR), "menu Bản sao trong Drive")
check(any("Xoá vĩnh viễn" in m[0] for m in DIR[1][1].menu), "menu chuột phải: xoá vĩnh viễn")
DRIVE["files"]["COPY4"]["createdTime"] = iso(9)
run("?action=cleanup")
check("COPY4" in DRIVE["deleted"] and any(l[0] == "ok" and "Đã xoá" in l[1] for l in LOG), "Dọn dẹp ngay hoạt động")
YESNO[:] = [True]
target = json.load(open(os.path.join(TMP, "copies.json")))[0]
run("?action=copy_delete&id=" + target["id"])
check(target["copy_id"] in DRIVE["deleted"], "xoá tay một bản sao (có hỏi xác nhận)")

# 10a. file đã bị ghi nhận khoá tải (do proxy báo) → lần sau sao luôn, không thử bản gốc
from resources.lib import storage as _st0  # noqa: E402
_st0.Store(os.path.join(TMP, "quota.json")).add({"id": "MARKED"})
n0 = DRIVE["copies"]
run("?action=play&id=MARKED&name=Tap169.mkv")
check(DRIVE["copies"] == n0 + 1 and "a=1" in resolved()[2], "file đã ghi nhận khoá tải → tạo bản sao ngay")
run("?action=play&id=FREE9&name=Tap7.mkv")
check("&n=Tap7.mkv" in resolved()[2] or "?n=Tap7.mkv" in resolved()[2], "URL proxy kèm tên phim")

# 10b. phiên hết hạn (Testing 7 ngày) khi bấm xem → hỏi đăng nhập lại → phát tiếp
EXPIRED["on"] = True
YESNO[:] = [True]
run("?action=play&id=FREE1&name=Tap2.mkv")
check(any(l[0] == "yesno" and "7 ngày" in l[1] for l in LOG) and LOGINS and resolved()[1],
      "hết hạn 7 ngày → hỏi đăng nhập lại, xong phát tiếp luôn")
EXPIRED["on"] = True
YESNO[:] = [False]
run("?action=play&id=FREE1&name=Tap2.mkv")
check(resolved()[1] and "/stream/FREE1/" in resolved()[2], "chọn Để sau → vẫn phát bản gốc qua đường dự phòng")
EXPIRED["on"] = False

# 11. menu gốc khi đã đăng nhập
run("")
check(any("ban@gmail.com" in d[1].label for d in DIR) and any("Bản sao trong Drive" in d[1].label for d in DIR),
      "menu gốc hiện tài khoản + Bản sao")
check(any("Chế độ:" in d[1].label and "chỉ tạo bản sao khi phim gốc bị khoá" in d[1].label for d in DIR),
      "menu gốc hiện chế độ đang dùng")
from resources.lib import storage as _st  # noqa: E402
gdrive.list_folder = lambda fid, rk, key: [
    {"id": "ORIG1", "name": "Tap1.mkv", "kind": "file", "mime": "video/x-matroska", "size": 1, "rk": "", "duration": 0, "height": 0},
    {"id": "ZZ", "name": "Tap5.mkv", "kind": "file", "mime": "video/x-matroska", "size": 1, "rk": "", "duration": 0, "height": 0}]
_st.Store(os.path.join(TMP, "copies.json")).add({"id": "ORIG1", "copy_id": "COPYX", "name": "Tap1.mkv"})
run("?action=folder&id=F&name=X")
lab = {d[1].label.split("  ")[0]: d[1].label for d in DIR}
check("đã có bản sao" in lab["Tap1.mkv"] and "đã có bản sao" not in lab["Tap5.mkv"], "thư mục: đánh dấu phim đã có bản sao")
d = json.load(open(tp)); d["login_at"] = time.time() - 6.5 * 86400; json.dump(d, open(tp, "w"))
run("")
acc = [x for x in DIR if "Tài khoản Google" in x[1].label][0]
check("đăng nhập lại" in acc[1].label and "action=login" in acc[0], "còn < 1 ngày → menu nhắc đăng nhập lại")
d["login_at"] = time.time() - 2 * 86400; json.dump(d, open(tp, "w"))
run("")
check(any("còn 4 ngày" in x[1].label for x in DIR), "menu hiện số ngày còn lại")

# 12. đăng xuất
YESNO[:] = [True]
run("?action=logout")
check(not os.path.exists(tp), "đăng xuất xoá token")

# ------------------------------------------------------------------ proxy: bản sao dùng Bearer token
print("proxy với bản sao (token)")
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from resources.lib.proxy import StreamProxy  # noqa: E402

DATA = os.urandom(200000)
SEEN = []


class G(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def do_GET(self):
        auth = self.headers.get("Authorization")
        SEEN.append(auth)
        if auth != "Bearer FRESH":
            body = b'{"error":{"code":401,"message":"Invalid Credentials"}}'
            self.send_response(401)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        a, b = self.headers["Range"].split("=")[1].split("-")
        a, b = int(a), int(b)
        self.send_response(206)
        self.send_header("Content-Type", "video/x-matroska")
        self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, len(DATA)))
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        self.wfile.write(DATA[a:b + 1])


g = ThreadingHTTPServer(("127.0.0.1", 0), G)
threading.Thread(target=g.serve_forever, daemon=True).start()
TOK = {"n": 0}


def res(fid, rk, auth=False, force=False):
    assert auth
    tok = "FRESH" if force else "STALE"
    return "http://127.0.0.1:%d/f/%s" % (g.server_address[1], fid), {"Authorization": "Bearer " + tok}


px = StreamProxy(res, lambda u, h, t: urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=t),
                 lambda m, warn=False: None, error_reason=gdrive.http_error_reason)
pp = px.start(0)
r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/stream/COPY9/video.mkv?a=1" % pp,
                                                  headers={"Range": "bytes=100-199"}), timeout=10)
check(r.status == 206 and r.read() == DATA[100:200], "phát bản sao bằng token")
check(SEEN == ["Bearer STALE", "Bearer FRESH"], "token hết hạn (401) → tự lấy token mới, thử lại")
px.stop()

# 1.4: phim đã nằm đủ trong bộ nhớ đệm → phát từ máy dù Google đang khoá, không tạo bản sao
from resources.lib.diskcache import DiskCache
dc = DiskCache(os.path.join(TMP, "cache"))
dc.set_meta("CACHEDFILM1", 1000)
dc.write_block("CACHEDFILM1", 0, b"x" * 1000)
DRIVE["quota"].add("CACHEDFILM1")
n_before = DRIVE["copies"]
run("?action=play&id=CACHEDFILM1&name=Da.mkv")
check(resolved()[1] and "/stream/CACHEDFILM1/" in resolved()[2] and DRIVE["copies"] == n_before
      and any(l[0] == "notify" and "bộ nhớ đệm" in l[1] for l in LOG), "1.4: phim đủ trong cache → phát từ máy, không sao")
dc.set_meta("HALFFILM123", 9 * 1024 * 1024)
dc.write_block("HALFFILM123", 0, b"x" * (8 * 1024 * 1024))
check(not dc.complete("HALFFILM123"), "cache dở dang không tính là đủ")

# 1.5: link Telegram trong danh sách → phát qua proxy, không đụng Google
n_before = DRIVE["copies"]
run("?action=play&id=tg_examplegrp_39759&name=Pham%20Nhan%20201.mkv")
check(resolved()[1] and "/stream/tg_examplegrp_39759/video.mkv" in resolved()[2] and DRIVE["copies"] == n_before
      and any(l[0] == "notify" and "Telegram" in l[1] for l in LOG), "1.5: phát link Telegram qua proxy")

# 1.5.1: đăng nhập Telegram – báo mã gửi đi đâu, bỏ trống → gửi lại → nhập mã
import main as M
TGCALLS = []
def fake_tg_api(action, timeout=90, **q):
    TGCALLS.append(action)
    if action == "tg_status":
        return {"logged_in": False}
    if action == "tg_send_code":
        return {"type": "SentCodeTypeApp", "where": "vào APP TELEGRAM", "next": "SMS", "timeout": 30}
    if action == "tg_resend":
        return {"type": "SentCodeTypeSms", "where": "qua SMS tới số điện thoại", "next": ""}
    if action == "tg_sign_in":
        return {"ok": True, "logged_in": True, "name": "Nguyen"}
    return {"ok": True}
M.tg_api = fake_tg_api
SETTINGS["tg_api_id"], SETTINGS["tg_api_hash"] = "123", "abc"
del LOG[:]
INPUTS[:] = ["0912345678", "", "12345"]
YESNO[:] = [True]
SELECTS[:] = [1]
check(M.tg_login() is True, "đăng nhập Telegram thành công")
check(TGCALLS == ["tg_restart", "tg_status", "tg_send_code", "tg_resend", "tg_sign_in"], "luồng: xin mã → gửi lại → nhập mã")
oks = [l[1] for l in LOG if l[0] == "ok"]
check(any("APP TELEGRAM" in m and "SMS" in m for m in oks) and any("qua SMS" in m for m in oks), "báo rõ mã gửi đi đâu, lần sau gửi bằng gì")
check(M.tg_user()["name"] == "Nguyen", "lưu tên tài khoản Telegram")

# 1.5.2: đăng nhập bằng mã QR (mã hết hạn 1 lần → tự đổi mã)
os.remove(M.TG_USER)
POLLS = ["waiting", "expired", "waiting", "ok"]
def fake_tg_api2(action, timeout=90, **q):
    TGCALLS.append(action)
    if action == "tg_status":
        return {"logged_in": False}
    if action == "tg_qr_start":
        return {"state": "waiting", "image": "/tmp/qr_%d.png" % TGCALLS.count("tg_qr_start")}
    if action == "tg_qr_poll":
        st = POLLS.pop(0)
        return {"state": st, "name": "Nguyen QR"} if st == "ok" else {"state": st}
    return {"ok": True}
M.tg_api = fake_tg_api2
class _Mon:
    def waitForAbort(self, t): return False
M.xbmc.Monitor = _Mon
del TGCALLS[:]; del LOG[:]
SELECTS[:] = [0]
check(M.tg_login() is True and M.tg_user()["name"] == "Nguyen QR", "đăng nhập bằng QR thành công")
check(TGCALLS.count("tg_qr_start") == 2 and "tg_qr_cancel" in TGCALLS, "QR hết hạn → tự tạo mã mới; xong thì dọn")
imgs = [l[1] for l in LOG if l[0] == "qrimg"]
check(imgs == ["/tmp/qr_1.png", "/tmp/qr_2.png"] and any(l[0] == "qrhelp" and "Thiết bị" in l[1] for l in LOG)
      and LOG[-1][0] != "qrshow" and any(l[0] == "qrclose" for l in LOG), "hiện mã QR + hướng dẫn, đóng cửa sổ khi xong")

# 1.6: dán link thread Telegram → mở danh sách phim; danh sách lưu được
def tg_api3(action, timeout=90, **q):
    if action == "tg_resolve":
        return {"kind": "thread", "peer": "examplegrp", "topic": 947, "title": "Phim A (4K)"}
    if action == "tg_list":
        if q.get("topic") == 0 or q.get("topic") == "0":
            return {"title": "Thùng", "topics": [{"topic": 947, "title": "Phim A (4K)"}, {"topic": 5, "title": "Phim B"}]}
        return {"title": "Thùng", "items": [
            {"id": "tg_examplegrp_39788", "name": "Phim A S1E2.mkv", "size": 3 * GB, "height": 2160},
            {"id": "tg_examplegrp_39789", "name": "Phim A S1E9.mkv", "size": 3 * GB, "height": 2160}]}
    return {"ok": True}
TG_FAKE["api"] = tg_api3
INPUTS[:] = ["https://t.me/examplegrp/947"]
YESNO[:] = [False]
run("?action=open_link")
check(any(l[0] == "builtin" and "action=tg_list" in l[1] and "tgt_examplegrp_947" in l[1] for l in LOG),
      "dán link thread → mở danh sách phim của thread")
run("?action=tg_list&id=tgt_examplegrp_947&name=Phim%20A")
labels = [d[1].label for d in DIR]
check("Lưu thread này" in labels[0] and "Phim A S1E2.mkv" in labels[1] and "2160p" in labels[1] or "4K" in labels[1],
      "danh sách: nút Lưu + các tập (có chất lượng/dung lượng)")
check("action=play" in DIR[1][0] and "tg_examplegrp_39788" in DIR[1][0] and DIR[1][1].props.get("IsPlayable") == "true",
      "bấm tập → phát")
check("Tải lại" in labels[-1], "có nút Tải lại danh sách")
run("?action=save&id=tgt_examplegrp_947&kind=folder&src=telegram&name=Phim%20A")
run("?action=saved")
row = [d for d in DIR if "Phim A" in d[1].label][0]
check("action=tg_list" in row[0] and row[2] is True and "[Telegram]" in row[1].label, "thread đã lưu → mở lại như thư mục")
run("?action=tg_list&id=tgt_examplegrp_0&name=Thung")
check(any("Phim B" in d[1].label and "action=tg_list" in d[0] and "tgt_examplegrp_5" in d[0] for d in DIR),
      "link nhóm → danh sách chủ đề, bấm vào chủ đề → danh sách phim")
# 1.6.2: tải trước
run("?action=tg_list&id=tgt_examplegrp_947&name=Phim%20A")
check(any("Tải trước vào máy" in m[0] and "action=prefetch" in m[1] for m in DIR[1][1].menu), "chuột phải tập phim → Tải trước vào máy")
PF_CALLS = []
def tg_api4(action, timeout=90, **q):
    PF_CALLS.append((action, q))
    if action == "prefetch_start":
        return {"percent": 12}
    if action == "prefetch_list":
        return {"jobs": [{"id": "tg_examplegrp_39788", "name": "Phim A S1E2.mkv", "rk": "", "state": "running",
                          "percent": 45, "speed": 2.5 * 1048576, "error": ""}]}
    return {"ok": True}
TG_FAKE["api"] = tg_api4
run("?action=prefetch&id=tg_examplegrp_39788&name=Phim%20A%20S1E2.mkv")
check(PF_CALLS[-1][0] == "prefetch_start" and PF_CALLS[-1][1]["id"] == "tg_examplegrp_39788"
      and any(l[0] == "notify" and "Đang tải trước" in l[1] for l in LOG), "bấm Tải trước → service bắt đầu tải, báo cho người dùng")
run("?action=prefetch_list")
check("45%" in DIR[0][1].label and "2.5 MB/s" in DIR[0][1].label and "action=play" in DIR[0][0],
      "màn Tải trước: % + tốc độ, bấm để xem")
TG_FAKE.clear()

print("\n%d kiểm tra bản 1.2 đều đạt." % ok)
