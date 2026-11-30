; Installateur Inno Setup — TICTAC Studio Regie
; La version est injectée par Build-Release.ps1 via /DMyAppVersion=...
; (fallback ci-dessous si compilation manuelle).

#ifndef MyAppVersion
  #define MyAppVersion "1.2.1"
#endif

#define MyAppName "TICTAC Studio Regie"
#define MyAppPublisher "STICK RDC SARLU"
#define MyAppURL "https://tictachebdo.cd"
#define MyAppExeName "TICTAC-Studio-Regie.exe"

#ifndef MyAppSourceDir
  #define MyAppSourceDir "..\dist"
#endif

#ifndef MyOutputDir
  #define MyOutputDir "..\dist\installer"
#endif

[Setup]
AppId={{8F3C2A1B-9D4E-4B6A-A7C1-2E5F8D0B91A3}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={localappdata}\TICTAC-Studio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir={#MyOutputDir}
OutputBaseFilename=TICTAC-Studio-Regie-Setup-{#MyAppVersion}
SetupIconFile=
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x86compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Même AppId → MAJ in-place sur une ancienne install (pas de 2e entrée Programmes).
CloseApplications=yes
UsePreviousAppDir=yes
UninstallDisplayName={#MyAppName} {#MyAppVersion}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright=Copyright (C) STICK RDC SARLU
ShowLanguageDialog=no
InfoBeforeFile=welcome-fr.txt
; Un seul raccourci Bureau (coché) — pas de multi-EXE côte à côte.
AllowNoIcons=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Messages]
french.WelcomeLabel1=Bienvenue dans l'assistant d'installation de [name]
french.WelcomeLabel2=Ceci installera [name/ver] sur votre ordinateur.%n%nVersion du produit : {#MyAppVersion}%nÉditeur : {#MyAppPublisher}%n%nLes anciennes versions (portable Downloads, Setup 1.0/1.1/1.2) sont retirées automatiquement.%n%nIl est recommandé de fermer toutes les autres applications avant de continuer.

[Tasks]
Name: "desktopicon"; Description: "Créer l'icône unique sur le Bureau"; GroupDescription: "Raccourcis :"; Flags: checkedonce

[Files]
Source: "{#MyAppSourceDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Groupe menu Démarrer : un seul raccourci app (+ désinstall)
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer {#MyAppName}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
; Nettoie d’éventuels vieux binaires dans le dossier d’install avant copie
Type: files; Name: "{app}\TICTAC-Studio-Regie-*.exe"
Type: files; Name: "{app}\TICTAC-Studio-Regie (*).exe"
Type: files; Name: "{app}\*.exe.old"

[Code]
procedure InitializeWizard();
begin
  WizardForm.WelcomeLabel2.Caption :=
    'Ceci installera ' + ExpandConstant('{#MyAppName}') + ' sur votre ordinateur.' + #13#10 + #13#10 +
    'Version du produit : ' + ExpandConstant('{#MyAppVersion}') + #13#10 +
    'Editeur : ' + ExpandConstant('{#MyAppPublisher}') + #13#10 + #13#10 +
    'Les anciennes versions (portable Downloads, Setup 1.0/1.1/1.2) sont retirees automatiquement.' + #13#10 + #13#10 +
    'Il est recommande de fermer toutes les autres applications avant de continuer.';
end;

procedure KillStudioProcesses();
var
  ResultCode: Integer;
begin
  Exec('taskkill.exe', '/F /IM TICTAC-Studio-Regie.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  { copies renommées fréquentes — best effort }
  Exec('taskkill.exe', '/F /IM "TICTAC-Studio-Regie (1).exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM "TICTAC-Studio-Regie-1.0.0.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM "TICTAC-Studio-Regie-1.1.0.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM "TICTAC-Studio-Regie-1.2.0.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure DeleteIfExists(const FileName: String);
begin
  if FileExists(FileName) then
    DeleteFile(FileName);
end;

procedure CleanupDirMask(const Dir, Mask: String);
var
  FindRec: TFindRec;
begin
  if not DirExists(Dir) then
    Exit;
  if FindFirst(Dir + '\' + Mask, FindRec) then
  begin
    try
      repeat
        if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0 then
          DeleteFile(Dir + '\' + FindRec.Name);
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

procedure CleanupLegacyShortcuts();
var
  Desktop, UserPrograms, CommonPrograms: String;
begin
  Desktop := ExpandConstant('{autodesktop}');
  UserPrograms := ExpandConstant('{userprograms}');
  CommonPrograms := ExpandConstant('{commonprograms}');

  DeleteIfExists(Desktop + '\TICTAC-Studio-Regie.lnk');
  DeleteIfExists(Desktop + '\TICTAC Studio Regie.lnk');
  DeleteIfExists(Desktop + '\TICTAC-Studio-Regie.exe.lnk');
  CleanupDirMask(Desktop, 'TICTAC-Studio-Regie*.lnk');
  CleanupDirMask(Desktop, 'TICTAC Studio*.lnk');

  CleanupDirMask(UserPrograms, 'TICTAC-Studio-Regie*.lnk');
  CleanupDirMask(UserPrograms + '\TICTAC Studio Regie', 'TICTAC-Studio-Regie*.lnk');
  CleanupDirMask(CommonPrograms, 'TICTAC-Studio-Regie*.lnk');
end;

procedure CleanupLegacyBinaries();
var
  UserProfile, LocalApp, PF, PF86: String;
begin
  (* OneDrive Documents != profil : toujours partir de %USERPROFILE% *)
  UserProfile := GetEnv('USERPROFILE');
  if UserProfile = '' then
    UserProfile := ExpandConstant('{localappdata}') + '\..\..';

  CleanupDirMask(ExpandConstant('{userdesktop}'), 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(ExpandConstant('{userdesktop}'), 'TICTAC-Studio-Regie-Setup*.exe');
  CleanupDirMask(UserProfile + '\Desktop', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(UserProfile + '\OneDrive\Desktop', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(UserProfile + '\Downloads', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(UserProfile + '\Downloads', 'TICTAC-Studio-Regie-Setup*.exe');
  CleanupDirMask(UserProfile + '\Téléchargements', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(UserProfile + '\OneDrive\Downloads', 'TICTAC-Studio-Regie*.exe');

  LocalApp := ExpandConstant('{localappdata}');
  CleanupDirMask(LocalApp + '\TICTAC-Studio', 'TICTAC-Studio-Regie-*.exe');
  CleanupDirMask(LocalApp + '\TICTAC-Studio', 'TICTAC-Studio-Regie (*).exe');
  CleanupDirMask(LocalApp + '\Programs\TICTAC-Studio', 'TICTAC-Studio-Regie*.exe');

  PF := ExpandConstant('{pf}');
  PF86 := ExpandConstant('{pf32}');
  CleanupDirMask(PF + '\TICTAC-Studio', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(PF + '\TICTAC Studio Regie', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(PF86 + '\TICTAC-Studio', 'TICTAC-Studio-Regie*.exe');
  CleanupDirMask(PF86 + '\TICTAC Studio Regie', 'TICTAC-Studio-Regie*.exe');

  (* Ne pas toucher windows-studio\dist (artefacts de release). *)
  CleanupDirMask('E:\STICKHOSTING\tictac-live\windows-studio', 'TICTAC-Studio-Regie.exe');
  CleanupDirMask('E:\STICKHOSTING\tictac-live\downloads', 'TICTAC-Studio-Regie*.exe');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  NeedsRestart := False;
  KillStudioProcesses();
  CleanupLegacyBinaries();
  CleanupLegacyShortcuts();
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    (* Apres copie : re-nettoyer les portables / doubles hors dossier install *)
    CleanupLegacyBinaries();
    CleanupLegacyShortcuts();
    (* version.txt pour ensure_installed() *)
    SaveStringToFile(ExpandConstant('{app}\version.txt'), ExpandConstant('{#MyAppVersion}'), False);
  end;
end;
