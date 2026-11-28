# -*- coding: utf-8 -*-
"""Proxy HTTP nội bộ (127.0.0.1) đứng giữa Kodi và Google Drive.

Vì sao cần:
  * Khi bấm Stop, Kodi chỉ phải đóng kết nối tới localhost (tức thì),
    còn kết nối tới Google do proxy tự đóng trong luồng riêng – Kodi không bị treo.
  * Mỗi lần Kodi xin một đoạn file (Range), proxy chuyển tiếp nguyên header Range
    tới Google và ghi log mã phản hồi (200/206/403...), giúp chẩn đoán lỗi.
  * Link tải đã giải (trang xác nhận virus-scan...) được nhớ tạm, nên tua không
    phải giải lại mỗi lần.

Module này không import xbmc để có thể test độc lập.
"""
import socket
import threading
import time
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .diskcache import BLOCK, parse_range

CHUNK = 256 * 1024
UPSTREAM_TIMEOUT = 30
CACHE_TTL = 600  # giây

PASS_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges",
                "Last-Modified", "ETag")


class StreamProxy(object):
    def __init__(self, resolver, opener, log, confirm_parser=None,
                 fallback_resolver=None, error_reason=None, on_fail=None, cache=None):
        """
        resolver(file_id, rk, auth, force) -> (url, headers) – giải link stream
            auth=True: file trong Drive của người dùng (Bearer token); force: lấy token mới
        opener(url, headers, timeout) -> response – mở kết nối upstream (urllib)
        log(msg, warn=False)
        confirm_parser(html, fallback_url) -> url – đọc trang xác nhận của Google
        fallback_resolver(file_id, rk)            – đường dự phòng khi đường chính lỗi
        error_reason(HTTPError) -> str            – đọc lý do lỗi để ghi log
        """
        self.resolver = resolver
        self.opener = opener
        self.log = log
        self.confirm_parser = confirm_parser
        self.fallback_resolver = fallback_resolver
        self.error_reason = error_reason or (lambda e: "HTTP %s" % e.code)
        self.on_fail = on_fail  # on_fail(file_id, rk, auth, query_dict, message)
        self.cache = cache      # DiskCache hoặc None (tắt cache)
        self.upstream_opens = 0  # số lần mở kết nối tới Google (để test / log)
        self.api_handler = None  # api_handler(action, query_dict) -> dict  (lệnh từ plugin)
        self.api_token = ""      # plugin phải gửi kèm header X-Token
        self.waiter = None       # waiter(file_id, block, total) -> bytes|None (khối đang được tải trước)
        self._cache = {}
        self._lock = threading.Lock()
        self.server = None
        self.thread = None
        self.active = 0  # số kết nối upstream đang mở (để test)

    # --------------------------------------------------------------- cache
    def resolve(self, file_id, rk, auth=False, fresh=False, fallback=False):
        key = (file_id, rk, auth)
        with self._lock:
            hit = self._cache.get(key)
            if hit and not fresh and time.time() - hit[2] < CACHE_TTL:
                return hit[0], hit[1]
        if fallback and not auth and self.fallback_resolver:
            url, headers = self.fallback_resolver(file_id, rk)
        else:
            url, headers = self.resolver(file_id, rk, auth, fresh)
        with self._lock:
            self._cache[key] = (url, headers, time.time())
        return url, headers

    def remember(self, file_id, rk, url, headers, auth=False):
        with self._lock:
            self._cache[(file_id, rk, auth)] = (url, headers, time.time())

    def forget(self, file_id, rk, auth=False):
        with self._lock:
            self._cache.pop((file_id, rk, auth), None)

    def open_upstream(self, file_id, rk, rng, auth=False):
        """Mở kết nối tới Google; tự giải lại link nếu Google trả trang HTML."""
        p = self
        for attempt in (0, 1):
            url, headers = p.resolve(file_id, rk, auth, fresh=bool(attempt), fallback=bool(attempt))
            h = dict(headers or {})
            if rng:
                h["Range"] = rng
            try:
                p.upstream_opens += 1
                resp = p.opener(url, h, UPSTREAM_TIMEOUT)
            except urllib.error.HTTPError as e:
                if e.code == 416:
                    return e, url
                reason = p.error_reason(e)
                p.forget(file_id, rk, auth)
                if attempt:
                    raise IOError("HTTP %s – %s" % (e.code, reason))
                p.log("proxy %s: Google trả %s (%s)%s" % (
                    file_id, e.code, reason,
                    " → lấy token mới, thử lại" if auth else
                    (" → thử lại không dùng API key" if p.fallback_resolver else "")), True)
                continue
            ctype = resp.headers.get("Content-Type", "")
            if "text/html" not in ctype:
                return resp, url
            # Trang cảnh báo / xác nhận của Google → thử đọc form xác nhận
            page = resp.read(200000).decode("utf-8", "replace")
            resp.close()
            p.forget(file_id, rk, auth)
            if p.confirm_parser and not auth:
                new_url = p.confirm_parser(page, None)
                if new_url:
                    p.remember(file_id, rk, new_url, headers)
                    try:
                        resp = p.opener(new_url, h, UPSTREAM_TIMEOUT)
                        if "text/html" not in resp.headers.get("Content-Type", ""):
                            return resp, new_url
                        resp.close()
                    except urllib.error.HTTPError:
                        pass
            if attempt:
                raise IOError("Google trả về trang HTML thay vì video")
        raise IOError("Không mở được luồng")

    # --------------------------------------------------------------- server
    def start(self, port=0):
        proxy = self

        class Handler(_Handler):
            owner = proxy

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, name="gdrivelink-proxy")
        self.thread.daemon = True
        self.thread.start()
        return self.server.server_address[1]

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


class _Handler(BaseHTTPRequestHandler):
    owner = None  # type: StreamProxy
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # tắt log mặc định ra stderr
        pass

    # /stream/<file_id>/<tên bất kỳ>.mkv?rk=<resource key>
    def _target(self):
        parsed = urllib.parse.urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) < 2 or parts[0] != "stream":
            return None, None, False
        qs = urllib.parse.parse_qs(parsed.query)
        rk = (qs.get("rk") or [""])[0]
        return parts[1], rk, (qs.get("a") or [""])[0] == "1"

    def _fail(self, code, msg):
        body = msg.encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass

    def _open_upstream(self, file_id, rk, rng, auth=False):
        return self.owner.open_upstream(file_id, rk, rng, auth)

    def do_HEAD(self):
        self._dispatch(head=True)

    def do_GET(self):
        self._dispatch(head=False)

    def _dispatch(self, head):
        if self.path.startswith("/api/"):
            return self._serve_api()
        if self.owner.cache is not None:
            self._serve_cached(head)
        else:
            self._serve(head)

    def _serve_api(self):
        import json
        p = self.owner
        parsed = urllib.parse.urlparse(self.path)
        action = parsed.path[len("/api/"):].strip("/")
        if not p.api_handler or not p.api_token or self.headers.get("X-Token") != p.api_token:
            return self._fail(403, "forbidden")
        q = dict(urllib.parse.parse_qsl(parsed.query))
        try:
            out = p.api_handler(action, q)
        except Exception as e:  # noqa: BLE001 – trả lỗi dạng JSON cho plugin
            out = {"error": str(e)}
        body = json.dumps(out, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass
        self.close_connection = True

    def _upstream_failed(self, file_id, rk, auth, e, head):
        p = self.owner
        p.log("proxy %s %s: lỗi upstream: %s" % (self.command, file_id, e), True)
        if p.on_fail and not head:
            try:
                qs = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
                p.on_fail(file_id, rk, auth, qs, str(e))
            except Exception as cb_err:  # noqa: BLE001
                p.log("on_fail lỗi: %s" % cb_err, True)

    # ------------------------------------------------------------ có cache
    def _serve_cached(self, head):
        """Phát theo khối 8 MB: khối có trên đĩa thì đọc đĩa, thiếu thì mở 1 kết nối
        tới Google từ khối đó trở đi và dùng tiếp kết nối ấy cho các khối sau."""
        p = self.owner
        c = p.cache
        file_id, rk, auth = self._target()
        if not file_id:
            return self._fail(404, "not found")
        client_range = self.headers.get("Range")
        rng = parse_range(client_range)
        try:
            meta = c.meta(file_id)
        except ValueError:
            return self._fail(404, "bad id")
        up, up_pos = None, None
        t0 = time.time()
        if meta is None:
            # Lần đầu gặp phim này: cần biết tổng dung lượng trước khi trả lời Kodi.
            start0 = rng[0] if rng and rng[0] is not None else 0
            bs = 0 if head else (start0 // BLOCK) * BLOCK
            try:
                resp, _ = self._open_upstream(file_id, rk, "bytes=0-0" if head else "bytes=%d-" % bs, auth)
            except Exception as e:  # noqa: BLE001
                self._upstream_failed(file_id, rk, auth, e, head)
                return self._fail(502, str(e))
            status = getattr(resp, "status", None) or resp.getcode()
            total = _total_of(status, resp.headers)
            if total is None or (status != 206 and bs > 0):
                # Google không hỗ trợ tải từng đoạn cho link này → phát kiểu cũ, không cache
                resp.close()
                p.log("proxy %s: không cache được (HTTP %s, Content-Range=%s) → phát trực tiếp"
                      % (file_id, status, resp.headers.get("Content-Range")), True)
                return self._serve(head)
            meta = c.set_meta(file_id, total, resp.headers.get("Content-Type", ""))
            if head:
                resp.close()
            else:
                up, up_pos = resp, bs
        total = int(meta["total"])

        if head:
            self.send_response(200)
            self.send_header("Content-Type", meta.get("ctype") or "application/octet-stream")
            self.send_header("Content-Length", str(total))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Connection", "close")
            self.end_headers()
            return

        if rng is None:
            start, end, partial = 0, total - 1, False
        else:
            start, end, suffix = rng
            if suffix is not None:
                start, end = max(0, total - suffix), total - 1
            end = total - 1 if end is None else min(end, total - 1)
            partial = True
        if start >= total or start > end:
            if up:
                up.close()
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        if up is not None and up_pos != (start // BLOCK) * BLOCK:
            up.close()
            up, up_pos = None, None

        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", meta.get("ctype") or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        if partial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Connection", "close")
        self.end_headers()

        c.begin(file_id)
        p.active += 1
        from_disk = from_google = 0
        opens = 1 if up is not None else 0
        pos = start
        client_ok = True
        try:
            while pos <= end and client_ok:
                bi = pos // BLOCK
                bstart = bi * BLOCK
                bend = bstart + c.block_len(total, bi)  # không bao gồm
                if up is None:
                    data = c.read_block(file_id, bi, total)
                    if data is None and p.waiter:
                        data = p.waiter(file_id, bi, total)  # đang tải trước tới gần đây → chờ
                    if data is not None:
                        self.wfile.write(data[pos - bstart:end + 1 - bstart])
                        from_disk += min(end + 1, bend) - pos
                        pos = bend
                        c.touch(file_id)
                        continue
                    try:
                        up, _ = self._open_upstream(file_id, rk, "bytes=%d-" % bstart, auth)
                    except Exception as e:  # noqa: BLE001 – đã gửi header, chỉ còn cách đóng
                        self._upstream_failed(file_id, rk, auth, e, False)
                        break
                    opens += 1
                    st = getattr(up, "status", None) or up.getcode()
                    cr = up.headers.get("Content-Range") or ""
                    if st != 206 or not cr.startswith("bytes %d-" % bstart):
                        p.log("proxy %s: Google trả sai đoạn (%s %s)" % (file_id, st, cr), True)
                        break
                    up_pos = bstart
                # Đọc trọn 1 khối từ Google, vừa đọc vừa gửi phần Kodi cần.
                buf = bytearray()
                need = bend - bstart
                grace = None
                while len(buf) < need:
                    chunk = up.read(min(CHUNK, need - len(buf)))
                    if not chunk:
                        raise IOError("Google ngắt giữa chừng")
                    off = bstart + len(buf)
                    buf += chunk
                    if client_ok:
                        lo, hi = max(pos, off), min(end + 1, off + len(chunk))
                        if hi > lo:
                            try:
                                self.wfile.write(chunk[lo - off:hi - off])
                            except (OSError, socket.timeout):
                                # Kodi đóng (Stop/tua): đọc nốt khối này (tối đa 15 giây)
                                # để lần sau khỏi phải xin lại Google đoạn đó.
                                client_ok = False
                                grace = time.time() + 15
                    elif time.time() > grace:
                        buf = None
                        break
                if buf is None:
                    break
                from_google += len(buf)
                c.write_block(file_id, bi, bytes(buf))
                up_pos = bend
                pos = bend
        except (OSError, socket.timeout) as e:
            if not isinstance(e, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                p.log("proxy %s: %s" % (file_id, e), True)
        finally:
            if up is not None:
                try:
                    up.close()
                except Exception:  # noqa: BLE001
                    pass
            c.end(file_id)
            p.active -= 1
            self.close_connection = True
            src = "Telegram" if file_id.startswith("tg_") else "Google"
            p.log("proxy GET %s range=%s: %s từ đĩa, %s từ %s, %d lần mở kết nối %s (%.1fs)" % (
                file_id, client_range or "-", _mb(from_disk), _mb(from_google), src, opens, src, time.time() - t0))

    def _serve(self, head):
        p = self.owner
        file_id, rk, auth = self._target()
        if not file_id:
            return self._fail(404, "not found")
        client_range = self.headers.get("Range")
        # HEAD: hỏi Google 1 byte để biết tổng dung lượng + có hỗ trợ Range không
        rng = "bytes=0-0" if head else client_range
        t0 = time.time()
        try:
            resp, _ = self._open_upstream(file_id, rk, rng, auth)
        except Exception as e:  # noqa: BLE001 – báo lỗi cho Kodi, ghi log
            self._upstream_failed(file_id, rk, auth, e, head)
            return self._fail(502, str(e))

        status = getattr(resp, "status", None) or resp.getcode()
        uh = resp.headers
        p.log("proxy %s %s range=%s -> %s (Content-Range=%s, Accept-Ranges=%s, %.2fs)" % (
            self.command, file_id, client_range or "-", status, uh.get("Content-Range"),
            uh.get("Accept-Ranges"), time.time() - t0))
        if client_range and not client_range.startswith("bytes=0-") and status == 200:
            p.log("Google KHÔNG hỗ trợ tải từng đoạn cho link này: tua/pause có thể lỗi. "
                  "Hãy nhập API key trong Cài đặt.", True)

        p.active += 1
        try:
            if head:
                self._reply_head(status, uh)
                return
            self.send_response(status)
            for k in PASS_HEADERS:
                if uh.get(k):
                    self.send_header(k, uh.get(k))
            if status == 206 and not uh.get("Accept-Ranges"):
                self.send_header("Accept-Ranges", "bytes")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (OSError, socket.timeout):
            # Kodi đã đóng kết nối (Stop/tua) hoặc mạng rớt: chỉ cần đóng upstream.
            pass
        finally:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass
            p.active -= 1
            self.close_connection = True

    def _reply_head(self, status, uh):
        total = None
        cr = uh.get("Content-Range") or ""
        if "/" in cr:
            total = cr.rsplit("/", 1)[1]
        elif status == 200:
            total = uh.get("Content-Length")
        self.send_response(200 if status in (200, 206) else status)
        if uh.get("Content-Type"):
            self.send_header("Content-Type", uh.get("Content-Type"))
        if total and total != "*":
            self.send_header("Content-Length", total)
        if status == 206 or uh.get("Accept-Ranges") == "bytes":
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Connection", "close")
        self.end_headers()


def _total_of(status, headers):
    cr = headers.get("Content-Range") or ""
    if "/" in cr:
        t = cr.rsplit("/", 1)[1]
        return int(t) if t.isdigit() else None
    if status == 200 and (headers.get("Content-Length") or "").isdigit():
        return int(headers.get("Content-Length"))
    return None


def _mb(n):
    return "%.1f MB" % (n / 1048576.0)
