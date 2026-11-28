# -*- coding: utf-8 -*-
"""Google Drive helpers: parse share links, list folders, build stream URLs.

Không phụ thuộc thư viện ngoài (chỉ dùng thư viện chuẩn của Python 3),
để chạy được trên mọi nền tảng Kodi 19+.
"""
import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

API = "https://www.googleapis.com/drive/v3"
USERCONTENT = "https://drive.usercontent.google.com/download"
FOLDER_MIME = "application/vnd.google-apps.folder"

VIDEO_EXT = {"mp4", "mkv", "m4v", "mov", "avi", "webm", "ts", "m2ts"}
SUB_EXT = {"srt", "ass", "ssa", "vtt", "sub"}

MIME_BY_EXT = {
    "mp4": "video/mp4", "m4v": "video/mp4", "mkv": "video/x-matroska",
    "mov": "video/quicktime", "avi": "video/x-msvideo", "webm": "video/webm",
    "ts": "video/mp2t", "m2ts": "video/mp2t",
}

_ID = r"[-\w]{10,}"


class DriveError(Exception):
    pass


class QuotaError(DriveError):
    """File bị Google khoá tải tạm thời (quá nhiều người tải)."""


# ----------------------------------------------------------------------------
# Link parsing
# ----------------------------------------------------------------------------
def parse_link(text):
    """Trả về dict {id, kind: 'file'|'folder', rk} hoặc None.

    Hỗ trợ:
      https://drive.google.com/file/d/<ID>/view?usp=sharing
      https://drive.google.com/open?id=<ID>
      https://drive.google.com/uc?id=<ID>&export=download
      https://drive.google.com/drive/folders/<ID>
      https://drive.google.com/drive/u/0/folders/<ID>?resourcekey=...
      https://drive.google.com/embeddedfolderview?id=<ID>
      hoặc chỉ dán ID trần (mặc định coi là file)
    """
    if not text:
        return None
    text = text.strip().strip('"\'')
    parsed = urllib.parse.urlparse(text)
    qs = urllib.parse.parse_qs(parsed.query)
    rk = (qs.get("resourcekey") or [""])[0]

    if not parsed.scheme:
        if re.fullmatch(_ID, text):
            return {"id": text, "kind": "file", "rk": ""}
        return None

    host = parsed.netloc.lower()
    if not (host.endswith("google.com") or host.endswith("googleusercontent.com")):
        return None
    path = parsed.path

    m = re.search(r"/folders/(" + _ID + ")", path)
    if m:
        return {"id": m.group(1), "kind": "folder", "rk": rk}
    if "folderview" in path and qs.get("id"):
        return {"id": qs["id"][0], "kind": "folder", "rk": rk}
    m = re.search(r"/(?:file/)?d/(" + _ID + ")", path)
    if m:
        return {"id": m.group(1), "kind": "file", "rk": rk}
    if qs.get("id") and re.fullmatch(_ID, qs["id"][0]):
        return {"id": qs["id"][0], "kind": "file", "rk": rk}
    return None


def ext_of(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def is_video(name, mime=""):
    return ext_of(name) in VIDEO_EXT or (mime or "").startswith("video/")


def human_size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%.0f %s" if unit in ("B", "KB") else "%.2f %s") % (n, unit)
        n /= 1024.0


# ----------------------------------------------------------------------------
# HTTP
# ----------------------------------------------------------------------------
def _request(url, headers=None, data=None, timeout=20, method=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h, data=data, method=method)
    ctx = ssl.create_default_context()
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def _get_text(url, headers=None, data=None, method=None, timeout=20):
    try:
        with _request(url, headers, data=data, method=method, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise _error_for(e.code, body)
    except urllib.error.URLError as e:
        raise DriveError("Không kết nối được tới Google: %s" % e.reason)


def _parse_err(body):
    try:
        err = json.loads(body).get("error", {})
        if not isinstance(err, dict):
            return str(err), ""
        msg = err.get("message") or ""
        reason = ((err.get("errors") or [{}])[0]).get("reason", "")
        return msg, reason
    except (ValueError, AttributeError):
        return "", ""


def is_download_quota(code, body):
    msg, reason = _parse_err(body)
    text = (reason + " " + msg).lower()
    return code == 403 and "storage" not in text and (
        "downloadquota" in text or "quota" in text or "ratelimit" in text)


def _error_for(code, body):
    msg = _api_error_message(code, body)
    return QuotaError(msg) if is_download_quota(code, body) else DriveError(msg)


def _api_error_message(code, body):
    msg, reason = _parse_err(body)
    text = (reason + " " + msg).lower()
    if "storagequotaexceeded" in text or "storage quota" in text:
        return "Drive của bạn đã hết dung lượng lưu trữ, không tạo được bản sao."
    if "cannotcopyfile" in text or "copyrequireswriterpermission" in text:
        return "Chủ file đã tắt quyền tải/sao chép cho người xem, không tạo được bản sao."
    if code == 401:
        return "Phiên đăng nhập Google không hợp lệ, hãy đăng nhập lại."
    if code == 404:
        return "Không tìm thấy (404). Link phải ở chế độ 'Bất kỳ ai có đường liên kết'."
    if "accessnotconfigured" in text or "has not been used" in text or "is disabled" in text:
        return ("Chưa bật Google Drive API cho project Google Cloud của bạn. Vào Google Cloud → "
                "APIs & Services → Library → Google Drive API → Enable (đợi vài phút).")
    if "referer" in text or "ip address" in text or "blocked" in text:
        return ("API key đang bị giới hạn (Application restrictions). Đặt 'None' cho "
                "Application restrictions, chỉ giữ API restrictions = Google Drive API.")
    if "abusive" in text or "malware" in text or "acknowledgeabuse" in text:
        return "Google đánh dấu file này, không cho tải qua API key."
    if "quota" in text or "ratelimit" in text:
        return "File đang bị Google khoá tải vì quá nhiều người tải (quota). Thử lại sau, thường tối đa 24 giờ."
    if "key" in text:
        return "API key không hợp lệ: %s" % (msg or reason)
    return "Lỗi Google Drive %s: %s" % (code, msg or reason or "không rõ")


def check_api(file_id, rk, api_key):
    """Gọi thử files.get để báo lỗi API key dễ hiểu trước khi phát."""
    params = {"fields": "id", "supportsAllDrives": "true"}
    extra, h = _cred(api_key)
    params.update(extra)
    h.update(_rk_header(file_id, rk))
    _get_text(API + "/files/%s?%s" % (file_id, urllib.parse.urlencode(params)), h)


def probe(file_id, rk="", api_key=""):
    """Đọc thử 256 KB đầu file giống cách Kodi đọc (Range bytes=0-).

    Google vẫn cho đọc 1 byte khi file đã bị khoá tải, nên phải đọc nhiều hơn.
    QuotaError nếu bị khoá."""
    if not api_key:
        return stream_url(file_id, rk, "", False)  # đường không key tự kiểm tra (raise QuotaError)
    url, headers = stream_url(file_id, rk, api_key, True)
    h = dict(headers)
    h["Range"] = "bytes=0-"
    try:
        with _request(url, h) as r:
            if "text/html" in (r.headers.get("Content-Type") or ""):
                page = r.read(200000).decode("utf-8", "replace").lower()
                if "quota" in page or "too many users" in page:
                    raise QuotaError("File đang bị Google khoá tải vì quá nhiều người tải (quota).")
            else:
                r.read(256 * 1024)
            return url, headers
    except urllib.error.HTTPError as e:
        if e.code == 416:
            return url, headers
        raise _error_for(e.code, e.read().decode("utf-8", "replace"))
    except urllib.error.URLError as e:
        raise DriveError("Không kết nối được tới Google: %s" % e.reason)


# ----------------------------------------------------------------------------
# Thao tác bằng tài khoản Google đã đăng nhập (Bearer token)
# ----------------------------------------------------------------------------
def _bearer(token, extra=None):
    h = {"Authorization": "Bearer " + token}
    if extra:
        h.update(extra)
    return h


def about_email(token):
    data = json.loads(_get_text(API + "/about?fields=user(emailAddress)", _bearer(token)))
    return (data.get("user") or {}).get("emailAddress", "")


def find_folder(token, name):
    """Id thư mục chứa bản sao ở gốc My Drive, hoặc None."""
    q = ("name = '%s' and mimeType = '%s' and 'root' in parents and trashed = false"
         % (name.replace("\\", "\\\\").replace("'", "\\'"), FOLDER_MIME))
    url = API + "/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "pageSize": "1"})
    found = json.loads(_get_text(url, _bearer(token))).get("files") or []
    return found[0]["id"] if found else None


def list_copies(token, folder_id):
    """Các file (bản sao) trong thư mục của addon: id, name, size, createdTime."""
    items, page = [], None
    while True:
        params = {"q": "'%s' in parents and trashed = false" % folder_id,
                  "fields": "nextPageToken,files(id,name,size,createdTime)", "pageSize": "1000"}
        if page:
            params["pageToken"] = page
        data = json.loads(_get_text(API + "/files?" + urllib.parse.urlencode(params), _bearer(token)))
        items.extend(data.get("files", []))
        page = data.get("nextPageToken")
        if not page:
            return items


def delete_file(token, file_id):
    """Xoá VĨNH VIỄN (không qua Thùng rác) để giải phóng dung lượng."""
    _get_text(API + "/files/%s" % file_id, _bearer(token), method="DELETE")


def ensure_folder(token, name):
    """Tìm (hoặc tạo) thư mục chứa bản sao ở gốc My Drive. Trả về id."""
    found = find_folder(token, name)
    if found:
        return found
    body = json.dumps({"name": name, "mimeType": FOLDER_MIME}).encode()
    created = json.loads(_get_text(API + "/files?fields=id", _bearer(token, {"Content-Type": "application/json"}),
                                   data=body, method="POST"))
    return created["id"]


def copy_file(token, file_id, rk, name, folder_id):
    """Sao file (phía máy chủ Google) vào thư mục của người dùng. Trả về dict id/name/size."""
    body = json.dumps({"name": name, "parents": [folder_id]}).encode()
    url = API + "/files/%s/copy?%s" % (file_id, urllib.parse.urlencode(
        {"supportsAllDrives": "true", "fields": "id,name,size"}))
    h = _bearer(token, {"Content-Type": "application/json"})
    h.update(_rk_header(file_id, rk))
    return json.loads(_get_text(url, h, data=body, method="POST", timeout=600))


def file_alive(token, file_id):
    """True nếu bản sao còn trong Drive (chưa bị xoá / vào thùng rác)."""
    try:
        data = json.loads(_get_text(API + "/files/%s?fields=id,trashed" % file_id, _bearer(token)))
    except DriveError:
        return False
    return not data.get("trashed")


def trash_file(token, file_id):
    _get_text(API + "/files/%s?fields=id" % file_id, _bearer(token, {"Content-Type": "application/json"}),
              data=json.dumps({"trashed": True}).encode(), method="PATCH")


def stream_url_authed(file_id, token):
    url = API + "/files/%s?%s" % (file_id, urllib.parse.urlencode({"alt": "media", "supportsAllDrives": "true"}))
    return url, _bearer(token)


def http_error_reason(err):
    """Đọc lý do từ HTTPError của Google (để ghi log)."""
    try:
        body = err.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        body = ""
    return _api_error_message(err.code, body)


def _cred(api_key):
    """api_key có thể là API key thường hoặc 'Bearer <token>' (tài khoản đã đăng nhập)."""
    if api_key and api_key.startswith("Bearer "):
        return {}, {"Authorization": api_key}
    return ({"key": api_key} if api_key else {}), {}


def _rk_header(file_id, rk):
    return {"X-Goog-Drive-Resource-Keys": "%s/%s" % (file_id, rk)} if rk else {}


# ----------------------------------------------------------------------------
# Folder listing
# ----------------------------------------------------------------------------
def list_folder(folder_id, rk="", api_key=""):
    """Trả về list dict: {id, name, kind, mime, size, rk, duration}."""
    if api_key:
        return _list_folder_api(folder_id, rk, api_key)
    return _list_folder_scrape(folder_id, rk)


def _list_folder_api(folder_id, rk, api_key):
    items, token = [], None
    fields = ("nextPageToken,files(id,name,mimeType,size,resourceKey,"
              "videoMediaMetadata(durationMillis,width,height))")
    while True:
        params = {
            "q": "'%s' in parents and trashed=false" % folder_id,
            "fields": fields,
            "pageSize": "1000",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        extra, h = _cred(api_key)
        params.update(extra)
        h.update(_rk_header(folder_id, rk))
        if token:
            params["pageToken"] = token
        url = API + "/files?" + urllib.parse.urlencode(params)
        data = json.loads(_get_text(url, h))
        for f in data.get("files", []):
            vm = f.get("videoMediaMetadata") or {}
            items.append({
                "id": f["id"],
                "name": f.get("name", f["id"]),
                "kind": "folder" if f.get("mimeType") == FOLDER_MIME else "file",
                "mime": f.get("mimeType", ""),
                "size": int(f.get("size") or 0),
                "rk": f.get("resourceKey", ""),
                "duration": int(vm.get("durationMillis") or 0) // 1000,
                "height": int(vm.get("height") or 0),
            })
        token = data.get("nextPageToken")
        if not token:
            return items


def _list_folder_scrape(folder_id, rk):
    """Không có API key: đọc trang embeddedfolderview công khai.

    Đây là trang không chính thức của Google, có thể thay đổi bất cứ lúc nào
    và có thể không trả đủ mọi file trong thư mục rất lớn.
    """
    params = {"id": folder_id}
    if rk:
        params["resourcekey"] = rk
    page = _get_text("https://drive.google.com/embeddedfolderview?" +
                     urllib.parse.urlencode(params))
    items = []
    for chunk in page.split('class="flip-entry"')[1:]:
        m_id = re.search(r'id="entry-(' + _ID + ')"', chunk)
        m_title = re.search(r'class="flip-entry-title">(.*?)</div>', chunk, re.S)
        m_href = re.search(r'href="([^"]+)"', chunk)
        if not (m_id and m_title):
            continue
        href = html.unescape(m_href.group(1)) if m_href else ""
        link = parse_link(href) or {}
        items.append({
            "id": m_id.group(1),
            "name": html.unescape(re.sub(r"<[^>]+>", "", m_title.group(1))).strip(),
            "kind": "folder" if "/folders/" in href else "file",
            "mime": "",
            "size": 0,
            "rk": link.get("rk", ""),
            "duration": 0,
            "height": 0,
        })
    if not items and "flip-entry" not in page and "ServiceLogin" in page:
        raise DriveError("Thư mục chưa chia sẻ công khai (yêu cầu đăng nhập).")
    return items


def get_metadata(file_id, rk="", api_key=""):
    if not api_key:
        return {}
    params = {"fields": "id,name,mimeType,size", "supportsAllDrives": "true"}
    extra, h = _cred(api_key)
    params.update(extra)
    h.update(_rk_header(file_id, rk))
    url = API + "/files/%s?%s" % (file_id, urllib.parse.urlencode(params))
    try:
        return json.loads(_get_text(url, h))
    except DriveError:
        return {}


# ----------------------------------------------------------------------------
# Streaming
# ----------------------------------------------------------------------------
def stream_url(file_id, rk="", api_key="", use_api=True):
    """Trả về (url, headers) để Kodi stream file GỐC (giữ nguyên chất lượng).

    Đường Drive API (API key hoặc tài khoản đã đăng nhập) trả byte gốc và hỗ trợ
    HTTP Range. Đường không key (drive.usercontent) là đường không chính thức.
    """
    if api_key and use_api:
        params = {"alt": "media", "supportsAllDrives": "true"}
        extra, h = _cred(api_key)
        params.update(extra)
        h.update(_rk_header(file_id, rk))
        url = API + "/files/%s?%s" % (file_id, urllib.parse.urlencode(params))
        return url, h
    return _usercontent_url(file_id, rk), {}


def _usercontent_url(file_id, rk):
    params = {"id": file_id, "export": "download", "confirm": "t"}
    if rk:
        params["resourcekey"] = rk
    url = USERCONTENT + "?" + urllib.parse.urlencode(params)
    # Kiểm tra nhanh: nếu Google trả trang HTML (cảnh báo virus/quota) thì
    # đọc form xác nhận trong trang để lấy link tải thật.
    try:
        with _request(url, {"Range": "bytes=0-0"}) as r:
            ctype = r.headers.get("Content-Type", "")
            if "text/html" not in ctype:
                return url
            page = r.read(200000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 416:
            return url
        raise _error_for(e.code, e.read().decode("utf-8", "replace"))
    except urllib.error.URLError:
        return url  # để Kodi tự thử
    return _url_from_confirm_page(page, url)


def _url_from_confirm_page(page, fallback):
    low = page.lower()
    if "quota" in low or "too many users" in low:
        raise QuotaError("File bị vượt giới hạn tải của Google. Thử lại sau, "
                         "hoặc dùng API key / tạo bản sao vào Drive của bạn.")
    form = re.search(r'<form[^>]+id="download-form"[^>]*action="([^"]+)"(.*?)</form>',
                     page, re.S)
    if not form:
        if "accounts.google.com" in low or "servicelogin" in low:
            raise DriveError("File chưa chia sẻ công khai.")
        return fallback
    action = html.unescape(form.group(1))
    fields = dict(re.findall(r'<input[^>]+name="([^"]+)"[^>]+value="([^"]*)"',
                             form.group(2)))
    return action + ("&" if "?" in action else "?") + urllib.parse.urlencode(fields)


def kodi_url(url, headers):
    """Gắn header theo cú pháp của Kodi: url|Header=value&Header2=value2."""
    h = {"User-Agent": UA}
    h.update(headers or {})
    return url + "|" + "&".join("%s=%s" % (k, urllib.parse.quote(v))
                                for k, v in h.items())


def download_small(file_id, rk, api_key, use_api, dest_path, limit=5 * 1024 * 1024):
    """Tải file nhỏ (phụ đề) về máy."""
    url, headers = stream_url(file_id, rk, api_key, use_api)
    with _request(url, headers) as r, open(dest_path, "wb") as out:
        out.write(r.read(limit))
    return dest_path
