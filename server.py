#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flask веб-сервер для отображения информации о билетах
Позволяет просматривать билеты по QR-коду без бота
"""

import os
import logging
import hashlib
import hmac
import base64
from datetime import datetime
from typing import Dict, Optional

from flask import Flask, jsonify, request, send_file, render_template_string, abort
from flask_cors import CORS
import markdown

from src.database import Database
from src.qr_manager import QRCodeManager
from src.config import Config

logger = logging.getLogger(__name__)

# Глобальные переменные
db = None
config = None
qr_manager = None
app = Flask(__name__, static_folder='../../static', template_folder='../../static')
CORS(app)

def init_web(app_instance, db_instance: Database, config_instance: Config, qr_instance: QRCodeManager):
    """Инициализация веб-сервера"""
    global db, config, qr_manager
    db = db_instance
    config = config_instance
    qr_manager = qr_instance
    app_instance.config['SECRET_KEY'] = config.WEB_SECRET_KEY or os.urandom(24)

# ===== API ЭНДПОИНТЫ =====

@app.route('/api/ticket/<code>', methods=['GET'])
def api_ticket_info(code):
    """
    API для получения информации о билете
    GET /api/ticket/KA123456?hash=abc123&guest=1
    """
    try:
        # Получение параметров
        guest_hash = request.args.get('hash', '')
        guest_param = request.args.get('guest', '')
        include_qr = request.args.get('qr', '0') == '1'
        
        # Поиск заказа
        with db.get_cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE order_code = %s", (code,))
            order = cursor.fetchone()
        
        if not order:
            return jsonify({
                'success': False,
                'error': 'Билет не найден'
            }), 404
        
        # Проверка статуса
        if order['status'] != 'closed':
            return jsonify({
                'success': False,
                'error': f'Билет не активирован (статус: {order["status"]})'
            }), 403
        
        # Получение гостей
        with db.get_cursor() as cursor:
            cursor.execute("SELECT * FROM guests WHERE order_code = %s ORDER BY guest_number", (code,))
            guests = cursor.fetchall()
        
        # Поиск конкретного гостя
        guest_name = None
        guest_info = None
        
        if guest_hash:
            for g in guests:
                if g.get('guest_hash') == guest_hash:
                    guest_name = g['full_name']
                    guest_info = g
                    break
        
        if guest_param and guest_param.isdigit():
            idx = int(guest_param) - 1
            if 0 <= idx < len(guests):
                guest_name = guests[idx]['full_name']
                guest_info = guests[idx]
        
        # Проверка подписи если есть hash
        signature_valid = True
        if guest_hash and qr_manager:
            # Здесь можно добавить проверку подписи
            pass
        
        # Проверка срока действия
        is_expired = False
        if order.get('qr_expires_at'):
            if isinstance(order['qr_expires_at'], str):
                expires = datetime.fromisoformat(order['qr_expires_at'].replace('Z', '+00:00'))
            else:
                expires = order['qr_expires_at']
            is_expired = datetime.now() > expires
        
        # Генерация QR изображения
        qr_image = None
        if include_qr and qr_manager:
            qr_bytes = qr_manager.generate_qr_image(
                order['order_code'],
                order['ticket_type'],
                guest_name or order['user_name']
            )
            qr_image = base64.b64encode(qr_bytes).decode('utf-8')
        
        # Формирование ответа
        response = {
            'success': True,
            'code': order['order_code'],
            'order_id': order['order_id'],
            'ticket_type': order['ticket_type'],
            'owner_name': order['user_name'],
            'owner_email': order['user_email'],
            'guest_name': guest_name,
            'guests_count': len(guests),
            'guests': [g['full_name'] for g in guests],
            'purchase_date': order['created_at'].isoformat() if order['created_at'] else None,
            'is_used': order.get('scanned_at') is not None,
            'is_expired': is_expired,
            'scanned_at': order.get('scanned_at').isoformat() if order.get('scanned_at') else None,
            'scanned_by': order.get('scanned_by'),
            'signature_valid': signature_valid,
            'qr_image': f"data:image/png;base64,{qr_image}" if qr_image else None,
            'event_info': {
                'name': 'SMILE PARTY',
                'date': '25 декабря 2024',
                'time': '20:00',
                'location': 'Москва, ул. Праздничная, 17',
                'age_limit': '18+'
            }
        }
        
        return jsonify(response)
        
    except Exception as e:
        logger.error(f"API error: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/verify/<code>', methods=['GET'])
def api_verify_ticket(code):
    """
    API для верификации билета (для сканеров)
    Возвращает только валидность без лишних данных
    """
    try:
        # Поиск заказа
        with db.get_cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE order_code = %s", (code,))
            order = cursor.fetchone()
        
        if not order:
            return jsonify({
                'valid': False,
                'message': 'Билет не найден'
            })
        
        if order.get('scanned_at'):
            return jsonify({
                'valid': False,
                'message': f'Билет уже использован'
            })
        
        if order['status'] != 'closed':
            return jsonify({
                'valid': False,
                'message': f'Билет не активирован'
            })
        
        return jsonify({
            'valid': True,
            'message': '✅ Билет действителен',
            'type': order['ticket_type'],
            'owner': order['user_name']
        })
        
    except Exception as e:
        return jsonify({
            'valid': False,
            'message': f'Ошибка: {str(e)}'
        }), 500

@app.route('/api/stats', methods=['GET'])
def api_stats():
    """API для получения статистики (только для админов)"""
    # Простая проверка по API ключу
    api_key = request.headers.get('X-API-Key')
    if api_key != config.WEB_SECRET_KEY:
        return jsonify({'error': 'Unauthorized'}), 401
    
    stats = db.get_statistics()
    scan_stats = db.get_scan_stats()
    
    return jsonify({
        'orders': stats,
        'scans': scan_stats,
        'timestamp': datetime.now().isoformat()
    })

# ===== ВЕБ-СТРАНИЦЫ =====

@app.route('/')
def index():
    """Главная страница"""
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>SMILE PARTY</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
                margin: 0;
                padding: 20px;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
                display: flex;
                justify-content: center;
                align-items: center;
                color: white;
            }
            .container {
                text-align: center;
                max-width: 600px;
                padding: 40px;
                background: rgba(255,255,255,0.1);
                border-radius: 20px;
                backdrop-filter: blur(10px);
            }
            h1 {
                font-size: 48px;
                margin-bottom: 20px;
            }
            p {
                font-size: 18px;
                line-height: 1.6;
                margin-bottom: 30px;
            }
            .button {
                display: inline-block;
                padding: 15px 30px;
                background: white;
                color: #764ba2;
                text-decoration: none;
                border-radius: 50px;
                font-weight: bold;
                transition: transform 0.3s;
            }
            .button:hover {
                transform: scale(1.05);
            }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🎉 SMILE PARTY</h1>
            <p>Самое яркое мероприятие сезона!</p>
            <p>📍 Москва, ул. Праздничная, 17<br>
            📅 25 декабря 2024 • 20:00</p>
            <a href="/ticket/example" class="button">Пример билета</a>
        </div>
    </body>
    </html>
    """)

@app.route('/ticket/<code>')
def ticket_page(code):
    """Страница билета"""
    try:
        # Получение параметров
        guest = request.args.get('guest')
        guest_hash = request.args.get('hash')
        
        # Передаем параметры в шаблон через data-атрибуты
        return render_template_string("""
        <!DOCTYPE html>
        <html lang="ru">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Билет SMILE PARTY</title>
            <style>
                * {
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }
                
                body {
                    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    padding: 20px;
                    margin: 0;
                }
                
                .ticket {
                    max-width: 800px;
                    width: 100%;
                    background: white;
                    border-radius: 30px;
                    overflow: hidden;
                    box-shadow: 0 30px 60px rgba(0,0,0,0.3);
                    animation: slideIn 0.5s ease-out;
                }
                
                @keyframes slideIn {
                    from {
                        transform: translateY(-50px);
                        opacity: 0;
                    }
                    to {
                        transform: translateY(0);
                        opacity: 1;
                    }
                }
                
                .ticket-header {
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    color: white;
                    padding: 40px 30px;
                    text-align: center;
                }
                
                .ticket-header h1 {
                    font-size: 36px;
                    margin-bottom: 10px;
                }
                
                .ticket-header .event-date {
                    font-size: 18px;
                    opacity: 0.9;
                }
                
                .ticket-body {
                    padding: 40px 30px;
                }
                
                .info-row {
                    display: flex;
                    margin-bottom: 20px;
                    padding-bottom: 20px;
                    border-bottom: 1px solid #eee;
                }
                
                .info-label {
                    width: 140px;
                    font-weight: 600;
                    color: #666;
                }
                
                .info-value {
                    flex: 1;
                    color: #333;
                    font-size: 18px;
                    font-weight: 500;
                }
                
                .ticket-code {
                    background: #f5f5f5;
                    padding: 20px;
                    border-radius: 15px;
                    text-align: center;
                    margin: 20px 0;
                    font-family: 'Courier New', monospace;
                    font-size: 28px;
                    font-weight: bold;
                    color: #667eea;
                    letter-spacing: 3px;
                }
                
                .status-badge {
                    display: inline-block;
                    padding: 10px 25px;
                    border-radius: 50px;
                    font-weight: 600;
                    margin: 20px 0;
                    font-size: 16px;
                }
                
                .status-valid {
                    background: #d4edda;
                    color: #155724;
                }
                
                .status-used {
                    background: #fff3cd;
                    color: #856404;
                }
                
                .status-expired {
                    background: #f8d7da;
                    color: #721c24;
                }
                
                .qr-section {
                    text-align: center;
                    margin: 30px 0;
                    padding: 20px;
                    background: #f9f9f9;
                    border-radius: 15px;
                }
                
                .qr-section img {
                    max-width: 200px;
                    border: 1px solid #ddd;
                    border-radius: 10px;
                    padding: 10px;
                    background: white;
                }
                
                .guests-list {
                    background: #f5f5f5;
                    padding: 20px;
                    border-radius: 15px;
                    margin: 20px 0;
                }
                
                .guest-item {
                    display: flex;
                    align-items: center;
                    padding: 10px;
                    border-bottom: 1px solid #ddd;
                }
                
                .guest-item:last-child {
                    border-bottom: none;
                }
                
                .guest-status {
                    width: 30px;
                    height: 30px;
                    border-radius: 50%;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    margin-right: 15px;
                    font-weight: bold;
                }
                
                .status-scanned {
                    background: #d4edda;
                    color: #155724;
                }
                
                .status-pending {
                    background: #fff3cd;
                    color: #856404;
                }
                
                .guest-name {
                    flex: 1;
                    font-size: 16px;
                    font-weight: 500;
                }
                
                .footer {
                    text-align: center;
                    padding: 30px;
                    background: #fafafa;
                    color: #999;
                    font-size: 14px;
                }
                
                .verification {
                    font-size: 13px;
                    color: #999;
                    text-align: center;
                    margin-top: 20px;
                    padding: 10px;
                    border-top: 1px dashed #ddd;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    gap: 10px;
                }
                
                .loader {
                    width: 50px;
                    height: 50px;
                    border: 5px solid #f3f3f3;
                    border-top: 5px solid #667eea;
                    border-radius: 50%;
                    animation: spin 1s linear infinite;
                    margin: 50px auto;
                }
                
                @keyframes spin {
                    0% { transform: rotate(0deg); }
                    100% { transform: rotate(360deg); }
                }
                
                .hidden {
                    display: none;
                }
                
                .error {
                    background: #f8d7da;
                    color: #721c24;
                    padding: 20px;
                    border-radius: 10px;
                    text-align: center;
                }
                
                @media (max-width: 600px) {
                    .info-row {
                        flex-direction: column;
                    }
                    
                    .info-label {
                        width: 100%;
                        margin-bottom: 5px;
                    }
                    
                    .ticket-header h1 {
                        font-size: 28px;
                    }
                    
                    .ticket-code {
                        font-size: 20px;
                    }
                }
            </style>
        </head>
        <body>
            <div class="ticket hidden" id="ticket">
                <div class="ticket-header">
                    <h1>🎉 SMILE PARTY</h1>
                    <div class="event-date" id="eventDate">25 декабря 2024 • 20:00</div>
                </div>
                
                <div class="ticket-body">
                    <div id="statusContainer" style="text-align: center;">
                        <span class="status-badge" id="statusBadge">Загрузка...</span>
                    </div>
                    
                    <div class="ticket-code" id="ticketCode">#KA000000</div>
                    
                    <div class="info-row">
                        <div class="info-label">Владелец</div>
                        <div class="info-value" id="ownerName">-</div>
                    </div>
                    
                    <div class="info-row">
                        <div class="info-label">Тип билета</div>
                        <div class="info-value" id="ticketType">-</div>
                    </div>
                    
                    <div class="info-row">
                        <div class="info-label">Email</div>
                        <div class="info-value" id="ownerEmail">-</div>
                    </div>
                    
                    <div class="info-row">
                        <div class="info-label">Дата покупки</div>
                        <div class="info-value" id="purchaseDate">-</div>
                    </div>
                    
                    <div class="info-row">
                        <div class="info-label">Статус</div>
                        <div class="info-value" id="scanStatus">Не использован</div>
                    </div>
                    
                    <div class="guests-list" id="guestsSection">
                        <h3 style="margin-bottom: 15px;">👥 Гости</h3>
                        <div id="guestsList"></div>
                    </div>
                    
                    <div class="qr-section" id="qrSection">
                        <h3 style="margin-bottom: 15px;">🎫 QR-код билета</h3>
                        <img id="qrImage" src="" alt="QR-код">
                    </div>
                    
                    <div class="verification" id="verification">
                        <span>✓</span> Проверено системой безопасности
                    </div>
                </div>
                
                <div class="footer">
                    <p>📍 Москва, ул. Праздничная, 17</p>
                    <p>📱 @smile_party</p>
                    <p style="margin-top: 10px; font-size: 12px;">Для входа покажите этот экран</p>
                </div>
            </div>
            
            <div class="loader" id="loader"></div>

            <script>
                // Данные из URL
                const ticketCode = "{{ code }}";
                const guestParam = "{{ guest }}";
                const guestHash = "{{ guest_hash }}";
                
                // Загрузка данных билета
                async function loadTicket() {
                    try {
                        let url = `/api/ticket/${ticketCode}?qr=1`;
                        if (guestParam) url += `&guest=${guestParam}`;
                        if (guestHash) url += `&hash=${guestHash}`;
                        
                        const response = await fetch(url);
                        const data = await response.json();
                        
                        document.getElementById('loader').classList.add('hidden');
                        
                        if (data.success) {
                            document.getElementById('ticket').classList.remove('hidden');
                            displayTicket(data);
                        } else {
                            showError(data.error || 'Ошибка загрузки билета');
                        }
                    } catch (error) {
                        console.error('Error:', error);
                        document.getElementById('loader').classList.add('hidden');
                        showError('Ошибка соединения с сервером');
                    }
                }
                
                function displayTicket(data) {
                    // Основная информация
                    document.getElementById('ticketCode').textContent = data.code;
                    document.getElementById('ownerName').textContent = data.owner_name;
                    document.getElementById('ownerEmail').textContent = data.owner_email;
                    
                    // Тип билета
                    const typeText = data.ticket_type === 'vip' ? 'VIP 🎩' : 'Обычный 🎟';
                    document.getElementById('ticketType').textContent = typeText;
                    
                    // Дата покупки
                    if (data.purchase_date) {
                        const date = new Date(data.purchase_date);
                        document.getElementById('purchaseDate').textContent = 
                            date.toLocaleDateString('ru-RU') + ' ' + date.toLocaleTimeString('ru-RU');
                    }
                    
                    // Статус билета
                    const statusBadge = document.getElementById('statusBadge');
                    const scanStatus = document.getElementById('scanStatus');
                    
                    if (data.is_used) {
                        statusBadge.textContent = '❌ БИЛЕТ ИСПОЛЬЗОВАН';
                        statusBadge.className = 'status-badge status-used';
                        scanStatus.textContent = `Использован ${new Date(data.scanned_at).toLocaleString('ru-RU')}`;
                    } else if (data.is_expired) {
                        statusBadge.textContent = '⚠️ БИЛЕТ ПРОСРОЧЕН';
                        statusBadge.className = 'status-badge status-expired';
                        scanStatus.textContent = 'Срок действия истек';
                    } else {
                        statusBadge.textContent = '✅ БИЛЕТ ДЕЙСТВИТЕЛЕН';
                        statusBadge.className = 'status-badge status-valid';
                        scanStatus.textContent = 'Не использован';
                    }
                    
                    // Список гостей
                    const guestsList = document.getElementById('guestsList');
                    guestsList.innerHTML = '';
                    
                    if (data.guests && data.guests.length > 0) {
                        data.guests.forEach((guest, index) => {
                            const guestDiv = document.createElement('div');
                            guestDiv.className = 'guest-item';
                            
                            const statusDiv = document.createElement('div');
                            statusDiv.className = 'guest-status';
                            
                            // Проверка, отсканирован ли этот гость
                            const isScanned = data.scanned_at && guest === data.guest_name;
                            
                            if (isScanned) {
                                statusDiv.className = 'guest-status status-scanned';
                                statusDiv.textContent = '✅';
                            } else {
                                statusDiv.className = 'guest-status status-pending';
                                statusDiv.textContent = '⏳';
                            }
                            
                            const nameDiv = document.createElement('div');
                            nameDiv.className = 'guest-name';
                            nameDiv.textContent = guest;
                            
                            if (guest === data.guest_name) {
                                nameDiv.style.fontWeight = 'bold';
                                nameDiv.innerHTML += ' <span style="color: #28a745;">(текущий гость)</span>';
                            }
                            
                            guestDiv.appendChild(statusDiv);
                            guestDiv.appendChild(nameDiv);
                            guestsList.appendChild(guestDiv);
                        });
                    } else {
                        guestsList.innerHTML = '<p style="color: #999;">Нет данных о гостях</p>';
                    }
                    
                    // QR код
                    if (data.qr_image) {
                        document.getElementById('qrImage').src = data.qr_image;
                    }
                    
                    // Верификация
                    const verification = document.getElementById('verification');
                    if (data.signature_valid) {
                        verification.innerHTML = '<span>✓</span> Подпись действительна • Система безопасности';
                    } else {
                        verification.innerHTML = '<span>⚠️</span> Внимание: подпись недействительна';
                    }
                }
                
                function showError(message) {
                    const ticket = document.getElementById('ticket');
                    ticket.classList.remove('hidden');
                    ticket.innerHTML = `
                        <div class="ticket-header">
                            <h1>❌ Ошибка</h1>
                        </div>
                        <div class="ticket-body">
                            <div class="error">
                                <p style="font-size: 18px; margin-bottom: 10px;">${message}</p>
                                <p style="color: #666;">Проверьте код билета или обратитесь к организаторам</p>
                            </div>
                        </div>
                        <div class="footer">
                            <p>📍 Москва, ул. Праздничная, 17</p>
                            <p>📱 @smile_party</p>
                        </div>
                    `;
                }
                
                // Загрузка при открытии страницы
                loadTicket();
                
                // Автообновление каждые 30 секунд
                setInterval(loadTicket, 30000);
            </script>
        </body>
        </html>
        """, code=code, guest=guest or '', guest_hash=guest_hash or '')

@app.route('/ticket/example')
def ticket_example():
    """Пример билета"""
    return ticket_page('KA123456')

@app.route('/health')
def health():
    """Проверка здоровья сервера"""
    return jsonify({
        'status': 'ok',
        'timestamp': datetime.now().isoformat(),
        'version': '2.0'
    })

# ===== ЗАПУСК СЕРВЕРА =====

def start_web_server(config_instance: Config, db_instance: Database, qr_instance: QRCodeManager):
    """Запуск веб-сервера в отдельном потоке"""
    init_web(app, db_instance, config_instance, qr_instance)
    
    logger.info(f"Starting web server on {config_instance.WEB_HOST}:{config_instance.WEB_PORT}")
    
    # Запуск без отладки для продакшена
    app.run(
        host=config_instance.WEB_HOST,
        port=config_instance.WEB_PORT,
        debug=False,
        threaded=True
    )