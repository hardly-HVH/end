#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Вспомогательные функции
"""

import re
import html
import random
import string
from datetime import datetime
from typing import Dict, List, Optional

def escape_markdown(text: str) -> str:
    """
    Экранирование специальных символов для MarkdownV2
    """
    if not text:
        return ""
    
    # Символы для экранирования: _ * [ ] ( ) ~ ` > # + - = | { } . !
    escape_chars = r'_*[]()~`>#+-=|{}.!'
    
    result = ''
    for char in text:
        if char in escape_chars:
            result += '\\' + char
        else:
            result += char
    
    return result

def validate_email(email: str) -> bool:
    """Проверка корректности email"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))

def validate_name(name: str) -> bool:
    """Проверка корректности имени"""
    if len(name) < 2 or len(name) > 100:
        return False
    
    # Разрешены буквы, пробелы, дефисы, точки
    pattern = r'^[a-zA-Zа-яА-ЯёЁ\s\-\'\.]+$'
    return bool(re.match(pattern, name))

def sanitize_input(text: str, max_length: int = 500) -> str:
    """Очистка ввода от HTML"""
    if not text:
        return ""
    
    # Экранирование HTML
    text = html.escape(text)
    
    # Обрезание длины
    if len(text) > max_length:
        text = text[:max_length]
    
    return text.strip()

def generate_code(length: int = 6) -> str:
    """Генерация уникального кода билета"""
    characters = string.digits
    numbers = ''.join(random.choices(characters, k=length))
    return f"#KA{numbers}"

def format_order_details(order: Dict, guests: Optional[List[Dict]] = None) -> str:
    """Форматирование деталей заказа для отображения"""
    if not order:
        return "Заказ не найден"
    
    # Экранирование
    user_name = escape_markdown(str(order['user_name']))
    username = escape_markdown(str(order.get('username', 'без username')))
    user_email = escape_markdown(str(order['user_email']))
    
    # Форматирование даты
    created_at = order['created_at']
    if created_at:
        if isinstance(created_at, str):
            created_date = created_at[:16].replace('T', ' ')
        else:
            created_date = created_at.strftime('%d.%m.%Y %H:%M')
    else:
        created_date = 'неизвестно'
    
    # Тип билета
    ticket_type = "VIP 🎩" if order.get('ticket_type') == 'vip' else "Обычный 🎟"
    
    # Основная информация
    text = (
        f"📋 *Детали заказа #{order['order_id']}*\n\n"
        f"🔑 Код: `{order['order_code']}`\n"
        f"🎫 Тип: {ticket_type}\n\n"
        f"👤 Контакт: {user_name}\n"
        f"📱 Telegram: @{username}\n"
        f"📧 Email: {user_email}\n"
        f"👥 Гостей: {order['group_size']}\n"
        f"💰 Сумма: {order['total_amount']} ₽\n"
        f"📅 Создан: {created_date}\n"
        f"📊 Статус: {order['status']}"
    )
    
    # Информация о сканировании
    if order.get('scanned_at'):
        scanned_at = order['scanned_at']
        if isinstance(scanned_at, str):
            scanned_time = scanned_at[:16]
        else:
            scanned_time = scanned_at.strftime('%d.%m.%Y %H:%M')
        text += f"\n📱 Сканирован: {scanned_time} (@{order.get('scanned_by', 'неизвестно')})"
    
    # Список гостей
    if guests:
        text += f"\n\n📝 *Гости:*"
        for guest in guests:
            guest_name = escape_markdown(str(guest['full_name']))
            scanned = "✅" if guest.get('scanned_at') else "⏳"
            text += f"\n{scanned} {guest_name}"
    
    return text

def format_price(group_size: int, ticket_type: str = "standard") -> Dict:
    """Расчет цены"""
    if ticket_type == "vip":
        price_per = 650
        total = price_per * group_size
        type_name = "VIP"
    else:
        if group_size >= 5:
            price_per = 350
            type_name = "Обычный (групповой)"
        else:
            price_per = 450
            type_name = "Обычный"
        total = price_per * group_size
    
    return {
        "type": type_name,
        "price_per": price_per,
        "total": total,
        "group_size": group_size
    }

def get_client_ip(request) -> Optional[str]:
    """Получение IP клиента"""
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    if request.headers.get('X-Real-IP'):
        return request.headers.get('X-Real-IP')
    return request.remote_addr

def parse_user_agent(user_agent: str) -> Dict:
    """Парсинг User-Agent"""
    result = {
        "browser": "Unknown",
        "os": "Unknown",
        "device": "Unknown"
    }
    
    if not user_agent:
        return result
    
    # Определение браузера
    if "Chrome" in user_agent and "Edg" not in user_agent:
        result["browser"] = "Chrome"
    elif "Firefox" in user_agent:
        result["browser"] = "Firefox"
    elif "Safari" in user_agent and "Chrome" not in user_agent:
        result["browser"] = "Safari"
    elif "Edg" in user_agent:
        result["browser"] = "Edge"
    elif "MSIE" in user_agent or "Trident" in user_agent:
        result["browser"] = "Internet Explorer"
    
    # Определение ОС
    if "Windows" in user_agent:
        result["os"] = "Windows"
    elif "Mac OS" in user_agent:
        result["os"] = "macOS"
    elif "Linux" in user_agent:
        result["os"] = "Linux"
    elif "Android" in user_agent:
        result["os"] = "Android"
    elif "iOS" in user_agent or "iPhone" in user_agent:
        result["os"] = "iOS"
    
    # Определение устройства
    if "Mobile" in user_agent:
        result["device"] = "Mobile"
    elif "Tablet" in user_agent or "iPad" in user_agent:
        result["device"] = "Tablet"
    else:
        result["device"] = "Desktop"
    
    return result

def truncate_string(text: str, max_length: int = 100) -> str:
    """Обрезание строки"""
    if len(text) <= max_length:
        return text
    return text[:max_length-3] + "..."

def format_timedelta(delta) -> str:
    """Форматирование временного интервала"""
    total_seconds = int(delta.total_seconds())
    
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    
    parts = []
    if days > 0:
        parts.append(f"{days}д")
    if hours > 0:
        parts.append(f"{hours}ч")
    if minutes > 0:
        parts.append(f"{minutes}мин")
    if seconds > 0 and not parts:
        parts.append(f"{seconds}сек")
    
    return " ".join(parts) if parts else "0сек"