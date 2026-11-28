import json, os, sys, tempfile, time, types
sys.path.insert(0, sys.argv[1])
TMP = tempfile.mkdtemp(); LOGS = []
def mod(n):
    m = types.ModuleType(n); sys.modules[n] = m; return m
x = mod("xbmc"); x.LOGWARNING, x.LOGINFO = 2, 1; x.log = lambda m, l=0: LOGS.append(m)
class P:
    def isPlaying(self): return True
    def getPlayingFile(self): return "http://127.0.0.1:5/stream/PLAYING/video.mkv?a=1"
x.Player = P
S = {"client_id": "c", "client_secret": "s", "copy_days": "7", "auto_clean": "true", "copy_limit_gb": "500", "copy_folder": "GDrive Link Player"}
class A:
    def getAddonInfo(self, k): return {"profile": TMP}[k]
    def getSetting(self, k): return S.get(k, "")
mod("xbmcaddon").Addon = A
mod("xbmcgui"); mod("xbmcvfs").translatePath = lambda p: p
import service
from resources.lib import gdrive, oauth
json.dump({"refresh_token": "RT"}, open(os.path.join(TMP, "token.json"), "w"))
oauth.OAuth.access_token = lambda self, force=False: "T"
old = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 9 * 86400))
new = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 86400))
FILES = [{"id": "OLD", "name": "old", "size": "10", "createdTime": old},
         {"id": "PLAYING", "name": "p", "size": "10", "createdTime": old},
         {"id": "NEW", "name": "n", "size": "10", "createdTime": new}]
DEL = []
gdrive.find_folder = lambda t, n: "F"; gdrive.list_copies = lambda t, f: FILES; gdrive.delete_file = lambda t, i: DEL.append(i)
json.dump([{"id": "o1", "copy_id": "OLD"}, {"id": "o2", "copy_id": "NEW"}], open(os.path.join(TMP, "copies.json"), "w"))
service.periodic_cleanup()
assert DEL == ["OLD"], DEL
assert [c["copy_id"] for c in json.load(open(os.path.join(TMP, "copies.json")))] == ["NEW"]
assert any("dọn dẹp định kỳ" in m for m in LOGS)
S["auto_clean"] = "false"; DEL.clear(); service.periodic_cleanup()
assert DEL == [], DEL
print("OK dọn định kỳ: xoá bản >7 ngày, bỏ qua phim đang phát, cập nhật danh sách; tắt auto_clean thì không xoá theo ngày")
