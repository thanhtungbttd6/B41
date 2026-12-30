# -*- mode: python ; coding: utf-8 -*-
# File cấu hình PyInstaller để đóng gói "Kiểm tra đường ngắm súng hỏa lực B41".
#
# Được gọi tự động bởi dong-goi.bat — không cần sửa file này để build bản thường,
# chỉ sửa khi thêm thư viện mới cho ứng dụng (xem danh sách collect_all bên dưới).
#
# Các quyết định quan trọng để bản cài đặt ỔN ĐỊNH (đã gặp lỗi ở các lần đóng gói
# trước, nên cố tình né trong file này):
#   - KHÔNG bật UPX nén exe/dll (upx=False): UPX hay bị Windows Defender/diệt virus
#     coi là đáng ngờ và cách ly (quarantine) một phần file .dll của Python, gây lỗi
#     "Failed to start embedded python interpreter!" dù máy dev chạy bình thường.
#     Đổi lại file build to hơn một chút, nhưng đáng đánh đổi để tránh lỗi khó debug.
#   - Dùng onedir (COLLECT), không dùng onefile: onefile phải tự giải nén ra thư mục
#     tạm mỗi lần chạy, chậm hơn và là một điểm lỗi nữa trên máy khách (quyền ghi
#     thư mục tạm, antivirus quét lại mỗi lần giải nén...). Inno Setup sẽ đóng gói
#     cả thư mục dist\ShootingApp_B41 nguyên vẹn.
#   - Dùng collect_all() thay vì tự đoán hiddenimports: ultralytics/torch/torchvision
#     nạp một phần module và file dữ liệu (yaml cấu hình, font...) theo kiểu PyInstaller
#     quét tĩnh (static analysis) không thấy hết — thiếu thì bản build chạy trên máy
#     khách mới báo lỗi, không tái hiện được lúc `python main.py` vì máy dev có sẵn
#     toàn bộ source gốc của các thư viện đó.

import os

from PyInstaller.utils.hooks import collect_all

block_cipher = None
PROJECT_ROOT = os.path.abspath(os.path.dirname(os.path.abspath(SPEC)))

datas = [
    (os.path.join(PROJECT_ROOT, "config.json"), "."),
    (os.path.join(PROJECT_ROOT, "assets"), "assets"),
]
binaries = []
hiddenimports = []

# Model YOLO (bia_so_15.pt...) không nằm trong git (xem .gitignore), nhưng nếu người
# đóng gói đã đặt sẵn vào assets/models/ trước khi chạy dong-goi.bat thì gói luôn vào
# bản cài đặt để khách hàng không phải tự tay copy file .pt — thiếu thì bỏ qua, ứng
# dụng vẫn mở được như hành vi gốc (xem CLAUDE.md).
_models_dir = os.path.join(PROJECT_ROOT, "assets", "models")
if os.path.isdir(_models_dir) and any(
    f.lower().endswith(".pt") for f in os.listdir(_models_dir)
):
    datas.append((_models_dir, os.path.join("assets", "models")))

for _pkg in ("ultralytics", "torch", "torchvision", "cv2", "pygame", "pynput"):
    _d, _b, _h = collect_all(_pkg)
    datas += _d
    binaries += _b
    hiddenimports += _h

a = Analysis(
    [os.path.join(PROJECT_ROOT, "main.py")],
    pathex=[PROJECT_ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Các thư viện từng bị ghim nhầm vào requirements.txt cũ nhưng không được
        # dùng ở đâu trong mã nguồn — loại hẳn khỏi bản build nếu lỡ có trong venv,
        # giúp file cài đặt nhẹ hơn đáng kể.
        "matplotlib",
        "pandas",
        "scipy",
        "openpyxl",
        "IPython",
        "notebook",
        "pytest",
        "tkinter",
    ],
    noarchive=False,
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ShootingApp_B41",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(PROJECT_ROOT, "assets", "app_icon.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ShootingApp_B41",
)
