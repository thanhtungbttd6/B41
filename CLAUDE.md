# CLAUDE.md

Hướng dẫn cho Claude Code (và người kế tiếp) khi làm việc trên nhánh `B41-claude`.

## Nhánh này là gì

`B41-claude` tách ra từ nhánh `B41` (phần mềm luyện ngắm súng B41 độc lập, không gộp
Trung liên). Đây là nhánh dành riêng cho các thay đổi do Claude thực hiện; **đừng commit
thẳng lên `B41`, `TongHop` hay `TrungLien`** — đó là các nhánh người dùng tự quản lý.

Phần mềm còn hai nhánh anh em trong cùng repo, hữu ích để tham chiếu:
- `bia-chi-do`: cùng khung GUI/worker, nhưng nhận diện bia bằng xử lý ảnh cổ điển
  (bia chỉ đỏ: thanh + tam giác), báo kết quả theo 2 trục (trái/phải/cao/thấp/trúng tâm).
  Đây là nguồn logic báo lệch đã được gán sang nhánh này (xem phần "Nhận diện" dưới).
- `TongHop`: gộp cả B41 và Trung liên vào một phần mềm, dùng YOLO cho cả hai.

## Chạy và kiểm thử

```bash
pip install -r requirements.txt   # hoặc cài theo constraints.txt cho các gói cốt lõi
python main.py
```

Chạy trực tiếp bằng `python main.py` trong VS Code để test — **không cần PyInstaller**
khi đang phát triển. Model YOLO (`bia_so_15.pt`, không nằm trong repo vì `.gitignore` loại
`*.pt`) phải được đặt vào thư mục dữ liệu ứng dụng (xem `config.py: APP_DATA_DIR`) hoặc
trỏ đúng tên trong `config.json: yolo_model_name` trước khi chạy; thiếu model thì worker
log lỗi `"Không tìm thấy file model..."` nhưng ứng dụng vẫn mở được (không crash).

## Đóng gói bản cài đặt

`dong-goi.bat` (gốc repo) tự động hóa toàn bộ: tạo venv riêng sạch (`build_venv`, xóa
venv cũ mỗi lần chạy để không lẫn gói thừa từ môi trường dev) → cài PyTorch **bản CPU**
qua `--index-url https://download.pytorch.org/whl/cpu` (bản mặc định trên PyPI có CUDA,
nặng gấp nhiều lần, không cần thiết vì app chỉ chạy YOLO theo từng phát bắn, không cần
GPU) → cài `requirements.txt` → build bằng `ShootingApp_B41.spec` (PyInstaller, `onedir`,
tắt UPX — UPX hay bị antivirus cách ly và gây lỗi `"Failed to start embedded python
interpreter!"` đã từng gặp) → tải `vc_redist.x64.exe` → đóng gói bằng Inno Setup
(`installer_script.iss`, đã lưu UTF-8-BOM để Inno Setup đọc đúng tên tiếng Việt có dấu).
`requirements.txt` đã được rà soát lại, chỉ còn các gói thực sự được `import` trong mã
nguồn (trước đây có hàng loạt gói không dùng tới như `pandas`, `scipy`, `matplotlib`,
`pyarmor`, và các gói `pyobjc-*` chỉ cho macOS lại bị ghim phiên bản cứng khiến
`pip install` thất bại ngay trên máy Windows).

`setup.py` (biên dịch mã nguồn sang Cython) là tàn dư từ lần thử trước, **không được
`dong-goi.bat` dùng tới** — nếu cần bảo vệ mã nguồn kỹ hơn UPX/.pyc mặc định của
PyInstaller thì đây là hướng có thể làm tiếp, nhưng chưa được kiểm chứng ổn định nên
không đưa vào quy trình đóng gói mặc định.

Không có bộ test tự động (`pytest`) trong repo. Khi sửa logic xử lý ảnh, cách kiểm tra
nhanh nhất là viết một script rời ở ngoài thư mục nguồn (ví dụ `/tmp/test_xxx.py`), import
thẳng module cần kiểm tra và chạy trên ảnh mẫu — xem cách làm trong lịch sử commit của
nhánh này (`module/geometry_target.py` được kiểm bằng ảnh thật trước khi tích hợp).

## Kiến trúc

```
main.py                     # Điểm vào, khởi tạo QApplication + các cửa sổ
core/
  worker.py                 # ProcessingWorker: nhận ảnh, gọi YOLO, chấm kết quả
  triggers.py                # Lắng nghe phím remote Bluetooth (bóp cò)
  database.py                 # SQLite: chiến sĩ, phiên tập, từng phát bắn
gui/
  windows/                  # Logic từng màn hình (main_menu, practice, manage, settings)
  ui/                        # Layout PySide6 thuần (không chứa logic nghiệp vụ)
module/
  detection_module.py        # Bọc YOLO (ultralytics)
  geometry_target.py          # MỚI: kiểm tra hình học + tính tâm/độ lệch (xem dưới)
utils/
  processing.py                # check_object_center: YOLO box nào chứa điểm ngắm
  audio.py, camera.py, branding.py, license_manager.py, ...
```

Luồng một phát bắn: `triggers.py` phát tín hiệu → `practice_window.py` chụp khung hình →
gửi qua `worker.py` (luồng riêng) → YOLO (`detection_module.py`) nhận diện khung bia →
`utils/processing.py: check_object_center` xem điểm ngắm có nằm trong khung nào không →
nếu có, **`module/geometry_target.py` xác thực lại bằng hình học và tính độ lệch chính
xác** → kết quả gửi `finished` signal về `practice_window.py` để hiển thị + phát âm thanh
+ ghi vào `database.py`.

## Nhận diện: tại sao thêm bước hình học sau YOLO

YOLO chỉ cho một khung chữ nhật quanh vật thể (không chính xác ở mức điểm ảnh, và không
biết vật thể có đúng hình dạng mong đợi hay không — có thể là ảnh mờ, vật khác trông hao
hao). Vật thể thật chỉ có **một hình dạng cố định**: ô chữ nhật trắng/trắng xám, bên trong
có một thanh ngang màu đen. Điểm cần báo trúng tâm là **trung điểm của thanh đen**, không
phải tâm khung YOLO.

`module/geometry_target.py` nhận khung YOLO (đã xác nhận điểm ngắm nằm trong) + điểm ngắm
tuyệt đối, rồi:
1. Lấy vùng ảnh quanh khung YOLO (nới rộng ra một chút vì khung AI hay bó sát/lệch nhẹ).
2. Dùng ngưỡng Otsu (tự thích nghi sáng/tối, không cần biết khoảng cách/kích thước) tách
   vùng tối (thanh đen) khỏi nền sáng.
3. Lọc theo hình dạng (bề ngang lớn hơn nhiều bề dọc) để chọn đúng thanh ngang, dùng PCA
   để lấy đúng trục ngay cả khi ảnh bị nghiêng.
4. Kiểm tra vành quanh thanh có sáng và ít bão hòa màu không (xác nhận đó là giấy trắng/
   xám, không phải vật thể lạ trông tối tương tự).
5. Tâm = trọng tâm khối thanh đen. Độ lệch được chuẩn hóa theo **bề dày thanh** (đơn vị
   `u`) nên không phụ thuộc bia to/nhỏ trong khung hay khoảng cách bắn — cùng nguyên lý
   với `bia-chi-do`.
6. Nếu không xác thực được hình học (ảnh quá mờ/thiếu sáng/vật bị che), **không coi là
   trượt** — vẫn giữ kết quả TRÚNG thô từ YOLO (như hành vi cũ của nhánh `B41`), chỉ là
   không có số liệu độ lệch. Xem lý do tại `module/geometry_target.py`, docstring của
   `analyze_target()`.

Quy ước lệch/đạt mượn nguyên từ `bia-chi-do`: `TRUNG_TAM` / `LECH` / nhãn hướng
`trai|phai|cao|thap`, các hằng số này **dùng chung tên** để tái sử dụng được
`utils/audio.py: build_result_announcement()` không đổi.

## Quy ước code trong repo này

- Comment và log bằng tiếng Việt, có dấu — giữ nguyên phong cách đã có.
- Không dùng `print()` cho logic nghiệp vụ mới; dùng `logging.getLogger(__name__)` như
  các module hiện có.
- Các hằng số/ngưỡng xử lý ảnh đặt trong `DEFAULT_PARAMS` ở đầu module (xem
  `module/geometry_target.py`, `module/red_target.py` bên nhánh `bia-chi-do`) và cho phép
  override một phần qua `config.json`, không hard-code rải rác trong hàm.
- GUI (`gui/ui/*.py`) chỉ dựng layout/widget, không chứa logic nghiệp vụ; logic nằm ở
  `gui/windows/*.py`.
- File nhị phân (`*.pt`, ảnh, âm thanh thêm mới) thêm vào `assets/` và cập nhật
  `.gitignore` nếu không nên commit (model) hoặc bỏ qua nếu nên commit (âm thanh có sẵn
  dùng `git add -f` vì `*.mp3` không bị ignore, nhưng `*.jpg`/`*.png` thì có).
