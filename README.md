# Phần mềm kiểm tra đường ngắm súng B41 (nhánh `B41-claude`)

Phần mềm desktop (PySide6) hỗ trợ luyện tập và kiểm tra đường ngắm súng B41 bằng camera:
chụp ảnh khi bóp cò, dùng YOLO nhận diện bia, xác thực lại bằng thuật toán hình học và
báo kết quả **trúng tâm / lệch (kèm hướng) / trượt**, lưu lịch sử theo từng chiến sĩ và
xuất báo cáo Excel.

Nhánh này dựa trên nhánh `B41` gốc, bổ sung:
- Thuật toán kiểm tra hình học sau khi YOLO nhận diện, báo độ lệch theo 2 trục thay vì
  chỉ trúng/trượt (mượn logic chấm điểm của nhánh `bia-chi-do`).
- Tài liệu `CLAUDE.md` cho các phiên làm việc AI sau này.

## Cài đặt

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Đặt file model YOLO (`.pt`, tên khớp `config.json: yolo_model_name`, mặc định
`bia_so_15.pt`) vào thư mục dữ liệu ứng dụng — xem đường dẫn in ra ở log khi chạy lần đầu,
hoặc đọc `APP_DATA_DIR` trong `config.py`.

## Chạy khi phát triển

```bash
python main.py
```

Chạy trực tiếp bằng Python, không cần đóng gói PyInstaller để test. Cắm remote Bluetooth
(đóng vai trò cò súng) và chọn camera trong màn hình luyện tập; nếu chưa có phần cứng,
vẫn mở được giao diện để kiểm tra các phần không liên quan tới camera/cò.

## Kết quả một phát bắn

Khi điểm ngắm rơi vào khung bia mà YOLO nhận diện được, phần mềm xác thực lại bằng hình
học (ô chữ nhật trắng/trắng xám có thanh ngang đen ở giữa) rồi báo:

- **Trúng tâm** — điểm ngắm nằm trong ngưỡng quanh trung điểm thanh đen.
- **Lệch** (kèm hướng trái/phải, cao/thấp) — nằm trong bia nhưng ngoài ngưỡng tâm.
- **Trượt** — điểm ngắm nằm ngoài mọi khung bia nhận diện được.

Độ lệch hiển thị theo tỷ lệ phần trăm so với bề dày thanh đen (không phụ thuộc khoảng
cách bắn hay kích thước bia trong khung hình).

## Đóng gói bản chạy (PyInstaller + Inno Setup)

Xem `installer_script.iss` và lệnh PyInstaller đã dùng trong lịch sử dự án. Không nằm
trong phạm vi phát triển thường ngày — chỉ chạy khi chuẩn bị bản cài đặt gửi cho người
dùng cuối.
