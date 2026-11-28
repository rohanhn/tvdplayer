"""Test Telegram 1.5 với Telegram giả (không cần mạng)."""
import asyncio, os, sys, tempfile, threading, time, urllib.request, json
ADDON = sys.argv[1]
sys.path.insert(0, ADDON); sys.path.insert(0, os.path.join(ADDON, "resources", "lib", "vendor"))
from resources.lib import tg, links  # noqa
from resources.lib.proxy import StreamProxy  # noqa
from resources.lib.diskcache import DiskCache, BLOCK  # noqa
ok = bad = 0
def check(c, m):
    global ok, bad
    if c: ok += 1; print("  OK", m)
    else: bad += 1; print("  FAIL", m)

# thư viện thật import được + giải mã bằng OpenSSL
import telethon
from telethon.crypto import libssl, aes
check(telethon.__version__ == "1.46.0", "telethon đóng gói kèm import được")
check(libssl.decrypt_ige is not None, "giải mã AES qua OpenSSL: %s" % libssl.LOADED_FROM)
k, iv, d = os.urandom(32), os.urandom(32), os.urandom(4096)
check(aes.AES.decrypt_ige(aes.AES.encrypt_ige(d, k, iv), k, iv) == d, "AES-IGE mã hoá/giải mã khớp")

SIZE = 21 * 1024 * 1024 + 777
DATA = os.urandom(SIZE)
CALLS = {"req": 0, "inflight": 0, "max": 0, "fileref": 0, "get_messages": 0}

class FakeFile:
    name = "Pham Nhan 201 4K.mkv"; size = SIZE; mime_type = "video/x-matroska"; ext = ".mkv"; duration = 1500; height = 2160
class FakeMsg:
    def __init__(self): self.file = FakeFile(); self.media = object(); self.message = "Hoạt Hình Trung Quốc"

class FakeIter:
    def __init__(self, offset, stride, chunk):
        self.off, self.stride, self.chunk = offset, stride, chunk
    def __aiter__(self): return self
    async def __anext__(self):
        if self.off >= SIZE: raise StopAsyncIteration
        CALLS["req"] += 1; CALLS["inflight"] += 1; CALLS["max"] = max(CALLS["max"], CALLS["inflight"])
        if CALLS["fileref"] == 1:
            CALLS["fileref"] = 2
            CALLS["inflight"] -= 1
            raise type("FileReferenceExpiredError", (Exception,), {})("expired")
        await asyncio.sleep(0.01)
        CALLS["inflight"] -= 1
        assert self.off % (512 * 1024) == 0, "offset phải chia hết 512KB"
        b = DATA[self.off:self.off + self.chunk]; self.off += self.stride
        return b
    async def close(self): pass

from telethon.tl.types import auth as TA
class FakeClient:
    sends = []
    async def send_code_request(self, phone):
        FakeClient.sends.append(phone)
        if len(FakeClient.sends) == 1:
            return TA.SentCode(type=TA.SentCodeTypeApp(length=5), phone_code_hash="H1", next_type=TA.CodeTypeSms(), timeout=30)
        return TA.SentCode(type=TA.SentCodeTypeSms(length=5), phone_code_hash="H2")
    connected = True
    connects = 0
    def is_connected(self): return self.connected
    async def connect(self): FakeClient.connects += 1; self.connected = True
    async def is_user_authorized(self): return True
    async def get_entity(self, peer): return "ENT:" + str(peer)
    async def get_messages(self, ent, ids): CALLS["get_messages"] += 1; return FakeMsg() if ids == 39759 else None
    def iter_download(self, media, offset, stride, chunk_size, request_size):
        assert chunk_size == request_size == 512 * 1024 and stride == tg.PARALLEL * 512 * 1024
        return FakeIter(offset, stride, chunk_size)

LOG = []
svc = tg.TgService(os.path.join(tempfile.mkdtemp(), "s"), "123", "hash", lambda m, w=False: LOG.append(m))
svc.loop = asyncio.new_event_loop(); svc.client = FakeClient()
threading.Thread(target=svc.loop.run_forever, daemon=True).start()

info = svc.api("info", {"link": "https://t.me/examplegrp/947/39759"})
check(info["id"] == "tg_examplegrp_39759" and info["size"] == SIZE and info["name"].endswith(".mkv"), "info: tên + dung lượng")
try:
    svc.api("info", {"link": "https://t.me/examplegrp/947/1"}); check(False, "x")
except tg.TgError as e:
    check("Không thấy tin nhắn" in str(e), "tin nhắn không tồn tại → báo rõ")

s = svc.open_stream("tg_examplegrp_39759", "bytes=0-")
got = s.read(SIZE + 10); s.close()
check(got == DATA, "đọc cả file đúng từng byte")
check(CALLS["max"] == tg.PARALLEL, "%d yêu cầu chạy song song" % CALLS["max"])
check(s.headers.get("content-range") == "bytes 0-%d/%d" % (SIZE - 1, SIZE) and s.status == 206, "header giống HTTP 206")
check(any("MB/s" in m for m in LOG), "ghi tốc độ vào log")

off = 3 * 1024 * 1024 + 12345
s = svc.open_stream("tg_examplegrp_39759", "bytes=%d-%d" % (off, off + 999)); b = s.read(5000); s.close()
check(b == DATA[off:off + 1000], "tua giữa file (offset lẻ) + giới hạn cuối đoạn")

CALLS["fileref"] = 1; n_msg = CALLS["get_messages"]
s = svc.open_stream("tg_examplegrp_39759", "bytes=1048576-"); b = s.read(3 * 1048576); s.close()
check(b == DATA[1048576:4 * 1048576] and CALLS["get_messages"] == n_msg + 1, "tham chiếu file hết hạn → lấy lại tin nhắn, chạy tiếp")

# Kodi pause (không đọc) → producer dừng ở hàng đợi 8 MB, không tải hết file
CALLS["req"] = 0
s = svc.open_stream("tg_examplegrp_39759", "bytes=0-"); s.read(10); time.sleep(1.0)
check(CALLS["req"] <= tg.QUEUE_CHUNKS + 2 * tg.PARALLEL, "pause: chỉ đệm ~8 MB rồi chờ (%d yêu cầu)" % CALLS["req"])
s.close(); time.sleep(0.2)

# xin mã + gửi lại mã
r1 = svc.api("send_code", {"phone": "+84912345678"})
check(r1["type"] == "SentCodeTypeApp" and "APP TELEGRAM" in r1["where"] and r1["next"] == "SMS", "xin mã: báo rõ gửi vào app, lần sau SMS")
r2 = svc.api("resend", {})
check(FakeClient.sends == ["+84912345678", "+84912345678"] and r2["type"] == "SentCodeTypeSms" and svc._phone_hash == "H2",
      "gửi lại mã: cùng số, đổi kênh SMS, cập nhật phone_code_hash")

# đăng nhập bằng mã QR
import datetime
class FakeQR:
    def __init__(self, ok_after):
        self.url = "tg://login?token=AQIDBAUGBwgJCgsMDQ4PEA"
        self.expires = datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(seconds=30)
        self.ok_after = ok_after
    async def wait(self, timeout=None):
        await asyncio.sleep(self.ok_after)
        if self.ok_after > 1:
            raise asyncio.TimeoutError()
        FakeClient._auth = True  # Telegram chấp nhận → đã đăng nhập
QRS = []
FakeClient._auth = False
async def _qr_login(self):
    QRS.append(1); return FakeQR(5 if len(QRS) == 1 else 0.3)
FakeClient.qr_login = _qr_login
_orig_auth = FakeClient.is_user_authorized
async def _auth(self): return FakeClient._auth
FakeClient.is_user_authorized = _auth
async def _me(self):
    class U: first_name, last_name, username, phone = "Nguyen", "An", "nguyenan", "84900000000"
    return U()
FakeClient.get_me = _me
class _Sess:
    def save(self): return "SESSIONSTRING"
FakeClient.session = _Sess()
r = svc.api("qr_start", {})
check(r["state"] == "waiting" and os.path.getsize(r["image"]) > 100 and open(r["image"], "rb").read(4) == b"\x89PNG",
      "QR: tạo ảnh PNG mã đăng nhập")
check(svc.api("qr_poll", {})["state"] == "waiting", "QR: đang chờ quét")
svc._qr_task.cancel()
svc._qr_state = {"state": "expired"}
r2 = svc.api("qr_start", {})
check(len(QRS) == 2 and r2["image"] != r["image"], "QR hết hạn → tạo mã mới (ảnh tên mới, Kodi không dùng ảnh cũ)")
time.sleep(0.8)
st = svc.api("qr_poll", {})
check(st["state"] == "ok" and st["name"] == "Nguyen An" and open(svc.session_path).read() == "SESSIONSTRING",
      "QR quét xong → đăng nhập, lưu phiên")
FakeClient.is_user_authorized = _orig_auth

# 1.6: link thread → danh sách phim
from telethon.tl.functions.messages import SearchRequest, GetForumTopicsRequest
from telethon.tl.types import InputMessagesFilterDocument, InputMessagesFilterVideo
class F:
    def __init__(self, name, size, mime): self.name, self.size, self.mime_type, self.ext, self.duration, self.height = name, size, mime, "." + name.rsplit(".", 1)[-1], 1400, 2160
class M:
    def __init__(self, mid, file=None, text="", action=None):
        self.id, self.file, self.message, self.action, self.media = mid, file, text, action, object()
THREAD = {947: [M(39790, F("Phim A 4K S1E10.mkv", 3 * 2**30, "video/x-matroska")),
                M(39789, F("Phim A 4K S1E9.mkv", 3 * 2**30, "video/x-matroska")),
                M(39788, F("Phim A 4K S1E2.mkv", 3 * 2**30, "video/x-matroska")),
                M(39700, F("poster.jpg", 2000, "image/jpeg")),
                M(39600, None, "chat thường")]}
SEARCHES = []
class Ent:
    title = "Thùng Phim"; forum = True
async def _call(self, req):
    if isinstance(req, SearchRequest):
        SEARCHES.append((type(req.filter).__name__, req.top_msg_id, req.offset_id))
        allm = [m for m in THREAD.get(req.top_msg_id, []) if m.file]
        if isinstance(req.filter, InputMessagesFilterVideo):
            allm = []  # mkv gửi dạng file → chỉ thấy ở bộ lọc Document
        allm = [m for m in allm if not req.offset_id or m.id < req.offset_id][:req.limit]
        class R: messages = allm
        return R()
    if isinstance(req, GetForumTopicsRequest):
        class T:
            def __init__(s, i, title, top, pinned=False): s.id, s.title, s.top_message, s.pinned = i, title, top, pinned
        class R:
            topics = [T(947, "Phim A (4K)", 39790), T(12, "Nội quy", 50, True)]
            messages = []
        return R()
    raise AssertionError(req)
FakeClient.__call__ = _call
_orig_entity = FakeClient.get_entity
async def _ent(self, peer): return Ent()
FakeClient.get_entity = _ent
async def _gm(self, ent, ids):
    CALLS["get_messages"] += 1
    class Act: title = "Phim A (4K)"
    if ids == 947: return M(947, None, "", Act())
    if ids == 39788: return [m for m in THREAD[947] if m.id == 39788][0]
    return None
_orig_gm = FakeClient.get_messages
FakeClient.get_messages = _gm
svc._entities.clear(); svc._msgs.clear()
r = svc.api("resolve", {"link": "https://t.me/examplegrp/947"})
check(r["kind"] == "thread" and r["topic"] == 947 and r["title"] == "Phim A (4K)", "link chủ đề → nhận ra là thread, lấy tên chủ đề")
r = svc.api("resolve", {"link": "https://t.me/examplegrp/947/39788"})
check(r["kind"] == "file" and r["id"] == "tg_examplegrp_39788", "link video trong chủ đề → phát")
r = svc.api("resolve", {"link": "https://t.me/examplegrp"})
check(r["kind"] == "chat", "link nhóm → mở nhóm")
lst = svc.api("list", {"peer": "examplegrp", "topic": "947"})
names = [i["name"] for i in lst["items"]]
check(names == ["Phim A 4K S1E2.mkv", "Phim A 4K S1E9.mkv", "Phim A 4K S1E10.mkv"], "chỉ lấy video, bỏ ảnh/chat, xếp đúng thứ tự tập (2, 9, 10)")
check(all(f[1] == 947 for f in SEARCHES) and {f[0] for f in SEARCHES} == {"InputMessagesFilterDocument", "InputMessagesFilterVideo"},
      "Telegram tự lọc file trong đúng chủ đề (không đọc từng tin chat)")
n = len(SEARCHES); svc.api("list", {"peer": "examplegrp", "topic": "947"})
check(len(SEARCHES) == n, "mở lại trong 10 phút → dùng danh sách đã nhớ")
svc.api("list", {"peer": "examplegrp", "topic": "947", "refresh": "1"})
check(len(SEARCHES) > n, "Tải lại → hỏi Telegram lại")
n_msg = CALLS["get_messages"]
inf = svc.api("info", {"id": "tg_examplegrp_39789"})
check(inf["name"] == "Phim A 4K S1E9.mkv" and CALLS["get_messages"] == n_msg, "bấm xem 1 tập trong danh sách → không phải hỏi lại Telegram")
tp = svc.api("list", {"peer": "examplegrp", "topic": "0"})
check([t["topic"] for t in tp["topics"]] == [947, 12], "link nhóm có chủ đề → danh sách chủ đề")
FakeClient.get_entity = _orig_entity
FakeClient.get_messages = _orig_gm
del FakeClient.__call__
svc._entities.clear(); svc._msgs.clear()

# mạng rớt → lần gọi sau tự kết nối lại
svc.client.connected = False
svc._msgs.clear()
info2 = svc.api("info", {"id": "tg_examplegrp_39759"})
check(FakeClient.connects == 1 and info2["size"] == SIZE, "mất kết nối → tự nối lại khi gọi")

# qua proxy + cache (đường thật của service)
def resolver(fid, rk, auth=False, force=False): return "tg:" + fid, {}
def opener(url, headers, timeout): return svc.open_stream(url[3:], headers.get("Range"))
root = tempfile.mkdtemp()
px = StreamProxy(resolver, opener, lambda m, w=False: LOG.append(m), cache=DiskCache(root))
px.api_token = "T"; px.api_handler = lambda a, q: svc.api(a[3:], q) if a.startswith("tg_") else {"error": "x"}
port = px.start(0)
U = "http://127.0.0.1:%d/stream/tg_examplegrp_39759/video.mkv" % port
r = urllib.request.urlopen(urllib.request.Request(U, headers={"Range": "bytes=0-"}), timeout=30)
check(r.read() == DATA, "proxy+cache: phát cả file từ Telegram")
CALLS["req"] = 0
r = urllib.request.urlopen(urllib.request.Request(U, headers={"Range": "bytes=%d-" % (BLOCK + 5)}), timeout=30)
check(r.read() == DATA[BLOCK + 5:] and CALLS["req"] == 0, "xem lại/tua: đọc từ cache, không gọi Telegram")
req = urllib.request.Request("http://127.0.0.1:%d/api/tg_info?link=https%%3A%%2F%%2Ft.me%%2Fexamplegrp%%2F947%%2F39759" % port,
                             headers={"X-Token": "T"})
check(json.loads(urllib.request.urlopen(req).read())["size"] == SIZE, "plugin hỏi info qua /api/ có mã")
try:
    urllib.request.urlopen("http://127.0.0.1:%d/api/tg_info" % port); check(False, "x")
except urllib.error.HTTPError as e:
    check(e.code == 403, "không có mã → 403")
px.stop()
print("\n%d kiểm tra Telegram đạt, %d lỗi." % (ok, bad))
sys.exit(1 if bad else 0)
