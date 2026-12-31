# TBH Auto

Tiện ích cộng đồng miễn phí cho **Taskbar Hero trên Windows x64**, ưu tiên giao diện game tiếng Việt. Ứng dụng đọc ảnh cửa sổ và điều khiển chuột. Hãy kiểm tra quy định của game trước khi dùng. Đây là dự án độc lập, không liên kết với nhà phát hành game.


Màn hình chính gồm mở rương, tổng hợp, kho nguyên liệu và thống kê phiên. Mở **Cài đặt** để đổi phím tắt, tỷ lệ hoặc kiểm tra cập nhật. Chỉ chuyển map khi bấm Tính trong Farming Optimizer. Không mở STATUS để đo định kỳ. Dữ liệu đo cũ vẫn nằm trên máy.

Nhấn **Ẩn vào khay** hoặc thu nhỏ cửa sổ để giữ Auto chạy nền. Nhấp biểu tượng rương trong khay hệ thống để mở lại. Nhấp chuột phải để mở menu hoặc thoát. Nút X thoát ứng dụng.

## Nhánh thử nghiệm 1.1.1

- **Build** kiểm tra save mới nhất mỗi lần mở tab. Hiện chưa có bộ đọc ES3 tương thích, vì vậy không hiển thị đội hình mẫu hoặc ước tính hiệu suất tài khoản. Save không được gửi lên wiki.
- **Farming Optimizer** thử nghiệm đo Thường 1-1, sau đó dò PORTAL từ độ khó cao nhất và thử màn farm liền trước màn mở cao nhất. Chỉ lùi tiếp nếu nhận được thông báo bại trận. Khi không đo được, Auto dừng hoặc báo hết thời gian chờ sau 30 phút. Các mốc không nhập tay. Cần Windows OCR, PowerShell và giao diện game tiếng Việt. Nhấn phím dừng để hủy. Theo dõi khi thử vì việc đọc cờ, màn khóa và bại trận chưa được xác minh trong game.
- **Drop Finder** lọc tên tiếng Việt không dấu, tiếng Anh hoặc mã vật phẩm. Chọn nguyên liệu để tra cứu nguồn có thể rơi. Chọn Cơ bản, Hunter, Slayer hoặc Cả hai theo DLC nhân vật của bạn. Tỷ lệ mỗi lượt rơi = xác suất rơi rương × xác suất mở ra nguyên liệu theo [Drop Finder](https://taskbarhero.wiki/tools/drops). Tách riêng quái và boss, không cộng gộp cả vòng. Bấm tiêu đề Màn hoặc Tỷ lệ để sắp xếp. Dấu — là chưa có tỷ lệ từ wiki.
- Dữ liệu từ [Farming Optimizer](https://taskbarhero.wiki/tools/farming), [Materials](https://taskbarhero.wiki/materials) và [Database](https://taskbarhero.wiki/database). Mở lần đầu cần kết nối mạng. Dữ liệu wiki được lưu ở %LOCALAPPDATA%/TBH_Auto/wiki, tách riêng khỏi cấu hình và save.

## Cài đặt

1. Tải [TBH_Auto.exe từ GitHub Releases](https://github.com/crowjay1807/TBH-Auto/releases/latest). Đặt tệp vào một thư mục có quyền ghi và giữ nguyên tên. Không cần cài Python. Bản EXE chưa ký mã.
2. Mở game ở chế độ cửa sổ. Bản thử nghiệm dùng khung hình chuẩn 970 × 892 hoặc 1940 × 1784 ở DPI 200%. Giao diện và tỉ lệ khác có thể giảm độ chính xác.
3. Kiểm tra thiết lập trước khi nhấn **F4** để bật hoặc dừng. Auto dùng chuột thật. Không thao tác cùng lúc. Quan sát vài vòng đầu, nhất là khi bật cất kho và tổng hợp.

## Kho và tổng hợp

Chỉ tính rương khi biểu tượng biến mất sau thao tác. Auto có thể mở túi khi đạt ngưỡng rương hoặc đến chu kỳ ghép. Auto không tự đổi từ Đội hình sang Túi đồ. Sau khi ghép hay cất đồ, Auto bấm Sort ở các bảng đang mở có nút nhận diện được.


- Auto nhận diện Material Stash khi cất đồ. Cài đặt DLC cũ không còn tác dụng. Khi chưa xác định được hàng tab kho, Auto bỏ qua lần chuyển đó.
- Có DLC, Auto dùng chuyển nhanh của game. Không DLC, hãy dành kho 1 cho nguyên liệu và các kho từ 2 trở đi cho trang bị. Chỉ học mẫu từ kho chứa toàn nguyên liệu.
- Tự động ghép trang bị tối đa 10 lượt mỗi đợt. Ghép nguyên liệu mặc định tắt.

## Cập nhật

Bản v1.1.0 được phát hành sau v1.2.0. Nếu đang dùng v1.2.0 hoặc bản thử v1.2.x, hãy thoát Auto và tải v1.1.0 thủ công từ [GitHub Releases](https://github.com/crowjay1807/TBH-Auto/releases/latest).

Bản EXE kiểm tra bản ổn định trên GitHub sau khi mở. Trong **Cài đặt**, dừng Auto và bấm **Kiểm tra cập nhật** hoặc nút hiện phiên bản mới. Sau khi xác nhận, ứng dụng tải toàn bộ EXE, so kích thước và SHA-256 với thông tin GitHub, giữ `TBH_Auto.exe.bak` và chạy kiểm thử khởi động. Nếu kiểm thử lỗi, ứng dụng thử khôi phục bản trước. Khi cần, thoát ứng dụng và đổi tên bản dự phòng về `TBH_Auto.exe`. Giữ lại thư mục mẫu tự học. Mất mạng vẫn dùng được bản đã cài.

## Phát triển

Dùng Python 3.12 x64 và PowerShell trên Windows.

```powershell
python -m pip install -r requirements.txt
python tbh_auto_v1_1.py
./tools/build.ps1
```

CI chạy kiểm thử, đóng gói và kiểm tra EXE trên Windows. Để phát hành, cập nhật `APP_VERSION` trong `tbh_v1_1/__init__.py` và CHANGELOG, kiểm tra CI của main rồi đẩy tag dạng `vX.Y.Z` khớp phiên bản. Chỉ job phát hành trên tag có quyền ghi.

Ảnh giao diện game thuộc chủ sở hữu tương ứng. Xin đừng gửi dữ liệu tài khoản, ảnh toàn màn hình hoặc cơ sở dữ liệu cá nhân khi báo lỗi.
