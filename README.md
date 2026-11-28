<p align="center">
  <img src="plugin.video.gdrivelink/resources/icon.png" width="128" alt="TVDPlayer">
</p>

# TVDPlayer

Addon **Kodi 19+** xem phim từ link **Google Drive**, **Telegram**, **Fshare** và **torrent**: dán link là xem.
Phát nguyên file gốc (1080p / 4K, mkv / mp4), không chuyển mã.

| Nguồn | Dán link dạng | Phát bằng |
|---|---|---|
| Google Drive | `drive.google.com/file/d/…`, `drive.google.com/drive/folders/…` | TVDPlayer |
| Telegram | `t.me/nhom`, `t.me/nhom/<thread>`, `t.me/nhom/<thread>/<tin>`, `t.me/c/…` | TVDPlayer (tài khoản Telegram của bạn) |
| Fshare | `fshare.vn/file/…`, `fshare.vn/folder/…` | chuyển sang addon VietmediaF |
| Torrent | `magnet:?xt=urn:btih:…`, link / file `.torrent` | chuyển sang addon Elementum |

## Tính năng
- **Duyệt thư mục Google Drive** (có thư mục con), tự gắn phụ đề cùng tên (`.srt`, `.ass`…).
- **Telegram:** dán link nhóm hoặc thread là có danh sách video, xếp đúng thứ tự tập (tập 2 trước tập 10).
  Đăng nhập bằng **mã QR**, hỗ trợ MTProxy / SOCKS5.
- **Lưu link** để xem lại, **Yêu thích**, đổi tên.
- **Proxy nội bộ:** pause / stop không treo Kodi.
- **Bộ nhớ đệm trên ổ đĩa** (mặc định 50 GB): xem lại, tua, pause không phải tải lại.
- **Tải trước vào máy:** tải cả tập ở chế độ nền khi mạng chậm, xem được ngay trong lúc tải.
- **Phim Google Drive bị khoá tải** ("quá nhiều người tải"): khi Google cho phép, tự sao đúng phim đó vào Drive của bạn rồi
  phát. Bản sao có giới hạn dung lượng và tự dọn sau 7 ngày.

## Cài đặt
1. Tải file `plugin.video.gdrivelink-<phiên bản>.zip` ở trang **[Releases](../../releases)**.
2. Kodi → **Cài đặt → Hệ thống → Add-ons** → bật **Nguồn không xác định** (Unknown sources).
3. **Add-ons → Cài từ file zip** (Install from zip file) → chọn file vừa tải.
4. Khởi động lại Kodi (để chạy service proxy). Addon nằm ở **Add-ons → Add-ons video → TVDPlayer**.

Nâng cấp: cài đè file zip mới. Danh sách đã lưu, Yêu thích, đăng nhập và bộ nhớ đệm vẫn giữ.

## Bắt đầu nhanh
- **Link Google Drive công khai:** **+ Mở link** → dán link → xem. Không cần thiết lập gì.
- **Mở thư mục lớn ổn định hơn, tự sao phim bị khoá:** đăng nhập Google một lần, xem
  [docs/thiet-lap-google.md](docs/thiet-lap-google.md) (khoảng 5 phút, dùng Gmail cá nhân, không cần Publish app).
- **Telegram:** lấy `api_id` / `api_hash` một lần rồi quét QR, xem [docs/thiet-lap-telegram.md](docs/thiet-lap-telegram.md).

Hướng dẫn đầy đủ: **[docs/huong-dan-su-dung.md](docs/huong-dan-su-dung.md)** ·
Lỗi thường gặp: **[docs/loi-thuong-gap.md](docs/loi-thuong-gap.md)**

## Yêu cầu
- Kodi 19 (Matrix) trở lên, Windows / Linux / Android / macOS. Đã chạy thực tế trên **Kodi 20.1 / Windows 11**.
- Telegram: Kodi cần dùng được OpenSSL để giải mã (log ghi `giải mã AES bằng OpenSSL`). Ở một số nơi mạng chặn Telegram,
  khi đó cần VPN hoặc proxy.
- Fshare: addon **VietmediaF** (đã nhập tài khoản Fshare). Torrent: addon **Elementum**.

## Lưu ý
- TVDPlayer chỉ là **trình phát**: không kèm, không lưu trữ, không chia sẻ nội dung nào. Bạn tự chịu trách nhiệm về
  quyền sử dụng nội dung mình mở.
- Đăng nhập Google / Telegram dùng **app do chính bạn tạo** (OAuth client, api_id). Thông tin đăng nhập chỉ nằm trên máy
  bạn, trong thư mục dữ liệu của addon. Đừng chia sẻ thư mục đó hay file `client_secret…json`.
- Phần Telegram vẫn ở mức **thử nghiệm**. Tốc độ phụ thuộc mạng và Telegram.

## Phát triển
```bash
python3 tests/run_all.py        # toàn bộ test – Kodi, Google, Telegram đều giả lập, không cần mạng
python3 tools/build_zip.py      # → dist/plugin.video.gdrivelink-<phiên bản>.zip
```
CI (GitHub Actions) chạy test trên Python 3.8 (Kodi 19/20) và 3.11 (Kodi 21). Đẩy tag `v1.7.0` thì CI tự tạo Release
kèm file zip. Cấu trúc mã: [docs/kien-truc.md](docs/kien-truc.md).

Mã addon là `plugin.video.gdrivelink` (tên cũ "GDrive Link Player"). Mã này được giữ nguyên để người đang dùng nâng cấp
không mất dữ liệu.

## Giấy phép
[MIT](LICENSE). Thư viện đi kèm trong `resources/lib/vendor/` giữ giấy phép riêng: Telethon (MIT), pyaes (MIT), rsa
(Apache-2.0), pyasn1 (BSD-2-Clause), python-socks (Apache-2.0), async-timeout (Apache-2.0), segno (BSD-3-Clause).
