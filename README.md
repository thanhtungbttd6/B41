# Phần mềm kiểm tra đường ngắm súng B41 (nhánh `B41-claude`)

Phần mềm desktop (PySide6) hỗ trợ luyện tập và kiểm tra đường ngắm súng B41 bằng camera:
chụp ảnh khi bóp cò, dùng YOLO nhận diện bia, xác thực lại bằng thuật toán hình học và
báo kết quả **trúng tâm / lệch (kèm hướng) / trượt**, lưu lịch sử theo từng chiến sĩ.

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

Chỉ báo **hướng** lệch (trái/phải, cao/thấp), không hiển thị số liệu phần trăm — độ lệch
thô (`dx`/`dy`, theo đơn vị bề dày thanh đen) vẫn được lưu vào database để tham khảo
thống kê sau này.

## Đóng gói bản cài đặt cho khách hàng

Double-click **`dong-goi.bat`** ở thư mục gốc dự án — script tự làm toàn bộ các bước:
tạo môi trường ảo riêng sạch (không lẫn gói thừa từ môi trường dev hằng ngày), cài
PyTorch bản CPU (nhẹ hơn nhiều so với bản CUDA mặc định vì ứng dụng không cần GPU), build
bằng PyInstaller, tải sẵn Visual C++ Redistributable rồi đóng gói bằng Inno Setup thành
một file `.exe` duy nhất trong thư mục `installers\`.

Yêu cầu trên máy build (không phải máy khách hàng): Python 3.10–3.12 trong PATH, đã cài
[Inno Setup](https://jrsoftware.org/isdl.php) (bản nào cũng được, script tự tìm), và có
mạng (để tải PyTorch + VC++ Redistributable — chỉ cần 1 lần, các lần sau script tự nhận
ra đã có sẵn).

Để bản cài đặt kèm sẵn model YOLO cho khách hàng (không cần khách tự chép file `.pt`),
đặt file model vào `assets\models\<tên khớp config.json: yolo_model_name>` trước khi
chạy `dong-goi.bat`; nếu không có, script vẫn chạy được nhưng cảnh báo rõ ràng, và khách
hàng sẽ phải tự đặt model vào thư mục dữ liệu ứng dụng như hướng dẫn ở trên.

Phần mềm khóa theo UUID phần cứng máy khách hàng (xem `utils/license_manager.py` và
`generate_license.py`) — một license key chỉ chạy được trên đúng máy đã tạo key, không
copy sang máy khác được.
