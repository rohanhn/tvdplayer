# Lịch sử phiên bản

## 1.0.0 – bản chia sẻ đầu tiên
Mã addon `plugin.video.tvdplayer`.

**Nguồn phát**
- Google Drive: phát file, duyệt thư mục (có thư mục con), tự gắn phụ đề cùng tên.
- Telegram (thử nghiệm): link video / thread / nhóm. Danh sách video lọc sẵn và xếp đúng thứ tự tập.
  Đăng nhập bằng mã QR, hỗ trợ MTProxy / SOCKS5.
- Fshare (chuyển sang VietmediaF), torrent / magnet (chuyển sang Elementum).

**Xem phim**
- Proxy nội bộ: pause / stop không treo Kodi.
- Bộ nhớ đệm trên ổ đĩa (mặc định 50 GB, xoá phim không xem lại sau 7 ngày).
- Tải trước vào máy (chạy nền, xem được trong lúc tải).
- Phim Google Drive bị khoá tải: tự sao đúng phim đó vào Drive của bạn (giới hạn 500 GB, tự dọn sau 7 ngày).

**Khác**
- Lưu link, Yêu thích, đổi tên.
- Chạy ổn định với Python trong Kodi: giao diện không nạp asyncio; service dùng asyncio thuần Python.
- Bộ test giả lập Kodi / Google / Telegram; CI trên Python 3.8 và 3.11.
