; === Shooting App Installer Script — Kiểm Tra Đường Ngắm Trung Liên (bản gọn nhẹ) ===
; Được gọi tự động bởi dong-goi.bat, không cần mở tay bằng Inno Setup trừ khi debug riêng
; bước đóng gói này. File lưu UTF-8 có BOM để Inno Setup đọc đúng tên tiếng Việt có dấu.

#define MyAppName "Kiểm Tra Đường Ngắm Trung Liên"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "LTSoftware"
#define MyAppExeName "ShootingApp_TrungLien.exe"
#define MyAppIconName "assets\app_icon.ico"
#define MyOutputFolder "dist\ShootingApp_TrungLien"
#define MyVcRedist "vc_redist.x64.exe"

[Setup]
; AppId giữ NGUYÊN GUID cũ để Windows hiểu đây là bản nâng cấp của cùng một ứng dụng
; (gỡ bản cũ sạch sẽ thay vì cài chồng ra thư mục/entry Thêm-Gỡ riêng).
AppId={{48E4CE15-BCC5-4488-B5DC-B7FE3AAC135E}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Cần quyền admin để ghi vào Program Files và chạy trình cài VC++ Redist.
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=installers
OutputBaseFilename=setup-{#MyAppName}-{#MyAppVersion}
SetupIconFile={#MyAppIconName}
; Nén mạnh nhất: bản cài đặt càng nhỏ càng tốt (chỉ tốn thêm thời gian lúc build).
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; Đóng ứng dụng đang chạy (nếu có) trước khi ghi đè file, tránh lỗi "file đang được sử dụng".
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}";

[Files]
; Toàn bộ thư mục output của PyInstaller (onedir) — giữ nguyên cấu trúc con.
Source: "{#MyOutputFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Visual C++ Redistributable 2015-2022 (x64): bắt buộc để Python embedded và onnxruntime
; chạy được trên máy khách chưa từng cài phần mềm C++ nào (thiếu thì báo lỗi "Failed to start
; embedded python interpreter!"). dong-goi.bat tải sẵn về installers\ trước khi Inno Setup
; chạy; nếu không có file này, dòng này bị bỏ qua và cần cài redist thủ công trên máy khách.
Source: "installers\{#MyVcRedist}"; DestDir: "{tmp}"; Flags: deleteafterinstall skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Cài VC++ Redistributable trong im lặng TRƯỚC khi chạy ứng dụng. An toàn gọi lại dù máy đã
; có sẵn (installer của Microsoft tự nhận ra và thoát ngay, không hỏi gì).
Filename: "{tmp}\{#MyVcRedist}"; Parameters: "/install /quiet /norestart"; StatusMsg: "Đang cài thành phần hệ thống cần thiết (Visual C++ Redistributable)..."; Flags: skipifdoesntexist waituntilterminated; Check: FileExists(ExpandConstant('{tmp}\{#MyVcRedist}'))
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
