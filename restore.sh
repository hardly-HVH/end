#!/bin/bash

# Скрипт для восстановления из бэкапа

BACKUP_DIR="/app/backups"
DB_NAME="smile_party_bot"
DB_USER="smile_user"
DB_HOST="localhost"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${RED}⚠️  ВНИМАНИЕ! Восстановление удалит текущие данные!${NC}"
echo "Доступные бэкапы:"
ls -lh $BACKUP_DIR/database/ | grep ".backup.gz"

read -p "Введите дату бэкапа (YYYYMMDD_HHMMSS): " BACKUP_DATE

if [ ! -f "$BACKUP_DIR/database/db_$BACKUP_DATE.backup.gz" ]; then
    echo -e "${RED}Бэкап не найден!${NC}"
    exit 1
fi

echo -e "${YELLOW}Начинаю восстановление...${NC}"

# Остановка бота
echo "Останавливаю бота..."
sudo systemctl stop smile-party-bot

# Распаковка бэкапа
gunzip -c "$BACKUP_DIR/database/db_$BACKUP_DATE.backup.gz" > /tmp/restore.backup

# Восстановление базы данных
echo "Восстанавливаю базу данных..."
PGPASSWORD=$DB_PASSWORD pg_restore \
    -h $DB_HOST \
    -U $DB_USER \
    -d $DB_NAME \
    --clean \
    --if-exists \
    /tmp/restore.backup

if [ $? -eq 0 ]; then
    echo -e "${GREEN}✓ База данных восстановлена${NC}"
else
    echo -e "${RED}✗ Ошибка восстановления базы данных${NC}"
fi

# Восстановление QR-кэша
if [ -f "$BACKUP_DIR/files/qr_cache_$BACKUP_DATE.tar.gz" ]; then
    echo "Восстанавливаю QR-кэш..."
    tar -xzf "$BACKUP_DIR/files/qr_cache_$BACKUP_DATE.tar.gz" -C /
    echo -e "${GREEN}✓ QR-кэш восстановлен${NC}"
fi

# Очистка
rm /tmp/restore.backup

# Запуск бота
echo "Запускаю бота..."
sudo systemctl start smile-party-bot

echo -e "${GREEN}=== ВОССТАНОВЛЕНИЕ ЗАВЕРШЕНО ===${NC}"