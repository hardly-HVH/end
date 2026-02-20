#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Основной файл бота
Запускает Telegram бота и веб-сервер
"""

import asyncio
import threading
import logging
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ConversationHandler
from telegram.ext import MessageHandler, filters

from src.config import Config
from src.database import Database
from src.qr_manager import QRCodeManager
from src.handlers import user_handlers, admin_handlers, promoter_handlers, scan_handlers
from src.utils.logger import setup_logging
from src.web.server import start_web_server

# Настройка логирования
logger = setup_logging()

# Состояния диалогов
(MAIN_MENU, BUY_TICKET, BUY_NAME, BUY_EMAIL, BUY_GUESTS, 
 BUY_CONFIRM, ADMIN_MENU, PROMOTER_MENU, SCAN_QR, SCAN_RESULT) = range(10)

class SmilePartyBot:
    """Основной класс бота"""
    
    def __init__(self):
        self.config = Config()
        self.db = Database(self.config.DB_CONFIG)
        self.qr_manager = QRCodeManager(self.config.QR_CONFIG)
        self.application = None
        
    def setup_handlers(self):
        """Настройка обработчиков команд"""
        
        # Базовые команды
        self.application.add_handler(CommandHandler("start", user_handlers.start))
        self.application.add_handler(CommandHandler("help", user_handlers.help_command))
        self.application.add_handler(CommandHandler("cancel", user_handlers.cancel))
        
        # Админские команды
        self.application.add_handler(CommandHandler("logs", admin_handlers.logs_command))
        self.application.add_handler(CommandHandler("export", admin_handlers.export_command))
        self.application.add_handler(CommandHandler("backup", admin_handlers.backup_command))
        self.application.add_handler(CommandHandler("broadcast", admin_handlers.broadcast_command))
        
        # Команды промоутеров
        self.application.add_handler(CommandHandler("dashboard", promoter_handlers.dashboard))
        self.application.add_handler(CommandHandler("scanqr", scan_handlers.scan_qr_command))
        self.application.add_handler(CommandHandler("scanstats", scan_handlers.scan_stats_command))
        
        # ConversationHandler для покупки билетов
        buy_handler = ConversationHandler(
            entry_points=[CallbackQueryHandler(user_handlers.start_buy, pattern="^buy_start$")],
            states={
                BUY_TICKET: [CallbackQueryHandler(user_handlers.select_ticket_type)],
                BUY_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, user_handlers.get_name)],
                BUY_EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, user_handlers.get_email)],
                BUY_GUESTS: [MessageHandler(filters.TEXT & ~filters.COMMAND, user_handlers.get_guests)],
                BUY_CONFIRM: [CallbackQueryHandler(user_handlers.confirm_order)],
            },
            fallbacks=[CommandHandler("cancel", user_handlers.cancel)],
            name="buy_ticket"
        )
        self.application.add_handler(buy_handler)
        
        # Обработчик callback запросов
        self.application.add_handler(CallbackQueryHandler(self._callback_handler))
        
        # Обработчик фото для сканирования QR
        self.application.add_handler(MessageHandler(filters.PHOTO, scan_handlers.handle_photo))
        
    async def _callback_handler(self, update, context):
        """Общий обработчик callback запросов"""
        query = update.callback_query
        data = query.data
        
        if data.startswith("admin_"):
            await admin_handlers.handle_admin_callback(update, context)
        elif data.startswith("promoter_"):
            await promoter_handlers.handle_promoter_callback(update, context)
        elif data.startswith("scan_"):
            await scan_handlers.handle_scan_callback(update, context)
        else:
            await user_handlers.handle_user_callback(update, context)
    
    def run(self):
        """Запуск бота"""
        try:
            # Создание приложения
            self.application = ApplicationBuilder()\
                .token(self.config.BOT_TOKEN)\
                .concurrent_updates(True)\
                .build()
            
            # Настройка обработчиков
            self.setup_handlers()
            
            # Запуск веб-сервера в отдельном потоке
            if self.config.WEB_HOST and self.config.WEB_PORT:
                web_thread = threading.Thread(
                    target=start_web_server,
                    args=(self.config, self.db, self.qr_manager),
                    daemon=True
                )
                web_thread.start()
                logger.info(f"🌐 Веб-сервер запущен на {self.config.WEB_HOST}:{self.config.WEB_PORT}")
            
            # Запуск Prometheus сервера
            if self.config.PROMETHEUS_ENABLED:
                from prometheus_client import start_http_server
                start_http_server(self.config.PROMETHEUS_PORT)
                logger.info(f"📊 Prometheus метрики доступны на порту {self.config.PROMETHEUS_PORT}")
            
            logger.info("🚀 Бот запущен и готов к работе!")
            
            # Запуск бота
            self.application.run_polling(allowed_updates=['message', 'callback_query'])
            
        except Exception as e:
            logger.error(f"❌ Ошибка запуска бота: {e}")
            raise
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Очистка ресурсов"""
        if hasattr(self, 'db'):
            self.db.close()
        logger.info("👋 Бот остановлен")

def main():
    """Точка входа"""
    bot = SmilePartyBot()
    bot.run()

if __name__ == "__main__":
    main()