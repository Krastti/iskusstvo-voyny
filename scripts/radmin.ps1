param([ValidateSet("start", "stop")][string]$Action = "start")

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
    throw "Не найден Docker Desktop. Установите его и запустите в режиме Linux containers."
}

if ($Action -eq "stop") {
    # Compose still interpolates the file on down, even after the VPN is gone.
    $env:LAN_MODE = "lan"
    $env:LAN_IP = "127.0.0.2"
    docker.exe compose -f compose.lan.yaml down
    exit $LASTEXITCODE
}

$Addresses = @(Get-NetAdapter | Where-Object {
    $_.Status -eq "Up" -and $_.InterfaceDescription -like "*Radmin VPN*"
} | ForEach-Object {
    Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 -AddressState Preferred
} | Where-Object { $_.IPAddress -like "26.*" } | Select-Object -ExpandProperty IPAddress -Unique)

if ($Addresses.Count -ne 1) {
    throw "Нужен один активный адаптер Radmin VPN с адресом 26.x.x.x. Подключитесь к частной сети и повторите запуск."
}
$env:LAN_IP = $Addresses[0]
$env:LAN_MODE = "radmin"
Write-Host "Radmin VPN: $($env:LAN_IP):8081. Поделитесь ссылкой из лобби только с друзьями."
docker.exe compose -f compose.lan.yaml up --build -d --wait
if ($LASTEXITCODE -ne 0) { throw "Комната не запущена. Проверьте Docker Desktop и доступность порта 8081." }
$Url = "http://127.0.0.1:8081/"
Write-Host "Организатор: $Url"
if ($env:RTS_NO_BROWSER -ne "1") { Start-Process $Url }
