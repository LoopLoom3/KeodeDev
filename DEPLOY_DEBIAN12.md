# Инструкция по развертыванию и запуску Keode на Debian 12 (VPS)

## 1. Системные требования и зависимости
```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git curl libsqlite3-dev
```

## 2. Установка браузера Playwright и зависимостей Chromium
```bash
python3 -m venv KeodeBuild/venv
source KeodeBuild/venv/bin/activate
pip install telethon python-dotenv aiohttp playwright
playwright install --with-deps chromium
```

## 3. Настройка sudoers для root-команд (по белому списку)
В `/etc/sudoers.d/keode`:
```text
keode ALL=(ALL) NOPASSWD: /usr/bin/apt, /usr/bin/systemctl, /usr/bin/journalctl
```

## 4. Конфигурация
1. Заполнить `KeodeDev/.env` (API ID, API Hash, Phone).
2. Заполнить `KeodeDev/KeodeSrc/Config.json` (OpenAI-совместимый API Key, URL, модель).
3. Проверить параметры в `KeodeDev/KeodeSrc/Settings.json`.

## 5. Запуск
```bash
# Запуск постоянного ядра в фоне или через systemd:
python KeodeDev/KeodeSrc/main.py

# Запуск интерактивной консоли управления:
python KeodeDev/KeodeSrc/console.py
```
