; Takhfifan - Windows installer
; Builds a per-user installer (no administrator rights required) with a Start
; Menu shortcut, an optional desktop shortcut, an Add/Remove entry and a full
; uninstaller. All user-facing strings are Persian.

Unicode True

!include "MUI2.nsh"
!include "x64.nsh"

!define APPNAME      "تخفیفیان"
!define COMPANYNAME  "Takhfifan"
!define VERSION      "0.1.0"
!define APPEXE       "Takhfifan.exe"
!define REGKEY       "Software\Takhfifan"
!define UNINSTKEY    "Software\Microsoft\Windows\CurrentVersion\Uninstall\Takhfifan"

Name "${APPNAME}"
OutFile "..\Takhfifan-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\Takhfifan"
InstallDirRegKey HKCU "${REGKEY}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "${APPNAME} ${VERSION}"

; ---------------------------------------------------------------------------
; Persian strings
; ---------------------------------------------------------------------------
LangString MSG_Welcome 1065 "این برنامه تخفیف‌های واقعی لوازم خانگی را در فروشگاه‌های ایرانی پیدا می‌کند و به شما اطلاع می‌دهد.$\r$\n$\r$\nبرای ادامه «بعدی» را بزنید."
LangString MSG_License 1065 "لطفاً پیش از نصب، شرایط استفاده را بخوانید."
LangString MSG_Dir 1065 "پوشه نصب را انتخاب کنید. برای کاربران عادی، مسیر پیش‌فرض مناسب است."
LangString MSG_Installing 1065 "در حال نصب ${APPNAME}…"
LangString MSG_Finished 1065 "نصب کامل شد."
LangString MSG_Run 1065 "اجرای برنامه بعد از پایان نصب"
LangString MSG_Desktop 1065 "ایجاد میان‌بر روی میز کار"
LangString MSG_Uninstall 1065 "حذف ${APPNAME}"
LangString MSG_Uninstalling 1065 "در حال حذف برنامه…"
LangString MSG_UninstallDone 1065 "برنامه با موفقیت حذف شد."
LangString MSG_ConfirmRemove 1065 "آیا مطمئن هستید که می‌خواهید ${APPNAME} حذف شود؟"

!define MUI_WELCOMEPAGE_TEXT "$(MSG_Welcome)"
!define MUI_WELCOMEPAGE_TITLE "نصب ${APPNAME}"
!define MUI_DIRECTORYPAGE_TEXT "$(MSG_Dir)"
!define MUI_FINISHPAGE_TEXT "$(MSG_Finished)"
!define MUI_FINISHPAGE_RUN_TEXT "$(MSG_Run)"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APPEXE}"
!define MUI_FINISHPAGE_RUN_FUNCTION "LaunchApp"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_LANGUAGE "Farsi"

; ---------------------------------------------------------------------------
Var DesktopShortcut
Var SMFolder

Function .onInit
  StrCpy $DesktopShortcut 1
  ${If} ${RunningX64}
    SetRegView 64
  ${EndIf}
FunctionEnd

Function LaunchApp
  Exec '"$INSTDIR\${APPEXE}"'
FunctionEnd

Function un.onInit
  ${If} ${RunningX64}
    SetRegView 64
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------------------
Section "برنامه اصلی" SecInstall
  SectionIn RO
  SetOutPath "$INSTDIR"

  ; Close a running copy so files can be replaced.
  nsExec::ExecToLog 'taskkill /F /IM "${APPEXE}"'
  Sleep 800

  DetailPrint "$(MSG_Installing)"
  File /r "..\dist\windows\Takhfifan\*"

  ; Start Menu shortcut
  StrCpy $SMFolder "$SMPROGRAMS\${APPNAME}"
  CreateDirectory "$SMFolder"
  CreateShortCut "$SMFolder\${APPNAME}.lnk" "$INSTDIR\${APPEXE}" "" "$INSTDIR\${APPEXE}" 0
  CreateShortCut "$SMFolder\حذف ${APPNAME}.lnk" "$INSTDIR\Uninstall.exe"


  ; Registry: install location + Add/Remove entry
  WriteRegStr HKCU "${REGKEY}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${COMPANYNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\${APPEXE}"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" 200000

  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "میان‌بر روی میز کار" SecDesktop
  CreateShortCut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${APPEXE}" "" "$INSTDIR\${APPEXE}" 0
SectionEnd

; ---------------------------------------------------------------------------
Section "Uninstall"
  DetailPrint "$(MSG_Uninstalling)"

  nsExec::ExecToLog 'taskkill /F /IM "${APPEXE}"'
  Sleep 600

  ; The uninstaller runs with $INSTDIR as its working directory, which keeps
  ; Windows from deleting the folder; move out first.
  SetOutPath "$TEMP"

  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}\حذف ${APPNAME}.lnk"
  RMDir "$SMPROGRAMS\${APPNAME}"

  Delete "$INSTDIR\${APPEXE}"
  Delete "$INSTDIR\Uninstall.exe"

  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Takhfifan"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "${REGKEY}"

  ; Remove every file the bundle contains (PyInstaller's _internal tree).
  RMDir /r "$INSTDIR"
  RMDir /r "$INSTDIR"
SectionEnd
