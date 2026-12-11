Unicode true
!include "MUI2.nsh"
!define PROJECT_ROOT ".."
!define APP_NAME "Aura Studio Companion"
!define APP_EXE "AuraStudioCompanionAI.exe"
!define APP_VERSION "0.3.1-preview"
!define MUI_ICON "${PROJECT_ROOT}\assets\aura-studio-companion.ico"
!define MUI_UNICON "${PROJECT_ROOT}\assets\aura-studio-companion.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "启动 Aura Studio Companion"

Name "${APP_NAME} ${APP_VERSION}"
OutFile "${PROJECT_ROOT}\dist\AuraStudioCompanion-Setup-0.3.1-preview-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\AuraStudioCompanion"
InstallDirRegKey HKCU "Software\AuraStudioCompanion" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID zlib
ShowInstDetails show
ShowUnInstDetails show
BrandingText "独立社区预览项目 · 非 Harman Kardon 官方软件"
VIProductVersion "0.3.1.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "FileVersion" "0.3.1.0"
VIAddVersionKey "FileDescription" "Unofficial Aura Studio 5 companion"
VIAddVersionKey "LegalCopyright" "Community project"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "Aura Studio Companion" MainSection
  SetOutPath "$INSTDIR"
  File "${PROJECT_ROOT}\dist\${APP_EXE}"
  File /oname=README.md "${PROJECT_ROOT}\README.md"
  SetOutPath "$INSTDIR\docs"
  File "${PROJECT_ROOT}\docs\USER-GUIDE.md"
  CreateDirectory "$SMPROGRAMS\Aura Studio Companion"
  CreateShortCut "$SMPROGRAMS\Aura Studio Companion\Aura Studio Companion.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
  CreateShortCut "$SMPROGRAMS\Aura Studio Companion\使用手册.lnk" "$INSTDIR\docs\USER-GUIDE.md"
  CreateShortCut "$SMPROGRAMS\Aura Studio Companion\卸载.lnk" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\AuraStudioCompanion" "InstallDir" "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "DisplayName" "${APP_NAME} ${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "Publisher" "Independent community project"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion" "NoRepair" 1
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\Aura Studio Companion\Aura Studio Companion.lnk"
  Delete "$SMPROGRAMS\Aura Studio Companion\使用手册.lnk"
  Delete "$SMPROGRAMS\Aura Studio Companion\卸载.lnk"
  RMDir "$SMPROGRAMS\Aura Studio Companion"
  Delete "$INSTDIR\docs\USER-GUIDE.md"
  RMDir "$INSTDIR\docs"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraStudioCompanion"
  DeleteRegKey HKCU "Software\AuraStudioCompanion"
SectionEnd
