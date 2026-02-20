#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Обработчики для сканирования QR-кодов
"""

import logging
import time
import tempfile
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from src.database import Database
from src.utils.helpers import escape_markdown
from src.config import Config

logger = logging.getLogger(__name__)

# Глобальные переменные
db = None
config = None
qr_manager = None

def init(db_instance: Database, config_instance: Config, qr_instance=None):
    """Инициализация модуля"""
    global db, config, qr_manager
    db = db_instance
    config = config_instance
    qr_manager = qr_instance

# ===== КОМАНДЫ =====

async def scan_qr_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /scanqr - начало сканирования"""
    user = update.effective_user
    
    if user.id not in config.SCANNER_IDS:
        await update.message.reply_text("❌ У вас нет прав для сканирования")
        return
    
    await update.message.reply_text(
        "📱 *Сканирование QR\\-кода*\n\n"
        "Отправьте фото QR\\-кода билета или введите код вручную\n"
        "Формат кода: #KA123456",
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    context.user_data['scan_mode'] = True
    return 8  # SCAN_QR

async def scan_stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /scanstats - статистика сканирований"""
    user = update.effective_user
    
    if user.id not in config.SCANNER_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    stats = db.get_scan_stats()
    
    text = (
        f"📊 *Статистика сканирований*\n\n"
        f"• Всего сканирований: {stats.get('total_scans', 0)}\n"
        f"• ✅ Успешных: {stats.get('success_scans', 0)}\n"
        f"• ❌ Ошибок: {stats.get('error_scans', 0)}\n"
        f"• 📱 Отсканировано билетов: {stats.get('scanned_tickets', 0)}\n"
        f"• 📅 Сегодня: {stats.get('today_scans', 0)}"
    )
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN_V2)

# ===== ОБРАБОТЧИКИ СООБЩЕНИЙ =====

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка фото с QR-кодом"""
    user = update.effective_user
    
    if user.id not in config.SCANNER_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    if not context.user_data.get('scan_mode'):
        return
    
    start_time = time.time()
    
    await update.message.reply_text("🔄 *Обрабатываю изображение\\.\\.\\.*", parse_mode=ParseMode.MARKDOWN_V2)
    
    # Получение фото
    photo = update.message.photo[-1]
    file = await context.bot.get_file(photo.file_id)
    
    # Сохранение во временный файл
    with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as tmp:
        await file.download_to_drive(tmp.name)
        tmp_path = tmp.name
    
    try:
        # Чтение файла
        with open(tmp_path, 'rb') as f:
            image_bytes = f.read()
        
        # Сканирование QR
        if qr_manager:
            result = qr_manager.scan_qr_image(image_bytes)
        else:
            # Заглушка если QR менеджер не доступен
            result = {"success": False, "error": "QR менеджер не инициализирован"}
        
        if result["success"] and result["data"]:
            await process_scan_result(update, context, result["data"], start_time)
        else:
            await update.message.reply_text(
                "❌ *Не удалось распознать QR\\-код*\n\n"
                "Попробуйте:\n"
                "• Сделать фото четче\n"
                "• Убрать блики\n"
                "• Ввести код вручную",
                parse_mode=ParseMode.MARKDOWN_V2
            )
            
            # Логирование ошибки
            db.log_scan(
                scanner_id=user.id,
                scanner_username=user.username,
                order_code="unknown",
                guest_name=None,
                result="error",
                message=result.get("error", "Failed to decode"),
                scan_time_ms=int((time.time() - start_time) * 1000)
            )
    
    finally:
        # Удаление временного файла
        try:
            os.unlink(tmp_path)
        except:
            pass

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка текстового ввода (ручной ввод кода)"""
    user = update.effective_user
    text = update.message.text.strip()
    
    if user.id not in config.SCANNER_IDS:
        return
    
    if not context.user_data.get('scan_mode'):
        return
    
    start_time = time.time()
    
    # Поиск кода в тексте
    import re
    code_pattern = r'#?KA\d{6}'
    match = re.search(code_pattern, text)
    
    if match:
        code = match.group()
        await process_scan_result(update, context, code, start_time)
    else:
        await update.message.reply_text(
            "❌ *Неверный формат кода*\n\n"
            "Код должен быть в формате #KA123456",
            parse_mode=ParseMode.MARKDOWN_V2
        )

# ===== ОБРАБОТКА РЕЗУЛЬТАТОВ СКАНИРОВАНИЯ =====

async def process_scan_result(update: Update, context: ContextTypes.DEFAULT_TYPE, qr_data: str, start_time: float):
    """Обработка результата сканирования"""
    user = update.effective_user
    username = user.username or f"user_{user.id}"
    
    # Парсинг QR данных
    if qr_manager and ':' in qr_data:
        parsed = qr_manager.parse_qr_data(qr_data)
        code = parsed.get("code")
        guest_hash = parsed.get("guest_hash")
        valid = parsed.get("valid", False)
        error = parsed.get("error")
        
        if not valid:
            await update.message.reply_text(
                f"❌ *{error}*",
                parse_mode=ParseMode.MARKDOWN_V2
            )
            
            db.log_scan(
                scanner_id=user.id,
                scanner_username=username,
                order_code="unknown",
                guest_name=None,
                result="error",
                message=error,
                scan_time_ms=int((time.time() - start_time) * 1000)
            )
            return
    else:
        # Простой код
        code = qr_data.replace('#', '').strip()
        parsed = {"valid": True, "code": code}
        guest_hash = None
    
    # Проверка rate limit
    if qr_manager:
        ok, wait = qr_manager.check_rate_limit(user.id, code)
        if not ok:
            await update.message.reply_text(
                f"⏰ *Слишком частые попытки*\n\nПодождите {wait} секунд",
                parse_mode=ParseMode.MARKDOWN_V2
            )
            return
    
    # Поиск заказа
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders WHERE order_code = %s", (code,))
        order = cursor.fetchone()
    
    if not order:
        await update.message.reply_text(
            "❌ *Билет не найден в системе*",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        
        db.log_scan(
            scanner_id=user.id,
            scanner_username=username,
            order_code=code,
            guest_name=None,
            result="error",
            message="Ticket not found",
            scan_time_ms=int((time.time() - start_time) * 1000)
        )
        return
    
    # Проверка статуса
    if order['status'] != 'closed':
        await update.message.reply_text(
            f"❌ *Билет не активирован*\n\nСтатус: {order['status']}",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        
        db.log_scan(
            scanner_id=user.id,
            scanner_username=username,
            order_code=code,
            guest_name=None,
            result="error",
            message=f"Status: {order['status']}",
            scan_time_ms=int((time.time() - start_time) * 1000)
        )
        return
    
    # Проверка на повторное использование
    if order.get('scanned_at'):
        scanned_time = order['scanned_at'].strftime('%d.%m.%Y %H:%M') if order['scanned_at'] else ''
        
        await update.message.reply_text(
            f"⚠️ *Билет уже использован*\n\n"
            f"Код: `{code}`\n"
            f"Время: {scanned_time}\n"
            f"Сканер: @{order.get('scanned_by', 'unknown')}",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        
        db.log_scan(
            scanner_id=user.id,
            scanner_username=username,
            order_code=code,
            guest_name=None,
            result="warning",
            message="Already scanned",
            scan_time_ms=int((time.time() - start_time) * 1000),
            signature_valid=parsed.get("valid", True),
            timestamp_valid=parsed.get("valid", True)
        )
        return
    
    # Поиск гостя
    guest_name = None
    if guest_hash:
        with db.get_cursor() as cursor:
            cursor.execute("""
                SELECT * FROM guests 
                WHERE order_code = %s AND guest_hash = %s
            """, (code, guest_hash))
            guest = cursor.fetchone()
            if guest:
                guest_name = guest['full_name']
    
    # Отметка как использованного
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE orders 
            SET scanned_at = CURRENT_TIMESTAMP, scanned_by = %s
            WHERE order_code = %s AND scanned_at IS NULL
        """, (username, code))
        
        if guest_name:
            cursor.execute("""
                UPDATE guests 
                SET scanned_at = CURRENT_TIMESTAMP, scanned_by = %s
                WHERE order_code = %s AND full_name = %s
            """, (username, code, guest_name))
    
    # Получение списка гостей
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM guests WHERE order_code = %s ORDER BY guest_number", (code,))
        guests = cursor.fetchall()
    
    # Формирование ответа
    type_emoji = "🎩" if order['ticket_type'] == 'vip' else "🎟"
    type_text = "VIP" if order['ticket_type'] == 'vip' else "Обычный"
    
    text = (
        f"✅ *Билет действителен\\!*\n\n"
        f"{type_emoji} Тип: {type_text}\n"
        f"🔑 Код: `{code}`\n"
        f"👤 Владелец: {escape_markdown(order['user_name'])}\n"
    )
    
    if guests:
        text += f"\n👥 *Гости:*\n"
        for g in guests:
            status = "✅" if g.get('scanned_at') else "⏳"
            name = escape_markdown(g['full_name'])
            text += f"{status} {name}\n"
        
        if guest_name:
            text += f"\n✅ Отсканирован гость: {escape_markdown(guest_name)}"
    
    text += f"\n\n✅ *Вход разрешен\\!*"
    
    keyboard = [
        [InlineKeyboardButton("📱 Сканировать еще", callback_data="scan_continue")],
        [InlineKeyboardButton("🔙 В меню", callback_data="back_to_menu")]
    ]
    
    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    # Логирование успеха
    db.log_scan(
        scanner_id=user.id,
        scanner_username=username,
        order_code=code,
        guest_name=guest_name,
        result="success",
        message="Valid ticket",
        scan_time_ms=int((time.time() - start_time) * 1000),
        signature_valid=parsed.get("valid", True),
        timestamp_valid=parsed.get("valid", True),
        qr_version=parsed.get("version") if 'parsed' in locals() else None
    )

# ===== ОБРАБОТЧИКИ CALLBACK =====

async def handle_scan_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback запросов сканирования"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    
    if data == "scan_qr_menu":
        await show_scan_menu(update, context)
    
    elif data == "scan_qr_start":
        await start_scan_mode(update, context)
    
    elif data == "scan_continue":
        await continue_scan(update, context)
    
    elif data == "scan_stats":
        await show_scan_stats(update, context)

async def show_scan_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ меню сканирования"""
    query = update.callback_query
    
    keyboard = [
        [InlineKeyboardButton("📱 Начать сканирование", callback_data="scan_qr_start")],
        [InlineKeyboardButton("📊 Статистика", callback_data="scan_stats")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]
    ]
    
    await query.edit_message_text(
        "📱 *Меню сканирования*\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def start_scan_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Активация режима сканирования"""
    query = update.callback_query
    context.user_data['scan_mode'] = True
    
    await query.edit_message_text(
        "📱 *Режим сканирования активирован*\n\n"
        "Отправьте фото QR\\-кода или введите код вручную",
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def continue_scan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Продолжить сканирование"""
    query = update.callback_query
    context.user_data['scan_mode'] = True
    
    await query.edit_message_text(
        "📱 *Отправьте следующий QR\\-код*",
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_scan_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ статистики сканирований"""
    query = update.callback_query
    
    stats = db.get_scan_stats()
    
    text = (
        f"📊 *Статистика сканирований*\n\n"
        f"• Всего: {stats.get('total_scans', 0)}\n"
        f"• ✅ Успешно: {stats.get('success_scans', 0)}\n"
        f"• ⚠️ Повторно: {stats.get('warning_scans', 0)}\n"
        f"• ❌ Ошибок: {stats.get('error_scans', 0)}\n"
        f"• 📱 Билетов: {stats.get('scanned_tickets', 0)}\n"
        f"• 📅 Сегодня: {stats.get('today_scans', 0)}"
    )
    
    # Последние сканирования
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT * FROM scan_logs 
            ORDER BY created_at DESC 
            LIMIT 5
        """)
        recent = cursor.fetchall()
    
    if recent:
        text += "\n\n*Последние:*\n"
        for scan in recent:
            time_str = scan['created_at'].strftime('%H:%M') if scan['created_at'] else ''
            emoji = "✅" if scan['scan_result'] == 'success' else "⚠️" if scan['scan_result'] == 'warning' else "❌"
            text += f"{emoji} {time_str} @{scan['scanner_username']} \\- {scan['order_code']}\n"
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="scan_qr_menu")]]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )