; Kill UI + backend before install/uninstall (backend locks resources/*.exe).
!macro KillLidarMcpFleetProcesses
  DetailPrint "Stopping lidar-mcp processes..."
  ExecWait 'taskkill /F /IM lidar-mcp-backend.exe /T' $0
  ExecWait 'taskkill /F /IM lidar-mcp-native.exe /T' $0
  !if "${INSTALLMODE}" == "currentUser"
    nsis_tauri_utils::KillProcessCurrentUser "lidar-mcp-backend.exe"
    Pop $0
    nsis_tauri_utils::KillProcessCurrentUser "lidar-mcp-native.exe"
    Pop $0
  !else
    nsis_tauri_utils::KillProcess "lidar-mcp-backend.exe"
    Pop $0
    nsis_tauri_utils::KillProcess "lidar-mcp-native.exe"
    Pop $0
  !endif
  Sleep 2000
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro KillLidarMcpFleetProcesses
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro KillLidarMcpFleetProcesses
!macroend

!macro NSIS_HOOK_POSTINSTALL
  IfFileExists "$INSTDIR\resources\install-mcp-clients.ps1" 0 mcp_hook_done
    DetailPrint "Optional: register lidar-mcp in Cursor / Claude Desktop"
    ExecWait 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\resources\install-mcp-clients.ps1" -Interactive'
  mcp_hook_done:
!macroend