#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Модуль для работы с QR-кодами
Генерация, сканирование, валидация
"""

import qrcode
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles.moduledrawers import RoundedModuleDrawer, CircleModuleDrawer
from qrcode.image.styles.colormasks import SolidFillColorMask
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
import io
import os
import time
import hashlib
import hmac
import base64
import logging
from typing import Dict, Optional, Tuple
from collections import defaultdict
import threading
import numpy as np

# Для сканирования
try:
    import cv2
    from pyzbar.pyzbar import decode
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

# Для кэширования
try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

logger = logging.getLogger(__name__)

class QRCodeManager:
    """Менеджер QR-кодов"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.stats = defaultdict(int)
        self.stats_lock = threading.Lock()
        self.last_scan = defaultdict(float)
        
        # Кэш в памяти
        self.memory_cache = {}
        self.memory_cache_ttl = {}
        
        # Redis
        self.redis_client = None
        if REDIS_AVAILABLE and config.get('redis_host'):
            try:
                self.redis_client = redis.Redis(
                    host=config['redis_host'],
                    port=config['redis_port'],
                    db=config['redis_db'],
                    password=config.get('redis_password'),
                    decode_responses=False
                )
                self.redis_client.ping()
                logger.info("✅ Redis подключен")
            except Exception as e:
                logger.warning(f"⚠️ Redis недоступен: {e}")
        
        # Директория для кэша
        if self.config.get("enable_qr_caching"):
            os.makedirs(self.config["cache_dir"], exist_ok=True)
            os.makedirs(os.path.join(self.config["cache_dir"], "generated"), exist_ok=True)
    
    def _generate_hmac(self, data: str) -> str:
        """Генерация HMAC подписи"""
        message = data.encode('utf-8')
        signature = hmac.new(
            self.config["secret_key"].encode('utf-8'),
            message,
            hashlib.sha256
        ).hexdigest()[:16]
        return signature
    
    def _verify_hmac(self, data: str, signature: str) -> bool:
        """Проверка HMAC подписи"""
        expected = self._generate_hmac(data)
        return hmac.compare_digest(expected, signature)
    
    def _add_timestamp(self, data: str) -> str:
        """Добавление временной метки"""
        timestamp = int(time.time())
        return f"{data}|{timestamp}"
    
    def _verify_timestamp(self, data: str, max_age: int = None) -> Tuple[bool, str]:
        """Проверка временной метки"""
        if '|' not in data:
            return True, data
        
        try:
            base_data, timestamp_str = data.rsplit('|', 1)
            timestamp = int(timestamp_str)
            current_time = int(time.time())
            
            max_age = max_age or (self.config.get("qr_expiry_days", 30) * 86400)
            
            if current_time - timestamp > max_age:
                return False, base_data
            
            return True, base_data
        except:
            return False, data
    
    def prepare_qr_data(self, order_code: str, ticket_type: str = "standard", guest_name: str = "") -> str:
        """Подготовка данных для QR-кода"""
        base_data = f"SMILE_PARTY:{order_code}:{ticket_type}"
        
        if guest_name:
            guest_hash = hashlib.sha256(guest_name.encode()).hexdigest()[:16]
            base_data += f":{guest_hash}"
        
        base_data = f"V{self.config['version']}:{base_data}"
        data_with_time = self._add_timestamp(base_data)
        signature = self._generate_hmac(data_with_time)
        
        return f"{data_with_time}|{signature}"
    
    def parse_qr_data(self, qr_data: str) -> Dict:
        """Парсинг данных QR-кода"""
        result = {
            "valid": False,
            "code": None,
            "ticket_type": None,
            "guest_hash": None,
            "error": None
        }
        
        try:
            parts = qr_data.split('|')
            if len(parts) < 2:
                result["error"] = "Неверный формат"
                return result
            
            data_part = '|'.join(parts[:-1])
            signature = parts[-1]
            
            # Проверка подписи
            if not self._verify_hmac(data_part, signature):
                result["error"] = "Недействительная подпись"
                return result
            
            # Проверка времени
            time_valid, data_without_time = self._verify_timestamp(data_part)
            if not time_valid:
                result["error"] = "Истек срок действия"
                return result
            
            # Парсинг данных
            main_parts = data_without_time.split(':')
            if len(main_parts) < 3 or main_parts[1] != "SMILE_PARTY":
                result["error"] = "Неверный формат данных"
                return result
            
            code = main_parts[2]
            ticket_type = main_parts[3] if len(main_parts) > 3 else "standard"
            guest_hash = main_parts[4] if len(main_parts) > 4 else ""
            
            result.update({
                "valid": True,
                "code": code,
                "ticket_type": ticket_type,
                "guest_hash": guest_hash,
                "version": main_parts[0]
            })
            
        except Exception as e:
            result["error"] = str(e)
        
        return result
    
    def generate_qr_image(self, data: str, ticket_type: str = "standard", guest_name: str = "") -> bytes:
        """Генерация QR-кода"""
        start_time = time.time()
        
        # Ключ кэша
        cache_key = hashlib.md5(f"{data}_{ticket_type}_{guest_name}".encode()).hexdigest()
        
        # Проверка кэша
        cached = self._get_from_cache(cache_key)
        if cached:
            self.stats["cache_hits"] += 1
            return cached
        
        self.stats["cache_misses"] += 1
        
        try:
            # Выбор стиля
            style = self.config.get("qr_style", "rounded")
            colors = self.config["qr_colors"].get(ticket_type, self.config["qr_colors"]["standard"])
            
            # Настройка модулей
            if style == "rounded":
                module_drawer = RoundedModuleDrawer(radius_ratio=0.5)
            elif style == "circle":
                module_drawer = CircleModuleDrawer()
            else:
                from qrcode.image.styles.moduledrawers import SquareModuleDrawer
                module_drawer = SquareModuleDrawer()
            
            # Цветовая маска
            color_mask = SolidFillColorMask(
                back_color=colors["back"],
                front_color=colors["fill"]
            )
            
            # Создание QR
            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_H,
                box_size=self.config["qr_size"],
                border=4
            )
            
            qr_data = self.prepare_qr_data(data, ticket_type, guest_name)
            qr.add_data(qr_data)
            qr.make(fit=True)
            
            # Генерация изображения
            img = qr.make_image(
                image_factory=StyledPilImage,
                module_drawer=module_drawer,
                color_mask=color_mask
            ).convert('RGB')
            
            # Добавление логотипа
            if self.config.get("logo_path") and os.path.exists(self.config["logo_path"]):
                img = self._add_logo(img)
            
            # Добавление водяного знака
            if self.config.get("enable_watermark"):
                img = self._add_watermark(img, self.config["watermark_text"])
            
            # Конвертация в байты
            img_bytes = self._image_to_bytes(img)
            
            # Сохранение в кэш
            self._save_to_cache(cache_key, img_bytes)
            
            self.stats["qr_generated"] += 1
            self.stats["total_generation_time"] += time.time() - start_time
            
            return img_bytes
            
        except Exception as e:
            logger.error(f"Ошибка генерации QR: {e}")
            self.stats["qr_errors"] += 1
            return self._generate_fallback_qr(data)
    
    def _add_logo(self, img: Image.Image) -> Image.Image:
        """Добавление логотипа"""
        try:
            logo = Image.open(self.config["logo_path"])
            
            if logo.mode != 'RGBA':
                logo = logo.convert('RGBA')
            
            qr_size = img.size[0]
            logo_size = int(qr_size * 0.2)
            
            logo = logo.resize((logo_size, logo_size), Image.Resampling.LANCZOS)
            
            # Маска для круглого логотипа
            mask = Image.new('L', (logo_size, logo_size), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((0, 0, logo_size, logo_size), fill=255)
            
            # Белая подложка
            white_bg = Image.new('RGBA', (logo_size, logo_size), 'white')
            
            # Позиция
            pos = ((qr_size - logo_size) // 2, (qr_size - logo_size) // 2)
            
            # Наложение
            img.paste(white_bg, pos, white_bg)
            img.paste(logo, pos, mask)
            
        except Exception as e:
            logger.error(f"Ошибка добавления логотипа: {e}")
        
        return img
    
    def _add_watermark(self, img: Image.Image, text: str) -> Image.Image:
        """Добавление водяного знака"""
        try:
            watermark = Image.new('RGBA', img.size, (255, 255, 255, 0))
            draw = ImageDraw.Draw(watermark)
            
            try:
                font = ImageFont.truetype("arial.ttf", 20)
            except:
                font = ImageFont.load_default()
            
            width, height = img.size
            
            # Повторяющийся водяной знак
            for x in range(0, width, 150):
                for y in range(0, height, 150):
                    draw.text((x, y), text, fill=(128, 128, 128, 30), font=font)
            
            # Наложение
            img = Image.alpha_composite(img.convert('RGBA'), watermark).convert('RGB')
            
        except Exception as e:
            logger.error(f"Ошибка добавления водяного знака: {e}")
        
        return img
    
    def _image_to_bytes(self, img: Image.Image) -> bytes:
        """Конвертация изображения в байты"""
        img_bytes = io.BytesIO()
        img.save(img_bytes, format='PNG', optimize=True)
        img_bytes.seek(0)
        return img_bytes.getvalue()
    
    def _generate_fallback_qr(self, data: str) -> bytes:
        """Запасной вариант QR-кода"""
        qr = qrcode.QRCode(version=1, box_size=10, border=4)
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        return self._image_to_bytes(img)
    
    def _get_from_cache(self, key: str) -> Optional[bytes]:
        """Получение из кэша"""
        if not self.config.get("enable_qr_caching"):
            return None
        
        # Проверка в памяти
        if key in self.memory_cache:
            if time.time() - self.memory_cache_ttl.get(key, 0) < 3600:
                return self.memory_cache[key]
            else:
                del self.memory_cache[key]
                del self.memory_cache_ttl[key]
        
        # Проверка в Redis
        if self.redis_client:
            try:
                data = self.redis_client.get(f"qr:{key}")
                if data:
                    self.memory_cache[key] = data
                    self.memory_cache_ttl[key] = time.time()
                    return data
            except:
                pass
        
        # Проверка в файловой системе
        cache_path = os.path.join(self.config["cache_dir"], "generated", f"{key}.png")
        if os.path.exists(cache_path):
            if time.time() - os.path.getmtime(cache_path) < self.config["cache_ttl"]:
                with open(cache_path, 'rb') as f:
                    data = f.read()
                self.memory_cache[key] = data
                self.memory_cache_ttl[key] = time.time()
                return data
        
        return None
    
    def _save_to_cache(self, key: str, data: bytes):
        """Сохранение в кэш"""
        if not self.config.get("enable_qr_caching"):
            return
        
        # В память
        self.memory_cache[key] = data
        self.memory_cache_ttl[key] = time.time()
        
        # В Redis
        if self.redis_client:
            try:
                self.redis_client.setex(
                    f"qr:{key}",
                    self.config["cache_ttl"],
                    data
                )
            except:
                pass
        
        # В файл
        try:
            cache_path = os.path.join(self.config["cache_dir"], "generated", f"{key}.png")
            with open(cache_path, 'wb') as f:
                f.write(data)
        except Exception as e:
            logger.error(f"Ошибка сохранения в кэш: {e}")
    
    def scan_qr_image(self, image_bytes: bytes) -> Dict:
        """Сканирование QR-кода"""
        start_time = time.time()
        
        result = {
            "success": False,
            "data": None,
            "parsed": None,
            "error": None,
            "scan_time": 0
        }
        
        if not CV2_AVAILABLE:
            result["error"] = "OpenCV не установлен"
            return result
        
        try:
            # Чтение изображения
            nparr = np.frombuffer(image_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if img is None:
                result["error"] = "Не удалось прочитать изображение"
                return result
            
            # Улучшение изображения
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            
            # Несколько методов распознавания
            qr_data = None
            
            # Метод 1: pyzbar
            try:
                decoded = decode(gray)
                if decoded:
                    qr_data = decoded[0].data.decode('utf-8')
            except:
                pass
            
            # Метод 2: OpenCV детектор
            if not qr_data:
                detector = cv2.QRCodeDetector()
                data, points, _ = detector.detectAndDecode(gray)
                if data:
                    qr_data = data
            
            if qr_data:
                result["success"] = True
                result["data"] = qr_data
                result["parsed"] = self.parse_qr_data(qr_data)
                
                self.stats["qr_scanned"] += 1
            else:
                result["error"] = "QR-код не найден"
                self.stats["scan_failures"] += 1
            
            result["scan_time"] = time.time() - start_time
            
        except Exception as e:
            result["error"] = str(e)
            self.stats["scan_errors"] += 1
        
        return result
    
    def check_rate_limit(self, scanner_id: int, code: str) -> Tuple[bool, int]:
        """Проверка лимита сканирований"""
        key = f"{scanner_id}:{code}"
        now = time.time()
        
        if key in self.last_scan:
            diff = now - self.last_scan[key]
            if diff < self.config["scan_timeout"]:
                return False, int(self.config["scan_timeout"] - diff)
        
        self.last_scan[key] = now
        return True, 0
    
    def get_stats(self) -> Dict:
        """Статистика"""
        with self.stats_lock:
            stats = dict(self.stats)
            
            total_cache = stats.get("cache_hits", 0) + stats.get("cache_misses", 0)
            stats["cache_hit_rate"] = (stats.get("cache_hits", 0) / max(total_cache, 1)) * 100
            
            if stats.get("qr_generated", 0) > 0:
                stats["avg_generation_time"] = stats.get("total_generation_time", 0) / stats.get("qr_generated", 1)
            
            return stats
    
    def clear_cache(self) -> int:
        """Очистка кэша"""
        cleared = 0
        
        # Очистка памяти
        self.memory_cache.clear()
        self.memory_cache_ttl.clear()
        cleared += 1
        
        # Очистка Redis
        if self.redis_client:
            try:
                self.redis_client.flushdb()
                cleared += 1
            except:
                pass
        
        # Очистка файлов
        cache_dir = os.path.join(self.config["cache_dir"], "generated")
        if os.path.exists(cache_dir):
            for f in os.listdir(cache_dir):
                try:
                    os.remove(os.path.join(cache_dir, f))
                    cleared += 1
                except:
                    pass
        
        logger.info(f"🧹 Очищено {cleared} элементов кэша")
        return cleared