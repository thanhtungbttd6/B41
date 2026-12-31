# CLAUDE.md

Hướng dẫn cho Claude Code (và người kế tiếp) khi làm việc trên nhánh `TrungLien-claude`.

## Nhánh này là gì

`TrungLien-claude` tách ra từ nhánh `TrungLien` (phần mềm luyện ngắm súng trung liên độc lập).
Đây là nhánh dành cho các thay đổi do Claude thực hiện; **đừng commit thẳng lên `TrungLien`,
`B41`, `TongHop`** — đó là các nhánh người dùng tự quản lý. Cách đóng gói tham chiếu từ nhánh
`B41-claude` (có `dong-goi.bat`, file `.spec`, `.iss` đã được sửa lỗi qua nhiều lần), nhưng bản
này nâng cấp thêm: bỏ torch, chạy model bằng onnxruntime. Phần kiểm tra hình học độ lệch của
`B41-claude` KHÔNG đưa sang vì viết riêng cho bia B41.

## Chạy và kiểm thử

```bash
pip install -r requirements.txt
python main.py
```

Chạy trực tiếp bằng `python main.py` để test, không cần PyInstaller khi đang phát triển.
Không có bộ test tự động. Cách kiểm nhanh phần nhận diện: viết script rời ngoài thư mục nguồn,
import `module.detection_module.ObjectDetector` và chạy trên ảnh mẫu; để thử luồng chấm một phát
bắn, dựng `core.worker.ProcessingWorker(config)` rồi gọi `process_image(...)` trực tiếp (slot
gọi được như hàm thường, `QCoreApplication` là đủ).

## Nhận diện (gọn nhẹ)

`module/detection_module.py: ObjectDetector` hỗ trợ hai định dạng model, cùng trả về
`[{'box': [x1,y1,x2,y2], 'conf': float, 'class_name': str}]` nên phần còn lại không phụ thuộc:

- `.onnx` → onnxruntime (CPU). Dùng cho bản đóng gói. Tự đọc tên lớp từ metadata của model,
  tự letterbox, tự NMS (theo từng lớp, IoU 0.7). Chỉ hỗ trợ đầu ra YOLOv8/YOLO11 dạng
  `(1, 4+nc, N)` và đầu vào vuông cố định; model khác sẽ báo lỗi rõ ràng khi nạp.
- `.pt` → ultralytics, `import` tại chỗ nên chỉ cần khi thật sự nạp `.pt`. Bản đóng gói không
  kèm ultralytics, nạp `.pt` ở đó sẽ báo lỗi hướng dẫn chuyển sang `.onnx`.

Kích thước nhận diện: với `.onnx`, dùng đúng kích thước đầu vào model đã xuất (bỏ qua
`yolo_imgsz` nếu khác); với `.pt`, dùng `config.json: yolo_imgsz`. Hai giá trị nên trùng nhau.
Khi chuyển model, `tools/export_onnx.py` xuất với `nms=False, dynamic=False`; đừng xuất kèm NMS
(đầu ra sẽ khác dạng, `detection_module` không đọc được).

`core/worker.py: _model_dest_path()` ưu tiên file `.onnx` cùng tên nếu config còn ghi `.pt`
(tương thích config cũ trên máy khách). Chức năng Cài đặt → Cập nhật model AI nhận cả `.onnx`
và `.pt`, nạp thử và chạy thử trước khi thay.

## Đóng gói bản cài đặt

`dong-goi.bat` (gốc repo) tự động hóa toàn bộ: tạo venv sạch `build_venv` (xóa venv cũ mỗi lần
để không lẫn gói thừa) → cài `requirements.txt` theo `constraints.txt` → build bằng
`ShootingApp_TrungLien.spec` (PyInstaller, `onedir`, tắt UPX) → tải `vc_redist.x64.exe` → đóng
gói bằng Inno Setup (`installer_script.iss`, lưu UTF-8-BOM để đọc đúng tên tiếng Việt có dấu).

Các quyết định cần giữ (đã gặp lỗi ở các lần đóng gói trước, xem comment trong file `.spec`):
- `upx=False` — UPX bị diệt virus cách ly `.dll`, gây "Failed to start embedded python interpreter!".
- `onedir`, không `onefile`.
- Kèm VC++ Redistributable trong bản cài đặt (onnxruntime và Python đều cần).
- `.spec` chỉ đóng gói model `.onnx` trong `assets/models/` (bỏ `.pt`) và lọc bớt thành phần Qt
  không dùng (QML/Quick/PDF, OpenGL mềm, bản dịch Qt). Khi thêm tính năng dùng module Qt khác
  (QtMultimedia, QtNetwork...), nhớ gỡ module đó khỏi `excludes` và `_DROP_BINARY_SUBSTR`.
- File `.bat`/`.iss` phải để CRLF (đã khai báo trong `.gitattributes`); `.bat` LF thuần có thể
  làm cmd báo "cannot find the batch label".

`requirements.txt` chỉ liệt kê gói được `import` trực tiếp; dùng `PySide6-Essentials` (không
kéo `PySide6-Addons`). `requirements-dev-pt.txt` dành cho máy phát triển (ultralytics) và KHÔNG
được đóng gói. `setup.py` (Cython) là tàn dư, `dong-goi.bat` không dùng tới.

## Quy ước code trong repo này

- Comment và log bằng tiếng Việt có dấu — giữ nguyên phong cách đã có.
- Không dùng `print()` cho logic nghiệp vụ mới; dùng `logging.getLogger(__name__)`.
- GUI (`gui/ui/*.py`) chỉ dựng layout/widget; logic nằm ở `gui/windows/*.py`.
- File nhị phân (model `.onnx`/`.pt`, ảnh) không commit — xem `.gitignore`.
