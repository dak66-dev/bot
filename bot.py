# bot.py
import os
import json
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton, InputMediaPhoto, InputMediaVideo
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram import Router
from datetime import datetime

# --- Чтение конфигурации из per.txt ---
def load_config():
    config = {}
    try:
        with open("per.txt", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and "=" in line:
                    key, value = line.split("=", 1)
                    config[key.strip()] = value.strip()
        return config
    except FileNotFoundError:
        raise Exception("Файл per.txt не найден. Убедитесь, что он находится в той же папке, что и bot.py")
    except Exception as e:
        raise Exception(f"Ошибка при чтении per.txt: {e}")

config = load_config()

BOT_TOKEN = config["BOT_TOKEN"]
CHANNEL_ID = int(config["CHANNEL_ID"])
ADMIN_ID = int(config["ADMIN_ID"])

# --- Загрузка банов и модерации ---
BANS_FILE = "banned_users.json"
MODERATED_FILE = "moderated_users.json"

def load_bans():
    if os.path.exists(BANS_FILE):
        with open(BANS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_bans():
    with open(BANS_FILE, "w", encoding="utf-8") as f:
        json.dump(banned_users, f, ensure_ascii=False, indent=4)

def load_moderated():
    if os.path.exists(MODERATED_FILE):
        with open(MODERATED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_moderated():
    with open(MODERATED_FILE, "w", encoding="utf-8") as f:
        json.dump(moderated_users, f, ensure_ascii=False, indent=4)

# --- Глобальные переменные ---
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
router = Router()

# --- Хранилище ---
pending_messages = {}
recent_posts = []
banned_users = load_bans()           # {user_id: "причина"}
moderated_users = load_moderated()   # {user_id: "причина"}
media_groups = {}

# --- Админ-панель ---
admin_kb = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="/last"),
            KeyboardButton(text="/bans"),
            KeyboardButton(text="/help")
        ],
    ],
    resize_keyboard=True
)

# --- Текст помощи ---
HELP_TEXT_USER = (
    "<b>📬 Связь с админом</b>\n"
    "Если у вас есть вопрос, жалоба или предложение — используйте:\n"
    "<code>/report</code> — отправить сообщение администратору"
)

HELP_TEXT_ADMIN = (
    "🛡 <b>Админ-панель</b>\n\n"
    "• <code>/last</code> — последние 15 сообщений\n"
    "• <code>/bans</code> — список забаненных\n"
    "• <code>/moderated</code> — пользователи в ручной модерации\n"
    "• <code>/moderate ID Причина</code> — включить модерацию\n"
    "• <code>/unmoderate ID</code> — отключить модерацию\n"
    "• <code>/reply ID Сообщение</code> — ответить пользователю\n"
    "• <code>/post Текст</code> — опубликовать в канал\n"
    "• <code>/help</code> — это сообщение"
)


# --- Старт ---
@router.message(Command("start"))
async def start_cmd(message: Message):
    if message.from_user.id == ADMIN_ID:
        await message.answer(HELP_TEXT_ADMIN, reply_markup=admin_kb, parse_mode="HTML")
    else:
        await message.answer("Привет! Ты можешь отправлять любые сообщения — они публикуются сразу.")
        await message.answer(HELP_TEXT_USER, parse_mode="HTML")


# --- Команда /help ---
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.from_user.id == ADMIN_ID:
        await message.answer(HELP_TEXT_ADMIN, reply_markup=admin_kb, parse_mode="HTML")
    else:
        await message.answer(HELP_TEXT_USER, parse_mode="HTML")


# --- Команда /report — пользователь пишет админу ---
@router.message(Command("report"))
async def cmd_report(message: Message):
    if message.from_user.id == ADMIN_ID:
        return

    text = message.text[len("/report"):].strip()
    if not text:
        await message.answer("UsageId: /report Ваше сообщение админу")
        return

    user = message.from_user
    username = f"@{user.username}" if user.username else "Без юзернейма"
    full_msg = (
        f"📬 <b>Сообщение от пользователя</b>\n"
        f"ID: <code>{user.id}</code>\n"
        f"Юзернейм: {username}\n"
        f"Сообщение:\n{htmlspecialchars(text)}"
    )

    await bot.send_message(ADMIN_ID, full_msg, parse_mode="HTML")


# --- Команда /moderate ID Причина ---
@router.message(Command("moderate"))
async def cmd_moderate(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    args = message.text.split(maxsplit=2)
    if len(args) < 2:
        await message.answer("UsageId: /moderate <ID> <причина>")
        return

    try:
        user_id = int(args[1])
        reason = args[2].strip() if len(args) > 2 else "Не указана"
        moderated_users[user_id] = reason
        save_moderated()

        user = await bot.get_chat(user_id)
        username = f"@{user.username}" if user.username else "Без юзернейма"
        await message.answer(f"✅ Пользователь {user_id} ({username}) теперь в ручной модерации.\nПричина: {reason}")

        # Уведомление пользователю
        await bot.send_message(
            user_id,
            f"⚠️ Вам включена ручная модерация.\nПричина: {reason}\n\n{HELP_TEXT_USER}",
            parse_mode="HTML"
        )
    except ValueError:
        await message.answer("UsageId: ID должно быть числом.")


# --- Команда /unmoderate ID ---
@router.message(Command("unmoderate"))
async def cmd_unmoderate(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    args = message.text.split()
    if len(args) != 2:
        await message.answer("UsageId: /unmoderate <ID>")
        return

    try:
        user_id = int(args[1])
        if user_id in moderated_users:
            del moderated_users[user_id]
            save_moderated()
            await message.answer(f"✅ Модерация для {user_id} отключена.")
            await bot.send_message(user_id, "✅ Ручная модерация отключена. Вы можете отправлять сообщения напрямую.")
        else:
            await message.answer(f"❌ Пользователь {user_id} не в ручной модерации.")
    except ValueError:
        await message.answer("UsageId: ID должно быть числом.")


# --- Команда /moderated — список ---
@router.message(Command("moderated"))
async def cmd_moderated(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    if not moderated_users:
        await message.answer("📋 Нет пользователей в ручной модерации.")
        return

    lst = ""
    for uid, reason in moderated_users.items():
        try:
            user = await bot.get_chat(uid)
            username = f"@{user.username}" if user.username else "Без юзернейма"
        except:
            username = "Неизвестный"
        lst += f"• ID <code>{uid}</code> {username}: {reason}\n"

    await message.answer(f"📋 Пользователи в ручной модерации:\n\n{lst}", parse_mode="HTML")


# --- Команда /reply ID Сообщение ---
@router.message(Command("reply"))
async def cmd_reply(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    args = message.text.split(maxsplit=2)
    if len(args) < 3:
        await message.answer("UsageId: /reply <ID> <сообщение>")
        return

    try:
        user_id = int(args[1])
        reply_text = args[2].strip()

        await bot.send_message(user_id, f"📬 Ответ от администратора:\n\n{htmlspecialchars(reply_text)}", parse_mode="HTML")
        await message.answer("✅ Сообщение отправлено пользователю.")
    except ValueError:
        await message.answer("UsageId: ID должно быть числом.")


# --- /post, /last, /ban — без изменений ---
@router.message(Command("post"))
async def cmd_post(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    text = message.text[len("/post"):].strip()
    if not text:
        await message.answer("UsageId: /post Текст сообщения")
        return
    try:
        await bot.send_message(chat_id=CHANNEL_ID, text=text)
        timestamp = datetime.now().strftime("%H:%M:%S")
        content_preview = text[:50] + "..." if len(text) > 50 else text
        recent_posts.append((timestamp, "ID<Админ>", content_preview))
        if len(recent_posts) > 15:
            recent_posts.pop(0)
        await message.answer("✅ Опубликовано.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

@router.message(Command("last"))
async def cmd_last(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    if not recent_posts:
        await message.answer("Пока нет сообщений.")
        return
    log = "📌 Последние 15 сообщений:\n\n"
    for time, user_display, content in reversed(recent_posts):
        log += f"[{time}] {user_display}: {content}\n"
    await message.answer(log)

@router.message(Command("ban"))
async def cmd_ban(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    args = message.text.split(maxsplit=2)
    if len(args) < 2:
        await message.answer("UsageId: /ban <ID> <причина>")
        return
    try:
        user_id = int(args[1])
        reason = args[2].strip() if len(args) > 2 else "Не указана"
        banned_users[user_id] = reason
        save_bans()
        user = await bot.get_chat(user_id)
        username = f"@{user.username}" if user.username else "Без юзернейма"
        await message.answer(f"✅ {user_id} ({username}) забанен.\nПричина: {reason}")
        await bot.send_message(user_id, f"❌ Вы забанены.\nПричина: {reason}\n\n{HELP_TEXT_USER}", parse_mode="HTML")
    except ValueError:
        await message.answer("UsageId: ID должно быть числом.")

@router.message(Command("unban"))
async def cmd_unban(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    args = message.text.split()
    if len(args) != 2:
        await message.answer("UsageId: /unban <ID>")
        return
    try:
        user_id = int(args[1])
        if user_id in banned_users:
            del banned_users[user_id]
            save_bans()
            await message.answer(f"✅ {user_id} разбанен.")
            await bot.send_message(user_id, "✅ Вы разбанены.")
        else:
            await message.answer(f"❌ {user_id} не в бане.")
    except ValueError:
        await message.answer("UsageId: ID должно быть числом.")

@router.message(Command("bans"))
async def cmd_bans(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    if not banned_users:
        await message.answer("📋 Список пуст.")
        return
    lst = "\n".join([f"• ID <code>{uid}</code>: {reason}" for uid, reason in banned_users.items()])
    await message.answer(f"📋 Забаненные:\n\n{lst}", parse_mode="HTML")


# --- Обработка медиа и сообщений ---
@router.message(F.photo | F.video)
async def handle_media(message: Message):
    user_id = message.from_user.id
    if user_id in banned_users:
        await message.answer("❌ Вы забанены.")
        return
    if user_id in moderated_users:
        return await send_to_moderation(message)
    await send_direct(message)

@router.message()
async def handle_text(message: Message):
    user_id = message.from_user.id
    if user_id in banned_users:
        await message.answer("❌ Вы забанены.\n\n" + HELP_TEXT_USER, parse_mode="HTML")
        return
    if user_id in moderated_users:
        return await send_to_moderation(message)
    if user_id == ADMIN_ID:
        return
    await send_direct(message)


async def send_direct(message: Message):
    try:
        await message.send_copy(chat_id=CHANNEL_ID)
        user = message.from_user
        username = f"@{user.username}" if user.username else "Без юзернейма"
        user_display = f"ID<{user.id}> {username}"
        timestamp = datetime.now().strftime("%H:%M:%S")
        content = message.text or f"[{message.content_type}]"
        content_preview = (content[:50] + "...") if len(content) > 50 else content
        recent_posts.append((timestamp, user_display, content_preview))
        if len(recent_posts) > 15:
            recent_posts.pop(0)
    except Exception as e:
        if message.from_user.id == ADMIN_ID:
            await message.answer(f"❌ Ошибка: {e}")

async def send_to_moderation(message: Message):
    user = message.from_user
    username = f"@{user.username}" if user.username else "Без юзернейма"
    reason = moderated_users.get(user.id, "Не указана")
    caption = f"⚠️ В РУЧНОЙ МОДЕРАЦИИ\nОт: ID<{user.id}> {username}\nПричина: {reason}"

    if message.photo:
        sent = await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=caption, reply_markup=get_moderation_keyboard())
    elif message.video:
        sent = await bot.send_video(ADMIN_ID, message.video.file_id, caption=caption, reply_markup=get_moderation_keyboard())
    else:
        sent = await bot.send_message(ADMIN_ID, caption, reply_markup=get_moderation_keyboard())
        await message.send_copy(ADMIN_ID)

    pending_messages[sent.message_id] = (user.id, message.message_id, message.content_type, getattr(message, 'text', '') or f"[{message.content_type}]")


# --- Кнопки модерации ---
@router.callback_query(F.data.in_(["approve", "reject"]))
async def handle_mod_callback(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Только админ!")
        return
    if callback.message.message_id not in pending_messages:
        await callback.answer("Устарело.")
        await callback.message.delete()
        return

    user_id, msg_id, content_type, content = pending_messages.pop(callback.message.message_id)

    if callback.data == "approve":
        try:
            msg = await bot.forward_message(CHANNEL_ID, user_id, msg_id)
            username = f"@{(await bot.get_chat(user_id)).username}" or "Без юзернейма"
            recent_posts.append((
                datetime.now().strftime("%H:%M:%S"),
                f"ID<{user_id}> {username}",
                content[:50] + "..." if len(content) > 50 else content
            ))
            if len(recent_posts) > 15:
                recent_posts.pop(0)
            await callback.answer("✅ Опубликовано!")
            await bot.send_message(user_id, "✅ Ваше сообщение опубликовано.")
        except Exception as e:
            await bot.send_message(ADMIN_ID, f"Ошибка: {e}")
            await callback.answer("❌ Ошибка.")
    else:
        await callback.answer("❌ Отклонено.")
        await bot.send_message(user_id, "❌ Ваше сообщение отклонено.")

    await callback.message.delete()


def get_moderation_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Принять", callback_data="approve"),
         InlineKeyboardButton(text="❌ Отклонить", callback_data="reject")]
    ])


# --- Экранирование HTML ---
def htmlspecialchars(text):
    return (text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


# --- Запуск ---
async def main():
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    print("✅ Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
