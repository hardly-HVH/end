#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Обработчики для администраторов
Управление ботом, статистика, настройки
"""

import logging
import csv
import io
from datetime import datetime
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

async def logs_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /logs - получение логов"""
    user = update.effective_user
    
    if user.id not in config.ADMIN_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    await update.message.reply_text("📋 *Собираю логи\\.\\.\\.*", parse_mode=ParseMode.MARKDOWN_V2)
    
    stats = db.get_statistics()
    scan_stats = db.get_scan_stats()
    
    log_text = (
        f"📊 *ЛОГИ БОТА*\n\n"
        f"*Время:* {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n"
        f"*Админ:* @{user.username}\n\n"
        f"📈 *СТАТИСТИКА:*\n"
        f"• Заказов всего: {stats.get('total_orders', 0)}\n"
        f"• Активных: {stats.get('active_orders', 0)}\n"
        f"• Закрытых: {stats.get('closed_orders', 0)}\n"
        f"• Выручка: {stats.get('revenue', 0)} ₽\n"
        f"• Гостей: {stats.get('total_guests', 0)}\n\n"
        f"📱 *СКАНИРОВАНИЯ:*\n"
        f"• Всего: {scan_stats.get('total_scans', 0)}\n"
        f"• Успешных: {scan_stats.get('success_scans', 0)}\n"
        f"• Сегодня: {scan_stats.get('today_scans', 0)}"
    )
    
    await update.message.reply_text(log_text, parse_mode=ParseMode.MARKDOWN_V2)

async def export_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /export - экспорт данных"""
    user = update.effective_user
    
    if user.id not in config.ADMIN_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    await update.message.reply_text("📊 *Подготавливаю данные\\.\\.\\.*", parse_mode=ParseMode.MARKDOWN_V2)
    
    # Получение закрытых заказов
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders WHERE status = 'closed' ORDER BY created_at")
        orders = cursor.fetchall()
    
    if not orders:
        await update.message.reply_text("❌ Нет данных для экспорта")
        return
    
    # Создание CSV
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Заголовки
    writer.writerow([
        'ID заказа', 'Код', 'Тип', 'Имя', 'Email', 'Telegram',
        'Кол-во', 'Сумма', 'Дата', 'Промоутер', 'Статус'
    ])
    
    # Данные
    for order in orders:
        writer.writerow([
            order['order_id'],
            order['order_code'],
            'VIP' if order['ticket_type'] == 'vip' else 'Standard',
            order['user_name'],
            order['user_email'],
            order.get('username', ''),
            order['group_size'],
            order['total_amount'],
            order['created_at'].strftime('%Y-%m-%d') if order['created_at'] else '',
            order.get('closed_by', ''),
            order['status']
        ])
    
    output.seek(0)
    
    # Отправка файла
    await update.message.reply_document(
        document=io.BytesIO(output.getvalue().encode('utf-8-sig')),
        filename=f"orders_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        caption="📊 Экспорт заказов"
    )

async def backup_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /backup - создание бэкапа"""
    user = update.effective_user
    
    if user.id not in config.ADMIN_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    await update.message.reply_text("💾 *Создаю резервную копию\\.\\.\\.*", parse_mode=ParseMode.MARKDOWN_V2)
    
    # Создание SQL дампа
    import subprocess
    import os
    
    backup_file = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sql"
    
    try:
        # Создание дампа через pg_dump
        cmd = [
            'pg_dump',
            '-h', config.DB_CONFIG['host'],
            '-p', str(config.DB_CONFIG['port']),
            '-U', config.DB_CONFIG['user'],
            '-d', config.DB_CONFIG['database'],
            '-f', backup_file
        ]
        
        env = os.environ.copy()
        env['PGPASSWORD'] = config.DB_CONFIG['password']
        
        subprocess.run(cmd, env=env, check=True)
        
        # Отправка файла
        with open(backup_file, 'rb') as f:
            await update.message.reply_document(
                document=f,
                filename=backup_file,
                caption="💾 Резервная копия базы данных"
            )
        
        # Удаление временного файла
        os.remove(backup_file)
        
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {str(e)}")

async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /broadcast - рассылка сообщений"""
    user = update.effective_user
    
    if user.id not in config.ADMIN_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    if not context.args:
        await update.message.reply_text(
            "📢 *Рассылка*\n\n"
            "Использование: /broadcast текст сообщения",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    message = ' '.join(context.args)
    
    # Получение всех пользователей
    with db.get_cursor() as cursor:
        cursor.execute("SELECT user_id FROM users WHERE is_active = TRUE")
        users = cursor.fetchall()
    
    await update.message.reply_text(
        f"📢 *Начинаю рассылку для {len(users)} пользователей\\.\\.\\.*",
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    success = 0
    failed = 0
    
    for user_data in users:
        try:
            await context.bot.send_message(
                chat_id=user_data['user_id'],
                text=message,
                parse_mode=ParseMode.MARKDOWN_V2
            )
            success += 1
            await asyncio.sleep(0.1)  # Защита от флуда
        except Exception as e:
            failed += 1
            logger.error(f"Ошибка отправки пользователю {user_data['user_id']}: {e}")
    
    await update.message.reply_text(
        f"✅ *Рассылка завершена\\!*\n\n"
        f"✅ Успешно: {success}\n"
        f"❌ Ошибок: {failed}",
        parse_mode=ParseMode.MARKDOWN_V2
    )

# ===== ОБРАБОТЧИКИ CALLBACK =====

async def handle_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback запросов администратора"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    
    if data == "admin_menu":
        await show_admin_menu(update, context)
    
    elif data == "admin_stats":
        await show_admin_stats(update, context)
    
    elif data == "admin_dashboard":
        await show_dashboard(update, context)
    
    elif data == "admin_settings":
        await show_settings(update, context)
    
    elif data == "admin_promo_codes":
        await show_promo_codes(update, context)
    
    elif data == "admin_export":
        await admin_export(update, context)
    
    elif data == "admin_backup":
        await admin_backup(update, context)

async def show_admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ меню администратора"""
    query = update.callback_query
    
    keyboard = [
        [InlineKeyboardButton("📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton("📈 Панель управления", callback_data="admin_dashboard")],
        [InlineKeyboardButton("⚙️ Настройки", callback_data="admin_settings")],
        [InlineKeyboardButton("🎫 Промокоды", callback_data="admin_promo_codes")],
        [InlineKeyboardButton("📤 Экспорт", callback_data="admin_export")],
        [InlineKeyboardButton("💾 Бэкап", callback_data="admin_backup")],
        [InlineKeyboardButton("🔙 Главное меню", callback_data="back_to_menu")]
    ]
    
    await query.edit_message_text(
        "⚡️ *Панель администратора*\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ статистики"""
    query = update.callback_query
    
    stats = db.get_statistics()
    scan_stats = db.get_scan_stats()
    
    text = (
        f"📊 *Статистика*\n\n"
        f"📋 *ЗАКАЗЫ:*\n"
        f"• Всего: {stats.get('total_orders', 0)}\n"
        f"• Активных: {stats.get('active_orders', 0)}\n"
        f"• Закрытых: {stats.get('closed_orders', 0)}\n"
        f"• Выручка: {stats.get('revenue', 0)} ₽\n"
        f"• Гостей: {stats.get('total_guests', 0)}\n\n"
        f"🎫 *ПО ТИПАМ:*\n"
        f"• Обычные: {stats.get('standard_tickets', 0)}\n"
        f"• VIP: {stats.get('vip_tickets', 0)}\n\n"
        f"📱 *СКАНИРОВАНИЯ:*\n"
        f"• Всего: {scan_stats.get('total_scans', 0)}\n"
        f"• Успешных: {scan_stats.get('success_scans', 0)}\n"
        f"• Сегодня: {scan_stats.get('today_scans', 0)}"
    )
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ панели управления"""
    query = update.callback_query
    
    stats = db.get_statistics()
    
    text = (
        f"📈 *ПАНЕЛЬ УПРАВЛЕНИЯ*\n\n"
        f"📅 *СЕГОДНЯ:*\n"
        f"• Заказов: {stats.get('today_orders', 0)}\n"
        f"• Выручка: {stats.get('today_revenue', 0)} ₽\n"
        f"• Покупателей: {stats.get('today_users', 0)}\n\n"
        f"📊 *ВСЕГО:*\n"
        f"• Заказов: {stats.get('total_orders', 0)}\n"
        f"• Выручка: {stats.get('revenue', 0)} ₽\n"
        f"• Гостей: {stats.get('total_guests', 0)}\n\n"
        f"🎟 *VIP:* {stats.get('vip_tickets', 0)} ({stats.get('vip_revenue', 0)} ₽)\n"
        f"🎟 *Обычные:* {stats.get('standard_tickets', 0)} ({stats.get('standard_revenue', 0)} ₽)"
    )
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ настроек"""
    query = update.callback_query
    
    keyboard = [
        [InlineKeyboardButton("💰 Изменить цены", callback_data="edit_prices")],
        [InlineKeyboardButton("📞 Контакты", callback_data="edit_contacts")],
        [InlineKeyboardButton("🎪 Текст события", callback_data="edit_event_info")],
        [InlineKeyboardButton("🔄 Сбросить", callback_data="reset_settings")],
        [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
    ]
    
    await query.edit_message_text(
        "⚙️ *Настройки*\n\nВыберите что изменить:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_promo_codes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ промокодов"""
    query = update.callback_query
    
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM promo_codes ORDER BY created_at DESC LIMIT 10")
        promos = cursor.fetchall()
    
    text = "🎫 *Промокоды*\n\n"
    
    if promos:
        for p in promos:
            status = "🟢" if p['is_active'] else "🔴"
            discount = f"{p['discount_value']}%" if p['discount_type'] == 'percent' else f"{p['discount_value']}₽"
            text += f"{status} `{p['code']}` \\- {discount} \\- использовано: {p['used_count']}/{p['max_uses'] or '∞'}\n"
    else:
        text += "Нет промокодов\n"
    
    keyboard = [
        [InlineKeyboardButton("➕ Создать", callback_data="create_promo")],
        [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
    ]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def admin_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Экспорт данных"""
    await export_command(update, context)

async def admin_backup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Создание бэкапа"""
    await backup_command(update, context)