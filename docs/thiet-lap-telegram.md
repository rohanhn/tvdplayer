# Thiết lập Telegram (thử nghiệm)

TVDPlayer dùng **tài khoản Telegram của chính bạn** qua API chính thức (thư viện [Telethon](https://github.com/LonamiWebs/Telethon)),
giống các ứng dụng Telegram bên thứ ba. Mỗi người tự tạo `api_id` / `api_hash` riêng.

## 1. Lấy api_id và api_hash (một lần)
1. Mở trình duyệt → <https://my.telegram.org> → đăng nhập bằng số điện thoại. Mã xác nhận được gửi vào app Telegram.
2. Chọn **API development tools** → điền tên app (tuỳ ý) → tạo.
3. Chép **App api_id** (dãy số) và **App api_hash** (32 ký tự) vào Kodi:
   TVDPlayer → **Cài đặt → Telegram**.

`api_hash` là thông tin riêng, đừng chia sẻ hay đưa lên GitHub.

## 2. Đăng nhập: quét mã QR (khuyên dùng)
1. Menu chính → **Đăng nhập Telegram** → chọn **Quét mã QR bằng app Telegram trên điện thoại**.
2. Trên điện thoại: Telegram → **Cài đặt → Thiết bị → Liên kết thiết bị máy tính** (một số bản ghi là *Thêm thiết bị*
   hoặc *Link Desktop Device*) → quét mã trên màn hình Kodi.
3. Mã tự đổi khoảng 30 giây một lần, bạn chờ được tối đa 3 phút. Bấm Back để huỷ.
4. Nếu tài khoản có **mật khẩu 2 lớp**, Kodi hỏi tiếp mật khẩu.

Cách **nhập số điện thoại + mã** vẫn còn, nhưng với app bên thứ ba Telegram chỉ gửi mã vào app Telegram đang đăng nhập
(không gửi SMS), và có lúc mã không tới. Addon báo rõ mã được gửi đi đâu và có nút **Gửi lại**.

## 3. Nếu mạng chặn Telegram
Ở một số nơi, nhà mạng chặn Telegram. Có hai cách:
- **Bật VPN cho cả máy**: TVDPlayer dùng luôn VPN đó.
- **Dùng proxy như trong app Telegram:** Cài đặt → Telegram → **Proxy**: *MTProxy* hoặc *SOCKS5*. Nhập máy chủ / cổng /
  secret, hoặc dán nguyên link `tg://proxy?server=…&port=…&secret=…` vào ô *Máy chủ*.
  MTProxy có secret bắt đầu bằng `ee` (fake-TLS) **chưa được hỗ trợ** bởi Telethon.

## 4. Tốc độ
- Xem `kodi.log`, các dòng `[TVDPlayer] telegram: …`:
  - `giải mã AES bằng OpenSSL (…)`: tốt. Nếu thấy `Python thuần – RẤT CHẬM` thì không đủ để xem phim.
  - `đọc X MB trong Ys = Z MB/s (… Telegram trả mỗi gói 512 KB sau trung bình …s)`: tốc độ thật và độ trễ phía Telegram.
- Phim 4K thường cần vài MB/s liên tục. Nếu chậm:
  - thử **Số yêu cầu tải song song** (Cài đặt → Telegram) ở mức 2, 4, 6, 8;
  - hoặc **Tải trước vào máy** rồi xem ([hướng dẫn](huong-dan-su-dung.md#tải-trước-vào-máy)).
- Telegram công bố tài khoản Premium được tải "nhanh nhất có thể", nghĩa là tài khoản thường có thể bị giới hạn tốc độ.

## Dữ liệu được lưu ở đâu
Phiên đăng nhập nằm trong `…/userdata/addon_data/plugin.video.gdrivelink/telegram.session` trên máy bạn. Ai có file này
sẽ dùng được tài khoản Telegram của bạn, nên **đừng chia sẻ**. **Đăng xuất** trong Cài đặt → Telegram sẽ đăng xuất phiên
trên Telegram và xoá file. Bạn cũng xem và đăng xuất được phiên "Kodi / TVDPlayer" trong app Telegram → Cài đặt → Thiết bị.
