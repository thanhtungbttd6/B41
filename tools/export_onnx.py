"""Chuyển model YOLO .pt sang .onnx để dùng với bản phần mềm gọn nhẹ (không cần torch).

Cách dùng (trên máy phát triển, đã cài requirements-dev-pt.txt):

    python tools/export_onnx.py duong_dan/bia_so_16.pt [kích_thước]

Kích thước mặc định 320 — PHẢI trùng "yolo_imgsz" trong config.json (cả hai cùng là 320
thì không cần chỉnh gì thêm). File .onnx được tạo cạnh file .pt, sau đó đặt vào
assets/models/ để đóng gói vào bản cài đặt, hoặc chọn trong Cài đặt > Cập nhật model AI.
"""

import os
import shutil
import sys


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    pt_path = os.path.abspath(sys.argv[1])
    imgsz = int(sys.argv[2]) if len(sys.argv) > 2 else 320
    if not os.path.isfile(pt_path) or not pt_path.lower().endswith(".pt"):
        print(f"[LOI] Khong thay file .pt: {pt_path}")
        return 1
    if imgsz % 32:
        print("[LOI] Kich thuoc phai la boi so cua 32 (vi du 320, 416, 640).")
        return 1
    try:
        from ultralytics import YOLO
    except ImportError:
        print("[LOI] Chua cai ultralytics. Xem huong dan trong requirements-dev-pt.txt.")
        return 1

    model = YOLO(pt_path)
    # simplify=True gọn đồ thị; dynamic=False cố định kích thước vào = imgsz (nhanh, nhẹ hơn);
    # nms=False: phần mềm tự lọc khung chồng nhau để không phụ thuộc phiên bản ultralytics.
    out = model.export(format="onnx", imgsz=imgsz, simplify=True, dynamic=False, nms=False)
    target = os.path.splitext(pt_path)[0] + ".onnx"
    if os.path.abspath(out) != target:
        shutil.move(out, target)
    print(f"[OK] Da tao: {target}  (cac lop: {model.names})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
