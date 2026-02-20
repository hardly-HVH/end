#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Модуль для работы с PostgreSQL
Реализует пул соединений и все запросы к БД
"""

import psycopg2
from psycopg2 import pool
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
import logging
import time
from datetime import datetime
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

class Database:
    """Класс для работы с PostgreSQL"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.pool = None
        self._init_pool()
        self._init_database()
    
    def _init_pool(self):
        """Инициализация пула соединений"""
        try:
            self.pool = psycopg2.pool.SimpleConnectionPool(
                self.config["min_connections"],
                self.config["max_connections"],
                host=self.config["host"],
                port=self.config["port"],
                database=self.config["database"],
                user=self.config["user"],
                password=self.config["password"]
            )
            logger.info(f"✅ Пул соединений создан")
        except Exception as e:
            logger.error(f"❌ Ошибка создания пула: {e}")
            raise
    
    @contextmanager
    def get_cursor(self):
        """Получение курсора из пула"""
        conn = None
        try:
            conn = self.pool.getconn()
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            yield cursor
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            raise e
        finally:
            if cursor:
                cursor.close()
            if conn:
                self.pool.putconn(conn)
    
    def _init_database(self):
        """Создание таблиц"""
        with self.get_cursor() as cursor:
            # Таблица пользователей
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT UNIQUE NOT NULL,
                    username VARCHAR(100),
                    first_name VARCHAR(100),
                    last_name VARCHAR(100),
                    role VARCHAR(20) DEFAULT 'user',
                    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_active BOOLEAN DEFAULT TRUE,
                    request_count INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Таблица заказов
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id SERIAL PRIMARY KEY,
                    order_id VARCHAR(20) UNIQUE NOT NULL,
                    order_code VARCHAR(20) UNIQUE NOT NULL,
                    user_id BIGINT NOT NULL,
                    username VARCHAR(100),
                    user_name VARCHAR(200) NOT NULL,
                    user_email VARCHAR(100) NOT NULL,
                    group_size INTEGER NOT NULL,
                    ticket_type VARCHAR(10) DEFAULT 'standard',
                    total_amount INTEGER NOT NULL,
                    status VARCHAR(20) DEFAULT 'active',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    assigned_promoter VARCHAR(100),
                    closed_by VARCHAR(100),
                    closed_at TIMESTAMP,
                    scanned_at TIMESTAMP,
                    scanned_by VARCHAR(100),
                    qr_hash VARCHAR(64),
                    qr_version VARCHAR(10),
                    qr_expires_at TIMESTAMP
                )
            """)
            
            # Таблица гостей
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS guests (
                    id SERIAL PRIMARY KEY,
                    order_id VARCHAR(20) NOT NULL,
                    order_code VARCHAR(20) NOT NULL,
                    guest_number INTEGER NOT NULL,
                    full_name VARCHAR(200) NOT NULL,
                    guest_hash VARCHAR(64),
                    scanned_at TIMESTAMP,
                    scanned_by VARCHAR(100),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (order_id) REFERENCES orders(order_id) ON DELETE CASCADE,
                    UNIQUE(order_id, guest_number)
                )
            """)
            
            # Таблица сканирований
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scan_logs (
                    id SERIAL PRIMARY KEY,
                    scanner_id BIGINT NOT NULL,
                    scanner_username VARCHAR(100),
                    order_code VARCHAR(20) NOT NULL,
                    guest_name VARCHAR(200),
                    scan_result VARCHAR(20),
                    scan_message TEXT,
                    scan_time_ms INTEGER,
                    qr_version VARCHAR(10),
                    signature_valid BOOLEAN,
                    timestamp_valid BOOLEAN,
                    ip_address INET,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Индексы
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_code ON orders(order_code)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scan_logs_scanner ON scan_logs(scanner_id)")
            
            logger.info("✅ Таблицы созданы")
    
    # === МЕТОДЫ ДЛЯ ПОЛЬЗОВАТЕЛЕЙ ===
    
    def add_user(self, user_id: int, username: str = None, first_name: str = None, last_name: str = None):
        """Добавление пользователя"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                INSERT INTO users (user_id, username, first_name, last_name, last_active)
                VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (user_id) DO UPDATE SET
                    username = EXCLUDED.username,
                    first_name = EXCLUDED.first_name,
                    last_name = EXCLUDED.last_name,
                    last_active = CURRENT_TIMESTAMP,
                    request_count = users.request_count + 1
                RETURNING id
            """, (user_id, username, first_name, last_name))
            return cursor.fetchone()
    
    def get_user(self, user_id: int) -> Optional[Dict]:
        """Получение пользователя"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM users WHERE user_id = %s", (user_id,))
            return cursor.fetchone()
    
    # === МЕТОДЫ ДЛЯ ЗАКАЗОВ ===
    
    def create_order(self, user_id: int, username: str, user_name: str, user_email: str,
                    group_size: int, ticket_type: str, total_amount: int) -> Dict:
        """Создание заказа"""
        with self.get_cursor() as cursor:
            # Генерация уникального кода
            cursor.execute("SELECT COALESCE(MAX(CAST(SUBSTRING(order_id FROM 3) AS INTEGER)), 999) FROM orders")
            max_id = cursor.fetchone()['coalesce'] or 999
            order_id = f"SP{max_id + 1}"
            
            # Генерация кода билета
            import random
            import string
            order_code = '#' + ''.join(random.choices(string.digits, k=6))
            
            cursor.execute("""
                INSERT INTO orders 
                (order_id, order_code, user_id, username, user_name, user_email, 
                 group_size, ticket_type, total_amount, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'active')
                RETURNING *
            """, (order_id, order_code, user_id, username, user_name, user_email,
                  group_size, ticket_type, total_amount))
            
            return cursor.fetchone()
    
    def get_order(self, order_id: str) -> Optional[Dict]:
        """Получение заказа по ID"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE order_id = %s", (order_id,))
            return cursor.fetchone()
    
    def get_order_by_code(self, code: str) -> Optional[Dict]:
        """Получение заказа по коду билета"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE order_code = %s", (code,))
            return cursor.fetchone()
    
    def get_user_orders(self, user_id: int) -> List[Dict]:
        """Получение заказов пользователя"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE user_id = %s ORDER BY created_at DESC", (user_id,))
            return cursor.fetchall()
    
    def update_order_status(self, order_id: str, status: str, closed_by: str = None) -> bool:
        """Обновление статуса заказа"""
        with self.get_cursor() as cursor:
            if status in ['closed', 'refunded']:
                cursor.execute("""
                    UPDATE orders 
                    SET status = %s, closed_by = %s, closed_at = CURRENT_TIMESTAMP
                    WHERE order_id = %s
                """, (status, closed_by, order_id))
            else:
                cursor.execute("""
                    UPDATE orders 
                    SET status = %s
                    WHERE order_id = %s
                """, (status, order_id))
            return cursor.rowcount > 0
    
    def mark_ticket_scanned(self, code: str, scanner_id: int, scanner_username: str) -> bool:
        """Отметка билета как использованного"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                UPDATE orders 
                SET scanned_at = CURRENT_TIMESTAMP, scanned_by = %s
                WHERE order_code = %s AND scanned_at IS NULL
            """, (scanner_username, code))
            return cursor.rowcount > 0
    
    # === МЕТОДЫ ДЛЯ ГОСТЕЙ ===
    
    def add_guests(self, order_id: str, order_code: str, guests: List[str]) -> bool:
        """Добавление гостей к заказу"""
        with self.get_cursor() as cursor:
            for i, name in enumerate(guests, 1):
                cursor.execute("""
                    INSERT INTO guests (order_id, order_code, guest_number, full_name)
                    VALUES (%s, %s, %s, %s)
                """, (order_id, order_code, i, name))
            return True
    
    def get_order_guests(self, order_id: str) -> List[Dict]:
        """Получение гостей заказа"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM guests WHERE order_id = %s ORDER BY guest_number", (order_id,))
            return cursor.fetchall()
    
    # === МЕТОДЫ ДЛЯ СКАНЕРОВ ===
    
    def log_scan(self, scanner_id: int, scanner_username: str, order_code: str,
                 guest_name: str, result: str, message: str, scan_time_ms: int = None,
                 signature_valid: bool = None, timestamp_valid: bool = None):
        """Логирование сканирования"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                INSERT INTO scan_logs 
                (scanner_id, scanner_username, order_code, guest_name, scan_result,
                 scan_message, scan_time_ms, signature_valid, timestamp_valid)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (scanner_id, scanner_username, order_code, guest_name, result,
                  message, scan_time_ms, signature_valid, timestamp_valid))
    
    def get_scan_stats(self) -> Dict:
        """Получение статистики сканирований"""
        with self.get_cursor() as cursor:
            stats = {}
            
            cursor.execute("SELECT COUNT(*) FROM scan_logs")
            stats['total_scans'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM scan_logs WHERE scan_result = 'success'")
            stats['success_scans'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM scan_logs WHERE scan_result = 'error'")
            stats['error_scans'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM orders WHERE scanned_at IS NOT NULL")
            stats['scanned_tickets'] = cursor.fetchone()['count']
            
            return stats
    
    # === МЕТОДЫ ДЛЯ СТАТИСТИКИ ===
    
    def get_statistics(self) -> Dict:
        """Общая статистика"""
        with self.get_cursor() as cursor:
            stats = {}
            
            cursor.execute("SELECT COUNT(*) FROM orders")
            stats['total_orders'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'active'")
            stats['active_orders'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'closed'")
            stats['closed_orders'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE status = 'closed'")
            stats['revenue'] = cursor.fetchone()['coalesce']
            
            cursor.execute("SELECT COUNT(*) FROM guests")
            stats['total_guests'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM orders WHERE ticket_type = 'vip' AND status = 'closed'")
            stats['vip_tickets'] = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) FROM orders WHERE DATE(created_at) = CURRENT_DATE")
            stats['today_orders'] = cursor.fetchone()['count']
            
            return stats
    
    def close(self):
        """Закрытие пула"""
        if self.pool:
            self.pool.closeall()
            logger.info("✅ Пул соединений закрыт")