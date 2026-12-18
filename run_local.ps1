$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host 'AIGC 作品标识版权自查工具：http://127.0.0.1:8766'
python .\app.py
