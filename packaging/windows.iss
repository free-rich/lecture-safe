#ifndef SourceDir
  #define SourceDir "..\dist\Lecture Safe"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif
[Setup]
#ifdef SmokeInstall
AppId=LectureSafeIsolatedSmoke
Uninstallable=no
#else
AppId={{0AD8B75C-3DB5-46D8-97C4-D431228305A2}
#endif
AppName=Lecture Safe
AppVersion=0.7.1
DefaultDirName={localappdata}\LS
DefaultGroupName=Lecture Safe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=LS-Setup
SetupIconFile=..\assets\lecture-safe.ico
UninstallDisplayIcon={app}\Lecture Safe.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
#ifdef SmokeInstall
AppMutex=Local\LectureSafeIsolatedSmoke
#else
AppMutex=Local\LectureSafeDesktop
#endif
UsePreviousAppDir=no
DisableProgramGroupPage=yes
[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
#ifndef SmokeInstall
Name: "{group}\Lecture Safe"; Filename: "{app}\Lecture Safe.exe"
Name: "{autodesktop}\Lecture Safe"; Filename: "{app}\Lecture Safe.exe"
Name: "{group}\Lecture Safe Background"; Filename: "{app}\Lecture Safe.exe"; Parameters: "--background"
#endif
[Code]
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (Length(WizardDirValue) > 100) then begin
    MsgBox('Choose a shorter installation folder (up to 100 characters). The default folder is recommended.', mbError, MB_OK);
    Result := False;
  end;
end;
