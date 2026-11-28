# Kiến trúc (cho người phát triển)

```
plugin.video.gdrivelink/
├── addon.xml              # id, phiên bản, 2 điểm mở rộng: pluginsource (main.py) + service (service.py)
├── main.py                # giao diện: menu, danh sách, hộp thoại, đăng nhập. Chạy mỗi lần bấm (sub-interpreter ngắn)
├── service.py             # chạy nền suốt phiên Kodi: proxy, bộ nhớ đệm, Telegram, tải trước, dọn dẹp định kỳ
└── resources/
    ├── settings.xml
    ├── icon.png, fanart.jpg
    └── lib/
        ├── gdrive.py      # Google Drive: đọc link, liệt kê thư mục (API / trang web), link stream, sao chép, xoá
        ├── oauth.py       # OAuth Desktop app (loopback 127.0.0.1 + PKCE), refresh token
        ├── cleanup.py     # quy tắc dọn bản sao trên Drive (quá N ngày, vượt giới hạn → cũ nhất trước)
        ├── proxy.py       # HTTP proxy 127.0.0.1: Range, đọc theo khối 8 MB, cache, cổng lệnh /api/ có mã
        ├── diskcache.py   # bộ nhớ đệm trên đĩa theo khối 8 MB + quy tắc dọn
        ├── prefetch.py    # tải trước cả phim vào bộ nhớ đệm (chạy nền, proxy chờ khối đang tải)
        ├── tg.py          # Telegram (Telethon) – CHỈ service import (dùng asyncio)
        ├── tglink.py      # đọc link t.me – không asyncio, giao diện dùng được
        ├── links.py       # nhận diện mọi loại link (Drive / Telegram / Fshare / torrent)
        ├── storage.py     # danh sách JSON (đã lưu, Yêu thích, bản sao, phim bị khoá)
        └── vendor/        # Telethon, pyaes, rsa, pyasn1, python-socks, async-timeout, segno
```

## Luồng phát
1. `main.py` quyết định nguồn: phim đã đủ trong bộ nhớ đệm → bản sao trong Drive của bạn → bản gốc → tạo bản sao.
2. Kodi nhận link `http://127.0.0.1:<port>/stream/<id>/video.mkv`, trỏ tới proxy trong `service.py`.
3. Proxy trả từng khối 8 MB: khối có trên đĩa thì đọc đĩa; khối đang được tải trước thì chờ; còn lại thì mở **một** kết nối
   tới nguồn (Google: `urllib`; Telegram: `TgStream`, giả làm phản hồi HTTP 206) và dùng tiếp kết nối đó cho các khối sau.
4. Nguồn báo khoá tải → `on_fail` → service ghi nhớ 24 giờ và gọi `copy_play` để tạo bản sao rồi phát lại.

## Những điều cần nhớ khi sửa code
- **Không import `asyncio` trong `main.py`** (kể cả gián tiếp). Phần C của asyncio không chạy an toàn trong các
  sub-interpreter của Kodi và làm Kodi crash (`_asyncio.pyd`). `service.py` chặn `_asyncio` (dùng bản thuần Python) và
  dùng `SelectorEventLoop`. Test `run_tests.py` kiểm tra điều này.
- Giao diện gọi service qua `http://127.0.0.1:<port>/api/<lệnh>` với header `X-Token`. Port và token nằm trong
  Window property `gdrivelink.proxy_port` / `gdrivelink.api_token`.
- Python 3.8 (Kodi 19/20) là mức tối thiểu. CI chạy test trên 3.8 và 3.11.
- `vendor/telethon/crypto/libssl.py` là bản **viết lại**: tìm libcrypto của Python trong Kodi và chép dữ liệu nhanh.
  Khi cập nhật Telethon, nhớ giữ file này.
- Service phải dừng trong **5 giây** khi Kodi thoát, nếu quá Kodi sẽ dừng ép.

## Test
`python3 tests/run_all.py`: Kodi (`xbmc*`), Google Drive và Telegram đều là bản giả, không cần mạng.

| File | Kiểm tra |
|---|---|
| `run_tests.py` | đọc link, menu, duyệt thư mục, lưu / Yêu thích, Fshare / torrent, giao diện không nạp asyncio |
| `test_v12.py` | đăng nhập Google, bản sao, giới hạn & dọn, Telegram trong giao diện, đăng nhập QR, tải trước |
| `test_proxy.py`, `test_quota_fix.py` | proxy, Range, lỗi 403 / quota, tự tạo bản sao |
| `test_cache.py` | bộ nhớ đệm: số lần gọi nguồn, xem lại không tải lại, quy tắc dọn |
| `test_tg.py` | Telethon thật + Telegram giả: tải song song, tua, thread / chủ đề, QR, gửi lại mã |
| `test_prefetch.py` | tải trước, xem trong lúc tải, mạng ngắt, huỷ, vượt giới hạn |
| `test_drive_http.py`, `test_service.py` | gọi Drive API, dọn định kỳ |

## Phát hành
1. Tăng `version` trong `addon.xml`, ghi `CHANGELOG.md`.
2. `git tag v<phiên bản> && git push --tags`. CI chạy test, đóng gói và tạo Release kèm file zip.
