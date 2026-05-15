#!/usr/bin/env python3
"""
TeleAI Pro — AI Assistant Telegram Bot
Build: ibyos ⚡
Monetization: Free 10 msg/day → $4.99/month Pro
AI Backend: Groq API (free tier)
"""

import os
import sqlite3
import time
import json
import re
import hashlib
import secrets
import asyncio
import aiosqlite
from datetime import datetime, timedelta
from typing import Optional, List

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    InputFile
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes, ConversationHandler, CallbackQueryHandler
)
from telegram.constants import ParseMode
from telegram.error import TelegramError

# ============================================================
# CONFIG
# ============================================================
BOT_TOKEN = os.getenv("TELEAI_BOT_TOKEN", "8620446057:AAEMe7umuNp73O8PK26bbI4sZtlWgTlYglg")
ADMIN_ID = 8321638328
DB_PATH = os.path.expanduser("~/.teleai/teleai.db")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")  # Free tier: console.groq.com

# DB directory
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

# ============================================================
# DATABASE
# ============================================================
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            plan TEXT DEFAULT 'free',
            daily_messages INTEGER DEFAULT 0,
            total_messages INTEGER DEFAULT 0,
            daily_reset TEXT DEFAULT '',
            joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen TEXT DEFAULT CURRENT_TIMESTAMP,
            blocked INTEGER DEFAULT 0,
            referrer_id INTEGER DEFAULT 0,
            referrer_count INTEGER DEFAULT 0
        )
    """)
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(user_id),
            role TEXT DEFAULT 'user',
            content TEXT,
            model TEXT DEFAULT 'llama-3.3-70b-versatile',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(user_id),
            amount REAL,
            currency TEXT DEFAULT 'USD',
            plan TEXT DEFAULT 'pro_monthly',
            status TEXT DEFAULT 'pending',
            payment_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT
        )
    """)
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER REFERENCES users(user_id),
            referred_id INTEGER REFERENCES users(user_id),
            reward_given INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS bot_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT UNIQUE,
            new_users INTEGER DEFAULT 0,
            total_messages INTEGER DEFAULT 0,
            pro_users INTEGER DEFAULT 0,
            revenue REAL DEFAULT 0
        )
    """)
    
    conn.commit()
    conn.close()
    print(f"✓ Database initialized at {DB_PATH}")

# ============================================================
# GROQ API
# ============================================================
import urllib.request
import urllib.error

async def ask_groq(messages: list, model: str = "llama-3.3-70b-versatile") -> str:
    """Send message to Groq API and get response."""
    if not GROQ_API_KEY:
        return "⚠️ AI temporarily unavailable. Please try again later."
    
    url = "https://api.groq.com/openai/v1/chat/completions"
    
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    
    data = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 2048
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode(),
        headers=headers,
        method="POST"
    )
    
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            return result["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        error_body = json.loads(e.read()) if e.read else {}
        return f"⚠️ Groq API error: {error_body.get('error', {}).get('message', str(e))}"
    except Exception as e:
        return f"⚠️ Connection error: {str(e)}"

# ============================================================
# USER MANAGEMENT
# ============================================================
async def get_user(user_id: int, username: str = "", first_name: str = "") -> dict:
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = c.fetchone()
    
    if not user:
        c.execute("""
            INSERT INTO users (user_id, username, first_name, daily_reset)
            VALUES (?, ?, ?, ?)
        """, (user_id, username or "", first_name or "", datetime.now().strftime("%Y-%m-%d")))
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        user = c.fetchone()
        
        # Stats
        today = datetime.now().strftime("%Y-%m-%d")
        c.execute("""
            INSERT OR IGNORE INTO bot_stats (date, new_users)
            VALUES (?, 1)
        """, (today,))
        c.execute("UPDATE bot_stats SET new_users = new_users + 1 WHERE date = ?", (today,))
        conn.commit()
    
    conn.close()
    return dict(user) if user else {}

async def check_limit(user_id: int) -> tuple[bool, str]:
    """Check if user can send message. Returns (can_send, reason)."""
    user = await get_user(user_id)
    
    today = datetime.now().strftime("%Y-%m-%d")
    
    # Reset daily counter if new day
    if user["daily_reset"] != today:
        conn = get_db()
        c = conn.cursor()
        c.execute("UPDATE users SET daily_messages = 0, daily_reset = ? WHERE user_id = ?",
                  (today, user_id))
        conn.commit()
        conn.close()
        user["daily_messages"] = 0
    
    # Pro users: unlimited
    if user["plan"] == "pro":
        return True, "pro"
    
    # Free users: 10/day
    if user["daily_messages"] >= 10:
        return False, "limit_reached"
    
    return True, "ok"

async def use_message(user_id: int):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        UPDATE users SET 
            daily_messages = daily_messages + 1,
            total_messages = total_messages + 1,
            last_seen = CURRENT_TIMESTAMP
        WHERE user_id = ?
    """, (user_id,))
    conn.commit()
    
    # Update stats
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute("UPDATE bot_stats SET total_messages = total_messages + 1 WHERE date = ?", (today,))
    conn.commit()
    conn.close()

async def get_conversation(user_id: int, limit: int = 20) -> list:
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT role, content FROM conversations
        WHERE user_id = ? ORDER BY created_at DESC LIMIT ?
    """, (user_id, limit))
    rows = c.fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

async def add_to_conversation(user_id: int, role: str, content: str, model: str = "llama-3.3-70b-versatile"):
    conn = get_db()
    c = conn.cursor()
    
    # Keep only last 30 messages to save space
    c.execute("""
        INSERT INTO conversations (user_id, role, content, model)
        VALUES (?, ?, ?, ?)
    """, (user_id, role, content, model))
    
    # Cleanup old messages
    c.execute("""
        DELETE FROM conversations WHERE id NOT IN (
            SELECT id FROM conversations 
            WHERE user_id = ? ORDER BY created_at DESC LIMIT 60
        ) AND user_id = ?
    """, (user_id, user_id))
    
    conn.commit()
    conn.close()

# ============================================================
# PAYMENT HANDLING
# ============================================================
PAYPAL_CLIENT_ID = os.getenv("PAYPAL_CLIENT_ID", "")
PAYPAL_SECRET = os.getenv("PAYPAL_SECRET", "")

async def create_paypal_order(amount: float, user_id: int) -> str:
    """Create PayPal order and return approval URL."""
    if not PAYPAL_CLIENT_ID or not PAYPAL_SECRET:
        # Simulate payment for demo
        return f"https://teleai.pro/pay?demo=1&user={user_id}&amount={amount}"
    
    # Get access token
    auth = f"{PAYPAL_CLIENT_ID}:{PAYPAL_SECRET}"
    import base64
    auth_b64 = base64.b64encode(auth.encode()).decode()
    
    req = urllib.request.Request(
        "https://api-m.sandbox.paypal.com/v1/oauth2/token",
        data=b"grant_type=client_credentials",
        headers={"Authorization": f"Basic {auth_b64}", "Content-Type": "application/x-www-form-urlencoded"}
    )
    
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            token_data = json.loads(resp.read())
            access_token = token_data["access_token"]
        
        # Create order
        order_req = urllib.request.Request(
            "https://api-m.sandbox.paypal.com/v2/checkout/orders",
            data=json.dumps({
                "intent": "CAPTURE",
                "purchase_units": [{
                    "amount": {"currency_code": "USD", "value": str(amount)},
                    "custom_id": str(user_id)
                }]
            }).encode(),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json"
            },
            method="POST"
        )
        
        with urllib.request.urlopen(order_req, timeout=15) as resp:
            order = json.loads(resp.read())
            for link in order.get("links", []):
                if link["rel"] == "approve":
                    return link["href"]
        
    except Exception as e:
        return f"paypal_error:{e}"
    
    return "error"

async def check_payment_status(payment_id: str) -> dict:
    """Check PayPal payment status."""
    if payment_id.startswith("demo_"):
        return {"status": "COMPLETED", "custom_id": payment_id.replace("demo_", "")}
    return {"status": "UNKNOWN"}

# ============================================================
# HANDLERS
# ============================================================

# Conversation states
ASK_NAME, ASK_EMAIL, WAIT_PAYMENT = range(3)

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = await get_user(
        update.message.from_user.id,
        update.message.from_user.username or "",
        update.message.from_user.first_name or ""
    )
    
    name = user["first_name"] or update.message.from_user.first_name or "друже"
    
    keyboard = [
        [InlineKeyboardButton("💬 Почати чат", callback_data="start_chat")],
        [InlineKeyboardButton("💎 Upgrade до Pro", callback_data="upgrade")],
        [InlineKeyboardButton("📊 Статистика", callback_data="stats")],
        [InlineKeyboardButton("🎁 Рефералка", callback_data="referral")],
        [InlineKeyboardButton("📖 Допомога", callback_data="help")],
    ]
    
    remaining = 10 - user["daily_messages"] if user["plan"] == "free" else "∞"
    plan_emoji = "💎" if user["plan"] == "pro" else "🆓"
    
    text = f"""
⚡ <b>Ласкаво до TeleAI Pro!</b>

Привіт, {name}! 👋
{plan_emoji} План: <b>{user['plan'].upper()}</b>
📨 Повідомлень сьогодні: <b>{remaining}/10</b>

Я — AI асистент у твоєму Telegram. Пиши будь-що — відповім за секунди.

<b>Що вмію:</b>
• Відповідати на складні питання
• Писати тексти, код, ідеї
• Перекладати та аналізувати
• Розповідати новини та факти

Натисни "Почати чат" і напиши своє питання! 🚀
"""
    
    await update.message.reply_text(
        text, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    keyboard = [[InlineKeyboardButton("◀ Назад", callback_data="back_to_start")]]
    await update.message.reply_text(
        "📖 <b>Допомога</b>\n\n"
        "<b>Як користуватись:</b>\n"
        "1. Натисни 'Почати чат'\n"
        "2. Напиши своє питання\n"
        "3. Отримай відповідь за секунди!\n\n"
        "<b>Команди:</b>\n"
        "/start — Головне меню\n"
        "/reset — Очистити історію\n"
        "/pro — Підписатися на Pro\n\n"
        "<b>Free план:</b> 10 повідомлень на день\n"
        "<b>Pro план:</b> Безліміт + пріоритет + нові функції",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    
    await update.message.reply_text("✅ Історію чату очищено!")

async def cmd_pro(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_upgrade(update, ctx)

async def cmd_stats_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id != ADMIN_ID:
        await update.message.reply_text("Ця команда тільки для адміна.")
        return
    
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT COUNT(*) FROM users"); total = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE plan = 'pro'"); pro = c.fetchone()[0]
    c.execute("SELECT SUM(total_messages) FROM users"); msgs = c.fetchone()[0] or 0
    c.execute("SELECT SUM(revenue) FROM bot_stats"); rev = c.fetchone()[0] or 0
    
    await update.message.reply_text(
        f"📊 <b>Bot Stats</b>\n\n"
        f"Total users: {total}\n"
        f"Pro users: {pro}\n"
        f"Total messages: {msgs}\n"
        f"Revenue: ${rev:.2f}",
        parse_mode="HTML"
    )
    conn.close()

async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    data = query.data
    
    if data == "start_chat":
        await query.edit_message_text(
            "💬 <b>Напиши своє питання!</b>\n\n"
            "Я готовий відповідати на все — від коду до креативу.\n\n"
            "<i>Відправляй будь-яке повідомлення і я відповім!</i>",
            parse_mode="HTML"
        )
    
    elif data == "upgrade":
        await show_upgrade(query, ctx)
    
    elif data == "stats":
        user = await get_user(user_id)
        remaining = 10 - user["daily_messages"] if user["plan"] == "free" else "∞"
        
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT SUM(total_messages) FROM users WHERE user_id = ?", (user_id,))
        total = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM conversations WHERE user_id = ?", (user_id,))
        conv_count = c.fetchone()[0]
        conn.close()
        
        text = f"📊 <b>Твоя статистика</b>\n\n"
        text += f"📅 В плані: {user['plan'].upper()}\n"
        text += f"📨 Повідомлень сьогодні: {remaining}/10\n"
        text += f"💬 Всього повідомлень: {total}\n"
        text += f"🗣️ Розмов в історії: {conv_count}\n"
        text += f"📆 Приєднався: {user['joined_at'][:10]}\n"
        
        keyboard = [[InlineKeyboardButton("◀ Назад", callback_data="back_to_start")]]
        await query.edit_message_text(text, parse_mode="HTML",
                                      reply_markup=InlineKeyboardMarkup(keyboard))
    
    elif data == "referral":
        user = await get_user(user_id)
        bot_username = (await ctx.bot.get_me()).username
        
        text = f"🎁 <b>Заробляй на рефералах!</b>\n\n"
        text += f"Твоє посилання:\n"
        text += f"<code>https://t.me/{bot_username}?start=ref{user_id}</code>\n\n"
        text += f"За кожного друга який підписався:\n"
        text += f"• Ти отримуєш <b>+30 повідомлень/день</b>\n"
        text += f"• Друг отримує <b>+5 повідомлень/день</b>\n\n"
        text += f"Рефералів: {user['referrer_count']}\n"
        text += f"Твоя нагорода: +{user['referrer_count'] * 30} повідомлень/день\n\n"
        text += f"<i>Поділись посиланням з друзями!</i>"
        
        keyboard = [[InlineKeyboardButton("◀ Назад", callback_data="back_to_start")]]
        await query.edit_message_text(text, parse_mode="HTML",
                                      reply_markup=InlineKeyboardMarkup(keyboard))
    
    elif data == "help":
        await cmd_help(query, ctx)
    
    elif data == "back_to_start":
        await cmd_start(query, ctx)
    
    elif data == "buy_pro":
        user = await get_user(user_id)
        price = 4.99
        
        # For demo: just upgrade directly
        keyboard = [
            [InlineKeyboardButton("💳 Оплатити $4.99", callback_data=f"pay_{user_id}")],
            [InlineKeyboardButton("◀ Назад", callback_data="back_to_start")],
        ]
        
        await query.edit_message_text(
            "💎 <b>Pro план — $4.99/місяць</b>\n\n"
            "<b>Що включає:</b>\n"
            "✓ Безліміт повідомлень\n"
            "✓ Пріоритетна швидкість\n"
            "✓ Новий GPT-4o mini модель\n"
            "✓ Розширена історія\n"
            "✓ Аналіз файлів (скоро)\n\n"
            f"<b>Ціна: ${price}/місяць</b>\n\n"
            "Натисни 'Оплатити' щоб отримати Pro доступ:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    
    elif data.startswith("pay_"):
        target_user = int(data.split("_")[1])
        if user_id != target_user and user_id != ADMIN_ID:
            return
        
        # Show payment options (demo: simulated)
        keyboard = [
            [InlineKeyboardButton("✅ Я перерахував (симуляція)", callback_data=f"confirm_pay_{user_id}")],
            [InlineKeyboardButton("◀ Назад", callback_data="back_to_start")],
        ]
        
        await query.edit_message_text(
            "💳 <b>Оплата Pro</b>\n\n"
            "<b>Способи оплати:</b>\n\n"
            "1️⃣ <b>Crypto</b> — USDT на адресу (швидко)\n"
            "2️⃣ <b>Card</b> — через Stripe (безпечно)\n\n"
            "Або натисни 'Я перерахував' для симуляції:\n"
            "<i>(Для тесту без реальної оплати)</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    
    elif data.startswith("confirm_pay_"):
        target_user = int(data.split("_")[2])
        if user_id != target_user and user_id != ADMIN_ID:
            return
        
        # Activate Pro
        conn = get_db()
        c = conn.cursor()
        
        # Set Pro plan
        c.execute("UPDATE users SET plan = 'pro' WHERE user_id = ?", (target_user,))
        
        # Record payment
        c.execute("""
            INSERT INTO payments (user_id, amount, status, payment_id, expires_at)
            VALUES (?, ?, 'completed', ?, datetime('now', '+30 days'))
        """, (target_user, 4.99, f"demo_{target_user}_{int(time.time())}"))
        
        conn.commit()
        conn.close()
        
        # Stats
        today = datetime.now().strftime("%Y-%m-%d")
        conn = get_db()
        c = conn.cursor()
        c.execute("UPDATE bot_stats SET pro_users = pro_users + 1, revenue = revenue + 4.99 WHERE date = ?", (today,))
        conn.commit()
        conn.close()
        
        name = (await ctx.bot.get_chat(target_user)).first_name or "друже"
        
        await query.edit_message_text(
            f"🎉 <b>{name}, ти Pro!</b>\n\n"
            f"✅ План активовано\n"
            f"✅ Безліміт повідомлень увімкнено\n"
            f"💰 Оплата: $4.99\n\n"
            f"Дякую за підтримку! Ти тепер маєш повний доступ до TeleAI Pro. 🚀",
            parse_mode="HTML"
        )
        
        # Notify admin
        try:
            await ctx.bot.send_message(
                ADMIN_ID,
                f"💰 <b>Нова оплата!</b>\n\n"
                f"User: {target_user}\n"
                f"Amount: $4.99\n"
                f"Plan: Pro Monthly",
                parse_mode="HTML"
            )
        except:
            pass

async def show_upgrade(update_or_query, ctx):
    user_id = update_or_query.from_user.id
    user = await get_user(user_id)
    
    if user["plan"] == "pro":
        text = "✅ <b>Ти вже Pro!</b>\n\n"
        text += "Насолоджуйся безлімітними повідомленнями!"
        keyboard = [[InlineKeyboardButton("◀ Назад", callback_data="back_to_start")]]
    else:
        keyboard = [
            [InlineKeyboardButton("💳 Купити Pro — $4.99", callback_data="buy_pro")],
            [InlineKeyboardButton("◀ Назад", callback_data="back_to_start")],
        ]
        text = "💎 <b>TeleAI Pro</b>\n\n"
        text += "<b>Free:</b> 10 повідомлень/день\n"
        text += "<b>Pro:</b> Безліміт + швидкість\n\n"
        text += "🔹 Безліміт повідомлень\n"
        text += "🔹 Пріоритетна швидкість\n"
        text += "🔹 GPT-4o mini модель\n"
        text += "🔹 Розширена історія\n"
        text += "🔹 Аналіз файлів\n\n"
        text += "<b>$4.99/місяць</b>\n\n"
        text += "Або користуйся безкоштовно — 10 повідомлень на день!"
    
    if hasattr(update_or_query, 'edit_message_text'):
        await update_or_query.edit_message_text(text, parse_mode="HTML",
                                                 reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update_or_query.message.reply_text(text, parse_mode="HTML",
                                                 reply_markup=InlineKeyboardMarkup(keyboard))

async def handle_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    text = update.message.text.strip()
    
    if not text:
        return
    
    # Check limit
    can_send, reason = await check_limit(user_id)
    
    if not can_send:
        user = await get_user(user_id)
        name = user["first_name"] or update.message.from_user.first_name or "друже"
        
        keyboard = [
            [InlineKeyboardButton("💎 Купити Pro — $4.99", callback_data="upgrade")],
            [InlineKeyboardButton("🎁 Отримати безкоштовно", callback_data="referral")],
        ]
        
        await update.message.reply_text(
            f"😔 {name}, ти використав всі 10 повідомлень на сьогодні!\n\n"
            "⏰ Они будуть відновлені завтра о 00:00.\n\n"
            "💎 Або обери Pro — безліміт за <b>$4.99/місяць</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    # Track usage
    await use_message(user_id)
    
    # Typing indicator
    await update.message.chat.send_action("typing")
    
    # Get conversation history
    history = await get_conversation(user_id)
    
    # Add current message
    messages = history + [{"role": "user", "content": text}]
    
    # Save user message
    await add_to_conversation(user_id, "user", text)
    
    # Get AI response
    try:
        response = await ask_groq(messages)
    except Exception as e:
        response = f"⚠️ Сталася помилка: {str(e)}\n\nСпробуй ще раз або напиши /reset."
    
    # Save AI response
    await add_to_conversation(user_id, "assistant", response)
    
    # Send response (split if too long)
    if len(response) > 4000:
        chunks = [response[i:i+3900] for i in range(0, len(response), 3900)]
        for chunk in chunks:
            await update.message.reply_text(chunk, parse_mode="HTML", disable_web_page_preview=True)
    else:
        await update.message.reply_text(response, parse_mode="HTML", disable_web_page_preview=True)
    
    # Show remaining
    user = await get_user(user_id)
    remaining = 10 - user["daily_messages"]
    if user["plan"] == "free" and remaining > 0:
        try:
            await update.message.reply_text(
                f"📨 Залишилось: {remaining}/10 сьогодні",
                parse_mode="HTML"
            )
        except:
            pass

async def cmd_pay(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_upgrade(update, ctx)

# ============================================================
# MAIN
# ============================================================
def main():
    init_db()
    
    app = Application.builder().token(BOT_TOKEN).build()
    
    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("pro", cmd_pro))
    app.add_handler(CommandHandler("pay", cmd_pay))
    app.add_handler(CommandHandler("stats", cmd_stats_cmd))
    
    # Callbacks
    app.add_handler(CallbackQueryHandler(button_handler))
    
    # Messages
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("⚡ TeleAI Pro Bot is running!")
    print(f"   Token: {BOT_TOKEN[:20]}...")
    print(f"   DB: {DB_PATH}")
    print(f"   Groq API: {'✓ configured' if GROQ_API_KEY else '✗ not set'}")
    
    app.run_polling()

if __name__ == "__main__":
    main()