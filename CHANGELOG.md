# Lịch sử phiên bản

## 1.7.0
- Đổi tên hiển thị thành **TVDPlayer**; thêm icon, fanart. Mã addon vẫn là `plugin.video.gdrivelink`.
- Sửa: trên Python 3.8 (Linux/Android) Telegram không khởi động được vì `ctypes.util.find_library` ném lỗi.
- Sắp xếp lại thành repo: hướng dẫn sử dụng, bộ test chạy được bằng 1 lệnh, công cụ đóng gói, CI.

## 1.6.x – Telegram
- 1.6.2: **Tải trước vào máy** (chạy nền, xem được trong lúc tải); log chẩn đoán tốc độ Telegram; service tắt dưới 5 giây.
- 1.6.1: sửa **Kodi crash** khi phát Telegram (phần C của asyncio không chạy an toàn trong sub-interpreter của Kodi);
  số luồng tải song song chỉnh được.
- 1.6.0: dán link **thread / nhóm** Telegram → danh sách video (lọc sẵn, xếp đúng thứ tự tập); lưu / Yêu thích thread.

## 1.5.x – Telegram (thử nghiệm)
- Xem video từ link tin nhắn `t.me/...` bằng tài khoản Telegram của bạn (Telethon), qua proxy + bộ nhớ đệm.
- Đăng nhập bằng **mã QR** (mã xác nhận Telegram có lúc không tới); proxy MTProxy / SOCKS5.

## 1.4.0
- **Bộ nhớ đệm trên ổ đĩa** (mặc định 50 GB, xoá phim không xem lại sau 7 ngày, xem lâu nhất bị xoá trước).
- Không đọc thử trước khi phát (đỡ 1 lượt tải Google); phim đã có đủ trên máy phát được cả khi Google khoá tải.

## 1.3.x
- Fshare (chuyển sang VietmediaF) và torrent (chuyển sang Elementum).
- Tự phát hiện phim bị khoá tải giữa chừng và tạo bản sao.

## 1.2.x
- Đăng nhập Google; tự sao phim bị khoá tải vào Drive của bạn; giới hạn 500 GB, tự xoá bản sao sau 7 ngày.

## 1.1.x
- Proxy nội bộ: hết treo khi pause/stop; báo rõ lý do lỗi của Google.

## 1.0.0
- Phát file / duyệt thư mục Google Drive, lưu link, Yêu thích, phụ đề cùng tên.
