#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import asyncio
import sqlite3
import json
import os
import sys
import shutil
import subprocess
import logging
import zipfile
import random
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, types, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton,
    BotCommand, FSInputFile, ReplyKeyboardRemove
)
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.enums import ParseMode, ChatAction
from aiogram.utils.keyboard import ReplyKeyboardBuilder
from aiogram.utils.media_group import MediaGroupBuilder
from aiogram.client.default import DefaultBotProperties

# ==================== ЛОГИРОВАНИЕ ====================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==================== КОНФИГ ====================
IS_MIRROR_MODE = '--mirror' in sys.argv

SHARED_DB_PATH = '/app/data/westvideo.db'
os.makedirs(os.path.dirname(SHARED_DB_PATH), exist_ok=True)

MEDIA_DIR = '/app/media'
MIRRORS_DIR = '/app/mirrors'
BACKUP_DIR = '/app/data/backups'

for path in [MEDIA_DIR, MIRRORS_DIR, BACKUP_DIR,
             f'{MEDIA_DIR}/menu', f'{MEDIA_DIR}/content/video',
             f'{MEDIA_DIR}/content/photo', f'{MEDIA_DIR}/content/video_vip',
             f'{MEDIA_DIR}/content/photo_vip', f'{MEDIA_DIR}/products']:
    os.makedirs(path, exist_ok=True)

if IS_MIRROR_MODE:
    BOT_FOLDER = os.path.dirname(__file__)
    with open(os.path.join(BOT_FOLDER, 'token.txt'), 'r') as f:
        BOT_TOKEN = f.read().strip()
    CONFIG_FILE = os.path.join(BOT_FOLDER, 'config.py')
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            exec(f.read())
    else:
        REQUIRED_CHANNEL = "solomka_market"
        ADMIN_ID = 5751229229
else:
    BOT_TOKEN = "8742194795:AAGkI_m5EXg2VTN4jQVEiccTs0NPNy-KVQM"
    ADMIN_ID = 5751229229
    REQUIRED_CHANNEL = "solomka_market"

SUPPORT_USERNAME = "solomka_legends"
MIRROR_REWARD = 10
MIRROR_LIMIT = 3
TIKTOK_REWARD = 15

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

subscription_cache = {}
temp_admin_sessions = {}
user_languages = {}
anti_bot_states = {}

ANTI_BOT_EMOJIS = ["💎", "♥️", "🔞", "⭐", "📸", "🎥", "👑", "💰"]

# ==================== БАЗА ДАННЫХ ====================
def get_db():
    return sqlite3.connect(SHARED_DB_PATH, check_same_thread=False)

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, username TEXT, display_name TEXT,
        diamonds INTEGER DEFAULT 0, is_premium INTEGER DEFAULT 0,
        last_bonus TIMESTAMP, vip_watch_count INTEGER DEFAULT 0,
        vip_watch_date TIMESTAMP, is_banned INTEGER DEFAULT 0,
        ban_until TIMESTAMP, ban_reason TEXT,
        referrer_id INTEGER, total_referrals INTEGER DEFAULT 0,
        language TEXT DEFAULT 'ru', passed_antibot INTEGER DEFAULT 0
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS content (
        id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, file_path TEXT,
        is_vip INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS purchases (
        user_id INTEGER, content_id INTEGER, content_type TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS pending_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, diamonds INTEGER,
        status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        photo_file_id TEXT, payment_type TEXT
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS support_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, message TEXT,
        is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS promo_codes (
        code TEXT PRIMARY KEY, diamonds INTEGER, uses_left INTEGER,
        expires TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS promo_activations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, promo_code TEXT,
        activated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS screenshot_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, screenshots TEXT,
        status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS user_tasks (
        user_id INTEGER, task_type TEXT, completed_at TIMESTAMP,
        UNIQUE(user_id, task_type, completed_at)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS mirrors (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_username TEXT UNIQUE,
        bot_token TEXT, owner_id INTEGER, is_active INTEGER DEFAULT 1,
        is_master INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY, name TEXT, description TEXT,
        price_rub INTEGER DEFAULT 0, price_stars INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS product_content (
        id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
        file_path TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS product_purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_id INTEGER,
        status TEXT DEFAULT 'pending', payment_method TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS channel_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
        status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, referrer_id INTEGER,
        referred_id INTEGER UNIQUE, reward_given INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS localization (
        key TEXT PRIMARY KEY, ru TEXT, en TEXT
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS antibot_fails (
        user_id INTEGER PRIMARY KEY, fail_count INTEGER DEFAULT 0,
        last_fail TIMESTAMP, banned_until TIMESTAMP
    )''')
    
    c.execute("SELECT COUNT(*) FROM mirrors WHERE is_master=1")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO mirrors (bot_username, bot_token, is_master, owner_id) VALUES (?, ?, 1, ?)",
                  ("main_bot", BOT_TOKEN, ADMIN_ID))
    
    for pid, name, desc in [(1, '🍼 ДЕТСКОЕ', ''), (2, '♥️ 0-8 ЛЕТ', ''), (3, '🔞 10-18 ЛЕТ', ''), (4, '🌟 ОБЩИЙ ПАК', '')]:
        c.execute("INSERT OR IGNORE INTO products (id, name, description) VALUES (?, ?, ?)", (pid, name, desc))
    
    defaults = [
        ('price_10', '50'), ('price_20', '90'), ('price_30', '130'), ('price_40', '170'),
        ('price_50', '200'), ('price_100', '350'), ('premium_price', '499'),
        ('private_channel_price', '299'), ('private_channel_link', ''),
        ('admin_password', '42304230aA'), ('card_number', '1234 5678 9012 3456'),
        ('card_holder', 'John Doe'), ('subscription_check_enabled', '0'),
        ('subscription_channel', REQUIRED_CHANNEL), ('referral_reward', '1')
    ]
    for k, v in defaults:
        c.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (k, v))
    
    loc_defaults = [
        ('main_menu', '🏠 ГЛАВНОЕ МЕНЮ', '🏠 MAIN MENU'),
        ('watch_photo', '📸 Смотреть фото', '📸 Watch photo'),
        ('watch_video', '🎥 Смотреть видео', '🎥 Watch video'),
        ('vip_content', '👑 VIP контент', '👑 VIP content'),
        ('profile', '👤 Профиль', '👤 Profile'),
        ('buy_diamonds', '💎 Купить алмазы', '💎 Buy diamonds'),
        ('premium', '⭐ Premium подписка', '⭐ Premium'),
        ('private_channel', '🔒 Приватный канал', '🔒 Private channel'),
        ('promo', '🎁 Промокод', '🎁 Promo code'),
        ('earn', '💰 Заработать', '💰 Earn'),
        ('create_bot', '🤖 Создать бота', '🤖 Create bot'),
        ('categories', '📋 Категории', '📋 Categories'),
        ('tiktok', '📸 Задание TikTok', '📸 TikTok task'),
        ('support', '❓ Поддержка', '❓ Support'),
        ('my_mirrors', '🪞 Мои зеркала', '🪞 My mirrors'),
        ('change_lang', '🌐 Сменить язык', '🌐 Change language')
    ]
    for k, ru, en in loc_defaults:
        c.execute("INSERT OR IGNORE INTO localization VALUES (?, ?, ?)", (k, ru, en))
    
    conn.commit()
    conn.close()
    logger.info("✅ База данных инициализирована")

init_db()

# ==================== ХЕЛПЕРЫ ====================
def get_setting(key, as_int=False):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    r = c.fetchone()
    conn.close()
    if not r: return None
    return int(r[0]) if as_int else r[0]

def set_setting(key, val):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, str(val)))
    conn.commit()
    conn.close()

def get_diamonds(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT diamonds FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r[0] if r else 0

def update_diamonds(uid, amt):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (uid,))
    c.execute("UPDATE users SET diamonds = diamonds + ? WHERE user_id=?", (amt, uid))
    conn.commit()
    conn.close()

def is_premium(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT is_premium FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r and r[0] == 1

def set_premium(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET is_premium = 1 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def is_banned(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT is_banned, ban_until FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    if r and r[0] == 1:
        if r[1] and datetime.fromisoformat(r[1]) > datetime.now():
            return True
        else:
            c.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (uid,))
            conn.commit()
    conn.close()
    return False

def ban_user(uid, days, reason):
    ban_until = None if days == 0 else (datetime.now() + timedelta(days=days)).isoformat()
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET is_banned=1, ban_until=?, ban_reason=? WHERE user_id=?", (ban_until, reason, uid))
    conn.commit()
    conn.close()

def unban_user(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def can_get_daily_bonus(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT last_bonus FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    if not r or not r[0]: return True
    return datetime.now() - datetime.fromisoformat(r[0]) > timedelta(days=1)

def set_daily_bonus(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET last_bonus = ? WHERE user_id=?", (datetime.now().isoformat(), uid))
    conn.commit()
    conn.close()

def can_watch_vip(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT vip_watch_date, vip_watch_count FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    if not r or not r[0]: return 5
    last = datetime.fromisoformat(r[0])
    if datetime.now() - last > timedelta(days=1): return 5
    return 5 - (r[1] or 0)

def increment_vip_watch(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT vip_watch_date FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    if not r or not r[0] or datetime.now() - datetime.fromisoformat(r[0]) > timedelta(days=1):
        c.execute("UPDATE users SET vip_watch_count = 1, vip_watch_date = ? WHERE user_id=?", (datetime.now().isoformat(), uid))
    else:
        c.execute("UPDATE users SET vip_watch_count = vip_watch_count + 1 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def get_unwatched(uid, ctype, vip=False):
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT id, file_path FROM content 
                 WHERE type=? AND is_vip=? 
                 AND id NOT IN (SELECT content_id FROM purchases WHERE user_id=? AND content_type=?) 
                 ORDER BY RANDOM() LIMIT 1""",
              (ctype, 1 if vip else 0, uid, ctype))
    rows = c.fetchall()
    conn.close()
    return rows

def mark_purchased(uid, cid, ctype):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO purchases (user_id, content_id, content_type) VALUES (?, ?, ?)", (uid, cid, ctype))
    conn.commit()
    conn.close()

def is_admin(uid):
    if uid == ADMIN_ID: return True
    return uid in temp_admin_sessions and temp_admin_sessions[uid] > datetime.now()

def add_temp_admin(uid):
    temp_admin_sessions[uid] = datetime.now() + timedelta(hours=24)

def get_mirrors():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, bot_username, bot_token, owner_id, is_master FROM mirrors WHERE is_active=1").fetchall()
    conn.close()
    return rows

def can_create_mirror(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM mirrors WHERE owner_id=? AND date(created_at)=date('now')", (uid,))
    cnt = c.fetchone()[0]
    conn.close()
    return cnt < MIRROR_LIMIT

def register_mirror(username, token, owner):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO mirrors (bot_username, bot_token, owner_id) VALUES (?, ?, ?)", (username, token, owner))
    conn.commit()
    conn.close()

def has_pending_tiktok(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM screenshot_tasks WHERE user_id=? AND status='pending'", (uid,))
    r = c.fetchone()
    conn.close()
    return r is not None

def can_do_tiktok(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT completed_at FROM user_tasks WHERE user_id=? AND task_type='tiktok' AND date(completed_at)=date('now')", (uid,))
    r = c.fetchone()
    conn.close()
    return r is None

def save_tiktok_task(uid, screenshots):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO screenshot_tasks (user_id, screenshots) VALUES (?, ?)", (uid, json.dumps(screenshots)))
    conn.commit()
    conn.close()

def get_pending_tiktok():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, user_id, screenshots, created_at FROM screenshot_tasks WHERE status='pending'").fetchall()
    conn.close()
    return rows

def approve_tiktok(tid, uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE screenshot_tasks SET status='approved' WHERE id=?", (tid,))
    c.execute("UPDATE users SET diamonds = diamonds + ? WHERE user_id=?", (TIKTOK_REWARD, uid))
    c.execute("INSERT INTO user_tasks (user_id, task_type, completed_at) VALUES (?, 'tiktok', ?)", (uid, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def reject_tiktok(tid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE screenshot_tasks SET status='rejected' WHERE id=?", (tid,))
    conn.commit()
    conn.close()

def is_sub_check_enabled():
    return get_setting('subscription_check_enabled', as_int=True) == 1

def get_sub_channel():
    return get_setting('subscription_channel') or REQUIRED_CHANNEL

async def is_subscribed(uid, channel):
    try:
        member = await bot.get_chat_member(f"@{channel}", uid)
        return member.status in ['member', 'administrator', 'creator']
    except:
        return False

def get_lang(uid):
    if uid in user_languages: return user_languages[uid]
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT language FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    lang = r[0] if r else 'ru'
    user_languages[uid] = lang
    return lang

def set_lang(uid, lang):
    user_languages[uid] = lang
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET language=? WHERE user_id=?", (lang, uid))
    conn.commit()
    conn.close()

def loc(key, uid):
    lang = get_lang(uid)
    conn = get_db()
    c = conn.cursor()
    c.execute(f"SELECT {lang} FROM localization WHERE key=?", (key,))
    r = c.fetchone()
    conn.close()
    return r[0] if r else key

def has_passed_antibot(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT passed_antibot FROM users WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r and r[0] == 1

def set_passed_antibot(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET passed_antibot = 1 WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def is_antibot_banned(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT banned_until FROM antibot_fails WHERE user_id=?", (uid,))
    r = c.fetchone()
    if r and r[0] and datetime.fromisoformat(r[0]) > datetime.now():
        return True
    conn.close()
    return False

def get_antibot_fails(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT fail_count FROM antibot_fails WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r[0] if r else 0

def reset_antibot_fails(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM antibot_fails WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()

def increment_antibot_fail(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO antibot_fails (user_id, fail_count, last_fail) VALUES (?, 1, ?) "
              "ON CONFLICT(user_id) DO UPDATE SET fail_count = fail_count + 1, last_fail = ?",
              (uid, datetime.now().isoformat(), datetime.now().isoformat()))
    c.execute("SELECT fail_count FROM antibot_fails WHERE user_id=?", (uid,))
    fails = c.fetchone()[0]
    if fails >= 3:
        ban_until = (datetime.now() + timedelta(hours=1)).isoformat()
        c.execute("UPDATE antibot_fails SET banned_until = ? WHERE user_id=?", (ban_until, uid))
    conn.commit()
    conn.close()
    return fails

def get_products():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, name, description, price_rub, price_stars, is_active FROM products").fetchall()
    conn.close()
    return rows

def get_product_content(pid):
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT file_path FROM product_content WHERE product_id=?", (pid,)).fetchall()
    conn.close()
    return rows

def add_product_content(pid, path):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO product_content (product_id, file_path) VALUES (?, ?)", (pid, path))
    conn.commit()
    conn.close()

def clear_product_content(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM product_content WHERE product_id=?", (pid,))
    conn.commit()
    conn.close()

def set_product_price(pid, rub, stars):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE products SET price_rub=?, price_stars=? WHERE id=?", (rub, stars, pid))
    conn.commit()
    conn.close()

def add_product_purchase(uid, pid, method):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO product_purchases (user_id, product_id, payment_method) VALUES (?, ?, ?)", (uid, pid, method))
    conn.commit()
    return c.lastrowid

def get_pending_product_purchases():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, user_id, product_id, payment_method, created_at FROM product_purchases WHERE status='pending'").fetchall()
    conn.close()
    return rows

def approve_product_purchase(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE product_purchases SET status='approved' WHERE id=?", (pid,))
    conn.commit()
    conn.close()

def reject_product_purchase(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE product_purchases SET status='rejected' WHERE id=?", (pid,))
    conn.commit()
    conn.close()

def add_channel_request(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO channel_requests (user_id) VALUES (?)", (uid,))
    conn.commit()
    conn.close()

def get_channel_requests():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, user_id, created_at FROM channel_requests WHERE status='pending'").fetchall()
    conn.close()
    return rows

def approve_channel_request(rid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE channel_requests SET status='approved' WHERE id=?", (rid,))
    conn.commit()
    conn.close()

def get_all_users():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT user_id, username, display_name, diamonds, is_banned FROM users").fetchall()
    conn.close()
    return rows

def get_user_by_id(uid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT user_id, username, display_name, diamonds, is_banned, is_premium FROM users WHERE user_id=?", (uid,))
    row = c.fetchone()
    conn.close()
    return row

def search_users(q):
    conn = get_db()
    c = conn.cursor()
    if q.isdigit():
        c.execute("SELECT user_id, username, display_name, diamonds, is_banned, is_premium FROM users WHERE user_id=?", (int(q),))
    else:
        c.execute("SELECT user_id, username, display_name, diamonds, is_banned, is_premium FROM users WHERE username LIKE ? OR display_name LIKE ?",
                  (f"%{q.lstrip('@')}%", f"%{q.lstrip('@')}%"))
    rows = c.fetchmany(5)
    conn.close()
    return rows

def add_promo(code, diamonds, uses, expires):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO promo_codes (code, diamonds, uses_left, expires) VALUES (?, ?, ?, ?)", (code, diamonds, uses, expires))
    conn.commit()
    conn.close()

def get_promo(code):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT diamonds, uses_left, expires FROM promo_codes WHERE code=?", (code,))
    r = c.fetchone()
    conn.close()
    return r

def use_promo(code):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE promo_codes SET uses_left = uses_left - 1 WHERE code=?", (code,))
    conn.commit()
    conn.close()

def add_promo_activation(uid, code):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO promo_activations (user_id, promo_code) VALUES (?, ?)", (uid, code))
    conn.commit()
    conn.close()

def has_activated_promo(uid, code):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM promo_activations WHERE user_id=? AND promo_code=?", (uid, code))
    r = c.fetchone()[0]
    conn.close()
    return r > 0

def add_pending_payment(uid, diamonds, photo_id, ptype):
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO pending_payments (user_id, diamonds, photo_file_id, payment_type) VALUES (?, ?, ?, ?)",
              (uid, diamonds, photo_id, ptype))
    conn.commit()
    conn.close()

def get_pending_payments():
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, user_id, diamonds, photo_file_id, payment_type FROM pending_payments WHERE status='pending'").fetchall()
    conn.close()
    return rows

def approve_payment(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE pending_payments SET status='approved' WHERE id=?", (pid,))
    conn.commit()
    conn.close()

def reject_payment(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE pending_payments SET status='rejected' WHERE id=?", (pid,))
    conn.commit()
    conn.close()

def get_payment_info(pid):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT user_id, diamonds, payment_type FROM pending_payments WHERE id=?", (pid,))
    r = c.fetchone()
    conn.close()
    return r

# ==================== ЗЕРКАЛА ====================
async def start_mirror(token, username):
    folder = f'{MIRRORS_DIR}/{username}'
    os.makedirs(folder, exist_ok=True)
    with open(f'{folder}/token.txt', 'w') as f: f.write(token)
    with open(f'{folder}/config.py', 'w') as f: f.write(f'REQUIRED_CHANNEL = "{REQUIRED_CHANNEL}"\nADMIN_ID = {ADMIN_ID}')
    shutil.copy(__file__, f'{folder}/bot.py')
    env = os.environ.copy()
    env['SHARED_DB_PATH'] = SHARED_DB_PATH
    subprocess.Popen(['python3', f'{folder}/bot.py', '--mirror'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=folder, env=env, start_new_session=True)
    logger.info(f"🪞 Зеркало @{username} запущено")

async def stop_mirror(username):
    try:
        r = subprocess.run(['pgrep', '-f', f'bot.py --mirror.*{username}'], capture_output=True, text=True)
        for pid in r.stdout.strip().split():
            if pid: os.kill(int(pid), 15)
    except: pass

async def start_all_mirrors():
    for mid, username, token, oid, master in get_mirrors():
        if not master:
            try: await start_mirror(token, username)
            except Exception as e: logger.error(f"Mirror @{username} error: {e}")

def delete_mirror(mid):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM mirrors WHERE id=?", (mid,))
    conn.commit()
    conn.close()

# ==================== СКАЧИВАНИЕ МЕДИА ====================
async def download_media(file_id, file_type, vip=False, menu_key=None, product_id=None):
    file_info = await bot.get_file(file_id)
    ext = 'mp4' if file_type == 'video' else 'jpg'
    if menu_key:
        folder = f'{MEDIA_DIR}/menu'
        fname = f'{folder}/{menu_key}.{ext}'
    elif product_id:
        folder = f'{MEDIA_DIR}/products/{product_id}'
        os.makedirs(folder, exist_ok=True)
        fname = f'{folder}/{datetime.now().strftime("%Y%m%d_%H%M%S")}.{ext}'
    else:
        sub = 'video_vip' if (file_type=='video' and vip) else 'video' if file_type=='video' else 'photo_vip' if vip else 'photo'
        folder = f'{MEDIA_DIR}/content/{sub}'
        fname = f'{folder}/{datetime.now().strftime("%Y%m%d_%H%M%S")}.{ext}'
    await bot.download_file(file_info.file_path, fname)
    return fname

# ==================== КЛАВИАТУРЫ ====================
def get_main_kb(uid):
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text=loc('watch_photo', uid)), KeyboardButton(text=loc('watch_video', uid)))
    builder.row(KeyboardButton(text=loc('vip_content', uid)), KeyboardButton(text=loc('premium', uid)))
    builder.row(KeyboardButton(text=loc('buy_diamonds', uid)), KeyboardButton(text=loc('promo', uid)))
    builder.row(KeyboardButton(text=loc('private_channel', uid)), KeyboardButton(text=loc('support', uid)))
    builder.row(KeyboardButton(text=loc('profile', uid)), KeyboardButton(text=loc('earn', uid)))
    builder.row(KeyboardButton(text=loc('tiktok', uid)), KeyboardButton(text=loc('create_bot', uid)))
    builder.row(KeyboardButton(text=loc('categories', uid)))
    if is_admin(uid): builder.row(KeyboardButton(text="👑 Админ панель"))
    builder.row(KeyboardButton(text=loc('my_mirrors', uid)), KeyboardButton(text=loc('change_lang', uid)))
    builder.row(KeyboardButton(text="🏠 Главное меню"), KeyboardButton(text="🔄 Обновить"))
    builder.row(KeyboardButton(text="❌ Отмена"))
    return builder.as_markup(resize_keyboard=True)

def get_admin_kb():
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="➕ Добавить видео"), KeyboardButton(text="➕ Добавить VIP видео"))
    builder.row(KeyboardButton(text="➕ Добавить фото"), KeyboardButton(text="➕ Добавить VIP фото"))
    builder.row(KeyboardButton(text="💰 Изменить цены"), KeyboardButton(text="💳 Реквизиты"))
    builder.row(KeyboardButton(text="💰 Запросы на оплату"), KeyboardButton(text="💎 Выдать алмазы"))
    builder.row(KeyboardButton(text="⭐ Выдать Premium"), KeyboardButton(text="🔒 Приватный канал (админ)"))
    builder.row(KeyboardButton(text="🖼️ Сменить медиа"), KeyboardButton(text="📨 Рассылка"))
    builder.row(KeyboardButton(text="👥 Все пользователи"), KeyboardButton(text="🔍 Поиск пользователя"))
    builder.row(KeyboardButton(text="📊 Статистика"), KeyboardButton(text="🎁 Промокоды (админ)"))
    builder.row(KeyboardButton(text="📩 Сообщения"), KeyboardButton(text="📸 Проверить задания"))
    builder.row(KeyboardButton(text="🪞 Все зеркала"), KeyboardButton(text="🔘 Проверка подписки"))
    builder.row(KeyboardButton(text="🛒 Управление магазином"), KeyboardButton(text="💾 Бэкап"))
    builder.row(KeyboardButton(text="🏠 Главное меню"), KeyboardButton(text="❌ Отмена"))
    return builder.as_markup(resize_keyboard=True)

def get_cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)

# ==================== АНТИ-БОТ ПРОВЕРКА ====================
def get_antibot_kb(correct_emoji):
    builder = ReplyKeyboardBuilder()
    emojis = random.sample(ANTI_BOT_EMOJIS, 4)
    if correct_emoji not in emojis:
        emojis[random.randint(0, 3)] = correct_emoji
    random.shuffle(emojis)
    builder.row(*[KeyboardButton(text=e) for e in emojis[:4]])
    builder.row(*[KeyboardButton(text=e) for e in emojis[4:]])
    builder.row(KeyboardButton(text="❌ Отмена"))
    return builder.as_markup(resize_keyboard=True), correct_emoji

# ==================== STATES ====================
class AntiBot(StatesGroup):
    waiting = State()
    target_emoji = State()

class AddContent(StatesGroup): waiting = State()
class AdminAuth(StatesGroup): waiting = State()
class GiveDiamonds(StatesGroup): waiting = State()
class GivePremium(StatesGroup): waiting = State()
class Broadcast(StatesGroup): waiting = State()
class CreatePromo(StatesGroup): code=State(); diamonds=State(); uses=State(); days=State()
class ActivatePromo(StatesGroup): waiting = State()
class SupportMsg(StatesGroup): waiting = State()
class TikTokTask(StatesGroup): waiting = State()
class CreateMirror(StatesGroup): waiting = State()
class SearchUser(StatesGroup): waiting = State()
class PaymentPhoto(StatesGroup): waiting = State()
class ChangePrice(StatesGroup): type=State(); val=State()
class ChangeCard(StatesGroup): num=State(); holder=State()
class ChangeMedia(StatesGroup): waiting = State()
class PrivateChannelPrice(StatesGroup): waiting = State()
class PrivateChannelLink(StatesGroup): waiting = State()
class AddProductContent(StatesGroup): waiting_product=State(); waiting_file=State()
class SetProductPrice(StatesGroup): waiting_product=State(); waiting_rub=State(); waiting_stars=State()
class BanUserState(StatesGroup): waiting_id=State(); waiting_days=State(); waiting_reason=State()

# ==================== ПРОВЕРКА ПОДПИСКИ ====================
async def check_sub(message: types.Message):
    if not is_sub_check_enabled(): return True
    uid = message.from_user.id
    if uid in subscription_cache and subscription_cache[uid]: return True
    if await is_subscribed(uid, get_sub_channel()):
        subscription_cache[uid] = True
        return True
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 ПОДПИСАТЬСЯ", url=f"https://t.me/{get_sub_channel()}")],
        [InlineKeyboardButton(text="✅ ПРОВЕРИТЬ", callback_data="check_sub")]
    ])
    await message.answer(f"🔒 ПОДПИШИТЕСЬ: @{get_sub_channel()}", reply_markup=kb)
    return False

@dp.callback_query(F.data == "check_sub")
async def sub_callback(callback: types.CallbackQuery):
    if await is_subscribed(callback.from_user.id, get_sub_channel()):
        subscription_cache[callback.from_user.id] = True
        await callback.answer("✅ Подписка подтверждена!")
        await callback.message.delete()
        await send_main(callback.message)
    else:
        await callback.answer("❌ Не подписаны!", show_alert=True)

async def send_main(message: types.Message):
    uid = message.from_user.id
    text = f"{loc('main_menu', uid)}\n\n💎 {get_diamonds(uid)}\n⭐ Premium: {'✅' if is_premium(uid) else '❌'}"
    await message.answer(text, reply_markup=get_main_kb(uid))

# ==================== СТАРТ ====================
@dp.message(CommandStart())
async def start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    
    args = message.text.split()
    if len(args) > 1 and args[1].startswith('ref_'):
        try:
            ref = int(args[1].replace('ref_', ''))
            if ref != uid:
                conn = get_db()
                c = conn.cursor()
                c.execute("SELECT referrer_id FROM users WHERE user_id=?", (uid,))
                if not c.fetchone():
                    c.execute("UPDATE users SET referrer_id=? WHERE user_id=?", (ref, uid))
                    c.execute("INSERT OR IGNORE INTO referrals (referrer_id, referred_id) VALUES (?, ?)", (ref, uid))
                    conn.commit()
                    reward = get_setting('referral_reward', as_int=True) or 1
                    update_diamonds(ref, reward)
                    c.execute("UPDATE users SET total_referrals = COALESCE(total_referrals,0)+1 WHERE user_id=?", (ref,))
                    conn.commit()
                    await bot.send_message(ref, f"🎉 +{reward}💎 за реферала!")
                conn.close()
        except: pass
    
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, username, display_name) VALUES (?, ?, ?)",
              (uid, message.from_user.username or 'нет', message.from_user.first_name))
    conn.commit()
    conn.close()
    
    if is_banned(uid):
        await message.answer("❌ ВЫ ЗАБАНЕНЫ!")
        return
    
    if is_antibot_banned(uid):
        await message.answer("🚫 ВЫ ВРЕМЕННО ЗАБЛОКИРОВАНЫ ЗА ПОДОЗРИТЕЛЬНУЮ АКТИВНОСТЬ. ПОПРОБУЙТЕ ПОЗЖЕ.")
        return
    
    if not has_passed_antibot(uid):
        kb, correct = get_antibot_kb(random.choice(ANTI_BOT_EMOJIS))
        await state.update_data(target=correct)
        await state.set_state(AntiBot.waiting)
        await message.answer(
            f"🤖 ПРОВЕРКА НА БОТА\n\nНажми на кнопку: {correct}",
            reply_markup=kb
        )
        return
    
    if not await check_sub(message):
        return
    
    await send_main(message)

@dp.message(AntiBot.waiting)
async def antibot_check(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    data = await state.get_data()
    target = data.get('target')
    
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("👋 До свидания!", reply_markup=ReplyKeyboardRemove())
        return
    
    if message.text == target:
        set_passed_antibot(uid)
        reset_antibot_fails(uid)
        await state.clear()
        await message.answer("✅ Проверка пройдена!")
        if not await check_sub(message):
            return
        await send_main(message)
    else:
        fails = increment_antibot_fail(uid)
        remaining = 3 - fails
        if fails >= 3:
            await state.clear()
            await message.answer("🚫 ВЫ ЗАБЛОКИРОВАНЫ НА 1 ЧАС ЗА ПОДОЗРИТЕЛЬНУЮ АКТИВНОСТЬ.", reply_markup=ReplyKeyboardRemove())
        else:
            kb, new_target = get_antibot_kb(random.choice(ANTI_BOT_EMOJIS))
            await state.update_data(target=new_target)
            await message.answer(
                f"❌ НЕВЕРНО! ОСТАЛОСЬ ПОПЫТОК: {remaining}\n\nНажми на кнопку: {new_target}",
                reply_markup=kb
            )

@dp.message(F.text.in_(["🏠 Главное меню", "❌ Отмена"]))
async def main_menu(message: types.Message, state: FSMContext):
    await state.clear()
    if not await check_sub(message): return
    await send_main(message)

@dp.message(F.text == "🔄 Обновить")
async def refresh(message: types.Message):
    subscription_cache.pop(message.from_user.id, None)
    if not await check_sub(message): return
    await send_main(message)

# ==================== КОНТЕНТ ====================
@dp.message(F.text.in_(["📸 Смотреть фото", "📸 Watch photo"]))
async def watch_photo(message: types.Message):
    if not await check_sub(message): return
    uid = message.from_user.id
    if get_diamonds(uid) < 1: return await message.answer("❌ 1💎 нужно")
    photos = get_unwatched(uid, 'photo')
    if not photos: return await message.answer("❌ Нет фото")
    pid, path = photos[0]
    if not os.path.exists(path): return await message.answer("❌ Файл не найден")
    update_diamonds(uid, -1)
    mark_purchased(uid, pid, 'photo')
    await message.answer_photo(FSInputFile(path), caption=f"🖼️ -1💎 | 💎 {get_diamonds(uid)}")

@dp.message(F.text.in_(["🎥 Смотреть видео", "🎥 Watch video"]))
async def watch_video(message: types.Message):
    if not await check_sub(message): return
    uid = message.from_user.id
    if get_diamonds(uid) < 2: return await message.answer("❌ 2💎 нужно")
    videos = get_unwatched(uid, 'video')
    if not videos: return await message.answer("❌ Нет видео")
    vid, path = videos[0]
    if not os.path.exists(path): return await message.answer("❌ Файл не найден")
    update_diamonds(uid, -2)
    mark_purchased(uid, vid, 'video')
    await message.answer_video(FSInputFile(path), caption=f"🎬 -2💎 | 💎 {get_diamonds(uid)}")

@dp.message(F.text.in_(["👑 VIP контент", "👑 VIP content"]))
async def vip_content(message: types.Message):
    if not await check_sub(message): return
    uid = message.from_user.id
    if not is_premium(uid): return await message.answer("❌ Только для Premium")
    
    if can_get_daily_bonus(uid):
        update_diamonds(uid, 5)
        set_daily_bonus(uid)
        await message.answer(f"🎁 +5💎 | 💎 {get_diamonds(uid)}")
    
    if can_watch_vip(uid) <= 0: return await message.answer("⏰ Лимит 5/5")
    videos = get_unwatched(uid, 'video', vip=True)
    if not videos: return await message.answer("❌ Нет VIP видео")
    vid, path = videos[0]
    if not os.path.exists(path): return await message.answer("❌ Файл не найден")
    increment_vip_watch(uid)
    mark_purchased(uid, vid, 'video')
    await message.answer_video(FSInputFile(path), caption=f"👑 VIP | осталось {can_watch_vip(uid)-1}/5")

# ==================== ПРОФИЛЬ ====================
@dp.message(F.text.in_(["👤 Профиль", "👤 Profile"]))
async def profile(message: types.Message):
    if not await check_sub(message): return
    uid = message.from_user.id
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT total_referrals FROM users WHERE user_id=?", (uid,))
    refs = c.fetchone()
    conn.close()
    me = await bot.get_me()
    text = f"🆔 {uid}\n💎 {get_diamonds(uid)}\n⭐ Premium: {'✅' if is_premium(uid) else '❌'}\n👥 Рефералов: {refs[0] if refs else 0}\n🔗 t.me/{me.username}?start=ref_{uid}"
    await message.answer(text)

# ==================== ПОКУПКА АЛМАЗОВ ====================
@dp.message(F.text.in_(["💎 Купить алмазы", "💎 Buy diamonds"]))
async def buy_diamonds(message: types.Message):
    if not await check_sub(message): return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"10💎 - {get_setting('price_10')}₽", callback_data="diam_10")],
        [InlineKeyboardButton(text=f"20💎 - {get_setting('price_20')}₽", callback_data="diam_20")],
        [InlineKeyboardButton(text=f"30💎 - {get_setting('price_30')}₽", callback_data="diam_30")],
        [InlineKeyboardButton(text=f"40💎 - {get_setting('price_40')}₽", callback_data="diam_40")],
        [InlineKeyboardButton(text=f"50💎 - {get_setting('price_50')}₽", callback_data="diam_50")],
        [InlineKeyboardButton(text=f"100💎 - {get_setting('price_100')}₽", callback_data="diam_100")]
    ])
    await message.answer("💰 Выберите количество:", reply_markup=kb)

@dp.callback_query(F.data.startswith("diam_"))
async def diam_selected(callback: types.CallbackQuery, state: FSMContext):
    diam = int(callback.data.split("_")[1])
    await state.update_data(diam=diam)
    price = get_setting(f'price_{diam}')
    text = f"💎 {diam} алмазов\n💰 {price}₽\n\n💳 {get_setting('card_number')}\n👤 {get_setting('card_holder')}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data="paid_diam")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_payment")]
    ])
    await callback.answer()
    await callback.message.answer(text, reply_markup=kb)

@dp.callback_query(F.data == "paid_diam")
async def paid_diam(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("📸 Отправьте фото чека:", reply_markup=get_cancel_kb())
    await state.set_state(PaymentPhoto.waiting)

@dp.callback_query(F.data == "cancel_payment")
async def cancel_payment(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("❌ Оплата отменена")
    await callback.message.delete()
    await send_main(callback.message)

# ==================== PREMIUM ====================
@dp.message(F.text.in_(["⭐ Premium подписка", "⭐ Premium"]))
async def premium_info(message: types.Message):
    if not await check_sub(message): return
    price = get_setting('premium_price', as_int=True) or 499
    text = (f"⚜️ Premium подписка:\n"
            f"• Улучшенная навигация ⏮️◀️▶️⏭️\n"
            f"• Возможность сохранять контент 🔐\n"
            f"• Самый жаркий контент 🔞\n"
            f"• Доступ к категориям 🔥\n"
            f"• VIP контент: 5 видео в день\n"
            f"• Ежедневный бонус: +5💎\n\n"
            f"⚜️ Premium активируется навсегда\n\n"
            f"💰 Цена: {price}₽\n\n"
            f"💳 {get_setting('card_number')}\n👤 {get_setting('card_holder')}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил Premium", callback_data="paid_premium")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_payment")]
    ])
    await message.answer(text, reply_markup=kb)

@dp.callback_query(F.data == "paid_premium")
async def paid_premium(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("📸 Отправьте фото чека:", reply_markup=get_cancel_kb())
    await state.update_data(payment_type='premium')
    await state.set_state(PaymentPhoto.waiting)

# ==================== ПРИВАТНЫЙ КАНАЛ ====================
@dp.message(F.text.in_(["🔒 Приватный канал", "🔒 Private channel"]))
async def private_channel(message: types.Message):
    if not await check_sub(message): return
    price = get_setting('private_channel_price', as_int=True) or 299
    text = f"🔒 Доступ в приватный канал\n💰 {price}₽\n\n💳 {get_setting('card_number')}\n👤 {get_setting('card_holder')}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data="paid_channel")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_payment")]
    ])
    await message.answer(text, reply_markup=kb)

@dp.callback_query(F.data == "paid_channel")
async def paid_channel(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("📸 Отправьте фото чека:", reply_markup=get_cancel_kb())
    await state.update_data(payment_type='channel')
    await state.set_state(PaymentPhoto.waiting)

@dp.message(PaymentPhoto.waiting, F.photo)
async def payment_photo(message: types.Message, state: FSMContext):
    data = await state.get_data()
    ptype = data.get('payment_type', 'diamonds')
    diam = data.get('diam', 0)
    add_pending_payment(message.from_user.id, diam, message.photo[-1].file_id, ptype)
    await message.answer("✅ Запрос отправлен! Ожидайте подтверждения.", reply_markup=get_main_kb(message.from_user.id))
    await bot.send_message(ADMIN_ID, f"💰 Новый запрос на оплату!\n👤 {message.from_user.id}\nТип: {ptype}\n💎 {diam}")
    await state.clear()

@dp.message(PaymentPhoto.waiting)
async def payment_not_photo(message: types.Message):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
    else:
        await message.answer("📸 Отправьте ФОТО чека!")

# ==================== ПРОМОКОД ====================
@dp.message(F.text.in_(["🎁 Промокод", "🎁 Promo code"]))
async def promo_activate_start(message: types.Message, state: FSMContext):
    if not await check_sub(message): return
    await message.answer("🎁 Введите промокод:", reply_markup=get_cancel_kb())
    await state.set_state(ActivatePromo.waiting)

@dp.message(ActivatePromo.waiting)
async def promo_activate(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
        return
    code = message.text.strip().upper()
    promo = get_promo(code)
    if not promo: return await message.answer("❌ Не найден")
    diam, uses, exp = promo
    if exp and datetime.fromisoformat(exp) < datetime.now(): return await message.answer("❌ Просрочен")
    if uses <= 0: return await message.answer("❌ Использован")
    if has_activated_promo(message.from_user.id, code): return await message.answer("❌ Уже активирован")
    update_diamonds(message.from_user.id, diam)
    use_promo(code)
    add_promo_activation(message.from_user.id, code)
    await message.answer(f"✅ +{diam}💎!", reply_markup=get_main_kb(message.from_user.id))
    await state.clear()

# ==================== ЗАРАБОТАТЬ ====================
@dp.message(F.text.in_(["💰 Заработать", "💰 Earn"]))
async def earn_ref(message: types.Message):
    if not await check_sub(message): return
    me = await bot.get_me()
    await message.answer(f"👥 Приглашай друзей и получай +1💎 за каждого!\n🔗 t.me/{me.username}?start=ref_{message.from_user.id}")

# ==================== СОЗДАТЬ БОТА ====================
@dp.message(F.text.in_(["🤖 Создать бота", "🤖 Create bot"]))
async def create_mirror_start(message: types.Message, state: FSMContext):
    if not await check_sub(message): return
    if not can_create_mirror(message.from_user.id):
        return await message.answer(f"❌ Лимит {MIRROR_LIMIT} бота в день!")
    await message.answer("📝 Отправьте токен от @BotFather:", reply_markup=get_cancel_kb())
    await state.set_state(CreateMirror.waiting)

@dp.message(CreateMirror.waiting)
async def create_mirror_process(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
        return
    token = message.text.strip()
    try:
        tb = Bot(token=token)
        me = await tb.get_me()
        username = me.username
        await tb.session.close()
    except: return await message.answer("❌ Неверный токен!")
    
    register_mirror(username, token, message.from_user.id)
    update_diamonds(message.from_user.id, MIRROR_REWARD)
    await start_mirror(token, username)
    await message.answer(f"✅ Зеркало @{username} создано и запущено! +{MIRROR_REWARD}💎", reply_markup=get_main_kb(message.from_user.id))
    await state.clear()

# ==================== КАТЕГОРИИ ====================
@dp.message(F.text.in_(["📋 Категории", "📋 Categories"]))
async def categories(message: types.Message):
    if not await check_sub(message): return
    products = get_products()
    if not products: return await message.answer("🛒 Пусто")
    kb = InlineKeyboardMarkup(row_width=1)
    for pid, name, desc, pr, ps, act in products:
        if act:
            price = f"{pr}₽" if pr else f"{ps}⭐" if ps else "Бесплатно"
            kb.add(InlineKeyboardButton(text=f"{name} - {price}", callback_data=f"cat_{pid}"))
    await message.answer("📋 Выберите категорию:", reply_markup=kb)

@dp.callback_query(F.data.startswith("cat_"))
async def category_buy(callback: types.CallbackQuery, state: FSMContext):
    pid = int(callback.data.split("_")[1])
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT name, price_rub, price_stars FROM products WHERE id=?", (pid,))
    name, pr, ps = c.fetchone()
    conn.close()
    text = f"📦 {name}\n"
    if pr: text += f"💰 {pr}₽\n💳 {get_setting('card_number')}\n👤 {get_setting('card_holder')}"
    else: text += f"⭐ {ps} Stars"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Купить", callback_data=f"buycat_{pid}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_payment")]
    ])
    await callback.answer()
    await callback.message.answer(text, reply_markup=kb)

@dp.callback_query(F.data.startswith("buycat_"))
async def category_buy_confirm(callback: types.CallbackQuery, state: FSMContext):
    pid = int(callback.data.split("_")[1])
    await state.update_data(cat_id=pid, payment_type='category')
    await callback.answer()
    await callback.message.answer("📸 Отправьте фото чека:", reply_markup=get_cancel_kb())
    await state.set_state(PaymentPhoto.waiting)

# ==================== TIKTOK ====================
@dp.message(F.text.in_(["📸 Задание TikTok", "📸 TikTok task"]))
async def tiktok_start(message: types.Message, state: FSMContext):
    if not await check_sub(message): return
    uid = message.from_user.id
    if has_pending_tiktok(uid): return await message.answer("⏰ Уже есть задание на проверке!")
    if not can_do_tiktok(uid): return await message.answer("⏰ Уже выполнили сегодня!")
    text = (f"🎬 Задание TikTok:\n\n"
            f"1️⃣ В поиске TikTok: детское питание\n"
            f"2️⃣ Под 10 видео комментарий:\n"
            f"@solomka_market бесплатное ♥(чек закреп)♥\n"
            f"3️⃣ Лайкните свой комментарий ❤️\n"
            f"4️⃣ Отправьте 10 скриншотов ОДНИМ сообщением\n\n"
            f"💰 Награда: {TIKTOK_REWARD}💎")
    await message.answer(text, reply_markup=get_cancel_kb())
    await state.set_state(TikTokTask.waiting)

@dp.message(TikTokTask.waiting, F.media_group_id)
async def tiktok_album(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
        return
    if not hasattr(tiktok_album, 'cache'): tiktok_album.cache = {}
    gid = message.media_group_id
    if gid not in tiktok_album.cache: tiktok_album.cache[gid] = []
    tiktok_album.cache[gid].append(message)
    if len(tiktok_album.cache[gid]) >= 10:
        screens = []
        for m in tiktok_album.cache[gid]:
            if m.photo: screens.append(m.photo[-1].file_id)
        if len(screens) >= 10:
            save_tiktok_task(message.from_user.id, screens[:10])
            await message.answer("✅ Отправлено на проверку!", reply_markup=get_main_kb(message.from_user.id))
            await bot.send_message(ADMIN_ID, f"📸 TikTok задание от {message.from_user.id}")
        del tiktok_album.cache[gid]
        await state.clear()

@dp.message(TikTokTask.waiting)
async def tiktok_not_album(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
    else:
        await message.answer("📸 Отправьте 10 скриншотов ОДНИМ СООБЩЕНИЕМ (выделите все 10 фото и отправьте разом)!")

# ==================== ПОДДЕРЖКА ====================
@dp.message(F.text.in_(["❓ Поддержка", "❓ Support"]))
async def support_start(message: types.Message, state: FSMContext):
    if not await check_sub(message): return
    await message.answer(f"📨 Напишите сообщение.\nИли обратитесь к @{SUPPORT_USERNAME}", reply_markup=get_cancel_kb())
    await state.set_state(SupportMsg.waiting)

@dp.message(SupportMsg.waiting)
async def support_send(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
        return
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO support_messages (user_id, message) VALUES (?, ?)", (message.from_user.id, message.text))
    conn.commit()
    conn.close()
    await message.answer("✅ Отправлено!", reply_markup=get_main_kb(message.from_user.id))
    await bot.send_message(ADMIN_ID, f"📨 От {message.from_user.id}:\n{message.text}")
    await state.clear()

# ==================== СМЕНА ЯЗЫКА ====================
@dp.message(F.text.in_(["🌐 Сменить язык", "🌐 Change language"]))
async def change_lang(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru")],
        [InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")]
    ])
    await message.answer("Выберите язык / Choose language:", reply_markup=kb)

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery):
    lang = callback.data.split("_")[1]
    set_lang(callback.from_user.id, lang)
    await callback.answer()
    await callback.message.answer("✅ Язык изменен!")
    await send_main(callback.message)

# ==================== МОИ ЗЕРКАЛА ====================
@dp.message(F.text.in_(["🪞 Мои зеркала", "🪞 My mirrors"]))
async def my_mirrors(message: types.Message):
    if not await check_sub(message): return
    mirrors = [m for m in get_mirrors() if m[3] == message.from_user.id]
    if not mirrors: return await message.answer("🪞 Нет зеркал")
    text = "🪞 Ваши зеркала:\n\n" + "\n".join([f"• @{m[1]}" for m in mirrors])
    await message.answer(text)

# ==================== АДМИН ПАНЕЛЬ ====================
@dp.message(F.text == "👑 Админ панель")
async def admin_panel(message: types.Message, state: FSMContext):
    if is_admin(message.from_user.id):
        await message.answer("👑 Админ панель", reply_markup=get_admin_kb())
    else:
        await message.answer("🔐 Введите пароль:", reply_markup=get_cancel_kb())
        await state.set_state(AdminAuth.waiting)

@dp.message(AdminAuth.waiting)
async def admin_auth(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await send_main(message)
        return
    if message.text == get_setting('admin_password'):
        add_temp_admin(message.from_user.id)
        await message.answer("✅ Доступ 24ч", reply_markup=get_admin_kb())
    else:
        await message.answer("❌ Неверно!")
    await state.clear()

# ==================== АДМИН: ДОБАВЛЕНИЕ КОНТЕНТА ====================
@dp.message(F.text.startswith("➕ Добавить"), lambda m: is_admin(m.from_user.id))
async def add_content_start(message: types.Message, state: FSMContext):
    txt = message.text
    vip = 1 if "VIP" in txt else 0
    ctype = 'video' if 'видео' in txt.lower() else 'photo'
    await state.update_data(ctype=ctype, vip=vip)
    await message.answer(f"📤 Отправьте {ctype}:", reply_markup=get_cancel_kb())
    await state.set_state(AddContent.waiting)

@dp.message(AddContent.waiting, F.video | F.photo)
async def add_content_file(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    data = await state.get_data()
    ctype, vip = data['ctype'], data['vip']
    file_id = message.video.file_id if message.video else message.photo[-1].file_id
    path = await download_media(file_id, ctype, vip=vip)
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO content (type, file_path, is_vip) VALUES (?, ?, ?)", (ctype, path, vip))
    conn.commit()
    conn.close()
    await message.answer(f"✅ {ctype.upper()} добавлен!", reply_markup=get_admin_kb())
    await state.clear()

@dp.message(AddContent.waiting)
async def add_content_invalid(message: types.Message):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, None)
    else:
        await message.answer("❌ Отправьте видео или фото!")

# ==================== АДМИН: ЗАПРОСЫ НА ОПЛАТУ ====================
@dp.message(F.text == "💰 Запросы на оплату", lambda m: is_admin(m.from_user.id))
async def pending_payments(message: types.Message):
    payments = get_pending_payments()
    if not payments: return await message.answer("💰 Нет запросов")
    for pid, uid, diam, photo, ptype in payments:
        text = f"🆔 #{pid} | 👤 {uid} | {ptype} | 💎{diam}"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"apppay_{pid}")],
            [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rejpay_{pid}")]
        ])
        if photo:
            await message.answer_photo(photo, caption=text, reply_markup=kb)
        else:
            await message.answer(text, reply_markup=kb)

@dp.callback_query(F.data.startswith("apppay_"))
async def approve_payment_cb(callback: types.CallbackQuery):
    pid = int(callback.data.split("_")[1])
    info = get_payment_info(pid)
    if not info:
        await callback.answer("❌ Запрос не найден")
        return
    uid, diam, ptype = info
    if ptype == 'diamonds':
        update_diamonds(uid, diam)
        await bot.send_message(uid, f"✅ +{diam}💎 зачислены!")
    elif ptype == 'premium':
        set_premium(uid)
        await bot.send_message(uid, "✅ Premium активирован навсегда!")
    elif ptype == 'channel':
        link = get_setting('private_channel_link')
        await bot.send_message(uid, f"✅ Доступ в канал: {link}")
    elif ptype == 'category':
        data = await state.get_data()
        cat_id = data.get('cat_id')
        if cat_id:
            videos = get_product_content(cat_id)
            for v in videos:
                if os.path.exists(v[0]):
                    await bot.send_video(uid, FSInputFile(v[0]))
    approve_payment(pid)
    await callback.answer()
    await callback.message.edit_text(f"✅ Запрос #{pid} подтверждён")

@dp.callback_query(F.data.startswith("rejpay_"))
async def reject_payment_cb(callback: types.CallbackQuery):
    pid = int(callback.data.split("_")[1])
    reject_payment(pid)
    await callback.answer()
    await callback.message.edit_text(f"❌ Запрос #{pid} отклонён")

# ==================== АДМИН: ВЫДАТЬ АЛМАЗЫ/PREMIUM ====================
@dp.message(F.text == "💎 Выдать алмазы", lambda m: is_admin(m.from_user.id))
async def give_diamonds_start(message: types.Message, state: FSMContext):
    await message.answer("📝 ID и количество:\nПример: 123456 100", reply_markup=get_cancel_kb())
    await state.set_state(GiveDiamonds.waiting)

@dp.message(GiveDiamonds.waiting)
async def give_diamonds_process(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        uid, amt = map(int, message.text.split())
        update_diamonds(uid, amt)
        await message.answer(f"✅ +{amt}💎 пользователю {uid}", reply_markup=get_admin_kb())
        await bot.send_message(uid, f"💰 +{amt}💎!")
    except: await message.answer("❌ Формат: ID КОЛИЧЕСТВО")
    await state.clear()

@dp.message(F.text == "⭐ Выдать Premium", lambda m: is_admin(m.from_user.id))
async def give_premium_start(message: types.Message, state: FSMContext):
    await message.answer("📝 ID пользователя:", reply_markup=get_cancel_kb())
    await state.set_state(GivePremium.waiting)

@dp.message(GivePremium.waiting)
async def give_premium_process(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        uid = int(message.text.strip())
        set_premium(uid)
        await message.answer(f"✅ Premium выдан {uid}", reply_markup=get_admin_kb())
        await bot.send_message(uid, "⭐ Premium активирован навсегда!")
    except: await message.answer("❌ Введите ID")
    await state.clear()

# ==================== АДМИН: БАН/РАЗБАН ====================
@dp.message(F.text == "🚫 Бан/Разбан", lambda m: is_admin(m.from_user.id))
async def ban_start(message: types.Message, state: FSMContext):
    await message.answer("📝 Введите ID пользователя:", reply_markup=get_cancel_kb())
    await state.set_state(BanUserState.waiting_id)

@dp.message(BanUserState.waiting_id)
async def ban_id(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        uid = int(message.text.strip())
        user = get_user_by_id(uid)
        if not user:
            await message.answer("❌ Пользователь не найден!")
            await state.clear()
            return
        await state.update_data(ban_uid=uid)
        if user[4] == 1:
            unban_user(uid)
            await message.answer(f"✅ Пользователь {uid} разбанен!", reply_markup=get_admin_kb())
            await state.clear()
        else:
            await message.answer("📝 Введите количество дней бана (0 = навсегда):", reply_markup=get_cancel_kb())
            await state.set_state(BanUserState.waiting_days)
    except:
        await message.answer("❌ Введите число!")

@dp.message(BanUserState.waiting_days)
async def ban_days(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        days = int(message.text.strip())
        await state.update_data(ban_days=days)
        await message.answer("📝 Введите причину бана:", reply_markup=get_cancel_kb())
        await state.set_state(BanUserState.waiting_reason)
    except:
        await message.answer("❌ Введите число!")

@dp.message(BanUserState.waiting_reason)
async def ban_reason(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    data = await state.get_data()
    uid = data['ban_uid']
    days = data['ban_days']
    reason = message.text.strip()
    ban_user(uid, days, reason)
    dur = "навсегда" if days == 0 else f"на {days} дней"
    await message.answer(f"✅ Пользователь {uid} забанен {dur}!\nПричина: {reason}", reply_markup=get_admin_kb())
    try: await bot.send_message(uid, f"🚫 Вы забанены {dur}!\nПричина: {reason}")
    except: pass
    await state.clear()

# ==================== АДМИН: ПРОВЕРИТЬ ЗАДАНИЯ TIKTOK ====================
@dp.message(F.text == "📸 Проверить задания", lambda m: is_admin(m.from_user.id))
async def check_tiktok(message: types.Message):
    tasks = get_pending_tiktok()
    if not tasks: return await message.answer("📸 Нет заданий")
    for tid, uid, shots, dt in tasks:
        screens = json.loads(shots)
        media = MediaGroupBuilder(caption=f"📸 #{tid} | 👤 {uid} | {dt[:16]}")
        for fid in screens[:10]: media.add_photo(media=fid)
        await message.answer_media_group(media=media.build())
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Выдать {TIKTOK_REWARD}💎", callback_data=f"apptik_{tid}_{uid}")],
            [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rejtik_{tid}")]
        ])
        await message.answer("📌 Действие:", reply_markup=kb)

@dp.callback_query(F.data.startswith("apptik_"))
async def approve_tiktok_cb(callback: types.CallbackQuery):
    tid, uid = int(callback.data.split("_")[1]), int(callback.data.split("_")[2])
    approve_tiktok(tid, uid)
    await callback.answer()
    await callback.message.edit_text(f"✅ Задание #{tid} одобрено! +{TIKTOK_REWARD}💎")
    await bot.send_message(uid, f"✅ TikTok задание проверено!\n💰 +{TIKTOK_REWARD}💎!")

@dp.callback_query(F.data.startswith("rejtik_"))
async def reject_tiktok_cb(callback: types.CallbackQuery):
    tid = int(callback.data.split("_")[1])
    reject_tiktok(tid)
    await callback.answer()
    await callback.message.edit_text(f"❌ Задание #{tid} отклонено")

# ==================== АДМИН: РАССЫЛКА ====================
@dp.message(F.text == "📨 Рассылка", lambda m: is_admin(m.from_user.id))
async def broadcast_start(message: types.Message, state: FSMContext):
    await message.answer("📨 Введите текст (можно с фото):", reply_markup=get_cancel_kb())
    await state.set_state(Broadcast.waiting)

@dp.message(Broadcast.waiting)
async def broadcast_send(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    conn = get_db()
    c = conn.cursor()
    users = c.execute("SELECT user_id FROM users").fetchall()
    conn.close()
    ok = 0
    if message.photo:
        for u in users:
            try: await bot.send_photo(u[0], message.photo[-1].file_id, caption=message.caption or "")
            except: pass
            ok += 1
            await asyncio.sleep(0.05)
    else:
        for u in users:
            try: await bot.send_message(u[0], message.text)
            except: pass
            ok += 1
            await asyncio.sleep(0.05)
    await message.answer(f"✅ Рассылка завершена! Доставлено: {ok}", reply_markup=get_admin_kb())
    await state.clear()

# ==================== АДМИН: ВСЕ ЗЕРКАЛА ====================
@dp.message(F.text == "🪞 Все зеркала", lambda m: is_admin(m.from_user.id))
async def all_mirrors_admin(message: types.Message):
    mirrors = get_mirrors()
    if not mirrors: return await message.answer("🪞 Нет зеркал")
    text = "🪞 Все зеркала:\n\n"
    kb = InlineKeyboardMarkup(row_width=1)
    for mid, username, token, oid, master in mirrors:
        marker = "👑" if master else "🪞"
        text += f"{marker} @{username} | owner: {oid}\n"
        if not master:
            kb.add(InlineKeyboardButton(text=f"🗑️ Удалить @{username}", callback_data=f"delmir_{mid}"))
    await message.answer(text, reply_markup=kb)

@dp.callback_query(F.data.startswith("delmir_"))
async def delete_mirror_admin(callback: types.CallbackQuery):
    mid = int(callback.data.split("_")[1])
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT bot_username FROM mirrors WHERE id=?", (mid,))
    row = c.fetchone()
    if row:
        await stop_mirror(row[0])
        shutil.rmtree(f'{MIRRORS_DIR}/{row[0]}', ignore_errors=True)
        delete_mirror(mid)
    conn.close()
    await callback.answer()
    await callback.message.edit_text("✅ Зеркало удалено!")

# ==================== АДМИН: ПРОВЕРКА ПОДПИСКИ ====================
@dp.message(F.text == "🔘 Проверка подписки", lambda m: is_admin(m.from_user.id))
async def toggle_sub_check(message: types.Message):
    cur = is_sub_check_enabled()
    set_setting('subscription_check_enabled', '0' if cur else '1')
    await message.answer(f"🔘 Проверка подписки: {'✅ ВКЛ' if not cur else '❌ ВЫКЛ'}")

# ==================== АДМИН: ПРИВАТНЫЙ КАНАЛ ====================
@dp.message(F.text == "🔒 Приватный канал (админ)", lambda m: is_admin(m.from_user.id))
async def private_channel_admin(message: types.Message):
    price = get_setting('private_channel_price', as_int=True) or 299
    link = get_setting('private_channel_link') or 'не установлена'
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Изменить цену", callback_data="ch_price")],
        [InlineKeyboardButton(text="🔗 Изменить ссылку", callback_data="ch_link")],
        [InlineKeyboardButton(text="📋 Запросы", callback_data="ch_requests")]
    ])
    await message.answer(f"🔒 Приватный канал\n💰 {price}₽\n🔗 {link}", reply_markup=kb)

@dp.callback_query(F.data == "ch_price")
async def change_channel_price(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("💰 Введите новую цену:", reply_markup=get_cancel_kb())
    await state.set_state(PrivateChannelPrice.waiting)

@dp.message(PrivateChannelPrice.waiting)
async def save_channel_price(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        price = int(message.text.strip())
        set_setting('private_channel_price', price)
        await message.answer(f"✅ Цена: {price}₽", reply_markup=get_admin_kb())
    except: await message.answer("❌ Введите число!")
    await state.clear()

@dp.callback_query(F.data == "ch_link")
async def change_channel_link(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("🔗 Введите новую ссылку:", reply_markup=get_cancel_kb())
    await state.set_state(PrivateChannelLink.waiting)

@dp.message(PrivateChannelLink.waiting)
async def save_channel_link(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    set_setting('private_channel_link', message.text.strip())
    await message.answer("✅ Ссылка сохранена!", reply_markup=get_admin_kb())
    await state.clear()

@dp.callback_query(F.data == "ch_requests")
async def channel_requests_list(callback: types.CallbackQuery):
    reqs = get_channel_requests()
    if not reqs:
        await callback.answer("Нет запросов!")
        return
    for rid, uid, dt in reqs:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Выдать доступ", callback_data=f"appch_{rid}_{uid}")]
        ])
        await callback.answer()
        await callback.message.answer(f"📨 Запрос #{rid}\n👤 {uid}\n📅 {dt[:16]}", reply_markup=kb)

@dp.callback_query(F.data.startswith("appch_"))
async def approve_channel_request_cb(callback: types.CallbackQuery):
    rid, uid = int(callback.data.split("_")[1]), int(callback.data.split("_")[2])
    approve_channel_request(rid)
    link = get_setting('private_channel_link')
    await callback.answer()
    await callback.message.edit_text(f"✅ Запрос #{rid} одобрен!")
    await bot.send_message(uid, f"✅ Доступ в приватный канал одобрен!\n🔗 {link}")

# ==================== АДМИН: ПОИСК ПОЛЬЗОВАТЕЛЯ ====================
@dp.message(F.text == "🔍 Поиск пользователя", lambda m: is_admin(m.from_user.id))
async def search_user_start(message: types.Message, state: FSMContext):
    await message.answer("🔍 Введите ID или @username:", reply_markup=get_cancel_kb())
    await state.set_state(SearchUser.waiting)

@dp.message(SearchUser.waiting)
async def search_user_process(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    users = search_users(message.text.strip())
    if not users: return await message.answer("❌ Не найдено")
    for uid, uname, dname, diam, banned, prem in users:
        name = dname or uname or uid
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔒 Бан" if not banned else "🔓 Разбан", callback_data=f"ban_{uid}")],
            [InlineKeyboardButton(text="💎 Выдать алмазы", callback_data=f"givediam_{uid}")],
            [InlineKeyboardButton(text="⭐ Выдать Premium", callback_data=f"giveprem_{uid}")]
        ])
        await message.answer(f"👤 {name} | 💎{diam} | Premium: {'✅' if prem else '❌'} | Бан: {'🚫' if banned else '✅'}", reply_markup=kb)
    await state.clear()

@dp.callback_query(F.data.startswith("ban_"))
async def ban_user_cb(callback: types.CallbackQuery):
    uid = int(callback.data.split("_")[1])
    if is_banned(uid):
        unban_user(uid)
        await callback.answer("Разбанен")
        await callback.message.edit_text(f"✅ {uid} разбанен")
    else:
        ban_user(uid, 30, "Нарушение правил")
        await callback.answer("Забанен")
        await callback.message.edit_text(f"🚫 {uid} забанен на 30 дней")

@dp.callback_query(F.data.startswith("givediam_"))
async def givediam_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = int(callback.data.split("_")[1])
    await state.update_data(give_uid=uid)
    await callback.answer()
    await callback.message.answer(f"💰 Введите количество алмазов для {uid}:", reply_markup=get_cancel_kb())
    await state.set_state(GiveDiamonds.waiting)

@dp.callback_query(F.data.startswith("giveprem_"))
async def giveprem_cb(callback: types.CallbackQuery):
    uid = int(callback.data.split("_")[1])
    set_premium(uid)
    await callback.answer()
    await callback.message.edit_text(f"✅ Premium выдан {uid}")
    await bot.send_message(uid, "⭐ Premium активирован навсегда!")

# ==================== АДМИН: СТАТИСТИКА ====================
@dp.message(F.text == "📊 Статистика", lambda m: is_admin(m.from_user.id))
async def stats_admin(message: types.Message):
    conn = get_db()
    c = conn.cursor()
    users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    banned = c.execute("SELECT COUNT(*) FROM users WHERE is_banned=1").fetchone()[0]
    premium = c.execute("SELECT COUNT(*) FROM users WHERE is_premium=1").fetchone()[0]
    videos = c.execute("SELECT COUNT(*) FROM content WHERE type='video' AND is_vip=0").fetchone()[0]
    vip_videos = c.execute("SELECT COUNT(*) FROM content WHERE type='video' AND is_vip=1").fetchone()[0]
    photos = c.execute("SELECT COUNT(*) FROM content WHERE type='photo' AND is_vip=0").fetchone()[0]
    vip_photos = c.execute("SELECT COUNT(*) FROM content WHERE type='photo' AND is_vip=1").fetchone()[0]
    mirrors = c.execute("SELECT COUNT(*) FROM mirrors").fetchone()[0]
    payments = c.execute("SELECT COUNT(*) FROM pending_payments WHERE status='pending'").fetchone()[0]
    tasks = c.execute("SELECT COUNT(*) FROM screenshot_tasks WHERE status='pending'").fetchone()[0]
    conn.close()
    text = (f"📊 СТАТИСТИКА (ОБЩАЯ СО ВСЕХ ЗЕРКАЛ)\n\n"
            f"👥 Пользователей: {users}\n"
            f"🚫 Забанено: {banned}\n"
            f"⭐ Premium: {premium}\n\n"
            f"🎬 Видео: {videos}\n"
            f"👑 VIP видео: {vip_videos}\n"
            f"🖼️ Фото: {photos}\n"
            f"👑 VIP фото: {vip_photos}\n\n"
            f"🪞 Зеркал: {mirrors}\n"
            f"💰 Запросов: {payments}\n"
            f"📸 Заданий: {tasks}")
    await message.answer(text)

# ==================== АДМИН: ПРОМОКОДЫ ====================
@dp.message(F.text == "🎁 Промокоды (админ)", lambda m: is_admin(m.from_user.id))
async def promo_admin(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Создать", callback_data="create_promo")]])
    await message.answer("🎁 Промокоды", reply_markup=kb)

@dp.callback_query(F.data == "create_promo")
async def create_promo_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("📝 Введите код:", reply_markup=get_cancel_kb())
    await state.set_state(CreatePromo.code)

@dp.message(CreatePromo.code)
async def promo_code(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    await state.update_data(code=message.text.strip().upper())
    await message.answer("💰 Количество алмазов:")
    await state.set_state(CreatePromo.diamonds)

@dp.message(CreatePromo.diamonds)
async def promo_diamonds(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        await state.update_data(diamonds=int(message.text.strip()))
        await message.answer("📊 Количество активаций:")
        await state.set_state(CreatePromo.uses)
    except: await message.answer("❌ Введите число!")

@dp.message(CreatePromo.uses)
async def promo_uses(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        await state.update_data(uses=int(message.text.strip()))
        await message.answer("📅 Срок (дней, 0 - бессрочно):")
        await state.set_state(CreatePromo.days)
    except: await message.answer("❌ Введите число!")

@dp.message(CreatePromo.days)
async def promo_days(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        days = int(message.text.strip())
        data = await state.get_data()
        exp = (datetime.now() + timedelta(days=days)).isoformat() if days > 0 else None
        add_promo(data['code'], data['diamonds'], data['uses'], exp)
        await message.answer(f"✅ Промокод {data['code']} создан!", reply_markup=get_admin_kb())
        await state.clear()
    except: await message.answer("❌ Введите число!")

# ==================== АДМИН: СМЕНИТЬ МЕДИА ====================
@dp.message(F.text == "🖼️ Сменить медиа", lambda m: is_admin(m.from_user.id))
async def change_media_menu(message: types.Message):
    kb = InlineKeyboardMarkup(row_width=2)
    for s in ['welcome', 'buy', 'vip', 'profile', 'support']:
        kb.add(InlineKeyboardButton(text=f"📸 {s}", callback_data=f"media_photo_{s}"))
        kb.add(InlineKeyboardButton(text=f"🎥 {s}", callback_data=f"media_video_{s}"))
    await message.answer("🖼️ Выберите раздел:", reply_markup=kb)

@dp.callback_query(F.data.startswith("media_"))
async def media_type_selected(callback: types.CallbackQuery, state: FSMContext):
    parts = callback.data.split("_")
    mtype, section = parts[1], parts[2]
    await state.update_data(mtype=mtype, section=section)
    await callback.answer()
    await callback.message.answer(f"📤 Отправьте {'видео' if mtype=='video' else 'фото'} для '{section}':", reply_markup=get_cancel_kb())
    await state.set_state(ChangeMedia.waiting)

@dp.message(ChangeMedia.waiting, F.video | F.photo)
async def media_received(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    data = await state.get_data()
    mtype, section = data['mtype'], data['section']
    file_id = message.video.file_id if message.video else message.photo[-1].file_id
    path = await download_media(file_id, mtype, menu_key=f"{mtype}_{section}")
    set_setting(f'{mtype}_{section}', path)
    await message.answer(f"✅ Медиа для '{section}' сохранено!", reply_markup=get_admin_kb())
    await state.clear()

# ==================== АДМИН: ИЗМЕНИТЬ ЦЕНЫ ====================
@dp.message(F.text == "💰 Изменить цены", lambda m: is_admin(m.from_user.id))
async def change_prices_menu(message: types.Message, state: FSMContext):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"10💎 - {get_setting('price_10')}₽", callback_data="price_10")],
        [InlineKeyboardButton(text=f"20💎 - {get_setting('price_20')}₽", callback_data="price_20")],
        [InlineKeyboardButton(text=f"30💎 - {get_setting('price_30')}₽", callback_data="price_30")],
        [InlineKeyboardButton(text=f"40💎 - {get_setting('price_40')}₽", callback_data="price_40")],
        [InlineKeyboardButton(text=f"50💎 - {get_setting('price_50')}₽", callback_data="price_50")],
        [InlineKeyboardButton(text=f"100💎 - {get_setting('price_100')}₽", callback_data="price_100")],
        [InlineKeyboardButton(text=f"Premium - {get_setting('premium_price')}₽", callback_data="price_premium")],
        [InlineKeyboardButton(text=f"Приватный канал - {get_setting('private_channel_price')}₽", callback_data="price_channel")]
    ])
    await message.answer("💰 Выберите позицию:", reply_markup=kb)
    await state.set_state(ChangePrice.type)

@dp.callback_query(ChangePrice.type, F.data.startswith("price_"))
async def price_type_selected(callback: types.CallbackQuery, state: FSMContext):
    await state.update_data(price_type=callback.data)
    await callback.answer()
    await callback.message.answer("📝 Введите новую цену:", reply_markup=get_cancel_kb())
    await state.set_state(ChangePrice.val)

@dp.message(ChangePrice.val)
async def price_value_save(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        val = int(message.text.strip())
        data = await state.get_data()
        set_setting(data['price_type'], val)
        await message.answer("✅ Цена обновлена!", reply_markup=get_admin_kb())
    except: await message.answer("❌ Введите число!")
    await state.clear()

# ==================== АДМИН: РЕКВИЗИТЫ ====================
@dp.message(F.text == "💳 Реквизиты", lambda m: is_admin(m.from_user.id))
async def card_menu(message: types.Message, state: FSMContext):
    await message.answer(f"💳 Текущие:\nКарта: {get_setting('card_number')}\nВладелец: {get_setting('card_holder')}\n\nВведите новый номер карты:", reply_markup=get_cancel_kb())
    await state.set_state(ChangeCard.num)

@dp.message(ChangeCard.num)
async def card_num(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    await state.update_data(card_num=message.text.strip())
    await message.answer("Введите владельца:")
    await state.set_state(ChangeCard.holder)

@dp.message(ChangeCard.holder)
async def card_holder(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    data = await state.get_data()
    set_setting('card_number', data['card_num'])
    set_setting('card_holder', message.text.strip())
    await message.answer("✅ Реквизиты обновлены!", reply_markup=get_admin_kb())
    await state.clear()

# ==================== АДМИН: ВСЕ ПОЛЬЗОВАТЕЛИ ====================
@dp.message(F.text == "👥 Все пользователи", lambda m: is_admin(m.from_user.id))
async def all_users_admin(message: types.Message):
    users = get_all_users()
    if not users: return await message.answer("👥 Нет пользователей")
    text = "👥 Пользователи:\n\n"
    for uid, uname, dname, diam, banned in users[:50]:
        name = dname or uname or str(uid)
        text += f"{'🚫' if banned else ''} {name} | 💎{diam} | ID: {uid}\n"
    if len(users) > 50:
        text += f"\n... и ещё {len(users)-50}"
    await message.answer(text)

# ==================== АДМИН: СООБЩЕНИЯ ====================
@dp.message(F.text == "📩 Сообщения", lambda m: is_admin(m.from_user.id))
async def support_messages_admin(message: types.Message):
    conn = get_db()
    c = conn.cursor()
    rows = c.execute("SELECT id, user_id, message, created_at FROM support_messages WHERE is_read=0").fetchall()
    conn.close()
    if not rows: return await message.answer("📩 Нет новых сообщений")
    for mid, uid, msg, dt in rows:
        await message.answer(f"📨 От {uid}\n📅 {dt[:16]}\n\n{msg}")
        conn = get_db()
        c = conn.cursor()
        c.execute("UPDATE support_messages SET is_read=1 WHERE id=?", (mid,))
        conn.commit()
        conn.close()

# ==================== АДМИН: УПРАВЛЕНИЕ МАГАЗИНОМ ====================
@dp.message(F.text == "🛒 Управление магазином", lambda m: is_admin(m.from_user.id))
async def admin_shop_menu(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📦 Загрузить видео в пак", callback_data="admin_add_product")],
        [InlineKeyboardButton(text="💰 Установить цены", callback_data="admin_set_prices")],
        [InlineKeyboardButton(text="📋 Запросы покупок", callback_data="admin_product_requests")],
        [InlineKeyboardButton(text="🗑️ Очистить пак", callback_data="admin_clear_product")]
    ])
    await message.answer("🛒 Управление магазином", reply_markup=kb)

@dp.callback_query(F.data == "admin_add_product")
async def admin_add_product_start(callback: types.CallbackQuery, state: FSMContext):
    products = get_products()
    kb = InlineKeyboardMarkup(row_width=1)
    for pid, name, desc, pr, ps, act in products:
        if act:
            kb.add(InlineKeyboardButton(text=name, callback_data=f"selprod_{pid}"))
    await callback.answer()
    await callback.message.answer("📦 Выберите пак:", reply_markup=kb)
    await state.set_state(AddProductContent.waiting_product)

@dp.callback_query(AddProductContent.waiting_product, F.data.startswith("selprod_"))
async def admin_select_product(callback: types.CallbackQuery, state: FSMContext):
    pid = int(callback.data.split("_")[1])
    await state.update_data(product_id=pid)
    await callback.answer()
    await callback.message.answer("📹 Отправьте видео:", reply_markup=get_cancel_kb())
    await state.set_state(AddProductContent.waiting_file)

@dp.message(AddProductContent.waiting_file, F.video)
async def admin_add_product_file(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    data = await state.get_data()
    pid = data['product_id']
    path = await download_media(message.video.file_id, 'video', product_id=pid)
    add_product_content(pid, path)
    await message.answer("✅ Видео добавлено!", reply_markup=get_admin_kb())
    await state.clear()

@dp.callback_query(F.data == "admin_set_prices")
async def admin_set_prices_start(callback: types.CallbackQuery, state: FSMContext):
    products = get_products()
    kb = InlineKeyboardMarkup(row_width=1)
    for pid, name, desc, pr, ps, act in products:
        if act:
            kb.add(InlineKeyboardButton(text=f"{name} ({pr}₽ / {ps}⭐)", callback_data=f"setprice_{pid}"))
    await callback.answer()
    await callback.message.answer("💰 Выберите товар:", reply_markup=kb)
    await state.set_state(SetProductPrice.waiting_product)

@dp.callback_query(SetProductPrice.waiting_product, F.data.startswith("setprice_"))
async def admin_set_price_product(callback: types.CallbackQuery, state: FSMContext):
    pid = int(callback.data.split("_")[1])
    await state.update_data(product_id=pid)
    await callback.answer()
    await callback.message.answer("💰 Введите цену в рублях (0 - бесплатно):", reply_markup=get_cancel_kb())
    await state.set_state(SetProductPrice.waiting_rub)

@dp.message(SetProductPrice.waiting_rub)
async def admin_set_price_rub(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        rub = int(message.text.strip())
        await state.update_data(price_rub=rub)
        await message.answer("⭐ Введите цену в звёздах (0 - бесплатно):")
        await state.set_state(SetProductPrice.waiting_stars)
    except: await message.answer("❌ Введите число!")

@dp.message(SetProductPrice.waiting_stars)
async def admin_set_price_stars(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await admin_panel(message, state)
        return
    try:
        stars = int(message.text.strip())
        data = await state.get_data()
        set_product_price(data['product_id'], data['price_rub'], stars)
        await message.answer(f"✅ Цены обновлены!", reply_markup=get_admin_kb())
        await state.clear()
    except: await message.answer("❌ Введите число!")

@dp.callback_query(F.data == "admin_product_requests")
async def admin_product_requests(callback: types.CallbackQuery):
    purchases = get_pending_product_purchases()
    if not purchases:
        await callback.answer("Нет запросов!")
        return
    for pid, uid, prod_id, method, dt in purchases:
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name FROM products WHERE id=?", (prod_id,))
        name = c.fetchone()[0]
        conn.close()
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Выдать", callback_data=f"appprod_{pid}_{uid}_{prod_id}")],
            [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rejprod_{pid}")]
        ])
        await callback.answer()
        await callback.message.answer(f"🛒 #{pid} | 👤 {uid}\n📦 {name}\n💳 {method}", reply_markup=kb)

@dp.callback_query(F.data.startswith("appprod_"))
async def approve_product_cb(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    pid, uid, prod_id = int(parts[1]), int(parts[2]), int(parts[3])
    videos = get_product_content(prod_id)
    for v in videos:
        if os.path.exists(v[0]):
            await bot.send_video(uid, FSInputFile(v[0]), caption=f"📦 Ваш товар!")
    approve_product_purchase(pid)
    await callback.answer()
    await callback.message.edit_text(f"✅ Запрос #{pid} выдан!")

@dp.callback_query(F.data.startswith("rejprod_"))
async def reject_product_cb(callback: types.CallbackQuery):
    pid = int(callback.data.split("_")[1])
    reject_product_purchase(pid)
    await callback.answer()
    await callback.message.edit_text(f"❌ Запрос #{pid} отклонён")

@dp.callback_query(F.data == "admin_clear_product")
async def admin_clear_product_start(callback: types.CallbackQuery):
    products = get_products()
    kb = InlineKeyboardMarkup(row_width=1)
    for pid, name, desc, pr, ps, act in products:
        if act:
            kb.add(InlineKeyboardButton(text=name, callback_data=f"clearprod_{pid}"))
    await callback.answer()
    await callback.message.answer("🗑️ Выберите пак для очистки:", reply_markup=kb)

@dp.callback_query(F.data.startswith("clearprod_"))
async def admin_clear_product(callback: types.CallbackQuery):
    pid = int(callback.data.split("_")[1])
    clear_product_content(pid)
    await callback.answer()
    await callback.message.edit_text("✅ Пак очищен!")

# ==================== АДМИН: БЭКАП ====================
@dp.message(F.text == "💾 Бэкап", lambda m: is_admin(m.from_user.id))
async def backup_menu_admin(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💾 Создать бэкап", callback_data="backup_create")],
        [InlineKeyboardButton(text="📦 Скачать БД", callback_data="backup_db")]
    ])
    await message.answer("💾 Бэкап", reply_markup=kb)

@dp.callback_query(F.data == "backup_create")
async def backup_create(callback: types.CallbackQuery):
    name = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
    path = f"{BACKUP_DIR}/{name}"
    with zipfile.ZipFile(path, 'w') as zf:
        zf.write(SHARED_DB_PATH, 'westvideo.db')
    await callback.answer()
    await callback.message.answer_document(FSInputFile(path), caption=f"📦 {name}")

@dp.callback_query(F.data == "backup_db")
async def backup_db(callback: types.CallbackQuery):
    if os.path.exists(SHARED_DB_PATH):
        await callback.answer()
        await callback.message.answer_document(FSInputFile(SHARED_DB_PATH), caption="📁 westvideo.db")
    else:
        await callback.answer("❌ БД не найдена!")

# ==================== ЗАПУСК ====================
async def set_commands():
    await bot.set_my_commands([BotCommand(command="start", description="Запуск")])

async def main():
    logger.info("🚀 Бот запущен!")
    logger.info(f"👑 Админ ID: {ADMIN_ID}")
    logger.info(f"🪞 Режим: {'ЗЕРКАЛО' if IS_MIRROR_MODE else 'ГЛАВНЫЙ'}")
    if not IS_MIRROR_MODE:
        await start_all_mirrors()
        logger.info("🪞 Все зеркала запущены")
    await set_commands()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())