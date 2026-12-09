$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $RootDir "manage.ps1") -Action restart -Port 8080
