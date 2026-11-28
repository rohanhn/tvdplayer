# Lỗi thường gặp

**Xem log:** `kodi.log` nằm ở `%APPDATA%\Kodi\kodi.log` (Windows), `~/.kodi/temp/kodi.log` (Linux), hoặc
`Android/data/org.xbmc.kodi/files/.kodi/temp/kodi.log` (Android). Các dòng của addon bắt đầu bằng `[TVDPlayer]`.
Khi báo lỗi, gửi kèm các dòng này. Log có thể chứa tên phim và email, nên xem lại trước khi đăng công khai.

## Google Drive
| Thông báo / hiện tượng | Nguyên nhân & cách xử lý |
|---|---|
| *File đang bị Google khoá tải vì quá nhiều người tải (quota)* | Google tạm khoá file đó. Đăng nhập Google để addon tự sao. Nếu Google cũng từ chối sao (`Google TỪ CHỐI tạo bản sao` trong log) thì chỉ còn cách chờ. Google không công bố thời gian mở lại. Phim đã có đủ trong bộ nhớ đệm vẫn xem được |
| *Không tìm thấy (404)* | Link chưa chia sẻ "Bất kỳ ai có đường liên kết", hoặc file đã bị xoá |
| `Error 403: access_denied` khi đăng nhập | Chưa thêm Gmail vào **Test users** ([bước 2](thiet-lap-google.md#2-tạo-màn-hình-đăng-nhập-chế-độ-testing)) |
| *Google chưa xác minh ứng dụng này* | Bình thường với app tự tạo: **Nâng cao → Đi tới … (không an toàn)** |
| Hết phiên đăng nhập sau 7 ngày | Bình thường với app ở chế độ Testing. Bấm **Đăng nhập lại** |
| Chọn file JSON báo sai loại | Phải là client loại **Desktop app**, không phải *Web application* |
| Thư mục mở không ra video dù có file | Đăng nhập Google, hoặc kiểm tra định dạng (mp4, mkv, avi, ts, m2ts, mov, webm…) |

## Telegram
| Thông báo / hiện tượng | Cách xử lý |
|---|---|
| *Không kết nối được Telegram … mạng có thể đang chặn Telegram* | Bật VPN cho cả máy, hoặc nhập proxy (Cài đặt → Telegram) |
| Không nhận được mã xác nhận | Dùng **Quét mã QR**. Mã chỉ gửi vào app Telegram, không có SMS cho app bên thứ ba |
| *Telegram đã dùng hết các cách gửi mã cho lần này* | Chờ vài phút, hoặc dùng mã QR |
| *api_id / api_hash không đúng* | Chép lại từ my.telegram.org |
| *Nhóm/kênh riêng tư: tài khoản của bạn chưa tham gia* | Vào nhóm bằng app Telegram trước |
| *Không thấy tin nhắn …* | Tin đã bị xoá, hoặc link sai |
| Giật, `stream stalled` trong log | Mạng / Telegram chậm hơn tốc độ phim. Thử số yêu cầu song song 2–8, hoặc **Tải trước vào máy** |
| *Service của addon chưa chạy* | Mới cài hoặc nâng cấp: tắt hẳn Kodi rồi mở lại |

## Kodi
| Hiện tượng | Cách xử lý |
|---|---|
| Màn hình đen vài giây khi bắt đầu / dừng phim HDR | Windows đang bật / tắt HDR. Xem tuỳ chọn *Use display HDR capabilities* trong cài đặt Player của Kodi |
| Phát được nhưng tua chậm | Đoạn tua tới chưa có trên máy, phải tải. Tải trước cả tập nếu hay tua |
| Hết dung lượng ổ C | Đổi *Thư mục cache* sang ổ khác, giảm dung lượng tối đa, hoặc **Xoá toàn bộ bộ nhớ đệm** |

## Báo lỗi
Mở *Issue* trên GitHub, ghi phiên bản (Cài đặt → Add-ons → TVDPlayer), phiên bản Kodi, hệ điều hành và các dòng
`[TVDPlayer]` trong log. **Xoá email, link riêng tư, api_hash** trước khi đăng.
