# Đăng nhập Google (một lần, khoảng 5 phút)

Không bắt buộc: link công khai vẫn xem được khi chưa đăng nhập. Đăng nhập giúp:
- mở thư mục qua Drive API, ổn định hơn;
- tự **sao phim bị khoá tải** vào Drive của bạn (xem [hướng dẫn sử dụng](huong-dan-su-dung.md#bản-sao-khi-phim-google-drive-bị-khoá-tải)).

Bạn tự tạo một "app" Google cho riêng mình. Dùng Gmail cá nhân, **không cần Publish app**, không cần điền thông tin branding.

## 1. Tạo project và bật Google Drive API
1. Vào <https://console.cloud.google.com> → tạo project mới (tên tuỳ ý), hoặc chọn project có sẵn.
2. **APIs & Services → Library** → tìm **Google Drive API** → **Enable**.

## 2. Tạo màn hình đăng nhập (chế độ Testing)
1. Tìm **Google Auth Platform** → **Get started**.
   - App name: tuỳ ý (ví dụ `TVDPlayer của tôi`). Email hỗ trợ: Gmail của bạn.
   - Audience: **External** → điền email liên hệ → **Create**.
2. **Audience → Test users → Add users** → thêm **chính Gmail bạn sẽ đăng nhập** → Save.
   Thiếu bước này, Google sẽ chặn đăng nhập (`Error 403: access_denied`).

## 3. Tạo OAuth client loại Desktop app
**Clients → Create client** → Application type **Desktop app** → Create → **Download JSON**.
Bạn được file `client_secret_….json`. **Giữ file này cho riêng mình, không đưa lên GitHub hay chia sẻ.**

## 4. Đăng nhập trong Kodi
1. Menu chính TVDPlayer → **Đăng nhập Google** → chọn file `client_secret_….json` (thường ở thư mục Downloads).
2. Trình duyệt mở trang Google → chọn Gmail của bạn.
3. Gặp cảnh báo *"Google chưa xác minh ứng dụng này"* → **Nâng cao** → **Đi tới … (không an toàn)** → **Tiếp tục**.
   Đây là app do chính bạn tạo và chỉ bạn dùng.
4. Menu chính hiện **Tài khoản Google: <gmail> (còn N ngày)**.

### Kodi trên TV / box không có trình duyệt
Ở bước 2, bấm **Huỷ** → **Nhập tay** → mở link hiện ra bằng điện thoại và đăng nhập. Trang cuối sẽ báo
*"không kết nối được 127.0.0.1"*, đó là bình thường. Chép **cả địa chỉ trang đó** rồi dán vào Kodi.

## Đăng nhập lại mỗi 7 ngày
App ở chế độ *Testing* nên Google chỉ giữ đăng nhập trong 7 ngày. Khi còn dưới 1 ngày, menu chính hiện chữ màu cam.
Lúc hết hạn và bạn bấm xem phim, addon hỏi **Đăng nhập lại** → trình duyệt mở → chọn tài khoản → Tiếp tục.
Không phải chọn lại file JSON. Muốn bỏ hẳn bước này thì phải Publish app, khi đó Google yêu cầu điền thêm thông tin.

## Dữ liệu được lưu ở đâu
Token đăng nhập nằm trong thư mục dữ liệu của addon trên máy bạn (`…/userdata/addon_data/plugin.video.gdrivelink/token.json`).
**Đăng xuất** trong Cài đặt → Tài khoản Google sẽ thu hồi token và xoá file này.
