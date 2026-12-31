# -*- mode: python ; coding: utf-8 -*-
# Cấu hình PyInstaller để đóng gói "Kiểm Tra Đường Ngắm Trung Liên" — BẢN GỌN NHẸ.
#
# Được gọi tự động bởi dong-goi.bat. Chỉ sửa khi thêm thư viện mới cho ứng dụng.
#
# Vì sao bản này nhẹ:
#   - Nhận diện chạy bằng onnxruntime với model .onnx: KHÔNG kèm torch / torchvision /
#     ultralytics (các gói này chiếm phần lớn dung lượng bản cài đặt cũ). Các gói đó còn được
#     đưa vào `excludes` để dù lỡ có trong môi trường build cũng không lọt vào bản cài đặt.
#   - Chỉ dùng PySide6-Essentials; lọc thêm các thành phần Qt không dùng (QML/Quick/PDF,
#     OpenGL mềm, bản dịch Qt) — xem _DROP_* bên dưới.
#   - Chỉ đóng gói đúng những gì cần trong assets/ (âm thanh, icon) và model .onnx; file .pt
#     nếu lỡ có trong assets/models/ KHÔNG được đưa vào.
#
# Các quyết định giữ nguyên để bản cài đặt ỔN ĐỊNH (đã gặp lỗi ở các lần đóng gói trước):
#   - upx=False: UPX hay bị diệt virus cách ly một phần .dll, gây lỗi
#     "Failed to start embedded python interpreter!".
#   - onedir (COLLECT), không onefile: onefile phải giải nén ra thư mục tạm mỗi lần mở, chậm
#     và dễ bị antivirus quét lại / thiếu quyền ghi thư mục tạm.

import os

from PyInstaller.utils.hooks import collect_dynamic_libs

block_cipher = None
PROJECT_ROOT = os.path.abspath(os.path.dirname(os.path.abspath(SPEC)))
APP_NAME = "ShootingApp_TrungLien"


def _asset_entries():
    """Toàn bộ assets/ (âm thanh, icon) + chỉ các model .onnx trong assets/models/."""
    root = os.path.join(PROJECT_ROOT, "assets")
    entries = []
    for dirpath, _dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, PROJECT_ROOT)
        in_models = rel.replace("\\", "/").startswith("assets/models")
        for name in filenames:
            if in_models and not name.lower().endswith(".onnx"):
                continue
            entries.append((os.path.join(dirpath, name), rel))
    return entries


datas = [(os.path.join(PROJECT_ROOT, "config.json"), ".")] + _asset_entries()
binaries = []
hiddenimports = []

# onnxruntime nạp các DLL/.pyd của nó bằng đường dẫn tương đối; thu thập đủ để chắc chắn.
binaries += collect_dynamic_libs("onnxruntime")
# pynput chọn backend theo hệ điều hành lúc chạy nên PyInstaller không thấy khi quét tĩnh.
hiddenimports += ["pynput.keyboard._win32", "pynput.mouse._win32", "pynput._util.win32"]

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
        # Bản gọn nhẹ không dùng AI framework nặng
        "torch", "torchvision", "torchaudio", "ultralytics", "onnx", "sympy", "networkx",
        "onnxruntime.transformers", "onnxruntime.tools", "onnxruntime.quantization",
        # Gói không dùng tới
        "matplotlib", "pandas", "scipy", "openpyxl", "PIL", "IPython", "notebook",
        "pytest", "tkinter", "setuptools", "pkg_resources", "distutils",
        # Module Qt không dùng (ứng dụng chỉ dùng QtCore/QtGui/QtWidgets)
        "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
        "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets", "PySide6.QtDBus", "PySide6.QtSql", "PySide6.QtTest",
        "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtPrintSupport",
    ],
    noarchive=False,
    cipher=block_cipher,
)

# Lọc thêm các file Qt không dùng mà PyInstaller kéo theo qua phụ thuộc của plugin.
_DROP_BINARY_SUBSTR = (
    "opengl32sw",        # OpenGL mềm ~20 MB, chỉ cần khi dùng QOpenGLWidget/Quick
    "d3dcompiler",       # kèm theo OpenGL ANGLE, không cần cho Qt Widgets
    "qt6pdf", "qpdf",    # đọc PDF
    "qt6quick", "qt6qml", "qt6virtualkeyboard",
)


def _norm(path):
    return str(path).replace("\\", "/").lower()


def _drop_entry(entry):
    dest = _norm(entry[0])
    base = dest.rsplit("/", 1)[-1]
    if any(s in base for s in _DROP_BINARY_SUBSTR):
        return True
    # Bản dịch của chính Qt: phần mềm không nạp QTranslator nên không bao giờ dùng đến.
    return "pyside6" in dest and "/translations/" in dest


a.binaries = [e for e in a.binaries if not _drop_entry(e)]
a.datas = [e for e in a.datas if not _drop_entry(e)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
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
    name=APP_NAME,
)
