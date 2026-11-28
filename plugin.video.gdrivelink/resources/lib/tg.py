# -*- coding: utf-8 -*-
"""Telegram cho addon (THỬ NGHIỆM, bản 1.5).

Service giữ 1 kết nối Telegram (Telethon, tài khoản của chính bạn) chạy trong 1 luồng riêng
có vòng lặp asyncio. Proxy gọi open_stream() để lấy một "phản hồi" giống HTTP 206 rồi đọc
như đọc từ Google – nhờ vậy dùng lại nguyên proxy + cache đĩa của 1.4.

Tải song song PARALLEL yêu cầu 512 KB (giới hạn tối đa mỗi yêu cầu của Telegram).
Module không import xbmc để test độc lập.
"""
import asyncio
import json
import os
import queue
import re
import threading
import time

from .tglink import (VIDEO_EXT, parse_link, thread_id, split_thread_id, split_id,  # noqa: F401
                     natural_key, _is_video, parse_proxy_link)

CHUNK = 512 * 1024
PARALLEL = 4
QUEUE_CHUNKS = 24          # đệm tối đa 12 MB trong RAM cho mỗi luồng phát
CALL_TIMEOUT = 60

class TgError(Exception):
    pass


def client_kwargs(proxy):
    """Tham số proxy cho TelegramClient."""
    if not proxy or not proxy.get("host"):
        return {}
    if proxy["type"] == "mtproxy":
        secret = proxy.get("secret", "")
        if secret.lower().startswith("ee"):
            raise TgError("MTProxy dạng 'ee…' (fake-TLS) chưa được hỗ trợ – dùng proxy có secret 'dd…' "
                          "hoặc SOCKS5, hoặc bật VPN cho cả máy")
        from telethon import connection
        return {"connection": connection.ConnectionTcpMTProxyRandomizedIntermediate,
                "proxy": (proxy["host"], int(proxy["port"]), secret)}
    return {"proxy": {"proxy_type": "socks5", "addr": proxy["host"], "port": int(proxy["port"]),
                      "username": proxy.get("user") or None, "password": proxy.get("pass") or None,
                      "rdns": True}}


class _Headers(dict):
    def get(self, k, default=None):  # không phân biệt hoa thường như HTTP
        for key, v in self.items():
            if key.lower() == k.lower():
                return v
        return default


class TgStream(object):
    """Đối tượng giống http.client.HTTPResponse (status, headers, read, close)."""

    def __init__(self, service, peer, msg_id, start, end):
        self.svc = service
        self.status = 206
        self._q = queue.Queue(maxsize=QUEUE_CHUNKS)
        self._buf = bytearray()
        self._eof = False
        self._closed = threading.Event()
        info = service.call(service._info(peer, msg_id))
        size = info["size"]
        if start >= size:
            raise TgError("vị trí %d vượt quá dung lượng %d" % (start, size))
        end = size - 1 if end is None else min(end, size - 1)
        self.size, self.start, self.end = size, start, end
        self.headers = _Headers({
            "Content-Type": info["mime"] or "application/octet-stream",
            "Content-Range": "bytes %d-%d/%d" % (start, end, size),
            "Content-Length": str(end - start + 1),
            "Accept-Ranges": "bytes",
        })
        self.bytes = 0
        self.lat_sum, self.lat_n = 0.0, 0
        self.t0 = time.time()
        self._fut = asyncio.run_coroutine_threadsafe(self._produce(peer, msg_id), service.loop)

    def getcode(self):
        return self.status

    async def _put(self, item):
        while not self._closed.is_set():
            try:
                self._q.put_nowait(item)
                return True
            except queue.Full:
                await asyncio.sleep(0.05)  # Kodi đang pause / đọc chậm
        return False

    async def _produce(self, peer, msg_id):
        svc = self.svc
        base = self.start - self.start % CHUNK
        pos = base
        stop = self.end + 1
        retried = False
        try:
            while pos < stop and not self._closed.is_set():
                msg = await svc._message(peer, msg_id, fresh=retried)
                n = svc.parallel
                iters = [svc.client.iter_download(msg.media, offset=pos + k * CHUNK, stride=n * CHUNK,
                                                  chunk_size=CHUNK, request_size=CHUNK)
                         for k in range(n)]
                tasks = [asyncio.ensure_future(it.__anext__()) for it in iters]
                born = [time.time()] * n
                k = 0
                try:
                    while pos < stop and not self._closed.is_set():
                        try:
                            chunk = bytes(await tasks[k])
                        except StopAsyncIteration:
                            break
                        self.lat_sum += time.time() - born[k]   # thời gian chờ Telegram trả 512 KB
                        self.lat_n += 1
                        tasks[k] = asyncio.ensure_future(iters[k].__anext__())
                        born[k] = time.time()
                        k = (k + 1) % n
                        lo = max(self.start - pos, 0)
                        hi = min(len(chunk), stop - pos)
                        if hi > lo and not await self._put(chunk[lo:hi]):
                            break
                        pos += len(chunk)
                        if len(chunk) < CHUNK:
                            break
                    break  # xong (hoặc Kodi đóng)
                except Exception as e:  # noqa: BLE001
                    if "FileReference" in type(e).__name__ and not retried:
                        retried = True  # tham chiếu file hết hạn → lấy lại tin nhắn, chạy tiếp
                        continue
                    raise
                finally:
                    for t in tasks:
                        t.cancel()
                    for it in iters:
                        try:
                            await it.close()
                        except Exception:  # noqa: BLE001
                            pass
            await self._put(None)
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001
            svc.log("telegram: lỗi tải %s/%s: %s: %s" % (peer, msg_id, type(e).__name__, e), True)
            await self._put(e)

    def read(self, n=-1):
        while (n < 0 or len(self._buf) < n) and not self._eof:
            try:
                item = self._q.get(timeout=CALL_TIMEOUT)
            except queue.Empty:
                raise IOError("Telegram không trả dữ liệu sau %d giây" % CALL_TIMEOUT)
            if item is None:
                self._eof = True
            elif isinstance(item, Exception):
                self._eof = True
                raise IOError("Telegram: %s" % item)
            else:
                self._buf += item
        if n < 0:
            out, self._buf = bytes(self._buf), bytearray()
        else:
            out, self._buf = bytes(self._buf[:n]), self._buf[n:]
        self.bytes += len(out)
        return out

    def close(self):
        if self._closed.is_set():
            return
        self._closed.set()
        self._fut.cancel()
        dt = time.time() - self.t0
        if self.bytes > 4 * CHUNK:
            lat = (self.lat_sum / self.lat_n) if self.lat_n else 0
            self.svc.log("telegram: đọc %.1f MB trong %.1fs = %.2f MB/s (%d luồng song song; Telegram trả mỗi "
                         "gói 512 KB sau trung bình %.1fs ≈ %.2f MB/s mỗi luồng)"
                         % (self.bytes / 1048576.0, dt, self.bytes / 1048576.0 / max(dt, 0.001), self.svc.parallel,
                            lat, (0.5 / lat) if lat else 0))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TgService(object):
    def __init__(self, session_path, api_id, api_hash, log, proxy=None, parallel=None):
        self.session_path = session_path
        self.api_id = int(api_id) if str(api_id or "").strip().isdigit() else 0
        self.api_hash = (api_hash or "").strip()
        self.proxy = proxy
        self.parallel = max(1, min(16, int(parallel or PARALLEL)))
        self.log = log
        self.loop = None
        self.client = None
        self.thread = None
        self._ready = threading.Event()
        self._msgs = {}           # (peer, msg) -> (message, time)
        self._entities = {}
        self._phone = None
        self._phone_hash = None
        self.start_error = None

    def configured(self):
        return bool(self.api_id and self.api_hash)

    # ------------------------------------------------------------ vòng lặp
    def start(self):
        if not self.configured():
            return False
        self.thread = threading.Thread(target=self._run, name="gdrivelink-telegram")
        self.thread.daemon = True
        self.thread.start()
        self._ready.wait(30)
        if self.client is None:
            return False
        try:
            self.call(asyncio.sleep(0), 40)  # kết nối lần đầu
            return True
        except TgError as e:
            self.start_error = str(e)
            return False  # vòng lặp vẫn chạy: lần gọi sau sẽ thử kết nối lại

    def _run(self):
        # SelectorEventLoop: không dùng module _overlapped (Proactor) trên Windows; Telethon chỉ cần socket.
        self.loop = asyncio.SelectorEventLoop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._create())
        except Exception as e:  # noqa: BLE001
            self.start_error = "%s: %s" % (type(e).__name__, e)
            self.log("telegram: không tạo được kết nối: %s" % self.start_error, True)
            self.client = None
            self._ready.set()
            return
        self._ready.set()
        try:
            self.loop.run_forever()
        finally:  # đóng gọn: huỷ các tác vụ còn chạy rồi mới đóng vòng lặp (tránh lỗi 'Event loop is closed')
            try:
                pending = [t for t in asyncio.all_tasks(self.loop) if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            self.loop.close()

    async def _create(self):
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.crypto import libssl
        self.log("telegram: giải mã AES bằng %s" % (
            ("OpenSSL (%s)" % libssl.LOADED_FROM) if libssl.decrypt_ige
            else "Python thuần – RẤT CHẬM, không đủ để xem phim"), not libssl.decrypt_ige)
        saved = ""
        try:
            with open(self.session_path, "r") as f:
                saved = f.read().strip()
        except OSError:
            pass
        kw = client_kwargs(self.proxy)
        if kw:
            self.log("telegram: kết nối qua %s %s:%s" % (self.proxy["type"], self.proxy["host"], self.proxy["port"]))
        self.client = self._new_client(saved)

    def _new_client(self, saved=""):
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        return TelegramClient(StringSession(saved), self.api_id, self.api_hash,
                              device_model="Kodi", app_version="TVDPlayer",
                              flood_sleep_threshold=30, connection_retries=2, retry_delay=1,
                              **client_kwargs(self.proxy))

    async def _connected(self, coro):
        """Chạy coro sau khi chắc chắn đã kết nối (tự nối lại nếu mạng vừa rớt)."""
        if not self.client.is_connected():
            try:
                await self.client.connect()
                self.start_error = None
            except Exception as e:  # noqa: BLE001
                coro.close()
                self.start_error = _friendly(e)
                raise TgError("Không kết nối được Telegram: %s" % self.start_error)
        return await coro

    def call(self, coro, timeout=CALL_TIMEOUT):
        if not self.client:
            coro.close()
            raise TgError(self.start_error or "Telegram chưa sẵn sàng (thiếu api_id/api_hash?)")
        fut = asyncio.run_coroutine_threadsafe(self._connected(coro), self.loop)
        try:
            return fut.result(timeout)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, TgError):
                raise
            raise TgError(_friendly(e))

    def stop(self):
        if self.loop and self.client and not self.loop.is_closed():
            try:
                fut = asyncio.run_coroutine_threadsafe(self.client.disconnect(), self.loop)
                fut.result(2)
            except Exception:  # noqa: BLE001
                pass
            try:
                self.loop.call_soon_threadsafe(self.loop.stop)
            except RuntimeError:
                pass
            if self.thread:
                self.thread.join(2)  # Kodi chỉ chờ service 5 giây khi thoát

    def _save_session(self):
        d = os.path.dirname(self.session_path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        tmp = self.session_path + ".tmp"
        with open(tmp, "w") as f:
            f.write(self.client.session.save())
        os.replace(tmp, self.session_path)

    # ------------------------------------------------------------ đăng nhập
    async def _status(self):
        if not await self.client.is_user_authorized():
            return {"logged_in": False}
        me = await self.client.get_me()
        name = " ".join(x for x in (me.first_name, me.last_name) if x) or ""
        return {"logged_in": True, "name": name, "username": me.username or "",
                "phone": ("+" + me.phone[:-4] + "****") if me.phone else ""}

    async def _send_code(self, phone, resend=False):
        if resend:
            phone = self._phone or phone
        r = await self.client.send_code_request(phone)  # lần 2 cùng số = Telegram gửi lại (thường đổi kênh)
        self._phone = phone
        if getattr(r, "phone_code_hash", None):
            self._phone_hash = r.phone_code_hash
        out = describe_sent_code(r)
        self.log("telegram: đã xin mã đăng nhập (%s) → %s; lần sau: %s, chờ %ss"
                 % ("gửi lại" if resend else "lần đầu", out["type"], out.get("next") or "-", out.get("timeout") or "-"))
        return out

    async def _sign_in(self, code=None, password=None):
        from telethon import errors
        try:
            if password is not None:
                await self.client.sign_in(password=password)
            else:
                await self.client.sign_in(phone=self._phone, code=code, phone_code_hash=self._phone_hash)
        except errors.SessionPasswordNeededError:
            return {"need_password": True}
        self._save_session()
        return dict(await self._status(), ok=True)

    # ------------------------------------------------------------ đăng nhập bằng mã QR
    async def _qr_start(self):
        """Tạo mã QR mới (Telegram cho mỗi mã khoảng 30 giây). Ghi ảnh PNG, trả về đường dẫn."""
        if getattr(self, "_qr_task", None) and not self._qr_task.done():
            self._qr_task.cancel()
        if await self.client.is_user_authorized():
            return dict(await self._status(), state="ok")
        self._qr = await self.client.qr_login()
        self._qr_n = getattr(self, "_qr_n", 0) + 1
        path = os.path.join(os.path.dirname(self.session_path) or ".", "tg_qr_%d.png" % (self._qr_n % 20))
        write_qr_png(self._qr.url, path)
        self._qr_state = {"state": "waiting"}
        self._qr_task = asyncio.ensure_future(self._qr_waiter(self._qr))
        left = (self._qr.expires.timestamp() - time.time())
        self.log("telegram: đã tạo mã QR đăng nhập (hết hạn sau %.0fs)" % left)
        return {"state": "waiting", "image": path, "expires_in": int(left)}

    async def _qr_waiter(self, qr):
        from telethon import errors
        try:
            await qr.wait()
            self._save_session()
            self._qr_state = dict(await self._status(), state="ok")
            self.log("telegram: đăng nhập bằng mã QR thành công")
        except errors.SessionPasswordNeededError:
            self._qr_state = {"state": "need_password"}
        except asyncio.TimeoutError:
            self._qr_state = {"state": "expired"}
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self._qr_state = {"state": "error", "error": _friendly(e)}
            self.log("telegram: đăng nhập QR lỗi: %s" % self._qr_state["error"], True)

    async def _qr_poll(self):
        return dict(getattr(self, "_qr_state", None) or {"state": "none"})

    async def _qr_cancel(self):
        if getattr(self, "_qr_task", None) and not self._qr_task.done():
            self._qr_task.cancel()
        self._qr_state = {"state": "none"}
        return {"ok": True}

    async def _logout(self):
        try:
            await self.client.log_out()
        finally:
            try:
                os.remove(self.session_path)
            except OSError:
                pass
            self.client = self._new_client("")
            await self.client.connect()
        return {"ok": True}

    # ------------------------------------------------------------ tin nhắn
    async def _entity(self, peer):
        if peer in self._entities:
            return self._entities[peer]
        if peer.startswith("-") and peer[1:].isdigit():
            from telethon.tl.types import PeerChannel
            try:
                ent = await self.client.get_entity(PeerChannel(int(peer[1:])))
            except ValueError:
                await self.client.get_dialogs()  # nạp danh sách nhóm đã tham gia để biết access hash
                ent = await self.client.get_entity(PeerChannel(int(peer[1:])))
        else:
            ent = await self.client.get_entity(peer)
        self._entities[peer] = ent
        return ent

    async def _message(self, peer, msg_id, fresh=False):
        key = (peer, msg_id)
        hit = self._msgs.get(key)
        if hit and not fresh and time.time() - hit[1] < 1800:
            return hit[0]
        if not await self.client.is_user_authorized():
            raise TgError("Chưa đăng nhập Telegram (Cài đặt → Telegram → Đăng nhập)")
        ent = await self._entity(peer)
        msg = await self.client.get_messages(ent, ids=msg_id)
        if msg is None:
            raise TgError("Không thấy tin nhắn %d (đã bị xoá, hoặc tài khoản chưa vào nhóm này)" % msg_id)
        if not msg.file:
            raise TgError("Tin nhắn %d không có file video" % msg_id)
        self._msgs[key] = (msg, time.time())
        return msg

    # ------------------------------------------------------------ thread / nhóm
    LIST_TTL = 600
    MAX_SCAN = 5000

    async def _resolve(self, link):
        """Link người dùng dán → file để phát, hoặc thread/nhóm để liệt kê."""
        ent = await self._entity(link["peer"])
        title = getattr(ent, "title", None) or link["peer"]
        if link["msg"] is None:
            return {"kind": "chat", "peer": link["peer"], "topic": 0, "title": title}
        msg = await self.client.get_messages(ent, ids=link["msg"])
        if msg is None:
            if link["topic"]:
                return {"kind": "thread", "peer": link["peer"], "topic": link["topic"], "title": title}
            raise TgError("Không thấy tin nhắn %d (đã bị xoá, hoặc tài khoản chưa vào nhóm này)" % link["msg"])
        if getattr(msg, "file", None) and _is_video(msg.file):
            self._msgs[(link["peer"], link["msg"])] = (msg, time.time())
            info = await self._info(link["peer"], link["msg"])
            return dict(info, kind="file", id="tg_%s_%d" % (link["peer"], link["msg"]))
        # Không phải video → coi là thread: chủ đề (forum topic) hoặc chuỗi trả lời của tin này
        action = getattr(msg, "action", None)
        topic = link["topic"] or link["msg"]
        name = getattr(action, "title", None) or (msg.message or "").strip().split("\n")[0][:80]
        if not name:
            name = "%s #%d" % (title, topic)
        return {"kind": "thread", "peer": link["peer"], "topic": topic, "title": name}

    async def _topics(self, ent):
        from telethon.tl.functions.messages import GetForumTopicsRequest
        out, off_date, off_id, off_topic = [], None, 0, 0
        for _ in range(20):
            r = await self.client(GetForumTopicsRequest(peer=ent, offset_date=off_date, offset_id=off_id,
                                                        offset_topic=off_topic, limit=100))
            topics = [t for t in r.topics if getattr(t, "title", None)]
            if not topics:
                break
            out += [{"topic": t.id, "title": t.title, "pinned": bool(getattr(t, "pinned", False))} for t in topics]
            last = r.topics[-1]
            off_topic, off_id = last.id, last.top_message
            by_id = {m.id: m for m in r.messages}
            off_date = getattr(by_id.get(last.top_message), "date", None)
            if len(r.topics) < 100:
                break
        return out

    async def _search_files(self, ent, top_id):
        """Tin có file trong 1 chủ đề (hoặc cả nhóm khi top_id=0). Telegram lọc sẵn, không phải đọc chat."""
        from telethon.tl.functions.messages import SearchRequest
        from telethon.tl.types import InputMessagesFilterDocument, InputMessagesFilterVideo
        found = {}
        for flt in (InputMessagesFilterDocument(), InputMessagesFilterVideo()):
            off = 0
            while len(found) < self.MAX_SCAN:
                r = await self.client(SearchRequest(peer=ent, q="", filter=flt, min_date=None, max_date=None,
                                                    offset_id=off, add_offset=0, limit=100, max_id=0, min_id=0,
                                                    hash=0, top_msg_id=top_id or None))
                msgs = [m for m in getattr(r, "messages", []) if getattr(m, "id", None)]
                if not msgs:
                    break
                for m in msgs:
                    found[m.id] = m
                off = msgs[-1].id
                if len(msgs) < 100:
                    break
        return list(found.values())

    async def _replies(self, ent, top_id):
        """Dự phòng: chuỗi trả lời (bình luận kênh / thread nhóm không chia chủ đề)."""
        out = []
        async for m in self.client.iter_messages(ent, reply_to=top_id, limit=self.MAX_SCAN):
            if getattr(m, "file", None):
                out.append(m)
        return out

    async def _list(self, peer, topic, refresh=False):
        key = ("list", peer, topic)
        hit = self._msgs.get(key)
        if hit and not refresh and time.time() - hit[1] < self.LIST_TTL:
            return hit[0]
        if not await self.client.is_user_authorized():
            raise TgError("Chưa đăng nhập Telegram")
        ent = await self._entity(peer)
        title = getattr(ent, "title", None) or peer
        if not topic and getattr(ent, "forum", False):
            out = {"title": title, "topics": await self._topics(ent)}
            self._msgs[key] = (out, time.time())
            return out
        try:
            msgs = await self._search_files(ent, topic)
        except Exception as e:  # noqa: BLE001 – vài loại thread không tìm theo chủ đề được
            self.log("telegram: tìm file theo chủ đề lỗi (%s) → đọc chuỗi trả lời" % _friendly(e), True)
            msgs = await self._replies(ent, topic)
        items = []
        for m in msgs:
            f = getattr(m, "file", None)
            if not f or not _is_video(f):
                continue
            self._msgs[(peer, m.id)] = (m, time.time())  # bấm xem khỏi phải hỏi lại Telegram
            name = f.name or ((m.message or "").strip().split("\n")[0][:120] + (f.ext or ".mp4")) \
                or "Video %d%s" % (m.id, f.ext or "")
            items.append({"id": "tg_%s_%d" % (peer, m.id), "name": name, "size": int(f.size or 0),
                          "duration": int(getattr(f, "duration", 0) or 0),
                          "height": int(getattr(f, "height", 0) or 0), "msg": m.id})
        items.sort(key=lambda x: (natural_key(x["name"]), x["msg"]))
        out = {"title": title, "items": items}
        self._msgs[key] = (out, time.time())
        self.log("telegram: %s/%s: %d video" % (peer, topic, len(items)))
        return out

    async def _info(self, peer, msg_id):
        msg = await self._message(peer, msg_id)
        f = msg.file
        name = f.name or ""
        if not name:
            ext = (f.ext or ".mp4")
            name = "Telegram %s %d%s" % (peer, msg_id, ext)
        return {"name": name, "size": int(f.size or 0), "mime": f.mime_type or "",
                "caption": (msg.message or "")[:300], "duration": int(getattr(f, "duration", 0) or 0),
                "height": int(getattr(f, "height", 0) or 0)}

    # ------------------------------------------------------------ cho proxy
    def open_stream(self, file_id, rng):
        peer, msg_id = split_id(file_id)
        start, end = 0, None
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a or 0)
            end = int(b) if b else None
        return TgStream(self, peer, msg_id, start, end)

    def api(self, action, q):
        """Lệnh từ plugin (qua HTTP nội bộ). Trả về dict, ném TgError."""
        if not self.configured():
            raise TgError("Chưa nhập api_id / api_hash (Cài đặt → Telegram)")
        if action == "status":
            return self.call(self._status())
        if action == "send_code":
            return self.call(self._send_code(q.get("phone", "")))
        if action == "resend":
            return self.call(self._send_code("", resend=True))
        if action == "sign_in":
            return self.call(self._sign_in(code=q.get("code", "")))
        if action == "password":
            return self.call(self._sign_in(password=q.get("password", "")))
        if action == "logout":
            return self.call(self._logout())
        if action == "qr_start":
            return self.call(self._qr_start())
        if action == "qr_poll":
            return self.call(self._qr_poll(), 10)
        if action == "qr_cancel":
            return self.call(self._qr_cancel(), 10)
        if action == "resolve":
            link = parse_link(q.get("link", ""))
            if not link:
                raise TgError("Link Telegram không hợp lệ")
            return self.call(self._resolve(link))
        if action == "list":
            return self.call(self._list(q.get("peer", ""), int(q.get("topic") or 0), q.get("refresh") == "1"), 180)
        if action == "info":
            link = parse_link(q.get("link", "")) if q.get("link") else None
            if link and link["msg"] is None:
                raise TgError("Đây là link nhóm, không phải link video")
            peer, msg_id = (link["peer"], link["msg"]) if link else split_id(q.get("id", ""))
            info = self.call(self._info(peer, msg_id))
            info["id"] = "tg_%s_%d" % (peer, msg_id)
            return info
        raise TgError("lệnh lạ: %s" % action)


_CODE_WHERE = {
    "SentCodeTypeApp": "vào APP TELEGRAM của bạn (điện thoại/máy tính đang đăng nhập): "
                       "tin nhắn từ tài khoản 'Telegram' có dấu tích xanh",
    "SentCodeTypeSms": "qua SMS tới số điện thoại",
    "SentCodeTypeSmsWord": "qua SMS (mã là 1 từ)",
    "SentCodeTypeSmsPhrase": "qua SMS (mã là 1 cụm từ)",
    "SentCodeTypeCall": "bằng CUỘC GỌI đọc mã",
    "SentCodeTypeFlashCall": "bằng cuộc gọi nhỡ (mã là các số cuối của số gọi đến)",
    "SentCodeTypeMissedCall": "bằng cuộc gọi nhỡ (mã là các số cuối của số gọi đến)",
    "SentCodeTypeEmailCode": "qua EMAIL đăng nhập",
    "SentCodeTypeFragmentSms": "qua Fragment (số ảo)",
    "SentCodeTypeFirebaseSms": "qua SMS",
    "SentCodeTypeSetUpEmailRequired": "",
}
_NEXT = {"CodeTypeSms": "SMS", "CodeTypeCall": "cuộc gọi", "CodeTypeFlashCall": "cuộc gọi nhỡ",
         "CodeTypeMissedCall": "cuộc gọi nhỡ", "CodeTypeFragmentSms": "Fragment"}


def describe_sent_code(r):
    """SentCode của Telegram → {type, where, length, next, timeout, email_setup}."""
    t = type(getattr(r, "type", None)).__name__
    where = _CODE_WHERE.get(t, t)
    if t == "SentCodeTypeEmailCode" and getattr(r.type, "email_pattern", ""):
        where += " (%s)" % r.type.email_pattern
    nxt = type(r.next_type).__name__ if getattr(r, "next_type", None) is not None else ""
    return {"type": t, "where": where, "length": int(getattr(r.type, "length", 0) or 0),
            "next": _NEXT.get(nxt, nxt), "timeout": int(getattr(r, "timeout", 0) or 0),
            "email_setup": t == "SentCodeTypeSetUpEmailRequired"}


_MESSAGES = {
    "PhoneNumberInvalidError": "Số điện thoại không đúng (nhập dạng +84...)",
    "PhoneCodeInvalidError": "Mã xác nhận sai",
    "PhoneCodeExpiredError": "Mã xác nhận đã hết hạn, gửi lại mã",
    "PasswordHashInvalidError": "Mật khẩu 2 lớp (2FA) sai",
    "ApiIdInvalidError": "api_id / api_hash không đúng (lấy lại ở my.telegram.org)",
    "ChannelPrivateError": "Nhóm/kênh riêng tư: tài khoản của bạn chưa tham gia",
    "UsernameNotOccupiedError": "Không có nhóm/kênh với tên này",
    "UsernameInvalidError": "Tên nhóm/kênh không hợp lệ",
    "FloodWaitError": "Telegram yêu cầu chờ",
    "SendCodeUnavailableError": "Telegram đã dùng hết các cách gửi mã cho lần này – chờ vài phút rồi xin mã mới",
    "PhoneNumberBannedError": "Số điện thoại này bị Telegram khoá",
    "PhoneNumberFloodError": "Xin mã quá nhiều lần – chờ một lúc rồi thử lại",
    "PhoneNumberUnoccupiedError": "Số này chưa có tài khoản Telegram",
}


def _friendly(e):
    name = type(e).__name__
    base = _MESSAGES.get(name)
    if name == "FloodWaitError":
        return "%s %s giây rồi thử lại" % (base, getattr(e, "seconds", "?"))
    if base:
        return base
    if name == "TimeoutError":
        return "Telegram không phản hồi (hết thời gian chờ)"
    if name in ("ConnectionError", "OSError", "IncompleteReadError", "ConnectionRefusedError",
                "ConnectionResetError", "ProxyError", "ProxyConnectionError", "ProxyTimeoutError"):
        return ("%s: %s – mạng có thể đang chặn Telegram: bật VPN cho cả máy, hoặc nhập proxy "
                "trong Cài đặt → Telegram" % (name, e))
    return "%s: %s" % (name, e)


def write_qr_png(text, path, scale=10):
    import segno
    tmp = path + ".tmp"
    segno.make(text, error="m").save(tmp, kind="png", scale=scale, border=3, dark="#000000", light="#ffffff")
    os.replace(tmp, path)
    return path


def to_json(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")
