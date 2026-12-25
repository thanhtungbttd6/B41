; === Shooting App Installer Script ===

#define MyAppName "Kiểm Tra Đường Ngắm Súng Hỏa Lực"
#define MyAppVersion "1.1.1"
#define MyAppPublisher "LTSoftware"
#define MyAppExeName "ShootingApp_TongHop.exe"
#define MyAppIconName "assets\app_icon.ico" 
#define MyOutputFolder "dist\ShootingApp_TongHop"

[Setup]
; AppId là một mã định danh duy nhất cho ứng dụng của bạn. 
; Bạn có thể tạo mã mới từ menu Tools > Generate GUID trong Inno Setup.
AppId={{7B1D3F52-9C0E-4A57-8E6B-2F4A6D91C3A8}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=installers
OutputBaseFilename=setup-{#MyAppName}-{#MyAppVersion}
SetupIconFile={#MyAppIconName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
; Hỗ trợ Tiếng Anh và Tiếng Việt
Name: "english"; MessagesFile: "compiler:Default.isl"
;Name: "vietnamese"; MessagesFile: "compiler:Languages\Vietnamese.isl"

[Tasks]
; Cho phép người dùng tùy chọn tạo icon trên desktop
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}";

[Files]
; Dòng quan trọng nhất: Lấy TẤT CẢ các file và thư mục con từ thư mục output
; của PyInstaller và đưa vào thư mục cài đặt của người dùng.
Source: "{#MyOutputFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Tạo shortcut trong Start Menu
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

; Tạo shortcut trên Desktop nếu người dùng chọn
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Cho phép chạy ứng dụng ngay sau khi cài đặt xong
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent