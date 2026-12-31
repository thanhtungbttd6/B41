# Phần mềm kiểm tra đường ngắm súng Trung liên (nhánh `TrungLien-claude`)

Phần mềm desktop (PySide6) luyện tập và kiểm tra đường ngắm súng trung liên RPD/RPK bằng
camera: nhận điểm bóp cò từ remote Bluetooth, chụp ảnh, nhận diện bia bằng YOLO và chấm
trúng/trượt cho từng phát trong loạt liên thanh, lưu lịch sử theo từng chiến sĩ.

Nhánh này tách từ `TrungLien`, bổ sung **bộ đóng gói gọn nhẹ**:

- Nhận diện chạy bằng **onnxruntime** (model `.onnx`), không còn cần `torch`, `torchvision`,
  `ultralytics` trong bản cài đặt — các gói này chiếm phần lớn dung lượng bản cũ.
- `dong-goi.bat`: bấm một lần là ra file cài đặt `.exe` (tạo môi trường sạch → cài thư viện
  → PyInstaller → tải VC++ Redistributable → Inno Setup).
- Model `.pt` vẫn dùng được **khi chạy từ mã nguồn** nếu cài thêm `requirements-dev-pt.txt`.

## Chạy khi phát triển

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Model nhận diện (tên khớp `config.json: yolo_model_name`, mặc định `bia_so_16.onnx`) đặt vào
thư mục dữ liệu ứng dụng (`APP_DATA_DIR` trong `config.py`) hoặc chọn trong **Cài đặt →
Chọn file model AI mới**. Thiếu model thì phần mềm vẫn mở được nhưng báo "Lỗi Model AI" khi bắn.

## Chuyển model `.pt` sang `.onnx`

Chỉ làm một lần mỗi khi có model mới, trên máy phát triển (cần Python có ultralytics, xem
`requirements-dev-pt.txt`):

```bash
python tools/export_onnx.py duong_dan/bia_so_16.pt 320
```

hoặc kéo-thả file `.pt` vào `chuyen-model-onnx.bat`. Con số `320` phải trùng
`config.json: yolo_imgsz`. File `.onnx` được tạo cạnh file `.pt`.

## Đóng gói bản cài đặt

1. (Tùy chọn) đặt file `.onnx` vào `assets\models\` để bản cài đặt kèm sẵn model; không có thì
   khách hàng phải tự chọn model trong Cài đặt.
2. Double-click **`dong-goi.bat`**. Kết quả nằm trong thư mục `installers\`.

Yêu cầu trên máy build (không phải máy khách hàng): Python 3.10–3.12 trong PATH, đã cài
[Inno Setup](https://jrsoftware.org/isdl.php) (bản nào cũng được, script tự tìm) và có mạng
ở lần chạy đầu. Chi tiết các quyết định đóng gói xem `CLAUDE.md` và `ShootingApp_TrungLien.spec`.

Phần mềm khóa theo UUID phần cứng máy khách hàng (xem `utils/license_manager.py` và
`generate_license.py`): một license key chỉ chạy được trên đúng máy đã tạo key.
