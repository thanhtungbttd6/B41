; === Shooting App Installer Script ===
; Được gọi tự động bởi dong-goi.bat, không cần mở tay bằng Inno Setup trừ khi debug
; riêng bước đóng gói này.

#define MyAppName "Kiểm tra đường ngắm súng hỏa lực B41 2.0"
#define MyAppVersion "2.0"
#define MyAppPublisher "LTSoftware"
#define MyAppExeName "ShootingApp_B41.exe"
#define MyAppMutex "ShootingApp_B41_SingleInstanceMutex"
#define MyAppIconName "assets\app_icon.ico"
#define MyOutputFolder "dist\ShootingApp_B41"
#define MyVcRedist "vc_redist.x64.exe"

[Setup]
; AppId giữ NGUYÊN GUID cũ để Windows hiểu đây là bản nâng cấp của cùng một ứng
; dụng (gỡ bản cũ sạch sẽ thay vì cài chồng ra thư mục/entry Thêm-Gỡ riêng).
AppId={{C194D481-22C5-42E1-975E-538F36C58925}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppMutex={#MyAppMutex}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Yêu cầu quyền admin vì cần ghi vào Program Files và chạy trình cài VC++ Redist.
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=installers
OutputBaseFilename={#MyAppName}
SetupIconFile={#MyAppIconName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; Đóng ứng dụng đang chạy (nếu có) trước khi ghi đè file — tránh lỗi "file đang
; được sử dụng bởi tiến trình khác" khi cài đè bản mới lên bản cũ đang mở.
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
; Trình cài Visual C++ Redistributable 2015-2022 (x64): bắt buộc để Python embedded
; interpreter chạy được trên máy khách chưa từng cài phần mềm C++ nào — thiếu gói
; này là nguyên nhân phổ biến nhất của lỗi "Failed to start embedded python
; interpreter!" từng gặp. File được dong-goi.bat tải sẵn về thư mục installers\
; trước khi Inno Setup chạy; nếu không tìm thấy, dòng này sẽ được bỏ qua (xem
; dong-goi.bat) và cần cài redist thủ công trên máy khách.
Source: "installers\{#MyVcRedist}"; DestDir: "{tmp}"; Flags: deleteafterinstall skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Cài VC++ Redistributable trong im lặng TRƯỚC khi chạy ứng dụng. An toàn gọi lại
; dù máy đã có sẵn (installer của Microsoft tự nhận ra và thoát ngay, không hỏi gì).
Filename: "{tmp}\{#MyVcRedist}"; Parameters: "/install /quiet /norestart"; StatusMsg: "Đang cài thành phần hệ thống cần thiết (Visual C++ Redistributable)..."; Flags: skipifdoesntexist waituntilterminated; Check: FileExists(ExpandConstant('{tmp}\{#MyVcRedist}'))
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
