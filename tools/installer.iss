; -*- coding: utf-8 -*-
; 第 29 项（Inno Setup 安装包）：系统铃声档案馆 安装向导脚本。
; 由 tools/build_installer.py 调用 ISCC.exe 编译，由该脚本提供核验过的文件清单。
;
; 设计：
;   - 简体中文向导（tools/inno/ChineseSimplified.isl，UTF-8 带 BOM）；WizardStyle=modern。
;   - 按用户安装（PrivilegesRequired=lowest）：默认装到 {autopf}\RingtoneArchive
;     = %LOCALAPPDATA%\Programs\RingtoneArchive，不需要管理员权限；卸载项写在 HKCU。
;   - 只安装 dist\RingtoneArchive\ 中通过审核的文件（RingtoneArchive.exe + _internal\）；程序自身只读，
;     数据写在 %LOCALAPPDATA%\RingtoneArchive\（见 tools/catalog_paths.py），升级和普通卸载保留，选择删除数据时清理。
;   - 任务：desktopicon（桌面快捷方式，默认勾选）、autostart（开机自启，默认不勾；写 HKCU Run
;     "RingtoneArchiveCatalog" = "<安装目录>\RingtoneArchive.exe" --tray，与程序内 autostart on 一致）。
;   - 开始菜单：系统铃声档案馆 / 卸载 系统铃声档案馆；控制面板卸载项（Inno 自动写 HKCU Uninstall）。
;   - 升级/重装：PrepareToInstall 读旧 InstallLocation（或目标目录）→ 执行旧程序 "stop"（优雅停服务+托盘+窗口）
;     → 失败时停止安装，请用户退出后重试。不用 Restart Manager（CloseApplications=no）：
;     本程序是托盘 + 应用窗口 + 服务子进程结构，RM 关不掉会弹「无法自动关闭所有应用程序」。
;   - 卸载：InitializeUninstall 先停程序；非静默时询问「是否同时删除个人数据（%LOCALAPPDATA%\RingtoneArchive）」，
;     默认「否=保留」；静默卸载默认保留（/DELETEUSERDATA 或环境变量 RINGTONE_UNINSTALL_DELETE_DATA=1 才删除）；
;     卸载后清理指向本程序的 HKCU Run 自启项。
;   - 静默安装：RingtoneArchiveSetup.exe /SILENT /DIR="D:\Apps\RingtoneArchive" [/TASKS="desktopicon,autostart"]
;     [/LOG="x.log"] [/NORESTART]；静默卸载：<安装目录>\unins000.exe /SILENT。

#ifndef AppVersion
  #define AppVersion "1.3.1"
#endif
#ifndef AppGuid
  #define AppGuid "D0D1D7C4-378B-4C7C-A7B4-CEEB9294242D"
#endif
#ifndef AppSrcDir
  #define AppSrcDir "..\dist\RingtoneArchive"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#ifndef IconFile
  #define IconFile "..\build\ringtone_archive.ico"
#endif
#ifndef LangFile
  #define LangFile "inno\ChineseSimplified.isl"
#endif

[Setup]
; AppId 里的 { 要写成 {{ 转义成字面量（Inno 自动生成 {GUID}_is1 卸载项；升级时按它识别旧版本）
AppId={{{#AppGuid}}
AppName=系统铃声档案馆
AppVersion={#AppVersion}
AppVerName=系统铃声档案馆 {#AppVersion}
AppPublisher=系统铃声档案馆
AppCopyright=系统铃声档案馆
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
VersionInfoProductName=系统铃声档案馆
VersionInfoDescription=系统铃声档案馆 {#AppVersion} 安装程序
VersionInfoCompany=系统铃声档案馆
VersionInfoCopyright=系统铃声档案馆
DefaultDirName={autopf}\RingtoneArchive
DefaultGroupName=系统铃声档案馆
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=RingtoneArchiveSetup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\RingtoneArchive.exe
UninstallDisplayName=系统铃声档案馆 {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
RestartIfNeededByRun=no
SetupLogging=yes
; 卸载时是否显示「删除个人数据」询问由 [Code] 处理（静默卸载默认保留）
ChangesAssociations=no
ChangesEnvironment=no

[Languages]
; 以 Default.isl 为底（补齐 6.7 新增的英文条目），再用简体中文文件覆盖
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl,{#LangFile}"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式："; Flags: checkedonce
Name: "autostart"; Description: "开机自动启动（登录后托盘常驻，可随时在程序里关闭）"; GroupDescription: "启动："; Flags: unchecked

[Files]
#ifndef AppFileList
  #error "Use tools/build_installer.py to supply the verified file list"
#else
  #include AppFileList
#endif

[Icons]
Name: "{group}\系统铃声档案馆"; Filename: "{app}\RingtoneArchive.exe"; WorkingDir: "{app}"; Comment: "系统铃声档案馆 {#AppVersion}"
Name: "{group}\卸载 系统铃声档案馆"; Filename: "{uninstallexe}"; Comment: "卸载 系统铃声档案馆"
Name: "{autodesktop}\系统铃声档案馆"; Filename: "{app}\RingtoneArchive.exe"; WorkingDir: "{app}"; Tasks: desktopicon; Comment: "系统铃声档案馆 {#AppVersion}"

[Registry]
; 开机自启（仅当安装时勾选 autostart 任务；与 RingtoneArchive.exe autostart on 写的是同一个值）
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RingtoneArchiveCatalog"; ValueData: """{app}\RingtoneArchive.exe"" --tray"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\RingtoneArchive.exe"; Description: "立即启动 系统铃声档案馆（托盘 + 应用窗口）"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
const
  UninstallSubKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + '{' + '{#AppGuid}' + '}_is1';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'RingtoneArchiveCatalog';
  AppExeName = 'RingtoneArchive.exe';

var
  DeleteUserData, MigrateLegacy: Boolean;

function GetOldInstallDir(): String;
var
  S: String;
begin
  Result := '';
  if RegQueryStringValue(HKLM, UninstallSubKey, 'InstallLocation', S) then
    Result := S
  else if RegQueryStringValue(HKCU, UninstallSubKey, 'InstallLocation', S) then
    Result := S;
  Result := RemoveBackslashUnlessRoot(Result);
end;

function StopAppIn(Dir: String): Boolean;
var
  Exe: String;
  ResultCode: Integer;
begin
  Result := True;
  if Dir = '' then Exit;
  Exe := AddBackslash(Dir) + AppExeName;
  if not FileExists(Exe) then Exit;
  Result := Exec(Exe, 'stop', Dir, SW_HIDE, ewWaitUntilTerminated, ResultCode);
  if Result then Result := ResultCode = 0;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldDir, NewDir, Previous, Registered: String;
begin
  Result := '';
  NewDir := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  OldDir := GetOldInstallDir();
  MigrateLegacy := RegQueryStringValue(HKCU, UninstallSubKey, 'DisplayVersion', Previous) and
    ((Previous = '1.0.1') or (Previous = '1.1.0')) and
    RegQueryStringValue(HKCU, UninstallSubKey, 'InstallLocation', Registered) and
    (CompareText(RemoveBackslashUnlessRoot(Registered), NewDir) = 0);
  if not StopAppIn(OldDir) then
    Result := '旧版停止失败，请退出正在运行的服务和托盘后重试。'
  else if CompareText(OldDir, NewDir) <> 0 then
    if not StopAppIn(NewDir) then
      Result := '目标目录中的程序停止失败，请退出后重试。';
end;

// 只在同一当前用户的旧版成功覆盖后清理。没有相同 SHA-256 就原样保留。
function LegacyAttributes(const Name: String): Integer;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function SafeLegacyPath(const Name, BaseDir: String): Boolean;
var
  Path, Parent: String;
  Attr: Integer;
begin
  Result := False;
  Path := Name;
  repeat
    Attr := LegacyAttributes(Path);
    if (Attr = -1) or ((Attr and $400) <> 0) then Exit;  // 不跟随重解析点
    if CompareText(Path, BaseDir) = 0 then
    begin
      Result := True;
      Exit;
    end;
    Parent := ExtractFileDir(Path);
    if (Length(Parent) >= Length(Path)) or (Length(Parent) < Length(BaseDir)) then Exit;
    Path := Parent;
  until False;
end;

procedure RetireOriginal(const Rel, Expected: String);
var
  BaseDir, Name, Parent: String;
begin
  BaseDir := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Name := AddBackslash(BaseDir) + Rel;
  try
    if not SafeLegacyPath(Name, BaseDir) then Exit;
    if CompareText(GetSHA256OfFile(Name), Expected) <> 0 then
    begin
      Log('Preserve modified legacy file: ' + Rel);
      Exit;
    end;
    if not DeleteFile(Name) then
    begin
      Log('Cannot remove legacy file: ' + Rel);
      Exit;
    end;
    Log('Retired original legacy file: ' + Rel);
    Parent := ExtractFileDir(Name);
    // 只移除刚刚清空的子目录，保留 _internal 及站点根目录。
    while (Length(Parent) > Length(BaseDir + '\_internal')) and
          (CompareText(Parent, BaseDir + '\_internal\index') <> 0) do
    begin
      if not RemoveDir(Parent) then Break;
      Parent := ExtractFileDir(Parent);
    end;
  except
    Log('Preserve unreadable legacy file: ' + Rel);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and MigrateLegacy then
  begin
    #ifdef LegacyFileList
      #include LegacyFileList
    #endif
  end;
end;

function HasParam(const P: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), P) = 0 then
    begin
      Result := True;
      Exit;
    end;
end;

function InitializeUninstall(): Boolean;
var
  Env: String;
begin
  DeleteUserData := False;
  Result := StopAppIn(ExpandConstant('{app}'));
  if not Result then
  begin
    if not UninstallSilent() then
      MsgBox('程序停止失败，请退出服务和托盘后重新卸载。', mbError, MB_OK);
    Exit;
  end;
  if UninstallSilent() then
  begin
    // 静默卸载默认保留个人数据；/DELETEUSERDATA 或环境变量 RINGTONE_UNINSTALL_DELETE_DATA=1 时一并删除
    Env := GetEnv('RINGTONE_UNINSTALL_DELETE_DATA');
    if HasParam('/DELETEUSERDATA') or (Env = '1') or (Env = 'true') then
      DeleteUserData := True;
  end
  else
  begin
    if MsgBox('是否同时删除个人数据？' + #13#10 + #13#10 +
              '个人数据位于 %LOCALAPPDATA%\RingtoneArchive，包括：收藏 / 标签 / 设置、' + #13#10 +
              '素材库目录配置、服务状态与日志、应用窗口位置、WebView2 缓存等。' + #13#10 + #13#10 +
              '选「是」= 一并删除（彻底卸载，个人设置不可恢复）；' + #13#10 +
              '选「否」= 保留数据（以后重新安装还能接着用）。',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DeleteUserData := True;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Val: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // 清理开机自启项（仅当它指向本程序时）
    if RegQueryStringValue(HKCU, RunKey, RunValue, Val) then
    begin
      if Pos(AppExeName, Val) > 0 then
        RegDeleteValue(HKCU, RunKey, RunValue);
    end;
    if DeleteUserData then
    begin
      Sleep(600);
      DelTree(ExpandConstant('{localappdata}\RingtoneArchive'), True, True, True);
    end;
  end;
end;
