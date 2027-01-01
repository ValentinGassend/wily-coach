; Wily's installer (08/10, the user: "une façon beaucoup plus simple d'installer l'app"). A small setup that downloads
; the app's three parts from the site (the release the app's own updates use: Python, the code, the base), checks each
; one's SHA-256 (baked in here by tools/make_beta.py at the release), unpacks them for this Windows user only (no
; administrator rights), writes the player's settings ({"role": "client"}), and makes the shortcuts: Start menu,
; desktop, start with Windows (Wily then opens Live by itself when CS2 starts). The uninstaller stops Wily and asks
; whether to keep the player's matches. Built by tools/make_beta.py from this template (@...@ are filled there).

#define AppVersion "@VERSION@"
#define AppVerNum "@VERNUM@"
#define Build "@BUILD@"
#define BaseUrl "@BASEURL@"
#define RtFile "@RT_FILE@"
#define RtSha "@RT_SHA@"
#define CodeFile "@CODE_FILE@"
#define CodeSha "@CODE_SHA@"
#define BaseFile "@BASE_FILE@"
#define BaseSha "@BASE_SHA@"
#define TotalMB "@TOTAL_MB@"

[Setup]
AppId={{6E9A3B51-4C2D-4F0E-9B7A-2D8C5A1F7E30}
AppName=Wily
AppVersion={#AppVersion}
AppVerName=Wily {#AppVersion}
VersionInfoVersion={#AppVerNum}
VersionInfoDescription=Wily, your CS2 coach (setup)
AppPublisher=Valentin Gassend
AppPublisherURL=https://wily.valentingassend.com
AppSupportURL=https://wily.valentingassend.com
DefaultDirName={autopf}\Wily
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=@OUTDIR@
OutputBaseFilename=WilySetup
SetupIconFile=@ICON@
UninstallDisplayIcon={app}\wily.ico
UninstallDisplayName=Wily
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; the parts are downloaded (1.3 GB) then unpacked: about 4 GB on the drive while installing, 2.6 GB after
ExtraDiskSpaceRequired=3900000000
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; tar.exe (the unpacking) comes with Windows 10 1803 and later
MinVersion=10.0.17134
ShowLanguageDialog=auto
CloseApplications=no
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
en.StartWithWindows=Start Wily with Windows (it opens Live by itself when CS2 starts)
fr.StartWithWindows=Démarrer Wily avec Windows (il ouvre Live tout seul quand CS2 démarre)
en.Downloading=Downloading Wily
fr.Downloading=Téléchargement de Wily
en.DownloadingDesc=About {#TotalMB} MB from wily.valentingassend.com, each part checked.
fr.DownloadingDesc=Environ {#TotalMB} Mo depuis wily.valentingassend.com, chaque partie vérifiée.
en.DownloadFailed=The download failed: %1%n%nCheck your connection, then click Install again.
fr.DownloadFailed=Le téléchargement a échoué : %1%n%nVérifie ta connexion, puis clique de nouveau sur Installer.
en.UnpackPython=Unpacking Python (about a minute)...
fr.UnpackPython=Décompression de Python (environ une minute)...
en.UnpackApp=Unpacking the app...
fr.UnpackApp=Décompression de l'application...
en.UnpackBase=Unpacking the base of matches...
fr.UnpackBase=Décompression de la base de matchs...
en.UnpackFailed=Unpacking %1 failed (code %2). Make sure the drive has 4 GB free, then click Install again.
fr.UnpackFailed=La décompression de %1 a échoué (code %2). Vérifie qu'il reste 4 Go libres sur le disque, puis clique de nouveau sur Installer.
en.InUse=Wily is still running and could not be stopped. Restart your PC, then open WilySetup.exe again.
fr.InUse=Wily tourne encore et n'a pas pu être arrêté. Redémarre ton PC, puis rouvre WilySetup.exe.
en.KeepData=Keep your matches and their demos (about 250 MB per match), your profile and your settings for a later reinstall? They stay in the "out" and "cache" folders.%n%nThe training server, if you installed it, keeps its folder CS2CoachServer on CS2's drive: you can delete it.
fr.KeepData=Garder tes matchs et leurs démos (environ 250 Mo par match), ton profil et tes réglages pour une prochaine installation ? Ils restent dans les dossiers « out » et « cache ».%n%nLe serveur d'entraînement, si tu l'as installé, garde son dossier CS2CoachServer sur le disque de CS2 : tu peux l'effacer.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "{cm:StartWithWindows}"

[Files]
Source: "@ICON@"; DestDir: "{app}"; DestName: "wily.ico"

[Icons]
Name: "{autoprograms}\Wily"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s serve.py"; WorkingDir: "{app}"; IconFilename: "{app}\wily.ico"; Comment: "Wily, your CS2 coach"
Name: "{autodesktop}\Wily"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s serve.py"; WorkingDir: "{app}"; IconFilename: "{app}\wily.ico"; Comment: "Wily, your CS2 coach"; Tasks: desktopicon
Name: "{userstartup}\Wily"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s serve.py --no-browser"; WorkingDir: "{app}"; IconFilename: "{app}\wily.ico"; Tasks: startup

[Run]
; never with the setup's rights (08/10: a Wily run as administrator started a training server nothing else could stop)
Filename: "{app}\python\pythonw.exe"; Parameters: "-s serve.py"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Wily}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
var
  DownloadPage: TDownloadWizardPage;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(CustomMessage('Downloading'), CustomMessage('DownloadingDesc'), @OnDownloadProgress);
  DownloadPage.ShowBaseNameInsteadOfUrl := True;
end;

// the processes running from this folder, never another Python of the PC. -> how many there were
function Running(const Stop: Boolean): Integer;
var
  Locator, Service, Procs, P, V: Variant;
  I: Integer;
  AppDir, Path: String;
begin
  Result := 0;
  AppDir := AnsiLowercase(ExpandConstant('{app}')) + '\';   // not Lowercase: it loses the letters of another alphabet
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Procs := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name = ''pythonw.exe'' OR Name = ''python.exe''');
    for I := 0 to Procs.Count - 1 do
    begin
      P := Procs.ItemIndex(I);
      V := P.ExecutablePath;
      if VarIsNull(V) then
        continue;
      Path := V;
      if Pos(AppDir, AnsiLowercase(Path)) = 1 then
      begin
        Result := Result + 1;
        if Stop then
          P.Terminate();
      end;
    end;
  except
    Log('Could not list the running processes: ' + GetExceptionMessage);
  end;
end;

// Wily stopped (a reinstall, the uninstall), its files let go of
procedure StopWily();
var
  I: Integer;
begin
  if Running(True) = 0 then
    exit;
  for I := 1 to 20 do
  begin
    Sleep(500);
    if Running(False) = 0 then
      exit;
  end;
end;

// the Python that was there, put aside while the new one is unpacked: over it, 300 of its files stayed among the new ones
function PutAside(const App: String): Boolean;
var
  I: Integer;
begin
  DelTree(App + '\_runtime_old', True, True, True);
  DelTree(App + '\_code_new', True, True, True);   // an update of the app's own cut in the middle: never put back over this one
  Result := not FileExists(App + '\python\.runtime');   // Wily's own only, never a "python" folder of the player's
  for I := 1 to 10 do
    if not Result then
    begin
      Result := RenameFile(App + '\python', App + '\_runtime_old');
      if not Result then
        Sleep(500);
    end;
  if not Result then
    SuppressibleMsgBox(CustomMessage('InUse'), mbCriticalError, MB_OK, IDOK);
end;

// tar in the folder itself, on a name without a path: it could not open a path with letters of another alphabet
function Unpack(const Zip, Dest, What: String): Boolean;
var
  Code: Integer;
begin
  DownloadPage.SetText(What, '');
  ForceDirectories(Dest);
  DeleteFile(Dest + '\' + Zip);
  Code := -1;
  Result := RenameFile(ExpandConstant('{tmp}\') + Zip, Dest + '\' + Zip)
            and Exec(ExpandConstant('{sys}\tar.exe'), '-xf ' + Zip, Dest, SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  if Result then
    DeleteFile(Dest + '\' + Zip)
  else
  begin
    RenameFile(Dest + '\' + Zip, ExpandConstant('{tmp}\') + Zip);   // "Install again": not downloaded again
    SuppressibleMsgBox(FmtMessage(CustomMessage('UnpackFailed'), [Zip, IntToStr(Code)]), mbCriticalError, MB_OK, IDOK);
  end;
end;

// the folder chosen is for Wily: named so, holding it (or the data an uninstall kept), or empty
function ForWily(const Dir: String): Boolean;
var
  FR: TFindRec;
begin
  Result := (CompareText(ExtractFileName(Dir), 'Wily') = 0) or FileExists(Dir + '\VERSION.json') or FileExists(Dir + '\out\settings.json')
            or FileExists(Dir + '\python\.runtime');   // a first install that stopped on the way
  if Result then
    exit;
  Result := True;
  if FindFirst(Dir + '\*', FR) then
  begin
    try
      repeat
        Result := (FR.Name = '.') or (FR.Name = '..');
      until not Result or not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;

// a folder with other things in it: Wily goes in its own, inside. On "Install": the three parts downloaded and checked,
// then unpacked; a failure keeps the page (Install again)
function NextButtonClick(CurPageID: Integer): Boolean;
var
  App: String;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not ForWily(RemoveBackslashUnlessRoot(WizardDirValue)) then
    WizardForm.DirEdit.Text := AddBackslash(WizardDirValue) + 'Wily';
  if CurPageID <> wpReady then
    exit;
  App := ExpandConstant('{app}');
  DownloadPage.Clear;
  DownloadPage.Add('{#BaseUrl}{#RtFile}', 'runtime.zip', '{#RtSha}');
  DownloadPage.Add('{#BaseUrl}{#CodeFile}', 'code.zip', '{#CodeSha}');
  DownloadPage.Add('{#BaseUrl}{#BaseFile}', 'base.zip', '{#BaseSha}');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
    except
      if not DownloadPage.AbortedByUser then
        SuppressibleMsgBox(FmtMessage(CustomMessage('DownloadFailed'), [GetExceptionMessage]), mbCriticalError, MB_OK, IDOK);
      Result := False;
      exit;
    end;
    StopWily();
    DownloadPage.ProgressBar.Style := npbstMarquee;
    Result := PutAside(App);
    if Result then
    begin
      Result := Unpack('runtime.zip', App, CustomMessage('UnpackPython'));
      if Result then
        DelTree(App + '\_runtime_old', True, True, True)
      else if DirExists(App + '\_runtime_old') then
      begin
        DelTree(App + '\python', True, True, True);
        RenameFile(App + '\_runtime_old', App + '\python');
      end;
    end;
    Result := Result and Unpack('code.zip', App, CustomMessage('UnpackApp')) and Unpack('base.zip', App + '\out', CustomMessage('UnpackBase'));
    if Result then
    begin
      ForceDirectories(App + '\cache');
      DeleteFile(App + '\out\update.json');   // what the version before had read as published: this one makes its own check (as wily-linux.sh)
      if not FileExists(App + '\out\settings.json') then   // a player's copy: never the coach's server mode
        SaveStringToFile(App + '\out\settings.json', '{"role": "client"}', False);
    end;
  finally
    DownloadPage.ProgressBar.Style := npbstNormal;
    DownloadPage.Hide;
  end;
end;

// what Wily puts in its folder: the uninstall removes these names, nothing else that is there (22/12: the whole folder went)
const
  OURS = '|cache|cs2coachserver|licenses|out|plugin|python|resources|templates|vendor|wily|_runtime_old|_runtime_new|_code_new|__pycache__|'
    + 'readme.txt|start with windows.bat|third_party_notices.txt|version.json|wily.bat|release_key.pub|requirements.txt|serve.py|wily.ico|wily.png|wily.sh|';

// the uninstall: Wily stopped, then everything it unpacked removed; the player's data and demos kept if they say so
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  App: String;
  KeepData: Boolean;
  FR: TFindRec;
begin
  if CurUninstallStep <> usUninstall then
    exit;
  App := ExpandConstant('{app}');
  StopWily();
  KeepData := SuppressibleMsgBox(CustomMessage('KeepData'), mbConfirmation, MB_YESNO, IDYES) = IDYES;
  if FindFirst(App + '\*', FR) then
  begin
    try
      repeat
        if (Pos('|' + AnsiLowercase(FR.Name) + '|', OURS) > 0)
           and not (KeepData and ((CompareText(FR.Name, 'out') = 0) or (CompareText(FR.Name, 'cache') = 0))) then
        begin
          if FR.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
            DelTree(App + '\' + FR.Name, True, True, True)
          else
            DeleteFile(App + '\' + FR.Name);
        end;
      until not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;
