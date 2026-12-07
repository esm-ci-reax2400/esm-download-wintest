; ESM Download installer (per-user, no admin)
!include "MUI2.nsh"
Name "ESM Download"
OutFile "ESM-Download-Setup.exe"
Unicode true
InstallDir "$LOCALAPPDATA\ESM-Download"
InstallDirRegKey HKCU "Software\ESM-Download" "InstallDir"
RequestExecutionLevel user
!define MUI_ICON "esm.ico"
!define MUI_UNICON "esm.ico"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TEXT "ESM Download is ready - a shortcut is on your Desktop.$\r$\n$\r$\nLast step for browser capture: leave the box below checked to install the Chrome/Edge extension (takes one minute, done once). You can also do it anytime from Start Menu > ESM Download > Install browser extension."
!define MUI_FINISHPAGE_RUN "$INSTDIR\2-Install-Extension.bat"
!define MUI_FINISHPAGE_RUN_TEXT "Install the browser extension now (Chrome/Edge)"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "ESM Download" SecMain
  ; An upgrade over a running copy used to leave a mix of the old exe and the new scripts,
  ; because a locked file cannot be replaced and NSIS deletes silently. Only processes running
  ; from THIS install folder are stopped: a wildcard over every python.exe on the PC would kill
  ; work that has nothing to do with ESM. ESM-Download.exe is stopped by name as well, because
  ; that name is this program's alone.
  ; Only a process whose executable path IS $INSTDIR\... is stopped. The path is compared
  ; with a separator, so a sibling folder like "ESM-Download2" cannot match "ESM-Download",
  ; and nothing is killed by image name: taskkill /IM ESM-Download.exe would stop a copy of
  ; the program installed anywhere else on this PC, or a file someone else happened to name
  ; that way. [char]92 is the separator, written that way so no quoting can eat it.
  nsExec::ExecToLog 'powershell -NoProfile -NonInteractive -WindowStyle Hidden -Command "$$r = (\"$INSTDIR\").TrimEnd([char]92); Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -and ([string]$$_.ExecutablePath -eq $$r -or ([string]$$_.ExecutablePath).StartsWith($$r + [char]92)) } | ForEach-Object { try { Stop-Process -Id $$_.ProcessId -Force -ErrorAction Stop } catch {} }"'
  Sleep 2500

  SetOutPath "$INSTDIR"
  File /r "payload\*.*"
  File "esm.ico"
  WriteRegStr HKCU "Software\ESM-Download" "InstallDir" "$INSTDIR"

  ; generate per-install RPC secret before anything runs
  nsExec::ExecToLog '"$INSTDIR\bin\python\python.exe" "$INSTDIR\scripts\make-token.py"'

  ; ffmpeg is NOT fetched at install time anymore: the helper downloads it lazily
  ; the first time a 1080p+ merge or mp3 needs it (scripts\fetch-ffmpeg.ps1 stays as a manual fallback).

  ; shortcuts (launcher exe carries the icon)
  CreateShortcut "$DESKTOP\ESM Download.lnk" "$INSTDIR\ESM-Download.exe" "" "$INSTDIR\ESM-Download.exe" 0
  CreateDirectory "$SMPROGRAMS\ESM Download"
  CreateShortcut "$SMPROGRAMS\ESM Download\ESM Download.lnk" "$INSTDIR\ESM-Download.exe" "" "$INSTDIR\ESM-Download.exe" 0
  CreateShortcut "$SMPROGRAMS\ESM Download\Install browser extension.lnk" "$INSTDIR\2-Install-Extension.bat"
  CreateShortcut "$SMPROGRAMS\ESM Download\Uninstall.lnk" "$INSTDIR\Uninstall.exe"

  ; file association: .torrent files and magnet: links open ESM Download
  WriteRegStr HKCU "Software\Classes\ESM.Download.Torrent" "" "Torrent file (ESM Download)"
  WriteRegStr HKCU "Software\Classes\ESM.Download.Torrent\DefaultIcon" "" "$INSTDIR\ESM-Download.exe,0"
  WriteRegStr HKCU "Software\Classes\ESM.Download.Torrent\shell\open\command" "" '"$INSTDIR\ESM-Download.exe" "%1"'
  WriteRegStr HKCU "Software\Classes\.torrent" "" "ESM.Download.Torrent"
  WriteRegStr HKCU "Software\Classes\magnet" "" "URL:Magnet link"
  WriteRegStr HKCU "Software\Classes\magnet" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\magnet\DefaultIcon" "" "$INSTDIR\ESM-Download.exe,0"
  WriteRegStr HKCU "Software\Classes\magnet\shell\open\command" "" '"$INSTDIR\ESM-Download.exe" "%1"'
  ; esmdownload: lets the browser extension start ESM when it is not running
  WriteRegStr HKCU "Software\Classes\esmdownload" "" "URL:ESM Download"
  WriteRegStr HKCU "Software\Classes\esmdownload" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\esmdownload\DefaultIcon" "" "$INSTDIR\ESM-Download.exe,0"
  WriteRegStr HKCU "Software\Classes\esmdownload\shell\open\command" "" '"$INSTDIR\ESM-Download.exe" "%1"'


  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "DisplayName" "ESM Download"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "UninstallString" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "DisplayIcon" "$INSTDIR\ESM-Download.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "Publisher" "Esmail Khaled"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download" "NoRepair" 1
SectionEnd



Section "Uninstall"
  ; An uninstall over a running copy used to leave half the program behind, saying nothing,
  ; because a locked file cannot be deleted and NSIS deletes silently. Only processes running
  ; from THIS install folder are stopped: a wildcard over every python.exe on the PC would kill
  ; work that has nothing to do with ESM. ESM-Download.exe is stopped by name as well, because
  ; that name is this program's alone.
  ; Only a process whose executable path IS $INSTDIR\... is stopped. The path is compared
  ; with a separator, so a sibling folder like "ESM-Download2" cannot match "ESM-Download",
  ; and nothing is killed by image name: taskkill /IM ESM-Download.exe would stop a copy of
  ; the program installed anywhere else on this PC, or a file someone else happened to name
  ; that way. [char]92 is the separator, written that way so no quoting can eat it.
  nsExec::ExecToLog 'powershell -NoProfile -NonInteractive -WindowStyle Hidden -Command "$$r = (\"$INSTDIR\").TrimEnd([char]92); Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -and ([string]$$_.ExecutablePath -eq $$r -or ([string]$$_.ExecutablePath).StartsWith($$r + [char]92)) } | ForEach-Object { try { Stop-Process -Id $$_.ProcessId -Force -ErrorAction Stop } catch {} }"'
  Sleep 2500

  ; the uninstaller runs from a temp copy (launched without _?=), so nothing here is a
  ; working directory: the folder can go, and so can the uninstaller's own exe
  SetOutPath $TEMP

  ; Files the app itself creates while it runs go first: they are the app's, not the user's,
  ; and removing them leaves a folder that held only these empty for the manifest below.
  ; a read-only file cannot be deleted by NSIS Delete, and Delete says nothing
  SetFileAttributes "$INSTDIR\scripts\secret.txt" NORMAL
  Delete "$INSTDIR\scripts\secret.txt"
  SetFileAttributes "$INSTDIR\scripts\start.log" NORMAL
  Delete "$INSTDIR\scripts\start.log"
  SetFileAttributes "$INSTDIR\scripts\aria2.log" NORMAL
  Delete "$INSTDIR\scripts\aria2.log"
  SetFileAttributes "$INSTDIR\scripts\helper.log" NORMAL
  Delete "$INSTDIR\scripts\helper.log"
  SetFileAttributes "$INSTDIR\scripts\sessions.txt" NORMAL
  Delete "$INSTDIR\scripts\sessions.txt"
  SetFileAttributes "$INSTDIR\scripts\esm-jobs.json" NORMAL
  Delete "$INSTDIR\scripts\esm-jobs.json"
  SetFileAttributes "$INSTDIR\scripts\esm-queues.json" NORMAL
  Delete "$INSTDIR\scripts\esm-queues.json"
  SetFileAttributes "$INSTDIR\scripts\esm-settings.json" NORMAL
  Delete "$INSTDIR\scripts\esm-settings.json"
  SetFileAttributes "$INSTDIR\scripts\esm-popup.json" NORMAL
  Delete "$INSTDIR\scripts\esm-popup.json"
  ; no wildcard and no /r here: every line names one file, and nothing the installer did not
  ; write can be caught by a pattern. The per-job scratch, the popup profile and __pycache__
  ; are no longer created inside the install folder at all (WORK_DIR, %LOCALAPPDATA%,
  ; PYTHONDONTWRITEBYTECODE), so there is nothing to sweep for.
  SetFileAttributes "$INSTDIR\app\token.js" NORMAL
  Delete "$INSTDIR\app\token.js"
  SetFileAttributes "$INSTDIR\extension-firefox\esm-token.js" NORMAL
  Delete "$INSTDIR\extension-firefox\esm-token.js"
  SetFileAttributes "$INSTDIR\extension-chrome\esm-token.js" NORMAL
  Delete "$INSTDIR\extension-chrome\esm-token.js"
  SetFileAttributes "$INSTDIR\bin\ffmpeg.exe" NORMAL
  Delete "$INSTDIR\bin\ffmpeg.exe"
  SetFileAttributes "$INSTDIR\bin\ffprobe.exe" NORMAL
  Delete "$INSTDIR\bin\ffprobe.exe"
  SetFileAttributes "$INSTDIR\bin\yt-dlp.exe.prev" NORMAL
  Delete "$INSTDIR\bin\yt-dlp.exe.prev"
  SetFileAttributes "$INSTDIR\bin\aria2c.prev.exe" NORMAL
  Delete "$INSTDIR\bin\aria2c.prev.exe"
  SetFileAttributes "$INSTDIR\bin\aria2c.next.exe" NORMAL
  Delete "$INSTDIR\bin\aria2c.next.exe"
  SetFileAttributes "$INSTDIR\scripts\esm-downloads.log" NORMAL
  Delete "$INSTDIR\scripts\esm-downloads.log"


  ; Then exactly what the installer wrote, from a list generated at build time by
  ; installer/mkmanifest.py: one Delete per file, then one RMDir per folder, deepest first.
  ; RMDir never takes /r, so a folder holding anything the installer did not write stays,
  ; whatever it is called. Every line in that list is validated to a plain relative path,
  ; so no wildcard and nothing outside the payload root can reach this section.
  !include "manifest.nsh"

  ; only removes the folder itself when it is empty
  SetFileAttributes "$INSTDIR" NORMAL
  RMDir "$INSTDIR"

  SetFileAttributes "$DESKTOP\ESM Download.lnk" NORMAL
  Delete "$DESKTOP\ESM Download.lnk"
  ; the three shortcuts the installer made, then the folder itself only if it is empty
  SetFileAttributes "$SMPROGRAMS\ESM Download\ESM Download.lnk" NORMAL
  Delete "$SMPROGRAMS\ESM Download\ESM Download.lnk"
  SetFileAttributes "$SMPROGRAMS\ESM Download\Install browser extension.lnk" NORMAL
  Delete "$SMPROGRAMS\ESM Download\Install browser extension.lnk"
  SetFileAttributes "$SMPROGRAMS\ESM Download\Uninstall.lnk" NORMAL
  Delete "$SMPROGRAMS\ESM Download\Uninstall.lnk"
  SetFileAttributes "$SMPROGRAMS\ESM Download" NORMAL
  RMDir "$SMPROGRAMS\ESM Download"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ESM-Download"
  DeleteRegKey HKCU "Software\Classes\ESM.Download.Torrent"
  DeleteRegKey HKCU "Software\Classes\.torrent"
  DeleteRegKey HKCU "Software\Classes\magnet"
  DeleteRegKey HKCU "Software\Classes\esmdownload"
  DeleteRegKey HKCU "Software\ESM-Download"

  ; nothing was deleted recursively, so whatever is left here is his: say where it is.
  ; a silent uninstall has nobody to tell, and a message box there would hang a script.
  IfSilent uninstall_clean
  IfFileExists "$INSTDIR\*.*" 0 uninstall_clean
    MessageBox MB_OK|MB_ICONINFORMATION "ESM Download has been removed.$\r$\n$\r$\nFiles that were not part of the program are still here:$\r$\n$INSTDIR$\r$\n$\r$\nThey were left untouched on purpose - delete that folder yourself when you no longer need them."
  uninstall_clean:
SectionEnd
