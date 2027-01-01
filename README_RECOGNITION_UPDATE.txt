# Bản cập nhật V9 – Module nhận diện độc lập

## Cách sử dụng trên máy khách
1. Mở phần mềm > CÀI ĐẶT.
2. Trong mục CẬP NHẬT NHẬN DIỆN BIA, chọn file `red_target.py` do nhà phát triển cung cấp.
3. Phần mềm kiểm tra API trước khi cài. Nếu hợp lệ, nhấn Lưu.
4. Module mới được nạp trong luồng xử lý; các lượt chụp tiếp theo sử dụng module mới. Không cần cài lại bộ cài.

Chỉ chọn file Python từ nguồn đáng tin cậy. File `.py` có thể thực thi mã trên máy tính.

## Lưu trữ
- Module tùy chỉnh: `%LOCALAPPDATA%\\LTSoftware\\ShootingApp_BiaDo\\recognition\\red_target.py` (đường dẫn thực tế do `platformdirs` xác định).
- Bản cũ được sao lưu trong thư mục `recognition\\backups`.
- Chọn “Dùng bản mặc định” để bỏ module tùy chỉnh và quay về module tích hợp.

## Đóng gói
Giữ `--onedir`. Bảo đảm PyInstaller thu thập module mặc định:
`--hidden-import=module.red_target`
