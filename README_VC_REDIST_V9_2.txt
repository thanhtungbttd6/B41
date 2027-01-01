# V9.2 – Tích hợp cài ngầm Microsoft Visual C++ Runtime

## 1. Thành phần
- `installer_script.iss`: Inno Setup kiểm tra và cài VC++ Runtime x64 ở chế độ im lặng.
- `build_release.ps1`: chạy Cython, PyInstaller và Inno Setup theo đúng thứ tự.
- Các file V9.1: giữ cập nhật module nhận diện và sửa tham chiếu VERDICT_CENTER.

## 2. Bắt buộc tải VC_redist chính thức
Tạo thư mục `redist` ở thư mục gốc dự án, sau đó tải:
https://aka.ms/vc14/vc_redist.x64.exe

Đặt file tại:
`redist\vc_redist.x64.exe`

Bộ cài Inno Setup sẽ nhúng file này vào installer. Máy khách không cần Internet.

Tài liệu Microsoft:
https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist

## 3. Cài đặt ngầm
Inno Setup kiểm tra registry:
`HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64`
Giá trị `Installed=1` thì bỏ qua. Nếu chưa có, chạy:
`vc_redist.x64.exe /install /quiet /norestart`

Trình cài Inno yêu cầu quyền quản trị (PrivilegesRequired=admin). Việc cài runtime có thể được Windows Installer ghi nhận cần khởi động lại trong một số tình huống; `/norestart` ngăn tự khởi động lại.

## 4. Build
Mở PowerShell tại thư mục gốc dự án, kích hoạt `.venv`, cài requirements rồi chạy:
`.\build_release.ps1`

Script yêu cầu `redist\vc_redist.x64.exe` tồn tại trước khi build. Đầu ra Inno Setup nằm trong `installers`.

## 5. Lưu ý kiến trúc
Cấu hình này dành cho bản ứng dụng Windows x64. Microsoft yêu cầu kiến trúc VC++ Redistributable phù hợp với kiến trúc ứng dụng. Nếu phát hành bản x86 hoặc ARM64, cần đóng gói đúng redistributable tương ứng.

## 6. Kiểm thử bắt buộc
- Máy Windows sạch chưa có VC++ v14 x64: bộ cài tự cài runtime, sau đó cài ứng dụng.
- Máy đã có VC++ v14 x64: bỏ qua bước cài runtime.
- Máy offline: cài được vì runtime nằm trong bộ cài.
- Sau cài đặt, chạy ứng dụng và kiểm tra camera, OpenCV, PySide6, âm thanh.
