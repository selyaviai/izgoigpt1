#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import json
import time
import aiohttp
import logging
import re
import base64
from typing import Dict, List

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.client.default import DefaultBotProperties
from aiohttp import web


# ================= CONFIG =================
load_dotenv()

API_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("IzgoiGPT")

bot = Bot(token=API_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()

session: aiohttp.ClientSession = None

memory: Dict[str, List[dict]] = {}
last_req = {}



# ================= MEMORY =================
MEM_FILE = "memory.json"

def load_memory():
    global memory
    if os.path.exists(MEM_FILE):
        memory = json.load(open(MEM_FILE, "r", encoding="utf-8"))

def save_memory():
    json.dump(memory, open(MEM_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def mem(uid):
    return memory.get(str(uid), [])[-6:]

def add_mem(uid, role, content):
    uid = str(uid)
    memory.setdefault(uid, []).append({"role": role, "content": content})
    memory[uid] = memory[uid][-10:]
    save_memory()

# ================= SPEED =================
def spam(uid):
    now = time.time()
    if uid in last_req and now - last_req[uid] < 0.7:
        return True
    last_req[uid] = now
    return False

# ================= DETECT MATH =================
def is_math(text: str) -> bool:
    return bool(re.search(r"[0-9\+\-\*/=√x]|sin|cos|tg|\\", text.lower()))

# ================= CLEAN TELEGRAM =================
def clean(text: str) -> str:
    if not text:
        return "Ошибка"

    text = text.replace("```", "")
    text = text.replace("**", "")
    text = text.replace("__", "")

    # убираем мусорные символы
    text = re.sub(r"\[.*?\]\(.*?\)", "", text)

    return text.strip()[:3900]

# ================= PROMPTS =================
SYSTEM_MATH = """
Ты IzgoiGPT (Photomath режим).

ОБЯЗАТЕЛЬНЫЙ ФОРМАТ:

📌 Дано:
(кратко условие)

📌 Решение:
1) шаг
2) шаг
3) шаг

📌 Ответ:
(только итог)

ПРАВИЛА:
- без LaTeX
- без воды
- аккуратно как в учебнике
"""

SYSTEM_CHAT = """
Ты IzgoiGPT — живой AI ассистент.
Отвечай просто, дружелюбно и коротко.
"""

# ================= MISTRAL =================
async def ask(messages):
    async with session.post(
        MISTRAL_URL,
        headers={
            "Authorization": f"Bearer {MISTRAL_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": "mistral-large-latest",
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 900
        }
    ) as r:
        data = await r.json()
        return data["choices"][0]["message"]["content"]

# ================= UI =================
def math_buttons():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🧠 проще", callback_data="simple"),
            InlineKeyboardButton(text="🔁 заново", callback_data="retry")
        ],
        [
            InlineKeyboardButton(text="📌 шаги", callback_data="steps")
        ]
    ])

# ================= TEXT =================
async def handle_text(uid, text):
    system = SYSTEM_MATH if is_math(text) else SYSTEM_CHAT

    messages = [{"role": "system", "content": system}]
    messages += mem(uid)
    messages.append({"role": "user", "content": text})

    ans = await ask(messages)

    add_mem(uid, "user", text)
    add_mem(uid, "assistant", ans)

    return ans, is_math(text)

# ================= START =================
@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(
        "🤖 <b>IzgoiGPT</b> на базе Mistral AI\n\n"
        "🧮 математика (Photomath режим)\n"
        "💬 чат\n"
        "📸 фото задачи\n\n"
        "Просто напиши что-нибудь 👇"
    )

# ================= TEXT =================
@dp.message(F.text)
async def text(m: Message):
    if spam(m.from_user.id):
        return

    await bot.send_chat_action(m.chat.id, "typing")

    ans, math = await handle_text(m.from_user.id, m.text)

    if math:
        await m.answer(clean(ans), reply_markup=math_buttons())
    else:
        await m.answer(clean(ans))

# ================= PHOTO =================
@dp.message(F.photo)
async def photo(m: Message):
    if spam(m.from_user.id):
        return

    await bot.send_chat_action(m.chat.id, "upload_photo")

    file = await bot.get_file(m.photo[-1].file_id)
    img = await bot.download_file(file.file_path)

    img_b64 = base64.b64encode(img.read()).decode()

    messages = [
        {"role": "system", "content": SYSTEM_MATH},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Реши задачу"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}}
            ]
        }
    ]

    ans = await ask(messages)

    await m.answer(clean(ans), reply_markup=math_buttons())

# ================= CALLBACK =================
@dp.callback_query(F.data.in_(["simple", "retry", "steps"]))
async def cb(c: CallbackQuery):
    data = {
        "simple": "Объясни проще",
        "retry": "Реши заново",
        "steps": "Покажи решение пошагово"
    }

    await c.message.answer(data[c.data])
    await c.answer()

# ================= RUN =================
async def on_start():
    global session
    session = aiohttp.ClientSession()
    load_memory()
    logger.info("🚀 IzgoiGPT FIXED RUNNING")

async def on_stop():
    await session.close()
    save_memory()

if __name__ == "__main__":
    dp.startup.register(on_start)
    dp.shutdown.register(on_stop)

    dp.run_polling(bot)