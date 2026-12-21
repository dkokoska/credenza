param(
    [int]$Port = 8085
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $RootDir "manage-alpha.ps1") -Action start -Port $Port
