; VoxFlow — Inno Setup 安装脚本
; 路径均相对于此文件所在目录（packaging\）
; 编译方法：用 Inno Setup Compiler 打开此文件 → 菜单 Build → Compile

#define AppName      "VoxFlow"
#define AppVersion   "1.0"
#define AppPublisher "VoxFlow"
#define AppExeName   "VoxFlow.exe"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppId={{A3B5C7D9-E1F2-4A3B-8C5D-7E9F0A1B2C3D}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputBaseFilename=VoxFlow_Setup
OutputDir=..\Output
Compression=lzma2/ultra64
SolidCompression=yes
SetupIconFile=..\assets\voxflow.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; 需要管理员权限（keyboard 库的全局热键需要）
PrivilegesRequired=admin
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
; 将 PyInstaller 构建产物整体复制到安装目录
Source: "dist\VoxFlow\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
; 开始菜单
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"
; 桌面快捷方式
Name: "{commondesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"

[Run]
; 安装完成后可选择立即启动
Filename: "{app}\{#AppExeName}"; Description: "启动 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时清理用户数据目录（可选，注释掉则保留用户数据）
; Type: filesandordirs; Name: "{userappdata}\VoxFlow"
