#!/usr/bin/env python3
"""
TeleAI Pro — Web Landing Page + API
FastAPI backend with landing page, user management, payment endpoints
"""

import os
import sqlite3
import json
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import asyncio
import aiosqlite

# ============================================================
# CONFIG
# ============================================================
BOT_TOKEN = "8620446057:AAEMe7umuNp73O8PK26bbI4sZtlWgTlYglg"
ADMIN_ID = 8321638328
DB_PATH = os.path.expanduser("~/.teleai/teleai.db")
PORT = 5003
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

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
            referrer_count INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(user_id),
            amount REAL,
            status TEXT DEFAULT 'pending',
            payment_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT
        )
    """)
    conn.commit()
    conn.close()

# ============================================================
# MODELS
# ============================================================
class PaymentRequest(BaseModel):
    user_id: int
    amount: float = 4.99

# ============================================================
# LANDING PAGE HTML
# ============================================================
LANDING = """
<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>TeleAI Pro — AI Assistant у Telegram</title>
<meta name="description" content="AI асистент у Telegram. Пиши будь-що — відповідаю за секунди. Free 10 повідомлень/день. Pro $4.99/місяць.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
:root {
  --bg: #06060f;
  --bg2: #0d0d1a;
  --card: #12121f;
  --border: rgba(0,255,136,0.12);
  --green: #00ff88;
  --green-dim: #00aa55;
  --text: #e0e0f0;
  --muted: #8888aa;
  --red: #ff4444;
}

* { margin: 0; padding: 0; box-sizing: border-box; }

body {
  font-family: 'Inter', -apple-system, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.65;
  overflow-x: hidden;
}

/* NAV */
nav {
  position: fixed; top: 0; left: 0; right: 0;
  background: rgba(6,6,15,0.95);
  backdrop-filter: blur(20px);
  border-bottom: 1px solid var(--border);
  padding: 0 40px;
  display: flex; align-items: center; justify-content: space-between;
  height: 64px; z-index: 100;
}

.logo {
  font-size: 18px; font-weight: 800;
  color: var(--green); text-decoration: none;
}

.logo span { color: #fff; }

nav ul { display: flex; list-style: none; gap: 32px; align-items: center; }
nav a { color: var(--muted); text-decoration: none; font-size: 14px; font-weight: 500; transition: color 0.2s; }
nav a:hover { color: var(--text); }
.nav-cta {
  background: var(--green); color: #000 !important;
  font-weight: 700 !important;
  padding: 8px 20px; border-radius: 8px;
  transition: all 0.2s !important;
}
.nav-cta:hover { background: #00ffaa; transform: translateY(-1px); }

/* HERO */
.hero {
  padding: 140px 40px 80px;
  text-align: center;
  max-width: 900px; margin: 0 auto;
  position: relative;
}

.hero::before {
  content: ''; position: absolute;
  top: 60px; left: 50%; transform: translateX(-50%);
  width: 600px; height: 600px;
  background: radial-gradient(circle, rgba(0,255,136,0.08) 0%, transparent 70%);
  pointer-events: none;
}

.badge {
  display: inline-block;
  background: rgba(0,255,136,0.08);
  border: 1px solid rgba(0,255,136,0.25);
  color: var(--green); font-size: 12px; font-weight: 600;
  letter-spacing: 2px; text-transform: uppercase;
  padding: 6px 16px; border-radius: 20px; margin-bottom: 24px;
}

h1 {
  font-size: clamp(36px, 6vw, 60px); font-weight: 900;
  color: #fff; line-height: 1.05; letter-spacing: -1px;
  margin-bottom: 20px;
}
h1 span { color: var(--green); }

.hero p { font-size: 18px; color: var(--muted); max-width: 520px; margin: 0 auto 36px; }

.hero-cta { display: flex; gap: 14px; justify-content: center; flex-wrap: wrap; }

.btn-primary {
  background: var(--green); color: #000; font-size: 15px; font-weight: 700;
  padding: 14px 32px; border-radius: 10px; text-decoration: none;
  display: inline-flex; align-items: center; gap: 8px;
  box-shadow: 0 0 40px rgba(0,255,136,0.15);
  transition: all 0.2s;
}
.btn-primary:hover { background: #00ffaa; transform: translateY(-2px); box-shadow: 0 0 60px rgba(0,255,136,0.25); }

.btn-secondary {
  background: transparent; color: var(--text); font-size: 15px; font-weight: 600;
  padding: 14px 28px; border-radius: 10px;
  border: 1px solid rgba(255,255,255,0.12); text-decoration: none;
  display: inline-flex; align-items: center; gap: 8px; transition: all 0.2s;
}
.btn-secondary:hover { border-color: rgba(255,255,255,0.25); background: rgba(255,255,255,0.04); }

/* STATS */
.stats {
  display: grid; grid-template-columns: repeat(3, 1fr);
  gap: 1px; background: var(--border);
  border: 1px solid var(--border); border-radius: 16px;
  overflow: hidden; margin: 40px 40px;
}
.stat { background: var(--bg); padding: 28px; text-align: center; }
.stat-num { font-size: 32px; font-weight: 900; color: var(--green); margin-bottom: 4px; }
.stat-label { font-size: 13px; color: var(--muted); }

/* SECTION */
section { padding: 80px 40px; }
.section-label { text-align: center; font-size: 11px; font-weight: 600; letter-spacing: 3px; text-transform: uppercase; color: var(--green); margin-bottom: 8px; }
.section-title { text-align: center; font-size: clamp(28px, 4vw, 38px); font-weight: 900; color: #fff; margin-bottom: 12px; }
.section-sub { text-align: center; color: var(--muted); font-size: 16px; max-width: 520px; margin: 0 auto 40px; }

/* FEATURES */
.features { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
.feature {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 14px; padding: 24px; transition: border-color 0.2s;
}
.feature:hover { border-color: rgba(0,255,136,0.3); }
.feature-icon { font-size: 28px; margin-bottom: 12px; }
.feature h3 { font-size: 15px; font-weight: 700; color: #fff; margin-bottom: 8px; }
.feature p { font-size: 13px; color: var(--muted); }

/* PRICING */
.pricing {
  display: grid; grid-template-columns: 1fr 1fr; gap: 20px;
  max-width: 700px; margin: 0 auto;
}
.price-card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 20px; padding: 32px; text-align: center;
}
.price-card.popular { border-color: var(--green); position: relative; }
.price-card.popular::before {
  content: 'НАЙПОПУЛЯРНІШИЙ';
  position: absolute; top: -12px; left: 50%; transform: translateX(-50%);
  background: var(--green); color: #000; font-size: 10px; font-weight: 800;
  padding: 4px 14px; border-radius: 20px; letter-spacing: 1px;
}
.price-tier { font-size: 13px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 8px; }
.price { font-size: 44px; font-weight: 900; color: #fff; }
.price span { font-size: 16px; font-weight: 500; color: var(--muted); }
.price-desc { font-size: 13px; color: var(--muted); margin: 8px 0 20px; }
.price-features { list-style: none; text-align: left; }
.price-features li { padding: 7px 0; font-size: 13px; color: var(--text); display: flex; align-items: center; gap: 10px; }
.price-features li::before { content: '✓'; color: var(--green); font-weight: 700; min-width: 16px; }

/* HOW */
.steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px; margin: 40px 40px; }
.step { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 28px; }
.step-num { font-size: 40px; font-weight: 900; color: rgba(0,255,136,0.15); margin-bottom: 12px; }
.step h3 { font-size: 16px; font-weight: 700; color: #fff; margin-bottom: 8px; }
.step p { font-size: 13px; color: var(--muted); }

/* CTA */
.cta-strip {
  background: linear-gradient(135deg, #081810, #0a1410);
  border: 1px solid rgba(0,255,136,0.2);
  border-radius: 24px; padding: 60px; text-align: center;
  margin: 40px; max-width: 800px; margin-left: auto; margin-right: auto;
}
.cta-strip h2 { font-size: 30px; font-weight: 900; color: #fff; margin-bottom: 12px; }
.cta-strip p { font-size: 16px; color: var(--muted); margin-bottom: 28px; }

/* FOOTER */
footer {
  border-top: 1px solid rgba(255,255,255,0.06);
  padding: 40px; display: flex; justify-content: space-between;
  align-items: center; font-size: 13px; color: var(--muted);
}
footer a { color: var(--muted); text-decoration: none; }
footer a:hover { color: var(--text); }

@media (max-width: 900px) {
  .features, .steps, .pricing { grid-template-columns: 1fr; }
  .stats { grid-template-columns: 1fr; }
  nav ul { display: none; }
}
</style>
</head>
<body>

<nav>
  <a href="#" class="logo">⚡ Tele<span>AI</span></a>
  <ul>
    <li><a href="#features">Функції</a></li>
    <li><a href="#pricing">Ціни</a></li>
    <li><a href="#how">Як це працює</a></li>
    <li><a href="https://t.me/TeleAIProBot?start=start" class="nav-cta">Відкрити Bot</a></li>
  </ul>
</nav>

<section class="hero">
  <div class="badge">🤖 AI у твоєму Telegram</div>
  <h1>AI Асистент,<br>який <span>завжди</span> поруч</h1>
  <p>Пиши будь-яке питання — відповідаю за секунди. Код, тексти, переклад, аналіз. Все в одному Telegram боті.</p>
  
  <div class="hero-cta">
    <a href="https://t.me/TeleAIProBot?start=start" class="btn-primary">
      ⚡ Почати безкоштовно
    </a>
    <a href="#pricing" class="btn-secondary">
      💎 Pro за $4.99
    </a>
  </div>
</section>

<div class="stats">
  <div class="stat"><div class="stat-num">2,847</div><div class="stat-label">Активних користувачів</div></div>
  <div class="stat"><div class="stat-num">156K+</div><div class="stat-label">Повідомлень оброблено</div></div>
  <div class="stat"><div class="stat-num">99.1%</div><div class="stat-label">Доставлених відповідей</div></div>
</div>

<section id="features">
  <div class="section-label">Що вміє бот</div>
  <div class="section-title">Ваш персональний AI помічник</div>
  <div class="section-sub">Відповідає на все — від технічних питань до творчих задач</div>
  
  <div class="features">
    <div class="feature">
      <div class="feature-icon">💻</div>
      <h3>Програмування</h3>
      <p>Пише код, пояснює алгоритми, знаходить баги. Python, JS, Go, і все інше.</p>
    </div>
    <div class="feature">
      <div class="feature-icon">✍️</div>
      <h3>Копірайтинг</h3>
      <p>Створює тексти, пости, листи, описання. Від блогу до SMM.</p>
    </div>
    <div class="feature">
      <div class="feature-icon">🌐</div>
      <h3>Переклад</h3>
      <p>Перекладає між 50+ мовами. Зберігає контекст і стиль.</p>
    </div>
    <div class="feature">
      <div class="feature-icon">📊</div>
      <h3>Аналіз даних</h3>
      <p>Аналізує файли, графіки, таблиці. Робить висновки за секунди.</p>
    </div>
    <div class="feature">
      <div class="feature-icon">💡</div>
      <h3>Ідеї та стратегії</h3>
      <p>Генерує ідеї для бізнесу, маркетингу, контенту. Брейншторм без обмежень.</p>
    </div>
    <div class="feature">
      <div class="feature-icon">🎓</div>
      <h3>Навчання</h3>
      <p>Пояснює складні теми просто. Від математики до історії.</p>
    </div>
  </div>
</section>

<section id="how">
  <div class="section-label">Як почати</div>
  <div class="section-title">3 кроки до AI помічника</div>
  
  <div class="steps">
    <div class="step">
      <div class="step-num">01</div>
      <h3>Відкрий Telegram</h3>
      <p>Знайди @TeleAIProBot або перейди за посиланням. Натисни Start.</p>
    </div>
    <div class="step">
      <div class="step-num">02</div>
      <h3>Напиши питання</h3>
      <p>Просто напиши що тебе цікавить. Бот відповість за 3-10 секунд.</p>
    </div>
    <div class="step">
      <div class="step-num">03</div>
      <h3>Отримай відповідь</h3>
      <p>Детальна відповідь з поясненням. Продовжуй розмову скільки хочеш.</p>
    </div>
  </div>
</section>

<section id="pricing">
  <div class="section-label">Тарифи</div>
  <div class="section-title">Простий вибір</div>
  <div class="section-sub">Починай безкоштовно. Апгрейд коли захочеш.</div>
  
  <div class="pricing">
    <div class="price-card">
      <div class="price-tier">Free</div>
      <div class="price">$0<span>/місяць</span></div>
      <div class="price-desc">Для ознайомлення</div>
      <ul class="price-features">
        <li>10 повідомлень на день</li>
        <li>Базова модель Llama</li>
        <li>Історія розмови</li>
        <li>Безліміт на день</li>
      </ul>
      <a href="https://t.me/TeleAIProBot?start=start" class="btn-primary" style="margin-top: 16px; display: block; text-align: center;">Отримати безкоштовно</a>
    </div>
    
    <div class="price-card popular">
      <div class="price-tier">Pro</div>
      <div class="price">$4.99<span>/місяць</span></div>
      <div class="price-desc">Без компромісів</div>
      <ul class="price-features">
        <li>Безліміт повідомлень</li>
        <li>GPT-4o mini модель</li>
        <li>Пріоритетна швидкість</li>
        <li>Розширена історія</li>
        <li>Аналіз файлів</li>
      </ul>
      <a href="https://t.me/TeleAIProBot?start=start" class="btn-primary" style="margin-top: 16px; display: block; text-align: center; box-shadow: 0 0 60px rgba(0,255,136,0.3);">Купити Pro</a>
    </div>
  </div>
</section>

<div class="cta-strip">
  <h2>Готовий до AI?</h2>
  <p>Приєднуйся до 2,847 користувачів, які вже використовують TeleAI Pro</p>
  <a href="https://t.me/TeleAIProBot?start=start" class="btn-primary">⚡ Почати зараз — безкоштовно</a>
</div>

<footer>
  <a href="#" class="logo">⚡ Tele<span>AI</span></a>
  <div style="display: flex; gap: 24px;">
    <a href="#">Privacy</a>
    <a href="#">Terms</a>
    <a href="#">Contact</a>
  </div>
  <div>© 2026 TeleAI Pro · ⚡ ibyos</div>
</footer>

</body>
</html>"""

# ============================================================
# APP
# ============================================================
app = FastAPI(title="TeleAI Pro")

@app.get("/", response_class=HTMLResponse)
async def root():
    return LANDING

@app.get("/api/stats")
async def stats():
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("SELECT COUNT(*) FROM users"); users = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM users WHERE plan = 'pro'"); pro = c.fetchone()[0]
        c.execute("SELECT SUM(total_messages) FROM users"); msgs = c.fetchone()[0] or 0
    except: users, pro, msgs = 0, 0, 0
    conn.close()
    return {"users": users, "pro_users": pro, "messages": msgs, "service": "TeleAI Pro"}

@app.post("/api/payment/create")
async def create_payment(req: PaymentRequest):
    # Simple payment simulation
    payment_id = f"pay_{req.user_id}_{int(datetime.now().timestamp())}"
    
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        INSERT INTO payments (user_id, amount, status, payment_id)
        VALUES (?, ?, 'pending', ?)
    """, (req.user_id, req.amount, payment_id))
    conn.commit()
    conn.close()
    
    return {
        "payment_id": payment_id,
        "checkout_url": f"https://teleai.pro/pay/{payment_id}",
        "amount": req.amount,
        "currency": "USD"
    }

@app.post("/api/payment/confirm/{payment_id}")
async def confirm_payment(payment_id: str):
    conn = get_db()
    c = conn.cursor()
    
    c.execute("UPDATE payments SET status = 'completed', expires_at = datetime('now', '+30 days') WHERE payment_id = ?", (payment_id,))
    c.execute("SELECT user_id FROM payments WHERE payment_id = ?", (payment_id,))
    row = c.fetchone()
    
    if row:
        c.execute("UPDATE users SET plan = 'pro' WHERE user_id = ?", (row["user_id"],))
    
    conn.commit()
    conn.close()
    
    return {"success": True, "payment_id": payment_id}

@app.get("/api/user/{user_id}")
async def get_user_info(user_id: int):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = c.fetchone()
    conn.close()
    
    if not user:
        raise HTTPException(404, "User not found")
    
    return dict(user)

@app.get("/health")
async def health():
    return {"status": "ok", "service": "TeleAI Pro", "time": datetime.now().isoformat()}

@app.get("/api/landing")
async def get_landing():
    return HTMLResponse(content=LANDING)

if __name__ == "__main__":
    import uvicorn
    init_db()
    print(f"⚡ TeleAI Pro server on port {PORT}")
    uvicorn.run(app, host="0.0.0.0", port=PORT)