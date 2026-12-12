# Phần mềm kiểm tra đường ngắm - Bia chỉ đỏ

Luyện tập ngắm bắn với bia trắng có **thanh chữ nhật đỏ + tam giác đỏ phía dưới**.
Tâm bia là điểm giao giữa đỉnh tam giác và cạnh dưới của thanh.

## Cách chấm
- **Ngoài mặt bia trắng** (hoặc không thấy bia): `Trượt`.
- **Trong mặt bia trắng**: so điểm ngắm với tâm theo hướng của camera
  - trục ngang: `trái` / `phải`; trục dọc: `cao` / `thấp`
  - mỗi trục lệch quá ngưỡng thì báo, ví dụ `Lệch trái, cao`
  - không trục nào vượt ngưỡng: `Trúng tâm`
- Thống kê chỉ tính **Trúng tâm** là trúng.
- Độ lệch tính theo **bề dày thanh đỏ** nên không phụ thuộc bia to/nhỏ hay khoảng cách.

## Cấu hình (`config.json`, mục `red_target`)
| Khóa | Ý nghĩa |
|---|---|
| `tolerance_ratio` | ngưỡng trúng tâm = tỷ lệ bề dày thanh (0.25 = 1/4) |
| `min_tolerance_px` | ngưỡng tối thiểu theo điểm ảnh khi bia quá nhỏ trong ảnh |
| `bar_thickness_cm` | bề dày thực của thanh đỏ (cm); khác 0 thì độ lệch hiển thị bằng cm |
| `min_bar_thickness_px` | thanh mỏng hơn mức này (px) thì không đủ chi tiết để chấm |
| `sat_min`, `val_min`, `hue_low`, `hue_high` | ngưỡng lọc màu đỏ |
| `board_color_delta` | độ lệch màu cho phép khi tách mặt bia trắng |
| `board_fallback_margin` | khi mặt bia hòa lẫn nền: vùng ước lượng rộng thêm bao nhiêu lần chiều dài thanh |

`save_failed_frames` (mặc định bật): lưu tối đa 300 ảnh không thấy bia vào `debug_ai_frames/not_found`
để chỉnh ngưỡng. `save_debug_frames`: lưu mọi phát (ảnh gốc + ảnh kết quả).

## Âm thanh (`assets/sounds`)
`shot`, `explosion`, `hit`, `miss` có sẵn. Đọc kết quả (tùy chọn):
`trung_tam`, `lech`, `trai`, `phai`, `cao`, `thap` - ví dụ "lệch" + "trái" + "cao".
Thiếu file thì phát `hit` (trúng tâm) hoặc `miss` (các trường hợp còn lại).

## Chạy
```
pip install -r requirements.txt
python main.py
```
Không dùng AI/YOLO nên không cần torch/ultralytics và không có chức năng cập nhật model.
Dữ liệu lưu riêng ở thư mục `ShootingApp_BiaDo`.
