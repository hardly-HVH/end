#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Обработчики для обычных пользователей
Покупка билетов, просмотр заказов, информация
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import re
import html
from datetime import datetime

from src.database import Database
from src.utils.helpers import escape_markdown, validate_email, validate_name, sanitize_input
from src.config import Config

logger = logging.getLogger(__name__)

# Получение конфигурации и базы данных (будут установлены при инициализации)
db = None
config = None

def init(db_instance: Database, config_instance: Config):
    """Инициализация модуля"""
    global db, config
    db = db_instance
    config = config_instance

# ===== КОМАНДЫ =====

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    
    # Добавление пользователя в БД
    db.add_user(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name
    )
    
    # Очистка данных
    context.user_data.clear()
    
    # Проверка роли
    role = "user"
    if user.id in config.ADMIN_IDS:
        role = "admin"
    elif user.id in config.PROMOTER_IDS:
        role = "promoter"
    
    context.user_data['role'] = role
    
    # Приветственное сообщение
    welcome_text = (
        "🎉 *Добро пожаловать в SMILE PARTY\\!*\n\n"
        "Я помогу вам приобрести билеты на самое яркое мероприятие сезона\\!\n\n"
        "Выберите действие:"
    )
    
    # Клавиатура в зависимости от роли
    keyboard = []
    
    if role == "admin":
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")],
            [InlineKeyboardButton("⚡️ Админ\\-панель", callback_data="admin_menu"),
             InlineKeyboardButton("📊 Панель управления", callback_data="admin_dashboard")],
            [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")]
        ]
    elif role == "promoter":
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")],
            [InlineKeyboardButton("👨‍💼 Панель промоутера", callback_data="promoter_menu"),
             InlineKeyboardButton("📊 Панель управления", callback_data="admin_dashboard")],
            [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")]
        ]
    else:
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")]
        ]
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    return 0  # MAIN_MENU

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = (
        "🎉 *SMILE PARTY Бот \\- Помощь*\n\n"
        "*Основные команды:*\n"
        "• /start \\- Начать работу\n"
        "• /help \\- Показать помощь\n"
        "• /cancel \\- Отменить действие\n\n"
        "*Функции:*\n"
        "• Узнать цены на билеты\n"
        "• Купить билеты онлайн\n"
        "• Просмотреть информацию о мероприятии\n"
        "• Посмотреть свои заказы\n"
        "• Получить QR\\-коды билетов\n\n"
        "*Для промоутеров:*\n"
        "• Просмотр активных заявок\n"
        "• Обработка заказов\n"
        "• Сканирование QR\\-кодов\n\n"
        "*Поддержка:* @smile\\_party"
    )
    
    await update.message.reply_text(
        help_text,
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /cancel"""
    context.user_data.clear()
    
    await update.message.reply_text(
        "❌ *Действие отменено*\n\nИспользуйте /start для возврата в меню",
        parse_mode=ParseMode.MARKDOWN_V2
    )

# ===== ОБРАБОТЧИКИ CALLBACK =====

async def handle_user_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback запросов от пользователей"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    user_id = query.from_user.id
    
    logger.info(f"User {user_id} callback: {data}")
    
    if data == "price_info":
        await show_price_info(update, context)
    
    elif data == "event_info":
        await show_event_info(update, context)
    
    elif data == "my_orders":
        await show_my_orders(update, context)
    
    elif data.startswith("get_qr_"):
        order_id = data.replace("get_qr_", "")
        await get_ticket_qr(update, context, order_id)
    
    elif data == "back_to_menu":
        await back_to_menu(update, context)

# ===== ПОКУПКА БИЛЕТОВ =====

async def start_buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало покупки билета"""
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [InlineKeyboardButton("🎟 Обычный билет", callback_data="ticket_standard")],
        [InlineKeyboardButton("🎩 VIP билет", callback_data="ticket_vip")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]
    ]
    
    await query.edit_message_text(
        "🎫 *Покупка билета*\n\nВыберите тип билета:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    return 1  # BUY_TICKET

async def select_ticket_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Выбор типа билета"""
    query = update.callback_query
    await query.answer()
    
    ticket_type = "vip" if query.data == "ticket_vip" else "standard"
    context.user_data['ticket_type'] = ticket_type
    
    # Клавиатура выбора количества
    keyboard = [
        [
            InlineKeyboardButton("1", callback_data="size_1"),
            InlineKeyboardButton("2", callback_data="size_2"),
            InlineKeyboardButton("3", callback_data="size_3"),
            InlineKeyboardButton("4", callback_data="size_4")
        ],
        [
            InlineKeyboardButton("5", callback_data="size_5"),
            InlineKeyboardButton("6", callback_data="size_6"),
            InlineKeyboardButton("7", callback_data="size_7"),
            InlineKeyboardButton("8", callback_data="size_8")
        ],
        [
            InlineKeyboardButton("9", callback_data="size_9"),
            InlineKeyboardButton("10", callback_data="size_10"),
            InlineKeyboardButton("10+", callback_data="size_custom")
        ],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]
    ]
    
    type_name = "VIP" if ticket_type == "vip" else "обычный"
    
    await query.edit_message_text(
        f"🎫 *Покупка {type_name} билета*\n\nВыберите количество человек:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    return 1  # BUY_TICKET

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получение имени"""
    text = update.message.text.strip()
    
    if not validate_name(text):
        await update.message.reply_text(
            "❌ *Некорректное имя*\n\n"
            "Введите имя и фамилию (только буквы, пробелы, дефисы):",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 2  # BUY_NAME
    
    context.user_data['name'] = sanitize_input(text, 100)
    
    await update.message.reply_text(
        "📧 *Введите ваш Email*\n\nНапример: example@gmail\\.com",
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    return 3  # BUY_EMAIL

async def get_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получение email"""
    text = update.message.text.strip()
    
    if not validate_email(text):
        await update.message.reply_text(
            "❌ *Некорректный Email*\n\n"
            "Введите корректный адрес электронной почты:",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 3  # BUY_EMAIL
    
    context.user_data['email'] = sanitize_input(text, 100)
    
    group_size = context.user_data.get('group_size', 1)
    
    if group_size == 1:
        # Для одного человека имя = имя гостя
        context.user_data['guests'] = [context.user_data['name']]
        await show_order_summary(update, context)
        return 5  # BUY_CONFIRM
    else:
        context.user_data['guest_counter'] = 1
        context.user_data['guests'] = []
        
        await update.message.reply_text(
            f"👥 *Введите имя гостя \\#1*\n\n"
            f"Например: Мария Смирнова",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 4  # BUY_GUESTS

async def get_guests(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получение имен гостей"""
    text = update.message.text.strip()
    
    if not validate_name(text):
        counter = context.user_data.get('guest_counter', 1)
        await update.message.reply_text(
            f"❌ *Некорректное имя*\n\n"
            f"Введите имя гостя \\#{counter} (только буквы, пробелы, дефисы):",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 4  # BUY_GUESTS
    
    context.user_data['guests'].append(sanitize_input(text, 100))
    
    group_size = context.user_data['group_size']
    current = context.user_data['guest_counter']
    
    if current < group_size:
        context.user_data['guest_counter'] = current + 1
        await update.message.reply_text(
            f"👥 *Введите имя гостя \\#{current + 1}*",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 4  # BUY_GUESTS
    else:
        await show_order_summary(update, context)
        return 5  # BUY_CONFIRM

async def show_order_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ сводки заказа"""
    name = context.user_data['name']
    email = context.user_data['email']
    group_size = context.user_data['group_size']
    guests = context.user_data['guests']
    ticket_type = context.user_data['ticket_type']
    
    # Расчет суммы
    if ticket_type == 'vip':
        price_per = 650
        total = price_per * group_size
        type_text = "VIP 🎩"
    else:
        if group_size >= 5:
            price_per = 350
            type_text = "Обычный 🎟 (групповой)"
        else:
            price_per = 450
            type_text = "Обычный 🎟"
        total = price_per * group_size
    
    summary = f"📋 *Сводка заказа*\n\n"
    summary += f"• Тип: *{type_text}*\n"
    summary += f"• Количество: *{group_size}*\n"
    summary += f"• Цена за билет: *{price_per} ₽*\n"
    summary += f"• Общая сумма: *{total} ₽*\n\n"
    summary += f"• Контакт: *{escape_markdown(name)}*\n"
    summary += f"• Email: *{escape_markdown(email)}*\n\n"
    
    if guests:
        summary += "*Список гостей:*\n"
        for i, guest in enumerate(guests, 1):
            summary += f"{i}\\. {escape_markdown(guest)}\n"
    
    summary += f"\n*Подтвердить покупку?*"
    
    keyboard = [
        [InlineKeyboardButton("✅ Подтвердить", callback_data="confirm_buy")],
        [InlineKeyboardButton("❌ Отмена", callback_data="cancel_buy")]
    ]
    
    if hasattr(update, 'message') and update.message:
        await update.message.reply_text(
            summary,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN_V2
        )
    else:
        query = update.callback_query
        await query.edit_message_text(
            summary,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN_V2
        )

async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подтверждение заказа"""
    query = update.callback_query
    await query.answer()
    
    user = query.from_user
    
    # Создание заказа в БД
    order = db.create_order(
        user_id=user.id,
        username=user.username,
        user_name=context.user_data['name'],
        user_email=context.user_data['email'],
        group_size=context.user_data['group_size'],
        ticket_type=context.user_data['ticket_type'],
        total_amount=context.user_data.get('total', 0)
    )
    
    if not order:
        await query.edit_message_text(
            "❌ *Ошибка при создании заказа*\n\nПопробуйте позже",
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return 0
    
    # Добавление гостей
    db.add_guests(
        order['order_id'],
        order['order_code'],
        context.user_data['guests']
    )
    
    # Очистка данных
    context.user_data.clear()
    
    # Сообщение об успехе
    success_text = (
        f"✅ *Заказ #{order['order_id']} создан\\!*\n\n"
        f"*Ваш код:* `{order['order_code']}`\n\n"
        f"💾 *Сохраните код\\!* Он понадобится для получения QR\\-кода\n\n"
        f"Ожидайте, с вами свяжется промоутер для подтверждения"
    )
    
    keyboard = [
        [InlineKeyboardButton("🎟 В главное меню", callback_data="back_to_menu")]
    ]
    
    await query.edit_message_text(
        success_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    # Отправка уведомления промоутерам
    await notify_promoters(context, order)
    
    return 0  # MAIN_MENU

# ===== ПРОСМОТР ИНФОРМАЦИИ =====

async def show_price_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ информации о ценах"""
    query = update.callback_query
    
    text = (
        "💰 *Цены на билеты*\n\n"
        "• 🎟 *Обычный билет:*\n"
        "  \\- 1 человек: *450 ₽*\n"
        "  \\- Группа от 5\\+: *350 ₽/чел\\.*\n\n"
        "• 🎩 *VIP билет:*\n"
        "  \\- *650 ₽* за человека\n\n"
        "🎉 Групповая скидка \\- экономия 100 ₽ с каждого\\!"
    )
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_event_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ информации о мероприятии"""
    query = update.callback_query
    
    text = (
        "🏢 *Информация о мероприятии*\n\n"
        "• 🎉 *Название:* SMILE PARTY\n"
        "• 📍 *Адрес:* Москва, ул\\. Праздничная, 17\n"
        "• 📅 *Дата:* 25 декабря 2024\n"
        "• ⏰ *Время:* 20:00 \\- 06:00\n"
        "• 🎭 *Возраст:* 18\\+\n"
        "• 📱 *Telegram:* @smile\\_party\n\n"
        "🎊 *Описание:*\n"
        "Самое громкое мероприятие сезона\\! "
        "Топовые DJ\\-сеты, live\\-выступления, конкурсы с призами\\."
    )
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")]]
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def show_my_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показ заказов пользователя"""
    query = update.callback_query
    user_id = query.from_user.id
    
    orders = db.get_user_orders(user_id)
    
    if not orders:
        await query.edit_message_text(
            "📭 *У вас пока нет заказов*\n\n"
            "Хотите купить билет?",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start"),
                InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    text = "📋 *Ваши заказы:*\n\n"
    keyboard = []
    
    for order in orders[:5]:
        status_emoji = {
            'active': '🟡',
            'closed': '✅',
            'refunded': '❌',
            'deferred': '⏳'
        }.get(order['status'], '⚪')
        
        created = order['created_at'].strftime('%d.%m.%Y') if order['created_at'] else ''
        
        text += f"{status_emoji} *Заказ #{order['order_id']}*\n"
        text += f"  Код: `{order['order_code']}`\n"
        text += f"  {order['group_size']} чел\\. | {order['total_amount']} ₽ | {created}\n\n"
        
        if order['status'] == 'closed':
            keyboard.append([
                InlineKeyboardButton(
                    f"🎫 QR для #{order['order_id']}",
                    callback_data=f"get_qr_{order['order_id']}"
                )
            ])
    
    keyboard.append([
        InlineKeyboardButton("🎟 Новый заказ", callback_data="buy_start"),
        InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu")
    ])
    
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def get_ticket_qr(update: Update, context: ContextTypes.DEFAULT_TYPE, order_id: str):
    """Получение QR-кода билета"""
    query = update.callback_query
    
    order = db.get_order(order_id)
    
    if not order or order['user_id'] != query.from_user.id:
        await query.edit_message_text(
            "❌ *Заказ не найден*",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Назад", callback_data="my_orders")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    if order['status'] != 'closed':
        await query.edit_message_text(
            "❌ *Билет еще не активирован*\n\n"
            "QR\\-код будет доступен после подтверждения промоутером",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Назад", callback_data="my_orders")
            ]]),
            parse_mode=ParseMode.MARKDOWN_V2
        )
        return
    
    await query.edit_message_text(
        "🔄 *Генерирую QR\\-коды\\.\\.\\.*",
        parse_mode=ParseMode.MARKDOWN_V2
    )
    
    # Получение гостей
    guests = db.get_order_guests(order_id)
    
    from src.qr_manager import qr_manager
    
    if guests:
        for guest in guests:
            qr_bytes = qr_manager.generate_qr_image(
                order['order_code'],
                order['ticket_type'],
                guest['full_name']
            )
            
            caption = (
                f"🎫 *Билет для {escape_markdown(guest['full_name'])}*\n\n"
                f"🔑 Код: `{order['order_code']}`\n"
                f"🎫 Тип: {'VIP' if order['ticket_type'] == 'vip' else 'Обычный'}"
            )
            
            await context.bot.send_photo(
                chat_id=query.message.chat_id,
                photo=qr_bytes,
                caption=caption,
                parse_mode=ParseMode.MARKDOWN_V2
            )
    else:
        qr_bytes = qr_manager.generate_qr_image(
            order['order_code'],
            order['ticket_type']
        )
        
        caption = (
            f"🎫 *Билет для {escape_markdown(order['user_name'])}*\n\n"
            f"🔑 Код: `{order['order_code']}`\n"
            f"🎫 Тип: {'VIP' if order['ticket_type'] == 'vip' else 'Обычный'}"
        )
        
        await context.bot.send_photo(
            chat_id=query.message.chat_id,
            photo=qr_bytes,
            caption=caption,
            parse_mode=ParseMode.MARKDOWN_V2
        )
    
    await query.message.delete()

# ===== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ =====

async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Возврат в главное меню"""
    query = update.callback_query
    role = context.user_data.get('role', 'user')
    
    keyboard = []
    if role == "admin":
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")],
            [InlineKeyboardButton("⚡️ Админ-панель", callback_data="admin_menu"),
             InlineKeyboardButton("📊 Панель управления", callback_data="admin_dashboard")],
            [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")]
        ]
    elif role == "promoter":
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")],
            [InlineKeyboardButton("👨‍💼 Панель промоутера", callback_data="promoter_menu"),
             InlineKeyboardButton("📊 Панель управления", callback_data="admin_dashboard")],
            [InlineKeyboardButton("📱 Сканировать QR", callback_data="scan_qr_menu")]
        ]
    else:
        keyboard = [
            [InlineKeyboardButton("💰 Цены", callback_data="price_info"),
             InlineKeyboardButton("🎟 Купить билет", callback_data="buy_start")],
            [InlineKeyboardButton("📋 Мои заказы", callback_data="my_orders"),
             InlineKeyboardButton("🎪 Событие", callback_data="event_info")]
        ]
    
    await query.edit_message_text(
        "🏠 *Главное меню*\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN_V2
    )

async def notify_promoters(context: ContextTypes.DEFAULT_TYPE, order: Dict):
    """Отправка уведомления промоутерам о новом заказе"""
    text = (
        f"🆕 *Новый заказ\\!*\n\n"
        f"ID: `{order['order_id']}`\n"
        f"Код: `{order['order_code']}`\n"
        f"Клиент: {escape_markdown(order['user_name'])}\n"
        f"Количество: {order['group_size']}\n"
        f"Сумма: {order['total_amount']} ₽\n"
        f"Тип: {'VIP' if order['ticket_type'] == 'vip' else 'Обычный'}"
    )
    
    try:
        await context.bot.send_message(
            chat_id=config.PROMOTERS_CHAT_ID,
            text=text,
            parse_mode=ParseMode.MARKDOWN_V2
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления промоутеров: {e}")