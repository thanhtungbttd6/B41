# Kiểm tra đường ngắm - Súng máy phòng không 12,7 mm (bắn UAV / máy bay)

Nhánh dựng từ phần mềm Trung liên: giữ nguyên camera, zoom, hiệu chỉnh tâm, bắn đơn / liên thanh,
phiên bắn, thống kê, âm thanh. Thay phần nhận diện bằng model YOLO-seg **ONNX** (onnxruntime).

## Model
- Đặt `weights.onnx` vào `assets/models/` (lần chạy đầu được chép sang thư mục dữ liệu), hoặc
  dùng Cài đặt -> "Chọn file model AI mới (.onnx)".
- Model YOLO segmentation 3 lớp: aircraft, bird, drone (tên lấy từ metadata của file ONNX).
- Kích thước đầu vào lấy từ model (640 với file hiện tại); model xuất ở kích thước khác vẫn dùng được
  nếu đầu vào là hình vuông.

## Cách tính trúng
Phần mềm cắt một cửa sổ vuông quanh điểm ngắm ở độ phân giải gốc rồi nhận diện:
- Vật thể đủ to (mask >= `mask_min_cells` ô và phủ >= `mask_min_fill` của hộp): trúng khi điểm ngắm
  nằm trong MASK (dung sai `mask_tolerance_px`).
- Vật thể quá nhỏ: trúng khi điểm ngắm nằm trong HỘP, nới mỗi phía `box_margin_px`.
- Không có vật thể nào gần điểm ngắm: chạy thêm 1 lượt phóng to `retry_zoom` lần để bắt vật thể nhỏ.
- Lớp được tính trúng: `uav.hit_classes` (mặc định cả drone, aircraft, bird).

## Cấu hình (`config.json`)
| Khóa | Mặc định | Ý nghĩa |
|---|---|---|
| yolo_confidence_threshold | 0.30 | Ngưỡng tin cậy |
| uav.hit_classes | drone, aircraft, bird | Lớp tính là trúng |
| uav.mask_min_cells | 48 | Số ô mask tối thiểu để tính theo mask |
| uav.mask_min_fill | 0.2 | Tỷ lệ mask/hộp tối thiểu |
| uav.mask_tolerance_px | 2 | Dung sai theo mask (px ảnh) |
| uav.box_margin_px | 3 | Nới hộp cho vật thể nhỏ (px ảnh) |
| uav.retry_zoom | 2 | Hệ số phóng to lượt 2 (<=1: tắt) |
| uav.retry_near_px | 120 | Có vật thể gần điểm ngắm hơn số này thì không chạy lượt 2 |
| uav.threads | 0 | Số luồng CPU (0 = tự chọn) |

Khi bật `save_training_images`, phát trúng được lưu kèm nhãn YOLO-seg (đa giác) trong
`auto_dataset/hits` để huấn luyện lại model.
