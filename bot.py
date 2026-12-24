import os
import asyncio
import logging
import time
import datetime

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN", "")

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Все, кто нажал «Старт»
subscribers = set()
# Кто записался и до какого времени площадка занята (в секундах)
current_occupant = None
occupied_until = None
# Когда начнётся прогулка (None — уже гуляем)
walk_start_at = None
# Очередь: кто записался сразу после текущего и на сколько минут
next_occupant = None
next_start_at = None
next_minutes = None
# Как подписать следующего в очереди (кликабельное имя)
next_mention = None


async def check_slot():
    """Площадка занята? Заодно, если время вышло, передаёт место из очереди."""
    global current_occupant, occupied_until, walk_start_at
    global next_occupant, next_start_at, next_minutes, next_mention
    if current_occupant is None:
        return False
    if time.time() < occupied_until:
        return True
    # Время вышло — смотрим, есть ли кто в очереди
    if next_occupant is not None:
        current_occupant = next_occupant
        occupied_until = next_start_at + next_minutes * 60
        walk_start_at = None
        next_occupant = None
        next_start_at = None
        next_minutes = None
        next_mention = None
        for chat_id in subscribers:
            if chat_id != current_occupant:
                try:
                    await bot.send_message(
                        chat_id,
                        f"🐾 Внимание: площадка занята Хвостиком до {fmt_time(occupied_until)}!",
                    )
                except Exception:
                    pass
        return True
    current_occupant = None
    occupied_until = None
    walk_start_at = None
    return False


def fmt_time(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


def user_mention(user: types.User):
    """Кликабельное упоминание: @username или ссылка на профиль по ID."""
    if user.username:
        return f"@{user.username}"
    return f'<a href="tg://user?id={user.id}">{user.full_name}</a>'


def left_text(left_seconds):
    left = int(left_seconds)
    mins = left // 60
    secs = left % 60
    return f"до {fmt_time(time.time() + left)} (осталось {mins} мин {secs} сек)"


async def offer_queue(chat_id: int):
    """Предложить записаться в очередь после текущей прогулки."""
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⏱ 15 минут после", callback_data=f"after_15_{chat_id}"),
        InlineKeyboardButton(text="⏰ 30 минут после", callback_data=f"after_30_{chat_id}"),
    ]])
    await bot.send_message(
        chat_id,
        f"Хотите записаться сразу после этой прогулки? 🐾\n"
        f"Место освободится в {fmt_time(occupied_until)} — на сколько записываем?",
        reply_markup=kb,
    )


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    chat_id = message.chat.id
    subscribers.add(chat_id)
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🐕 На прогулку с хвостиком")],
            [KeyboardButton(text="Можно присоединиться к прогулке?")],
        ],
        resize_keyboard=True,
    )
    await message.answer(
        "Привет! Я Хвостик 🐶\nВыбирай действие кнопками внизу:",
        reply_markup=kb,
    )

@dp.message(F.text == "🐕 На прогулку с хвостиком")
async def occupy(message: types.Message):
    subscribers.add(message.chat.id)
    if await check_slot() and current_occupant != message.chat.id:
        left = occupied_until - time.time()
        await message.answer(
            f"Увы! Площадка уже занята Хвостиком 🐕\nСвободна будет {left_text(left)}."
        )
        if next_occupant is None:
            await offer_queue(message.chat.id)
        else:
            await message.answer(
                f"После этой прогулки место уже занято до {fmt_time(next_start_at + next_minutes * 60)} 🐕"
            )
        return
    if await check_slot():
        await message.answer("Вы уже записаны на прогулку 🐶")
        return
    # Шаг 1: когда вы будете на площадке?
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🐾 Уже на площадке", callback_data=f"when_now_{message.chat.id}"),
        InlineKeyboardButton(text="⏳ Через 10 мин", callback_data=f"when_10_{message.chat.id}"),
    ]])
    await message.answer("Вы уже на площадке или подойдёте позже? 🐾", reply_markup=kb)

@dp.callback_query(F.data.startswith("when_"))
async def choose_when(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    when = parts[1]  # now или 10
    user_id = int(parts[2])
    if user_id != callback.from_user.id:
        await callback.answer("Это не ваш выбор 🙂", show_alert=True)
        return
    if await check_slot() and current_occupant != user_id:
        left = occupied_until - time.time()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Увы! Площадка уже занята Хвостиком 🐕\nСвободна будет {left_text(left)}."
        )
        await callback.answer()
        if next_occupant is None:
            await offer_queue(user_id)
        else:
            await callback.message.answer(
                f"После этой прогулки место уже занято до {fmt_time(next_start_at + next_minutes * 60)} 🐕"
            )
        return
    # Шаг 2: сколько гуляем? Таймер пока не идёт — стартует только после выбора
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⏱ 15 минут", callback_data=f"slot_{when}_15_{user_id}"),
        InlineKeyboardButton(text="⏰ 30 минут", callback_data=f"slot_{when}_30_{user_id}"),
    ]])
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("А гулять сколько будем? 🐾", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data.startswith("slot_"))
async def choose_slot(callback: types.CallbackQuery):
    global current_occupant, occupied_until, walk_start_at
    # Разбираем данные: slot_<when>_<minutes>_<user_id>
    parts = callback.data.split("_")
    when = parts[1]
    minutes = int(parts[2])
    user_id = int(parts[3])
    if user_id != callback.from_user.id:
        await callback.answer("Это не ваш выбор 🙂", show_alert=True)
        return
    if await check_slot() and current_occupant != user_id:
        left = occupied_until - time.time()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Увы! Площадка уже занята Хвостиком 🐕\nСвободна будет {left_text(left)}."
        )
        await callback.answer()
        if next_occupant is None:
            await offer_queue(user_id)
        else:
            await callback.message.answer(
                f"После этой прогулки место уже занято до {fmt_time(next_start_at + next_minutes * 60)} 🐕"
            )
        return
    current_occupant = user_id
    if when == "10":
        # Резерв сразу, а слот пойдёт с момента начала прогулки — через 10 минут
        walk_start_at = time.time() + 10 * 60
        occupied_until = walk_start_at + minutes * 60
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Записались! 🐾 Прогулка начнётся в {fmt_time(walk_start_at)}.\n"
            f"Слот начнет идти с этого времени — занято до {fmt_time(occupied_until)}.\n"
            f"Пока вы добираетесь, другие записаться не смогут."
        )
        for chat_id in subscribers:
            if chat_id != user_id:
                try:
                    await bot.send_message(
                        chat_id,
                        f"🐾 Площадка зарезервирована: прогулка с Хвостиком начнётся в {fmt_time(walk_start_at)}, "
                        f"занята до {fmt_time(occupied_until)}.",
                    )
                except Exception:
                    pass
    else:
        # Слот стартует прямо сейчас, с момента выбора
        walk_start_at = None
        occupied_until = time.time() + minutes * 60
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Хорошо! Площадка занята Хвостиком 🐾 Гуляем!\n"
            f"Таймер пошёл: {minutes} минут — до {fmt_time(occupied_until)}."
        )
        for chat_id in subscribers:
            if chat_id != user_id:
                try:
                    await bot.send_message(
                        chat_id,
                        f"🐾 Внимание: площадка занята Хвостиком до {fmt_time(occupied_until)}!",
                    )
                except Exception:
                    pass
    await callback.answer()

@dp.message(F.text == "Можно присоединиться к прогулке?")
async def request_join(message: types.Message):
    subscribers.add(message.chat.id)
    if not await check_slot():
        await message.answer(
            "Сейчас на площадке никого нет 🐕\n"
            "Хотите быть первым? Нажмите «🐕 На прогулку с хвостиком»."
        )
    elif current_occupant == message.chat.id:
        await message.answer("Вы уже на прогулке 🐶")
    else:
        occupant = current_occupant
        requester = message.chat.id
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Да, ждём", callback_data=f"yes_{requester}"),
            InlineKeyboardButton(text="Не сегодня", callback_data=f"no_{requester}"),
        ]])
        mention = user_mention(message.from_user)
        text = f"Здравствуйте! 🐾 К вам на прогулку просится гость {mention}.\nПримете его?"
        if walk_start_at:
            text = (
                f"Здравствуйте! 🐾 К вам на прогулку (начнётся в {fmt_time(walk_start_at)}) "
                f"просится гость {mention}.\nПримете его?"
            )
        await bot.send_message(occupant, text, reply_markup=kb, parse_mode="HTML")
        await message.answer("Запрос отправлен! 🐾 Ожидаем ответа...")

@dp.callback_query(F.data.startswith("yes_"))
async def answer_yes(callback: types.CallbackQuery):
    requester_id = int(callback.data.split("_")[1])
    try:
        await bot.send_message(
            requester_id,
            "Да! Ждём вас на площадке 🐾 Приятной прогулки с Хвостиком!",
        )
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("Вы ответили «Да, ждём» — гость получил приглашение ✅")
    except Exception:
        pass
    await callback.answer()

@dp.callback_query(F.data.startswith("no_"))
async def answer_no(callback: types.CallbackQuery):
    requester_id = int(callback.data.split("_")[1])
    try:
        await bot.send_message(
            requester_id,
            "Не сегодня. Приходите в другой раз — площадка будет свободна. 🐾",
        )
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("Вы ответили «Не сегодня» — гость уведомлён.")
        # Предлагаем отказанному гостю записаться сразу после текущей прогулки
        if await check_slot() and next_occupant is None and requester_id != current_occupant:
            await offer_queue(requester_id)
    except Exception:
        pass
    await callback.answer()

@dp.callback_query(F.data.startswith("after_"))
async def choose_after(callback: types.CallbackQuery):
    global next_occupant, next_start_at, next_minutes, next_mention
    # Разбираем данные: after_<minutes>_<user_id>
    parts = callback.data.split("_")
    minutes = int(parts[1])
    user_id = int(parts[2])
    if user_id != callback.from_user.id:
        await callback.answer("Это не ваш выбор 🙂", show_alert=True)
        return
    if not await check_slot():
        # Прогулка уже закончилась — можно записаться прямо сейчас
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            "Площадка уже свободна 🐕\nНажмите «🐕 На прогулку с хвостиком», чтобы записаться прямо сейчас."
        )
        await callback.answer()
        return
    if next_occupant is not None:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Увы! После этой прогулки место уже занято до {fmt_time(next_start_at + next_minutes * 60)} 🐕"
        )
        await callback.answer()
        return
    if current_occupant == user_id:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("Вы и так гуляете! 🐶")
        await callback.answer()
        return
    # Занимаем очередь
    next_occupant = user_id
    next_start_at = occupied_until
    next_minutes = minutes
    next_mention = user_mention(callback.from_user)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"Записались в очередь! 🐾 Ваша прогулка начнётся в {fmt_time(next_start_at)} "
        f"и продлится {minutes} минут — до {fmt_time(next_start_at + minutes * 60)}.\n"
        f"Место закреплено за вами — перехватить его не смогут."
    )
    # Уведомляем всех: тому, кто на площадке — кто за ним записался, остальным — расписание
    for chat_id in subscribers:
        if chat_id == user_id:
            continue
        try:
            if chat_id == current_occupant:
                await bot.send_message(
                    chat_id,
                    f"🐾 За вами уже записались: следующая прогулка у {next_mention}, "
                    f"начнётся в {fmt_time(next_start_at)} — занято до "
                    f"{fmt_time(next_start_at + minutes * 60)}.",
                    parse_mode="HTML",
                )
            else:
                await bot.send_message(
                    chat_id,
                    f"🐾 После текущей прогулки место занято до "
                    f"{fmt_time(next_start_at + minutes * 60)}.",
                )
        except Exception:
            pass
    await callback.answer()

@dp.message()
async def any_message(message: types.Message):
    await message.answer("Гав! 🐾 Нажмите кнопку внизу, чтобы выбрать действие.")

async def main():
    await dp.start_polling(bot)

asyncio.run(main())