#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Настройка логирования
"""

import logging
import logging.handlers
import sys
import os
from datetime import datetime

def setup_logging(log_level=logging.INFO):
    """Настройка логирования"""
    
    # Создание директории для логов
    os.makedirs('logs', exist_ok=True)
    
    # Форматтер
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Корневой логгер
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Консольный обработчик
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # Файловый обработчик с ротацией
    file_handler = logging.handlers.RotatingFileHandler(
        'logs/bot.log',
        maxBytes=10*1024*1024,  # 10 MB
        backupCount=10,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
    
    # JSON логгер для структурированных логов
    json_handler = logging.handlers.RotatingFileHandler(
        'logs/bot.json.log',
        maxBytes=10*1024*1024,
        backupCount=5,
        encoding='utf-8'
    )
    
    class JsonFormatter(logging.Formatter):
        def format(self, record):
            import json
            log_record = {
                "timestamp": datetime.now().isoformat(),
                "level": record.levelname,
                "name": record.name,
                "message": record.getMessage(),
                "module": record.module,
                "line": record.lineno
            }
            if hasattr(record, 'json_data'):
                log_record.update(record.json_data)
            return json.dumps(log_record, ensure_ascii=False)
    
    json_handler.setFormatter(JsonFormatter())
    root_logger.addHandler(json_handler)
    
    # Специализированные логгеры
    create_specialized_logger('user_actions', 'logs/user_actions.log')
    create_specialized_logger('qr_codes', 'logs/qr_codes.log')
    create_specialized_logger('performance', 'logs/performance.log')
    create_specialized_logger('security', 'logs/security.log')
    
    return root_logger

def create_specialized_logger(name: str, filename: str):
    """Создание специализированного логгера"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    
    handler = logging.handlers.RotatingFileHandler(
        filename,
        maxBytes=5*1024*1024,
        backupCount=5,
        encoding='utf-8'
    )
    
    formatter = logging.Formatter(
        '%(asctime)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    handler.setFormatter(formatter)
    
    logger.addHandler(handler)
    return logger

def log_json(logger, level, message, **kwargs):
    """Логирование в JSON формате"""
    if isinstance(logger, str):
        logger = logging.getLogger(logger)
    
    record = logging.LogRecord(
        name=logger.name,
        level=level,
        pathname='',
        lineno=0,
        msg=message,
        args=(),
        exc_info=None
    )
    record.json_data = {
        "timestamp": datetime.now().isoformat(),
        "message": message,
        "level": logging.getLevelName(level),
        **kwargs
    }
    logger.handle(record)