; -*- coding: utf-8 -*-
; 第 29 项（Inno Setup 安装包）：系统铃声档案馆 安装向导脚本。
; 由 tools/build_installer.py 调用 ISCC.exe 编译（也可手工：ISCC.exe tools\installer.iss）。
;
; 设计：
;   - 简体中文向导（tools/inno/ChineseSimplified.isl，UTF-8 带 BOM）；WizardStyle=modern。
;   - 按用户安装（PrivilegesRequired=lowest）：默认装到 {autopf}\RingtoneArchive
;     = %LOCALAPPDATA%\Programs\RingtoneArchive，不需要管理员权限；卸载项写在 HKCU。
;   - 装 dist\RingtoneArchive\ 整个目录（RingtoneArchive.exe + _internal\）；程序自身只读，
;     数据写在 %LOCALAPPDATA%\RingtoneArchive\（见 tools/catalog_paths.py），所以升级/卸载不动数据。
;   - 任务：desktopicon（桌面快捷方式，默认勾选）、autostart（开机自启，默认不勾；写 HKCU Run
;     "RingtoneArchiveCatalog" = "<安装目录>\RingtoneArchive.exe" --tray，与程序内 autostart on 一致）。
;   - 开始菜单：系统铃声档案馆 / 卸载 系统铃声档案馆；控制面板卸载项（Inno 自动写 HKCU Uninstall）。
;   - 升级/重装：PrepareToInstall 读旧 InstallLocation（或目标目录）→ 执行旧程序 "stop"（优雅停服务+托盘+窗口）
;     → taskkill /F /T /IM RingtoneArchive.exe 兜底。不用 Restart Manager（CloseApplications=no）：
;     本程序是托盘 + 应用窗口 + 服务子进程结构，RM 关不掉会弹「无法自动关闭所有应用程序」。
;   - 卸载：InitializeUninstall 先停程序；非静默时询问「是否同时删除个人数据（%LOCALAPPDATA%\RingtoneArchive）」，
;     默认「否=保留」；静默卸载默认保留（/DELETEUSERDATA 或环境变量 RINGTONE_UNINSTALL_DELETE_DATA=1 才删除）；
;     卸载后清理指向本程序的 HKCU Run 自启项。
;   - 静默安装：RingtoneArchiveSetup.exe /SILENT /DIR="D:\Apps\RingtoneArchive" [/TASKS="desktopicon,autostart"]
;     [/LOG="x.log"] [/NORESTART]；静默卸载：<安装目录>\unins000.exe /SILENT。

#ifndef AppVersion
  #define AppVersion "1.0.1"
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
Source: "{#AppSrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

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
  DeleteUserData: Boolean;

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

procedure StopAppIn(Dir: String);
var
  Exe: String;
  ResultCode: Integer;
begin
  if Dir = '' then
    Exit;
  Exe := AddBackslash(Dir) + AppExeName;
  if FileExists(Exe) then
    // 先优雅退出：停服务 + 关托盘/应用窗口 + 清状态文件（命令约 1-2 秒返回）
    Exec(Exe, 'stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // 兜底：强杀同名残留进程（--serve 子进程等）；没有进程时 taskkill 返回 128，忽略
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM ' + AppExeName, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldDir, NewDir: String;
begin
  Result := '';
  NewDir := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  OldDir := GetOldInstallDir();
  // 升级/重装：旧安装目录（或目标目录）里有正在运行的本程序时，先执行 "RingtoneArchive.exe stop"
  // （停服务 + 关托盘/窗口 + 清状态文件，约 1–2 秒），再 taskkill 兜底。
  // 必须在这里停：本程序是「托盘 + 应用窗口」多进程 + 子进程结构，Restart Manager 的 CloseApplications
  // 关不掉（会弹「无法自动关闭所有应用程序」），所以 [Setup] 里 CloseApplications=no。
  if OldDir <> '' then
    StopAppIn(OldDir);
  if CompareText(OldDir, NewDir) <> 0 then
    StopAppIn(NewDir);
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
  ResultCode: Integer;
  Exe: String;
  Env: String;
begin
  Result := True;
  DeleteUserData := False;
  // 卸载前先停掉正在运行的程序（否则文件被占用、删不掉）
  Exe := ExpandConstant('{app}\' + AppExeName);
  if FileExists(Exe) then
    Exec(Exe, 'stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM ' + AppExeName, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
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
