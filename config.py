#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Модуль конфигурации
Загружает настройки из .env файла
"""

import os
from dotenv import load_dotenv

# Загрузка .env файла
load_dotenv()

class Config:
    """Класс конфигурации"""
    
    def __init__(self):
        # Telegram
        self.BOT_TOKEN = os.getenv("BOT_TOKEN")
        self.ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x]
        self.PROMOTER_IDS = [int(x) for x in os.getenv("PROMOTER_IDS", "").split(",") if x]
        self.SCANNER_IDS = list(set(self.ADMIN_IDS + self.PROMOTER_IDS))
        
        # Каналы
        self.CLOSED_ORDERS_CHANNEL_ID = int(os.getenv("CLOSED_ORDERS_CHANNEL_ID", "0"))
        self.REFUND_ORDERS_CHANNEL_ID = int(os.getenv("REFUND_ORDERS_CHANNEL_ID", "0"))
        self.PROMOTERS_CHAT_ID = int(os.getenv("PROMOTERS_CHAT_ID", "0"))
        self.LISTS_CHANNEL_ID = int(os.getenv("LISTS_CHANNEL_ID", "0"))
        self.LOGS_CHANNEL_ID = int(os.getenv("LOGS_CHANNEL_ID", "0"))
        
        # База данных
        self.DB_CONFIG = {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": int(os.getenv("DB_PORT", "5432")),
            "database": os.getenv("DB_NAME", "smile_party_bot"),
            "user": os.getenv("DB_USER", "smile_user"),
            "password": os.getenv("DB_PASSWORD", ""),
            "min_connections": int(os.getenv("MIN_CONNECTIONS", "1")),
            "max_connections": int(os.getenv("MAX_CONNECTIONS", "10"))
        }
        
        # Redis
        self.REDIS_CONFIG = {
            "host": os.getenv("REDIS_HOST", "localhost"),
            "port": int(os.getenv("REDIS_PORT", "6379")),
            "db": int(os.getenv("REDIS_DB", "0")),
            "password": os.getenv("REDIS_PASSWORD", None)
        }
        
        # QR коды
        self.QR_CONFIG = {
            "secret_key": os.getenv("QR_SECRET_KEY", ""),
            "version": os.getenv("QR_VERSION", "2.0"),
            "cache_dir": "qr_cache",
            "cache_ttl": int(os.getenv("QR_CACHE_TTL", "604800")),
            "qr_size": 10,
            "logo_path": "logo.png" if os.path.exists("logo.png") else None,
            "enable_watermark": True,
            "watermark_text": "SMILE PARTY",
            "max_scan_attempts": 3,
            "scan_timeout": 10,
            "enable_hmac": True,
            "enable_timestamp": True,
            "enable_qr_caching": True,
            "qr_style": "rounded",
            "qr_colors": {
                "standard": {"fill": "#000000", "back": "#FFFFFF"},
                "vip": {"fill": "#FFD700", "back": "#000000"},
                "used": {"fill": "#808080", "back": "#FFFFFF"}
            },
            "encryption_enabled": True,
            "qr_expiry_days": int(os.getenv("QR_EXPIRY_DAYS", "30")),
            "max_scans_per_minute": 30,
            "fraud_detection": True
        }
        
        # Логирование
        self.LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
        self.LOG_MAX_SIZE = int(os.getenv("LOG_MAX_SIZE", "10485760"))
        self.LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "10"))
        
        # Prometheus
        self.PROMETHEUS_ENABLED = os.getenv("PROMETHEUS_ENABLED", "true").lower() == "true"
        self.PROMETHEUS_PORT = int(os.getenv("PROMETHEUS_PORT", "8000"))
        
        # Веб-интерфейс
        self.WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
        self.WEB_PORT = int(os.getenv("WEB_PORT", "5000"))
        self.WEB_SECRET_KEY = os.getenv("WEB_SECRET_KEY", "")
        
        # Проверка обязательных параметров
        self._validate()
    
    def _validate(self):
        """Проверка обязательных параметров"""
        if not self.BOT_TOKEN:
            raise ValueError("BOT_TOKEN не установлен")
        if not self.QR_CONFIG["secret_key"]:
            raise ValueError("QR_SECRET_KEY не установлен")
        if not self.DB_CONFIG["password"]:
            raise ValueError("DB_PASSWORD не установлен")