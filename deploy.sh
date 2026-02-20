#!/bin/bash
# Скрипт для деплоя бота на сервер

set -e

echo "🚀 Начало деплоя SMILE PARTY BOT"

# Конфигурация
APP_DIR="/opt/smile_party_bot"
BACKUP_DIR="/opt/backups"
REPO_URL="https://github.com/yourusername/smile-party-bot.git"
BRANCH="main"

# Цвета для вывода
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Функции
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Проверка прав
if [ "$EUID" -ne 0 ]; then 
    log_error "Пожалуйста, запустите с sudo"
    exit 1
fi

# Создание бэкапа
log_info "Создание резервной копии..."
BACKUP_NAME="backup_$(date +%Y%m%d_%H%M%S)"
mkdir -p $BACKUP_DIR

if [ -d "$APP_DIR" ]; then
    tar -czf "$BACKUP_DIR/$BACKUP_NAME.tar.gz" -C /opt smile_party_bot
    log_info "✅ Бэкап создан: $BACKUP_NAME.tar.gz"
fi

# Остановка сервиса
log_info "Остановка бота..."
systemctl stop smile-party-bot || true

# Обновление кода
log_info "Обновление кода..."
if [ -d "$APP_DIR" ]; then
    cd $APP_DIR
    git fetch origin
    git checkout $BRANCH
    git pull origin $BRANCH
else
    git clone -b $BRANCH $REPO_URL $APP_DIR
    cd $APP_DIR
fi

# Обновление зависимостей
log_info "Обновление зависимостей..."
source venv/bin/activate
pip install -r requirements.txt

# Проверка конфигурации
log_info "Проверка конфигурации..."
if [ ! -f ".env" ]; then
    log_warn "Файл .env не найден, создаю из примера"
    cp .env.example .env
    log_warn "⚠️ Отредактируйте .env файл перед запуском!"
fi

# Настройка прав
log_info "Настройка прав..."
chown -R smilebot:smilebot $APP_DIR
chmod 600 .env
chmod +x scripts/*.sh

# Создание директорий
log_info "Создание директорий..."
mkdir -p logs qr_cache/generated qr_cache/temp backups
chown -R smilebot:smilebot logs qr_cache backups

# Запуск сервиса
log_info "Запуск бота..."
systemctl daemon-reload
systemctl enable smile-party-bot
systemctl start smile-party-bot

# Проверка статуса
log_info "Проверка статуса..."
sleep 5
if systemctl is-active --quiet smile-party-bot; then
    log_info "✅ Бот успешно запущен!"
    
    # Показ логов
    echo ""
    log_info "Последние логи:"
    journalctl -u smile-party-bot -n 10 --no-pager
else
    log_error "❌ Ошибка запуска бота"
    journalctl -u smile-party-bot -n 50 --no-pager
    exit 1
fi

log_info "✅ Деплой завершен!"