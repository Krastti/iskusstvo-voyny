param([ValidateSet("start", "stop")][string]$Action = "start")

Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$Url = "http://localhost:8080/"
$Loopback = "http://127.0.0.1:8080/"

function Fail([string]$Reason) {
    Write-Host "`nОшибка: $Reason" -ForegroundColor Red
    Write-Host "Логи из корня проекта: docker compose logs --tail=100"
    exit 1
}

if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
    Fail "Docker не найден. Установите Docker Desktop."
}
docker.exe compose version *> $null
if ($LASTEXITCODE -ne 0) { Fail "Не найден Docker Compose v2 (команда docker compose)." }
docker.exe info *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker недоступен. Запустите Docker Desktop и дождитесь его готовности (Linux containers)." }
docker.exe compose config --quiet
if ($LASTEXITCODE -ne 0) { Fail "Не удалось прочитать compose.yaml." }

if ($Action -eq "stop") {
    docker.exe compose stop
    if ($LASTEXITCODE -ne 0) { Fail "Не удалось остановить контейнеры." }
    Write-Host "Игра остановлена. Данные сохранены."
    exit 0
}

if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) {
    Fail "Для проверки готовности нужен curl.exe. Он входит в актуальные версии Windows."
}
$Running = docker.exe compose ps --status running --quiet web
if ($LASTEXITCODE -ne 0) { Fail "Не удалось проверить контейнер игры." }
if (-not $Running) {
    $Probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 8080)
    try {
        $Probe.Start()
    } catch {
        Fail "Не удалось занять порт 8080: $($_.Exception.Message)"
    } finally {
        $Probe.Stop()
    }
}

docker.exe image inspect iskusstvo-voyny-backend:local iskusstvo-voyny-web:local *> $null
if ($LASTEXITCODE -eq 0) {
    docker.exe compose up -d --no-build --pull never
    if ($LASTEXITCODE -ne 0) { Fail "Не удалось запустить игру из локальных образов." }
} else {
    Write-Host "Первая сборка: Docker может скачать образы и зависимости."
    docker.exe compose up --build -d
    if ($LASTEXITCODE -ne 0) { Fail "Не удалось собрать или запустить игру. Для первой сборки нужен интернет." }
}

Write-Host "Ожидание готовности игры (до 60 секунд)…"
$Timer = [System.Diagnostics.Stopwatch]::StartNew()
$Ready = $false
while ($Timer.Elapsed.TotalSeconds -lt 60) {
    $Health = curl.exe --noproxy '*' -fsS --max-time 2 "${Loopback}api/health" 2>$null
    if (($LASTEXITCODE -eq 0) -and ($Health -match '"status"\s*:\s*"ok"')) {
        curl.exe --noproxy '*' -fsS --max-time 2 -o NUL $Loopback 2>$null
        if ($LASTEXITCODE -eq 0) {
            $Ready = $true
            break
        }
    }
    Start-Sleep -Seconds 1
}
if (-not $Ready) { Fail "Меню или API не ответили за 60 секунд." }
Write-Host "Игра готова: $Url"
if ($env:RTS_NO_BROWSER -ne '1') {
    try { Start-Process $Url -ErrorAction Stop }
    catch { Write-Host "Откройте ссылку вручную: $Url" }
}
