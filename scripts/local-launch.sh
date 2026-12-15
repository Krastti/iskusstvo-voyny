#!/usr/bin/env bash
set -u
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit 1
export LC_ALL=C.UTF-8
url=http://localhost:8080/
loopback_url=http://127.0.0.1:8080/
action=${1:-start}

fail() {
    printf '\nОшибка: %s\nЛоги из корня проекта: docker compose logs --tail=100\n' "$*" >&2
    exit 1
}

case "$action" in start|stop) ;; *) fail "Используйте start или stop." ;; esac
command -v docker >/dev/null || fail "Docker не найден. Установите Docker Engine и Docker Compose v2."
docker compose version >/dev/null 2>&1 || fail "Не найден Docker Compose v2 (команда docker compose)."
docker info >/dev/null 2>&1 || fail "Docker недоступен. Проверьте, запущен ли он и есть ли у вас доступ к Docker (docker info)."
docker compose config --quiet || fail "Не удалось прочитать compose.yaml."

if [[ $action == stop ]]; then
    docker compose stop || fail "Не удалось остановить контейнеры."
    printf 'Игра остановлена. Данные сохранены.\n'
    exit 0
fi
command -v curl >/dev/null || fail "Для проверки готовности нужен curl (sudo apt install curl)."
running=$(docker compose ps --status running --quiet web) || fail "Не удалось проверить контейнер игры."
if [[ -z $running ]] && ( : </dev/tcp/127.0.0.1/8080 ) 2>/dev/null; then
    fail "Порт 8080 занят. Освободите его и запустите игру снова."
fi

if docker image inspect iskusstvo-voyny-backend:local iskusstvo-voyny-web:local >/dev/null 2>&1; then
    docker compose up -d --no-build --pull never || fail "Не удалось запустить игру из локальных образов."
else
    printf 'Первая сборка: Docker может скачать образы и зависимости.\n'
    docker compose up --build -d || fail "Не удалось собрать или запустить игру. Для первой сборки нужен интернет."
fi

printf 'Ожидание готовности игры (до 60 секунд)…\n'
deadline=$((SECONDS + 60))
ready=0
while (( SECONDS < deadline )); do
    if curl --noproxy '*' -fsS --max-time 2 "${loopback_url}api/health" 2>/dev/null |
        grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' &&
        curl --noproxy '*' -fsS --max-time 2 "$loopback_url" >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 1
done
[[ $ready == 1 ]] || fail "Меню или API не ответили за 60 секунд."
printf 'Игра готова: %s\n' "$url"

if [[ ${RTS_NO_BROWSER:-0} != 1 ]]; then
    if command -v xdg-open >/dev/null; then
        xdg-open "$url" >/dev/null 2>&1 || printf 'Откройте ссылку вручную: %s\n' "$url"
    else
        printf 'Откройте ссылку вручную: %s\n' "$url"
    fi
fi
