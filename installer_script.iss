; === Shooting App Installer Script ===

#define MyAppName "Kiểm Tra Đường Ngắm Bia Chỉ Đỏ"
#define MyAppVersion "1.1.1"
#define MyAppPublisher "LTSoftware"
#define MyAppExeName "ShootingApp_BiaDo.exe"
#define MyAppIconName "assets\app_icon.ico"
#define MyOutputFolder "dist\ShootingApp_BiaDo"
#define VCRedistFile "redist\vc_redist.x64.exe"

[Setup]
AppId={{5E8A2B7C-3D14-4F69-A0B2-9C6E1D7F4A35}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64
OutputDir=installers
OutputBaseFilename=setup-{#MyAppName}-{#MyAppVersion}
SetupIconFile={#MyAppIconName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Cài đặt cần quyền admin để cài VC++ Runtime dùng chung trên máy.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}";

[Files]
Source: "{#MyOutputFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Nhúng VC++ Redistributable vào bộ cài, giải nén tạm khi cần.
Source: "{#VCRedistFile}"; DestDir: "{tmp}"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Chỉ cài runtime nếu registry chưa ghi nhận VC++ v14 x64 đã được cài.
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; \
    StatusMsg: "Đang cài Microsoft Visual C++ Runtime..."; \
    Flags: runhidden waituntilterminated; Check: not IsVCRedistInstalled
; Chỉ mở ứng dụng sau khi các bước cài đặt trước hoàn tất.
Filename: "{app}\{#MyAppExeName}"; \
    Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; \
    Flags: nowait postinstall skipifsilent

[Code]
function IsVCRedistInstalled: Boolean;
var
  Installed: Cardinal;
begin
  Result :=
    RegQueryDWordValue(
      HKLM64,
      'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
      'Installed',
      Installed
    ) and (Installed = 1);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if not IsVCRedistInstalled then
      ExtractTemporaryFile('vc_redist.x64.exe');
  end;
end;
