!define RavenHostKey "Software\Google\Chrome\NativeMessagingHosts\com.raven.host"
!macro customInstall
  ReadRegStr $0 HKCU "${RavenHostKey}" ""
  ${If} $0 == ""
    WriteRegStr HKCU "${RavenHostKey}" "" "$INSTDIR\resources\raven-agent\com.raven.host.json"
  ${EndIf}
!macroend

!macro customUnInstall
  ReadRegStr $0 HKCU "${RavenHostKey}" ""
  ${If} $0 == "$INSTDIR\resources\raven-agent\com.raven.host.json"
    DeleteRegValue HKCU "${RavenHostKey}" ""
    DeleteRegKey /ifempty HKCU "${RavenHostKey}"
  ${EndIf}
!macroend
