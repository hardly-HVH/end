#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Обработчики для промоутеров
Просмотр и обработка заказов, работа с отложенными заявками
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from src.database import Database
from src.utils.helpers import escape_markdown, format_order_details
from src.config import Config

logger = logging.getLogger(__name__)

# Глобальные переменные
db = None
config = None

def init(db_instance: Database, config_instance: Config):
    """Инициализация модуля"""
    global db, config
    db = db_instance
    config = config_instance

# ===== КОМАНДЫ =====

async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /dashboard - панель управления"""
    user = update.effective_user
    
    if user.id not in config.PROMOTER_IDS and user.id not in config.ADMIN_IDS:
        await update.message.reply_text("❌ Нет прав")
        return
    
    stats = db.get_statistics()
    
    text = (
        f"📊 *Панель управления*\n\n"
        f"📅 *Сегодня:*\n"
        f"• Заказов: {stats.get('today_orders', 0)}\n"
        f"• Выручка: {stats.get('today_revenue', 0)} ₽\n\n"
        f"📈 *Всего:*\n"
        f"• Активных заказов: {stats.get('active_orders', 0)}\n"
        f"• Закрытых: {stats.get('closed_orders', 0)}\n"
        f"• Выручка: {stats.get('revenue', 0)} ₽\n"
        f"• Гостей в списках: {stats.get('total_guests', 0)}"
    )
    
    keyboard = [
        [InlineKeyboardButton("📋 Активные заявки", callback_data="promoter_active")],
        [InlineKeyboardButton("⏳ Отложенные", callback_data="promoter_deferred")],
        [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]
    ]
    
    if hasattr(update, 'callback_query') and update.callback_query:
        await update.callback_query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN_V2
        )
    else:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN_V2
        )

# ===== ОБРАБОТЧИКИ CALLBACK =====

async def handle_promoter_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback запросов промоутера"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    user_id = query.from_user.id
    
    logger.info(f"Promoter {user_id} callback: {data}")
    
    if data == "promoter_menu":
        await show_promoter_menu(update, context)
    
    elif data == "promoter_active":
        await show_active_orders(update, context)
    
    elif data == "promoter_deferred":
        await show_deferred_orders(update, context)
    
    elif data.startswith("view_order_"):
        order_id = data.replace("view_order_", "")
        await view_order(update, context, order_id)
    
    elif data.startswith("close_order_"):
        order_id = data.replace("close_order_", "")
        await close_order(update, context, order_id)
    
    elif data.startswith("defer_order_"):
        order_id = data.replace("defer_order_", "")
        await defer_order(update, context, order_id)
    
    elif data.startswith("refund_order_"):
        order_id = data.replace("refund_order_", "")
        await refund_order(update, context, order_id)
    
    elif data.startswith("activate_order_"):
        order_id = data.replace("activate_order_", "")
        await activate_order(update, context, order_id)

async def show_promoter_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ меню промоутера"""
    query = update.callback_query
    
    keyboard = [
        [InlineKeyboardButton("📋 Активные заявки", callback_data="promoter_active")],
        [InlineKeyboardButton("⏳ Отложенные", callback_data="promoter_deferred")],
        [InlineKeyboardButton("📊 Панель управления", callback_data="admin_dashboard")],
        [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")],
        [InlineKeyboardButton("🔙 Главное меню", callback_data="back_to_menu")]
    ]
    
    await query.edit_message_text(
        "👨‍💼 *Панель промоутера*\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_active_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ активных заказов"""
    query = update.callback_query
    user_id = query.from_user.id
    
    # Получение активных заказов
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT * FROM orders 
            WHERE status = 'active' 
            ORDER BY created_at
        """)
        orders = cursor.fetchall()
    
    # Фильтрация своих заказов
    filtered = [o for o in orders if o['user_id'] != user_id]
    
    if not filtered:
        await query.edit_message_text(
            "✅ *Нет активных заявок*",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Назад", callback_data="promoter_menu")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    text = f"📋 *Активные заявки \\( {len(filtered)} \\)*\n\n"
    keyboard = []
    
    for order in filtered[:10]:
        type_emoji = "🎩" if order['ticket_type'] == 'vip' else "🎟"
        created = order['created_at'].strftime('%d.%m %H:%M') if order['created_at'] else ''
        
        text += f"{type_emoji} *{escape_markdown(order['user_name'])}*\n"
        text += f"  Код: `{order['order_code']}` \\| {order['group_size']} чел \\| {order['total_amount']}₽\n"
        text += f"  {created}\n\n"
        
        keyboard.append([
            InlineKeyboardButton(
                f"📋 Заказ #{order['order_id']}",
                callback_data=f"view_order_{order['order_id']}"
            )
        ])
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="promoter_menu")])
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_deferred_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ отложенных заказов"""
    query = update.callback_query
    user_id = query.from_user.id
    
    # Получение отложенных заказов
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT * FROM orders 
            WHERE status = 'deferred' 
            ORDER BY created_at
        """)
        orders = cursor.fetchall()
    
    # Фильтрация своих заказов
    filtered = [o for o in orders if o['user_id'] != user_id]
    
    if not filtered:
        await query.edit_message_text(
            "✅ *Нет отложенных заявок*",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Назад", callback_data="promoter_menu")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    text = f"⏳ *Отложенные заявки \\( {len(filtered)} \\)*\n\n"
    keyboard = []
    
    for order in filtered[:10]:
        type_emoji = "🎩" if order['ticket_type'] == 'vip' else "🎟"
        created = order['created_at'].strftime('%d.%m %H:%M') if order['created_at'] else ''
        
        text += f"{type_emoji} *{escape_markdown(order['user_name'])}*\n"
        text += f"  Код: `{order['order_code']}` \\| {order['group_size']} чел \\| {order['total_amount']}₽\n"
        text += f"  {created}\n\n"
        
        keyboard.append([
            InlineKeyboardButton(
                f"📋 Заказ #{order['order_id']}",
                callback_data=f"view_order_{order['order_id']}"
            )
        ])
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="promoter_menu")])
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def view_order(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Просмотр деталей заказа"""
    query = update.callback_query
    user_id = query.from_user.id
    username = query.from_user.username or f"user_{user_id}"
    
    # Получение заказа
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders WHERE order_id = %s", (order_id,))
        order = cursor.fetchone()
        
        if order:
            cursor.execute("SELECT * FROM guests WHERE order_id = %s ORDER BY guest_number", (order_id,))
            guests = cursor.fetchall()
    
    if not order:
        await query.edit_message_text(
            "❌ *Заказ не найден*",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Назад", callback_data="promoter_active")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    # Форматирование деталей
    text = format_order_details(order, guests)
    
    # Клавиатура действий
    keyboard = []
    
    if order['user_id'] != user_id:  # Не свой заказ
        if order['status'] == 'active':
            keyboard = [
                [
                    InlineKeyboardButton("✅ Закрыть", callback_data=f"close_order_{order_id}"),
                    InlineKeyboardButton("⏳ Отложить", callback_data=f"defer_order_{order_id}")
                ],
                [
                    InlineKeyboardButton("❌ Возврат", callback_data=f"refund_order_{order_id}"),
                    InlineKeyboardButton("💬 Диалог", url=f"tg://user?id={order['user_id']}")
                ]
            ]
        elif order['status'] == 'deferred':
            keyboard = [
                [
                    InlineKeyboardButton("✅ Активировать", callback_data=f"activate_order_{order_id}"),
                    InlineKeyboardButton("💬 Диалог", url=f"tg://user?id={order['user_id']}")
                ]
            ]
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="promoter_active")])
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def close_order(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Закрытие заказа (подтверждение покупки)"""
    query = update.callback_query
    username = query.from_user.username or f"user_{query.from_user.id}"
    
    # Получение заказа
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders WHERE order_id = %s", (order_id,))
        order = cursor.fetchone()
    
    if not order:
        await query.edit_message_text("❌ Заказ не найден")
        return
    
    # Обновление статуса
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE orders 
            SET status = 'closed', closed_by = %s, closed_at = CURRENT_TIMESTAMP
            WHERE order_id = %s
        """, (username, order_id))
    
    # Отправка уведомлений
    await send_closed_notification(context, order, username)
    await send_to_lists_channel(context, order, username)
    await notify_user(context, order, 'closed', username)
    
    await query.edit_message_text(
        f"✅ *Заказ #{order_id} закрыт\\!*\n\n"
        f"Уведомления отправлены",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 К заказам", callback_data="promoter_active")
        ]]),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def defer_order(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Откладывание заказа"""
    query = update.callback_query
    username = query.from_user.username or f"user_{query.from_user.id}"
    
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE orders 
            SET status = 'deferred', assigned_promoter = %s
            WHERE order_id = %s
        """, (username, order_id))
    
    await query.edit_message_text(
        f"⏳ *Заказ #{order_id} отложен*",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 К заказам", callback_data="promoter_active")
        ]]),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def refund_order(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Возврат заказа"""
    query = update.callback_query
    username = query.from_user.username or f"user_{query.from_user.id}"
    
    # Получение заказа
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders WHERE order_id = %s", (order_id,))
        order = cursor.fetchone()
    
    if not order:
        await query.edit_message_text("❌ Заказ не найден")
        return
    
    # Обновление статуса
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE orders 
            SET status = 'refunded', closed_by = %s, closed_at = CURRENT_TIMESTAMP
            WHERE order_id = %s
        """, (username, order_id))
    
    # Отправка уведомлений
    await send_refund_notification(context, order, username)
    await notify_user(context, order, 'refunded', username)
    
    await query.edit_message_text(
        f"❌ *Возврат по заказу #{order_id} оформлен*",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 К заказам", callback_data="promoter_active")
        ]]),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def activate_order(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Активация отложенного заказа"""
    query = update.callback_query
    username = query.from_user.username or f"user_{query.from_user.id}"
    
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE orders 
            SET status = 'active', assigned_promoter = %s
            WHERE order_id = %s
        """, (username, order_id))
    
    await query.edit_message_text(
        f"✅ *Заказ #{order_id} активирован*",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 К заказам", callback_data="promoter_deferred")
        ]]),
        parse_mode=ParseMode.MARKDOWN_V2
    )

# ===== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ =====

async def send_closed_notification(context: ContextTypes.DEFAULT_TYPE, order: Dict, promoter: str):
    """Отправка уведомления о закрытом заказе"""
    text = (
        f"✅ *Заказ закрыт*\n\n"
        f"Код: `{order['order_code']}`\n"
        f"Промоутер: @{escape_markdown(promoter)}\n"
        f"Клиент: {escape_markdown(order['user_name'])}\n"
        f"Сумма: {order['total_amount']} ₽"
    )
    
    try:
        await context.bot.send_message(
            chat_id=config.CLOSED_ORDERS_CHANNEL_ID,
            text=text,
            parse_mode=ParseMode.MARKDOWN_V2
        )
    except Exception as e:
        logger.error(f"Ошибка отправки в канал: {e}")

async def send_refund_notification(context: ContextTypes.DEFAULT_TYPE, order: Dict, promoter: str):
    """Отправка уведомления о возврате"""
    text = (
        f"❌ *Возврат*\n\n"
        f"Код: `{order['order_code']}`\n"
        f"Промоутер: @{escape_markdown(promoter)}\n"
        f"Клиент: {escape_markdown(order['user_name'])}\n"
        f"Сумма: {order['total_amount']} ₽"
    )
    
    try:
        await context.bot.send_message(
            chat_id=config.REFUND_ORDERS_CHANNEL_ID,
            text=text,
            parse_mode=ParseMode.MARKDOWN_V2
        )
    except Exception as e:
        logger.error(f"Ошибка отправки в канал: {e}")

async def send_to_lists_channel(context: ContextTypes.DEFAULT_TYPE, order: Dict, promoter: str):
    """Отправка списка гостей"""
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM guests WHERE order_id = %s", (order['order_id'],))
        guests = cursor.fetchall()
    
    for guest in guests:
        text = (
            f"✅ *Гость добавлен в список*\n\n"
            f"Имя: {escape_markdown(guest['full_name'])}\n"
            f"Код: `{order['order_code']}`\n"
            f"Тип: {'VIP' if order['ticket_type'] == 'vip' else 'Обычный'}\n"
            f"Промоутер: @{escape_markdown(promoter)}"
        )
        
        try:
            await context.bot.send_message(
                chat_id=config.LISTS_CHANNEL_ID,
                text=text,
                parse_mode=ParseMode.MARKDOWN_V2
            )
        except Exception as e:
            logger.error(f"Ошибка отправки в канал списков: {e}")

async def notify_user(context: ContextTypes.DEFAULT_TYPE, order: Dict, action: str, promoter: str):
    """Уведомление пользователя"""
    if action == 'closed':
        text = (
            f"✅ *Ваш заказ подтвержден\\!*\n\n"
            f"Код билета: `{order['order_code']}`\n\n"
            f"💾 *Сохраните код* \\- он понадобится для входа\n\n"
            f"QR\\-код можно получить в меню \"Мои заказы\""
        )
    else:
        text = (
            f"❌ *Возврат по заказу*\n\n"
            f"Код: `{order['order_code']}`\n\n"
            f"По вопросам: {config.CONTACT_TELEGRAM}"
        )
    
    try:
        await context.bot.send_message(
            chat_id=order['user_id'],
            text=text,
            parse_mode=ParseMode.MARKDOWN_V2
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления пользователя: {e}")