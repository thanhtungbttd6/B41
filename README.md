# Phần mềm kiểm tra đường ngắm súng hỏa lực (B41 + Trung liên)

Một phần mềm duy nhất, hai chế độ luyện tập, **dùng chung một cơ sở dữ liệu**
(một chiến sĩ luyện được cả B41 và Trung liên, thống kê xem chung ở "Quản lý - Thống kê").

## Chạy
```
pip install -r requirements.txt
python main.py
```

## Model AI (mỗi loại súng một model)
Đặt file `.pt` vào `assets/models/` (khi đóng gói) hoặc cập nhật ngay trong phần mềm:
**CÀI ĐẶT -> Model AI -> chọn file mới cho B41 / Trung liên**.

| Súng | Khóa trong config.json | Mặc định |
|---|---|---|
| B41 | `yolo_model_name_b41` | `bia_so_15.pt` |
| Trung liên | `yolo_model_name_trung_lien` | `bia_so_16.pt` |

Hai súng không được dùng chung tên file model. Ảnh training lưu riêng:
`auto_dataset/b41/...` và `auto_dataset/trung_lien/...`.

## Dữ liệu
Thư mục dữ liệu chung: `ShootingApp` (LTSoftware). Lần chạy đầu phần mềm tự nhập
license, model, cài đặt giao diện và dữ liệu bắn từ hai bản cũ (`ShootingApp_B41`,
`ShootingApp_TrungLien`) nếu có; dữ liệu cũ không bị xóa. Phiên bắn ghi loại súng
trong cột `sessions.weapon`.

## Âm thanh (`assets/sounds`)
`shot`, `explosion`, `hit`, `miss` (B41); `trung_lien_shot`, `1`..`7`, `trung`, `tren` (Trung liên).
