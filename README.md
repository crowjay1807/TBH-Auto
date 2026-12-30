# TBH Auto

Tiện ích cộng đồng miễn phí cho **Taskbar Hero trên Windows x64**, ưu tiên giao diện game tiếng Việt. Ứng dụng đọc ảnh cửa sổ và điều khiển chuột. Hãy kiểm tra quy định của game trước khi dùng. Đây là dự án độc lập, không liên kết với nhà phát hành game.

## Cài đặt

1. Tải [TBH_Auto.exe từ GitHub Releases](https://github.com/crowjay1807/TBH-Auto/releases/latest). Đặt tệp vào một thư mục có quyền ghi và giữ nguyên tên. Không cần cài Python. Bản EXE chưa ký mã.
2. Mở game ở chế độ cửa sổ. Bản thử nghiệm dùng khung hình chuẩn 970 × 892 hoặc 1940 × 1784 ở DPI 200%. Giao diện và tỉ lệ khác có thể giảm độ chính xác.
3. Kiểm tra thiết lập trước khi nhấn **F4** để bật hoặc dừng. Auto dùng chuột thật. Không thao tác cùng lúc. Quan sát vài vòng đầu, nhất là khi bật cất kho và tổng hợp.

## Kho và tổng hợp

- **Không DLC** là mặc định. Dành Stash 1 cho nguyên liệu và từ Stash 2 cho trang bị. Bot đóng CUBE và quét lại túi trước khi chuyển đồ hàng loạt.
- **Có DLC** dùng chuyển nhanh. Người chơi tự chọn chế độ. Chỉ học mẫu nguyên liệu từ kho chứa toàn nguyên liệu.
- Tự động ghép trang bị tối đa 10 lượt mỗi đợt. Ghép nguyên liệu mặc định tắt.

## Đo hiệu suất

Trong **Dữ liệu**, đặt tên hồ sơ riêng cho từng tài khoản hoặc bộ rune và bấm **Áp dụng** khi Auto đang dừng. Nếu tự chọn màn trong game, chọn đúng map và độ khó trong tab này. Khi đổi map thủ công, dừng và chọn lại trước khi đo.

Auto mở STATUS lúc bắt đầu, mỗi 300 giây và khi nhận ra thông báo hoàn thành màn tiếng Việt, sau đó đóng bảng. Mini hiển thị mốc gần nhất. Vàng tính theo chênh lệch số dư, gồm cả chi tiêu. EXP hỗ trợ tăng một cấp giữa hai mốc. OCR có thể đọc nhầm hoặc bỏ lỡ thông báo. Khi bắt đầu giữa vòng, lần hoàn thành đầu tiên chỉ đặt mốc.

Bấm tiêu đề cột để xếp hạng theo EXP/phút hoặc vàng/phút. Trung bình bằng tổng giá trị hợp lệ chia cho tổng số phút tương ứng. CSV và bảng xếp hạng chỉ tính vòng hoàn chỉnh đã gán map. Dữ liệu SQLite và thiết lập nằm trong `%LOCALAPPDATA%\TBH_Auto`. Mẫu tự học nằm trong `learned_materials` và `learned_levels` cạnh EXE. Không tải dữ liệu người chơi lên GitHub.

## Chuyển màn

Bản cộng đồng kèm nhãn **1-1 và 1-2** từ ảnh PORTAL tiếng Việt. Đo thủ công dùng được cả 30 màn. Muốn tự chuyển tới màn khác, dùng **Treo Map → Từ màn → Học màn**, chọn ảnh PNG toàn cửa sổ game có PORTAL, sau đó nhấp giữa nhãn màn trên ảnh. Dùng ảnh có nhãn rõ và không bị khóa. Màn thiếu mẫu sẽ bị bỏ qua. Tính năng chuyển màn đang thử nghiệm.

## Cập nhật

Bản EXE kiểm tra bản ổn định trên GitHub sau khi mở. Trong **Khung Auto & Nhật Ký**, dừng Auto và bấm **Kiểm tra cập nhật** hoặc nút hiện phiên bản mới. Sau khi xác nhận, ứng dụng tải toàn bộ EXE, so kích thước và SHA-256 với thông tin GitHub, giữ `TBH_Auto.exe.bak` và chạy kiểm thử khởi động. Nếu kiểm thử lỗi, ứng dụng thử khôi phục bản trước. Khi cần, thoát ứng dụng và đổi tên bản dự phòng về `TBH_Auto.exe`. Giữ lại thư mục mẫu tự học. Mất mạng vẫn dùng được bản đã cài.

## Phát triển

Dùng Python 3.12 x64 và PowerShell trên Windows.

```powershell
python -m pip install -r requirements.txt
python tbh_auto_v1_1.py
./tools/build.ps1
```

CI chạy kiểm thử, đóng gói và kiểm tra EXE trên Windows. Để phát hành, cập nhật `APP_VERSION` trong `tbh_v1_1/__init__.py` và CHANGELOG, kiểm tra CI của main rồi đẩy tag dạng `vX.Y.Z` khớp phiên bản. Chỉ job phát hành trên tag có quyền ghi.

Ảnh giao diện game thuộc chủ sở hữu tương ứng. Xin đừng gửi dữ liệu tài khoản, ảnh toàn màn hình hoặc cơ sở dữ liệu cá nhân khi báo lỗi.
