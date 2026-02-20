#!/bin/bash
# Скрипт для мониторинга состояния бота

echo "📊 Мониторинг SMILE PARTY BOT"
echo "================================"
echo ""

# Конфигурация
APP_DIR="/opt/smile_party_bot"
LOG_FILE="$APP_DIR/logs/bot.log"

# Загрузка переменных
source $APP_DIR/.env 2>/dev/null || true

# Цвета
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Функции
check_service() {
    if systemctl is-active --quiet $1; then
        echo -e "${GREEN}✅ $1 запущен${NC}"
        return 0
    else
        echo -e "${RED}❌ $1 остановлен${NC}"
        return 1
    fi
}

check_port() {
    if nc -z localhost $1 2>/dev/null; then
        echo -e "${GREEN}✅ Порт $1 открыт${NC}"
        return 0
    else
        echo -e "${RED}❌ Порт $1 закрыт${NC}"
        return 1
    fi
}

# 1. Системная информация
echo -e "${BLUE}1. СИСТЕМА${NC}"
echo "   Хост: $(hostname)"
echo "   Время: $(date)"
echo "   Uptime: $(uptime | awk '{print $3}' | sed 's/,//')"
echo ""

# 2. Сервисы
echo -e "${BLUE}2. СЕРВИСЫ${NC}"
check_service "postgresql"
check_service "redis-server"
check_service "smile-party-bot"
echo ""

# 3. Порты
echo -e "${BLUE}3. ПОРТЫ${NC}"
check_port ${WEB_PORT:-5000}
check_port ${PROMETHEUS_PORT:-8000}
check_port 5432
check_port 6379
echo ""

# 4. Ресурсы
echo -e "${BLUE}4. РЕСУРСЫ${NC}"
echo "   CPU: $(top -bn1 | grep "Cpu(s)" | awk '{print $2}' | cut -d'%' -f1)%"
echo "   RAM: $(free -h | awk '/^Mem:/ {print $3 "/" $2}')"
echo "   Диск: $(df -h / | awk 'NR==2 {print $3 "/" $2 " (" $5 ")"}')"
echo ""

# 5. Логи
echo -e "${BLUE}5. ПОСЛЕДНИЕ ОШИБКИ${NC}"
if [ -f "$LOG_FILE" ]; then
    ERRORS=$(tail -n 100 $LOG_FILE | grep -c "ERROR" || true)
    WARNINGS=$(tail -n 100 $LOG_FILE | grep -c "WARNING" || true)
    echo "   Ошибок (100 строк): $ERRORS"
    echo "   Предупреждений: $WARNINGS"
    
    if [ $ERRORS -gt 0 ]; then
        echo ""
        echo "   Последние ошибки:"
        tail -n 50 $LOG_FILE | grep "ERROR" | tail -5 | sed 's/^/   /'
    fi
else
    echo "   Файл лога не найден"
fi
echo ""

# 6. Статистика БД
echo -e "${BLUE}6. СТАТИСТИКА БД${NC}"
if command -v psql &> /dev/null; then
    PGPASSWORD=$DB_PASSWORD psql -h ${DB_HOST:-localhost} -U ${DB_USER:-smile_user} -d ${DB_NAME:-smile_party_bot} -t -c "
        SELECT 
            (SELECT COUNT(*) FROM users) as users,
            (SELECT COUNT(*) FROM orders) as orders,
            (SELECT COUNT(*) FROM orders WHERE status='active') as active,
            (SELECT COUNT(*) FROM orders WHERE status='closed') as closed,
            (SELECT COUNT(*) FROM guests) as guests,
            (SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE status='closed') as revenue
    " 2>/dev/null | while read line; do
        echo "   $line" | tr -d ' ' | sed 's/|/ /g'
    done
else
    echo "   psql не найден"
fi
echo ""

# 7. Redis статистика
echo -e "${BLUE}7. REDIS СТАТИСТИКА${NC}"
if command -v redis-cli &> /dev/null; then
    REDIS_INFO=$(redis-cli -h ${REDIS_HOST:-localhost} -p ${REDIS_PORT:-6379} info stats 2>/dev/null | grep -E "keyspace_hits|keyspace_misses" | tr '\n' ' ')
    echo "   $REDIS_INFO"
else
    echo "   redis-cli не найден"
fi
echo ""

# 8. Проверка API
echo -e "${BLUE}8. TELEGRAM API${NC}"
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "https://api.telegram.org/bot$BOT_TOKEN/getMe" 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo -e "${GREEN}   ✅ API доступен${NC}"
else
    echo -e "${RED}   ❌ API недоступен (код: $HTTP_CODE)${NC}"
fi
echo ""

# 9. Веб-сервер
echo -e "${BLUE}9. ВЕБ-СЕРВЕР${NC}"
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:${WEB_PORT:-5000}/health 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo -e "${GREEN}   ✅ Веб-сервер работает${NC}"
else
    echo -e "${RED}   ❌ Веб-сервер недоступен (код: $HTTP_CODE)${NC}"
fi
echo ""

# 10. Итог
echo -e "${BLUE}10. ИТОГ${NC}"
if systemctl is-active --quiet smile-party-bot && \
   systemctl is-active --quiet postgresql && \
   systemctl is-active --quiet redis-server; then
    echo -e "${GREEN}✅ Все системы работают нормально${NC}"
else
    echo -e "${RED}❌ Обнаружены проблемы!${NC}"
fi

echo ""
echo "================================"