# Hướng dẫn sử dụng TVDPlayer

Mục lục: [Menu chính](#menu-chính) · [Google Drive](#google-drive) · [Telegram](#telegram) ·
[Fshare và torrent](#fshare-và-torrent) · [Lưu link và Yêu thích](#lưu-link-và-yêu-thích) ·
[Bộ nhớ đệm](#bộ-nhớ-đệm-trên-máy) · [Tải trước](#tải-trước-vào-máy) ·
[Bản sao khi phim bị khoá tải](#bản-sao-khi-phim-google-drive-bị-khoá-tải) · [Cài đặt](#toàn-bộ-cài-đặt)

> **Menu ngữ cảnh** (nhắc nhiều trong hướng dẫn): chuột phải, phím **C** trên bàn phím, nút **Menu** trên điều khiển,
> hoặc nhấn giữ trên màn hình cảm ứng.

## Menu chính
| Mục | Dùng để |
|---|---|
| **+ Mở link** | Dán link Google Drive / Telegram / Fshare / magnet / `.torrent` |
| **Danh sách đã lưu** | Link, thư mục, thread đã lưu để xem lại |
| **Yêu thích** | Mục đã thêm vào Yêu thích |
| **Bản sao trong Drive của tôi** | (khi đã đăng nhập Google) các phim đã tự sao, dung lượng, dọn dẹp |
| **Tài khoản Google** / **Chế độ** | Tài khoản đang dùng, còn bao nhiêu ngày đăng nhập, chế độ tạo bản sao |
| **Telegram** / **Đăng nhập Telegram** | Tài khoản Telegram đang dùng |
| **Tải trước vào máy** | Tiến độ các phim đang tải trước; bấm để xem |
| **Bộ nhớ đệm trên máy: X / 50 GB** | Dung lượng đang dùng; bấm để xoá hết |
| **Cài đặt** | Mở cài đặt addon |

## Google Drive
**Link file** (`drive.google.com/file/d/<ID>/view…`): **+ Mở link** → dán → chọn *Lưu* hoặc *Không, chỉ xem* →
phim phát ngay.

**Link thư mục** (`drive.google.com/drive/folders/<ID>`): mở thành danh sách: thư mục con trước, rồi tới video
xếp theo tên. Mỗi video ghi chất lượng (1080p / 4K) và dung lượng. Đầu danh sách có nút **★ Lưu thư mục này**.

- Link phải được chia sẻ ở chế độ **"Bất kỳ ai có đường liên kết"**.
- **Phụ đề:** file `Tên phim.srt`, `Tên phim.vi.srt`, `.ass`… nằm cùng thư mục được tự gắn (tắt được trong Cài đặt → Nâng cao).
- **Không đăng nhập** vẫn xem được link công khai. **Đăng nhập Google** ([hướng dẫn](thiet-lap-google.md)) giúp mở thư mục
  ổn định hơn và tự sao phim bị khoá tải.
- Khi phát, góc màn hình báo nguồn: *Phát bản gốc (qua tài khoản Google)*, *Phát bản sao trong Drive của bạn*,
  *Phát từ bộ nhớ đệm trên máy*…

## Telegram
Cần thiết lập một lần: [docs/thiet-lap-telegram.md](thiet-lap-telegram.md). Tài khoản Telegram phải xem được nhóm hay kênh đó
(nhóm công khai, hoặc nhóm riêng bạn đã tham gia).

| Dán link | Kết quả |
|---|---|
| `t.me/<nhóm>` | Nhóm chia chủ đề: danh sách **chủ đề** (chủ đề ghim lên đầu). Nhóm thường: danh sách video |
| `t.me/<nhóm>/<thread>` | Danh sách **video trong thread / chủ đề đó** |
| `t.me/<nhóm>/<thread>/<tin>` hoặc `t.me/<nhóm>/<tin>` | Phát **video đó** |
| `t.me/c/<số>/…` | Như trên, cho nhóm **riêng** |

- Danh sách chỉ lấy **video** (bỏ ảnh, phụ đề, tin chat) và xếp theo tên, đúng thứ tự tập.
- Lấy link trên Telegram Desktop: chuột phải vào chủ đề hoặc tin nhắn → **Sao chép liên kết**.
- Thread / nhóm **Lưu** được hoặc thêm vào **Yêu thích**. Lần sau mở lại không cần dán link.
- Danh sách được nhớ 10 phút. Cuối danh sách có **↻ Tải lại danh sách** để lấy tập mới đăng.
- Trong danh sách chủ đề, dùng menu ngữ cảnh → *Thêm vào Yêu thích* để vào thẳng từng bộ phim.

## Fshare và torrent
TVDPlayer nhận link rồi **chuyển cho addon chuyên dụng** phát:

| Link | Phát bằng | Cần |
|---|---|---|
| `fshare.vn/file/…`, `fshare.vn/folder/…` | **VietmediaF** | VietmediaF đã cài và đã nhập tài khoản Fshare trong cài đặt của VietmediaF |
| `magnet:?…`, link / file `.torrent` | **Elementum** | Elementum (TVDPlayer đề nghị cài nếu máy chưa có) |

Lưu link và Yêu thích dùng như các nguồn khác (nhãn **[Fshare]** / **[Torrent]**).

## Lưu link và Yêu thích
- Khi **+ Mở link**, addon hỏi có lưu không. Bạn đặt được tên hiển thị.
- Menu ngữ cảnh trên phim / thư mục / thread: **Thêm vào Yêu thích**, **Lưu vào danh sách xem lại**.
- Trong *Danh sách đã lưu* / *Yêu thích*: menu ngữ cảnh → **Đổi tên**, **Xoá khỏi danh sách**.

## Bộ nhớ đệm trên máy
Phim đang xem được lưu xuống ổ đĩa theo từng khối 8 MB. Đoạn nào đã có thì đọc từ đĩa, không tải lại. Nhờ đó pause,
tua lùi, xem lại đều mượt, và phim Google Drive đã có **đủ** trên máy vẫn phát được khi Google đang khoá tải.

- Mặc định giới hạn **50 GB**. Vượt thì xoá phim **xem lâu nhất** trước. Phim **không xem lại sau 7 ngày** bị xoá.
  Addon kiểm tra lúc mở Kodi và mỗi 6 giờ. Phim đang phát không bao giờ bị xoá.
- Luôn chừa trống ổ đĩa ít nhất 2 GB.
- **Thư mục cache:** mặc định nằm trong thư mục dữ liệu của addon (trên Windows: ổ C, trong `%APPDATA%\Kodi\userdata\addon_data\plugin.video.gdrivelink\cache`).
  Nếu ổ C ít chỗ, đổi trong Cài đặt → Bộ nhớ đệm → *Thư mục cache* rồi khởi động lại Kodi.
- Dữ liệu là các mảnh `.blk`, **không phải file .mkv**. Chỉ xem được qua TVDPlayer.

## Tải trước vào máy
Dùng khi mạng chậm hơn tốc độ phim (4K thường cần vài MB/s): menu ngữ cảnh trên một tập (Google Drive hoặc Telegram) →
**Tải trước vào máy**.

- Addon tải cả tập ở chế độ nền, lần lượt từng phim. Bạn **xem được ngay** trong lúc đang tải: tới đoạn chưa xong thì
  Kodi chờ, không mở thêm kết nối để tranh băng thông.
- Mạng rớt thì addon tự thử lại và tải tiếp từ chỗ còn thiếu.
- Menu chính → **Tải trước vào máy**: phần trăm, tốc độ. Bấm để xem, menu ngữ cảnh → *Dừng tải trước*.
- Trong danh sách phim có nhãn `[trên máy 45%]` / `[đã có trên máy]`.
- Phần đã tải dùng chung quy tắc dọn của bộ nhớ đệm (50 GB, 7 ngày).

## Bản sao khi phim Google Drive bị khoá tải
Google tạm khoá file khi có quá nhiều người tải. Google không công bố thời gian mở lại. Khi đã đăng nhập Google, phim
**bạn bấm xem** mà bị khoá sẽ được sao **đúng phim đó** (không bao giờ cả thư mục) vào thư mục `GDrive Link Player`
trong My Drive, rồi phát bản sao. Lần sau xem lại sẽ dùng bản sao cũ.

| Cài đặt → Tài khoản Google | Mặc định |
|---|---|
| Khi bấm xem phim | Chỉ tạo bản sao khi file gốc bị khoá tải (hoặc: luôn tạo bản sao) |
| Dung lượng tối đa cho bản sao | 500 GB. Vượt thì xoá bản sao **cũ nhất** trước |
| Tự xoá bản sao cũ / Giữ tối đa | Bật / 7 ngày |

- Dọn dẹp **xoá vĩnh viễn** (Thùng rác vẫn tính dung lượng) và **chỉ** trong thư mục `GDrive Link Player`.
  Đừng để file riêng vào thư mục này.
- Menu **Bản sao trong Drive của tôi**: dung lượng, tuổi từng bản, *Dọn dẹp ngay*, menu ngữ cảnh → xoá từng bản.
- Google có thể **từ chối tạo bản sao** khi file đang bị khoá. Khi đó chỉ còn cách chờ. Addon nhớ file bị khoá trong
  24 giờ rồi thử lại.

## Toàn bộ cài đặt
| Nhóm | Mục | Mặc định |
|---|---|---|
| Tài khoản Google | Đăng nhập / Đăng xuất, chế độ tạo bản sao, giới hạn & tự dọn bản sao | 500 GB, 7 ngày |
| Telegram | api_id, api_hash, Proxy (MTProxy / SOCKS5), số yêu cầu tải song song, Đăng nhập / Đăng xuất | 4 luồng |
| Bộ nhớ đệm | Bật/tắt, dung lượng tối đa, số ngày giữ, thư mục cache, xoá toàn bộ | Bật, 50 GB, 7 ngày |
| Nâng cao | Nhập lại file client_secret, API key (chỉ khi không đăng nhập), tên thư mục bản sao, phụ đề, proxy nội bộ, Drive API | thường không cần chỉnh |

Gặp lỗi: xem [docs/loi-thuong-gap.md](loi-thuong-gap.md).
