[Setup]
AppId={{7A3E2F6C-5B1D-4A8E-9C3F-2D6B1E8A4F70}
AppName=AgentWorkbench
AppVersion=0.1.0
AppVerName=AgentWorkbench 0.1.0
AppPublisher=AgentWorkbench
DefaultDirName={localappdata}\Programs\AgentWorkbench
DefaultGroupName=AgentWorkbench
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=AgentWorkbench-Setup-0.1.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=AgentWorkbench
UninstallDisplayIcon={app}\AgentWorkbench.exe
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"; Flags: unchecked

[Files]
Source: "..\dist\AgentWorkbench\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AgentWorkbench"; Filename: "{app}\AgentWorkbench.exe"; WorkingDir: "{app}"
Name: "{group}\卸载 AgentWorkbench"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AgentWorkbench"; Filename: "{app}\AgentWorkbench.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\AgentWorkbench.exe"; Description: "启动 AgentWorkbench"; Flags: nowait postinstall skipifsilent
