param(
    [int]$Port = 8086
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $RootDir "manage-briefcase.ps1") -Action start -Port $Port
