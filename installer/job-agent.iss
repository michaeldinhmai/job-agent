; Windows installer for job-agent, built with Inno Setup (https://jrsoftware.org).
; Wraps the folder installer/build.py makes into job-agent-setup.exe:
; installs for the current user only (no admin rights), adds Start menu and
; desktop shortcuts, and an uninstaller. Settings, listings and resumes live
; in %LOCALAPPDATA%\job-agent and are kept when the app is updated or removed.
;
;   iscc /DAppVersion=1.2.0 installer\job-agent.iss   -> dist\job-agent-setup.exe

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId=job-agent
AppName=job-agent
AppVersion={#AppVersion}
AppPublisher=job-agent contributors
DefaultDirName={localappdata}\Programs\job-agent
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=job-agent-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=job-agent
UninstallDisplayIcon={app}\job-agent.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Put a job-agent shortcut on the desktop"

[Files]
Source: "..\dist\job-agent\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\job-agent"; Filename: "{app}\job-agent.exe"
Name: "{userdesktop}\job-agent"; Filename: "{app}\job-agent.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\job-agent.exe"; Description: "Open job-agent now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Remove the daily schedule if it was turned on.
Filename: "schtasks.exe"; Parameters: "/delete /f /tn ""job-agent daily digest"""; Flags: runhidden; RunOnceId: "RemoveSchedule"
