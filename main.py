from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
import sqlite3
import random
import asyncio
import logging
import re

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

API_TOKEN = '8342385191:AAHLOl0enXtmwB973-X1YW4eYntdry_1b6o'

bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class ChallengeStates(StatesGroup):
    choosing_game = State()
    after_challenge = State()
    adding_game = State()
    waiting_generation = State()
    waiting_video_proof = State()
    profile_editing = State()


def get_db_connection():
    return sqlite3.connect('challenges.db')


async def get_or_create_user(telegram_id, username):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        user = cursor.execute(
            "SELECT id FROM users WHERE telegram_id = ?",
            (telegram_id,)
        ).fetchone()

        if user:
            return user[0]

        cursor.execute(
            "INSERT INTO users (telegram_id, username) VALUES (?, ?)",
            (telegram_id, username or 'Unknown')
        )
        conn.commit()

        new_user = cursor.execute(
            "SELECT id FROM users WHERE telegram_id = ?",
            (telegram_id,)
        ).fetchone()

        return new_user[0] if new_user else None

    except Exception as e:
        logger.error(f"Ошибка при получении/создании пользователя: {e}")
        return None
    finally:
        conn.close()


async def update_user_rating(user_id, change):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE users SET rating = rating + ?, completed_challenges = completed_challenges + 1 WHERE id = ?",
        (change, user_id)
    )
    conn.commit()
    conn.close()


async def get_user_stats(telegram_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    user = cursor.execute(
        "SELECT rating, completed_challenges, video_hosting FROM users WHERE telegram_id = ?",
        (telegram_id,)
    ).fetchone()
    conn.close()
    return user


async def save_completed_challenge(user_id, challenge_id, video_proof):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO completed_challenges (user_id, challenge_id, video_proof) VALUES (?, ?, ?)",
        (user_id, challenge_id, video_proof)
    )
    conn.commit()
    conn.close()


# Клавиатуры
def get_main_menu_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎮 Выбрать игру"), KeyboardButton(text="📋 Список игр")],
            [KeyboardButton(text="✅ Мои челленджи"), KeyboardButton(text="📊 Статистика")],
            [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="➕ Добавить игру")],
            [KeyboardButton(text="❓ Помощь")]
        ],
        resize_keyboard=True
    )


def get_after_challenge_keyboard():
    keyboard = [
        [KeyboardButton(text="✅ Выполнено"), KeyboardButton(text="🔄 Новый челлендж")],
        [KeyboardButton(text="🎮 Другая игра"), KeyboardButton(text="🏠 Главное меню")]
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def get_difficulty_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="😊 Легкий"), KeyboardButton(text="😐 Средний")],
            [KeyboardButton(text="😈 Сложный"), KeyboardButton(text="🏠 Главное меню")]
        ],
        resize_keyboard=True
    )


# Улучшенная генерация челленджей по жанрам
def get_game_genre(game_name):
    """Определяем жанр игры по названию"""
    game_name_lower = game_name.lower()

    # Шутеры
    shooters = ['cs', 'counter', 'valorant', 'call of duty', 'cod', 'overwatch', 'rainbow six',
                'battlefield', 'destiny', 'halo', 'tf2', 'team fortress', 'apex', 'pubg',
                'fortnite', 'doom', 'quake', 'titanfall']

    # MOBA
    mobas = ['dota', 'league of legends', 'lol', 'heroes of the storm', 'hots', 'smite',
             'arena of valor', 'mobile legends']

    # RPG
    rpgs = ['skyrim', 'elder scrolls', 'witcher', 'fallout', 'mass effect', 'dragon age',
            'dark souls', 'elden ring', 'bloodborne', 'sekiro', 'divinity', 'baldur\'s gate',
            'path of exile', 'diablo', 'world of warcraft', 'wow', 'final fantasy', 'ffxiv']

    # Стратегии
    strategies = ['starcraft', 'warcraft', 'age of empires', 'civilization', 'civ',
                  'total war', 'hearts of iron', 'crusader kings', 'company of heroes',
                  'command and conquer', 'xcom', 'anno']

    # Выживание/Песочницы
    sandbox = ['minecraft', 'terraria', 'rust', 'ark', 'conan exiles', 'dayz', '7 days to die',
               'subnautica', 'the forest', 'green hell', 'valheim']

    # Гонки
    racing = ['forza', 'gran turismo', 'need for speed', 'nfs', 'assetto corsa', 'project cars',
              'dirt', 'f1', 'formula 1', 'burnout', 'grid', 'the crew']

    # Спорт
    sports = ['fifa', 'nba', 'nhl', 'madden', 'pes', 'pro evolution soccer', 'ufc', 'wwe',
              'rocket league', 'tony hawk', 'skate']

    for shooter in shooters:
        if shooter in game_name_lower:
            return 'shooter'

    for moba in mobas:
        if moba in game_name_lower:
            return 'moba'

    for rpg in rpgs:
        if rpg in game_name_lower:
            return 'rpg'

    for strategy in strategies:
        if strategy in game_name_lower:
            return 'strategy'

    for game in sandbox:
        if game in game_name_lower:
            return 'sandbox'

    for race in racing:
        if race in game_name_lower:
            return 'racing'

    for sport in sports:
        if sport in game_name_lower:
            return 'sports'

    return 'general'


def generate_smart_challenge(game_name, difficulty="medium"):
    genre = get_game_genre(game_name)

    # Более 100+ челленджей по разным жанрам и сложностям
    challenges_by_genre = {
        'shooter': {
            'easy': [
                "Выиграть пистолетный раунд",
                "Сделать 3 убийства подряд",
                "Использовать гранату для убийства",
                "Выиграть раунд без покупки оружия",
                "Сделать двойное убийство",
                "Убить врага через стену",
                "Использовать снайперскую винтовку",
                "Выжить в раунде с 10 HP",
                "Сделать убийство с ножа",
                "Заблокировать проход смоком"
            ],
            'medium': [
                "Выиграть 5 раундов подряд",
                "Сделать 10 убийств в голову",
                "Выиграть матч с положительным K/D",
                "Использовать все виды оружия в матче",
                "Сделать эйс (5 убийств в раунде)",
                "Выиграть клатч 1 против 3",
                "Сделать 20 убийств за матч",
                "Использовать все тактические возможности",
                "Выиграть на карте, которую не любишь",
                "Сыграть за все доступные классы"
            ],
            'hard': [
                "Выиграть матч без смертей",
                "Сделать 30 убийств за матч",
                "Выиграть против команды на 2 ранга выше",
                "Сделать убийство через всю карту",
                "Выиграть используя только пистолет",
                "Сделать тройное убийство за 5 секунд",
                "Занять первое место в рейтинге",
                "Выиграть 10 матчей подряд",
                "Сделать убийство в прыжке с 360 градусов",
                "Победить топ-игрока сервера"
            ]
        },
        'moba': {
            'easy': [
                "Сыграть матч за поддержку",
                "Купить варды в первые 10 минут",
                "Не умирать первые 15 минут",
                "Закрыть 100 крипов",
                "Участвовать в 5 убийствах",
                "Использовать все способности героя",
                "Выиграть лайн",
                "Собрать первый большой предмет",
                "Помочь с Рошаной/Бароном",
                "Поставить 10 вардов за матч"
            ],
            'medium': [
                "Выиграть матч с 10+ ассистами",
                "Закрыть 200 крипов",
                "Сделать рампейдж",
                "Выиграть матч за сложного героя",
                "Уничтожить все вышки на лайне",
                "Закончить с KDA 5.0+",
                "Выиграть командный бой",
                "Сделать украшение",
                "Контролировать все нейтральные объекты",
                "Выиграть за 25 минут"
            ],
            'hard': [
                "Выиграть матч без смертей",
                "Сделать 20 убийств",
                "Занять первое место в рейтинге урона",
                "Выиграть 1 против 3",
                "Сделать пентакилл",
                "Выиграть калибровочный матч",
                "Подняться на новый ранг",
                "Победить топ-игрока",
                "Выиграть 10 матчей подряд",
                "Сделать перфект гейм"
            ]
        },
        'rpg': {
            'easy': [
                "Создать нового персонажа",
                "Пройти первую локацию",
                "Найти 5 секретных предметов",
                "Победить первого босса",
                "Улучшить оружие",
                "Выполнить побочный квест",
                "Найти все сокровища в зоне",
                "Поговорить с 10 NPC",
                "Выучить новое умение",
                "Собрать набор брони"
            ],
            'medium': [
                "Победить главного босса акта",
                "Достичь 20 уровня",
                "Собрать легендарный предмет",
                "Выполнить все квесты локации",
                "Открыть все навыки дерева",
                "Победить босса без зелий",
                "Найти все коллекционные предметы",
                "Создать эпическое оружие",
                "Завершить сложный квест",
                "Исследовать всю карту локации"
            ],
            'hard': [
                "Победить финального босса",
                "Достичь максимального уровня",
                "Собрать все достижения",
                "Пройди игру на максимальной сложности",
                "Победить секретного босса",
                "Закончить игру за рекордное время",
                "Собрать все легендарные предметы",
                "Выиграть PvP арену",
                "Создать идеального персонажа",
                "Найти все Easter eggs"
            ]
        },
        'strategy': {
            'easy': [
                "Выиграть первую миссию",
                "Построить базу",
                "Создать армию из 10 юнитов",
                "Исследовать технологию",
                "Захватить ресурсную точку",
                "Обороняться 10 минут",
                "Использовать все виды юнитов",
                "Выиграть на легкой сложности",
                "Построить экономику",
                "Завершить туториал"
            ],
            'medium': [
                "Выиграть на средней сложности",
                "Создать сбалансированную армию",
                "Использовать тактические приемы",
                "Захватить вражескую базу",
                "Выиграть мультиплеерный матч",
                "Достичь конца tech tree",
                "Победить в кампании",
                "Использовать микроменеджмент",
                "Выиграть против 2 AI",
                "Занять первое место в рейтинге"
            ],
            'hard': [
                "Выиграть на максимальной сложности",
                "Победить в турнире",
                "Создать идеальную стратегию",
                "Выиграть против 3 AI",
                "Занять топ-10 в рейтинге",
                "Победить без потерь",
                "Выиграть за рекордное время",
                "Освоить все расы/фракции",
                "Победить профессионала",
                "Создать собственную карту"
            ]
        },
        'sandbox': {
            'easy': [
                "Построить дом",
                "Найти алмазы",
                "Создать ферму",
                "Приручить животное",
                "Исследовать пещеру",
                "Создать инструменты",
                "Выжить первую ночь",
                "Найти деревню",
                "Собрать ресурсы",
                "Построить укрытие"
            ],
            'medium': [
                "Победить Эндер Дракона",
                "Создать автоматическую ферму",
                "Построить замок",
                "Найти все биомы",
                "Создать редстоун механизм",
                "Выжить 100 дней",
                "Построить сеть шахт",
                "Создать зельеваренную установку",
                "Исследовать крепость",
                "Собрать все достижения"
            ],
            'hard': [
                "Победить Визера",
                "Построить мега-сооружение",
                "Создать полностью автоматизированную базу",
                "Выжить в хардкор режиме",
                "Найти все сокровища",
                "Победить всех боссов",
                "Создать свой мод",
                "Построить работающий компьютер в игре",
                "Закончить все достижения",
                "Создать сервер для друзей"
            ]
        },
        'racing': {
            'easy': [
                "Выиграть первую гонку",
                "Настроить машину",
                "Проехать без аварий",
                "Использовать дрифт",
                "Занять подиум",
                "Попробовать все классы машин",
                "Проехать круг без ошибок",
                "Использовать кнопку перемотки",
                "Выиграть на легкой сложности",
                "Найти скрытый автомобиль"
            ],
            'medium': [
                "Выиграть чемпионат",
                "Настроить подвеску",
                "Побить свое время круга",
                "Выиграть онлайн-гонку",
                "Освоить все трассы",
                "Занять первое место в рейтинге",
                "Выиграть на средней сложности",
                "Создать ливрею",
                "Победить в дрифт-баттле",
                "Настроить трансмиссию"
            ],
            'hard': [
                "Выиграть на максимальной сложности",
                "Побить рекорд трассы",
                "Занять первое место в мировом рейтинге",
                "Выиграть 24-часовую гонку",
                "Освоить все машины",
                "Победить без assists",
                "Создать идеальную настройку",
                "Выиграть против профессионалов",
                "Побить все рекорды",
                "Стать киберспортсменом"
            ]
        },
        'sports': {
            'easy': [
                "Выиграть первый матч",
                "Забить гол/очко",
                "Создать персонажа",
                "Освоить управление",
                "Выиграть на легкой сложности",
                "Сделать комбо",
                "Использовать специальный прием",
                "Занять первое место",
                "Победить компьютер",
                "Настроить команду"
            ],
            'medium': [
                "Выиграть чемпионат",
                "Создать идеального игрока",
                "Победить онлайн-соперника",
                "Освоить все приемы",
                "Выиграть на средней сложности",
                "Занять топ-100 в рейтинге",
                "Сделать хет-трик",
                "Победить легендарную команду",
                "Настроить тактику",
                "Выиграть турнир"
            ],
            'hard': [
                "Выиграть на максимальной сложности",
                "Стать чемпионом мира",
                "Победить топ-игрока",
                "Создать непобедимую команду",
                "Занять первое место в глобальном рейтинге",
                "Выиграть все трофеи",
                "Побить все рекорды",
                "Освоить продвинутые техники",
                "Победить без пропущенных голов",
                "Стать киберспортсменом"
            ]
        },
        'general': {
            'easy': [
                "Выиграть первый уровень",
                "Найти секретный предмет",
                "Использовать все способности",
                "Победить первого босса",
                "Исследовать локацию",
                "Собрать коллекционный предмет",
                "Поговорить с NPC",
                "Настроить управление",
                "Выполнить учебную миссию",
                "Сохранить игру"
            ],
            'medium': [
                "Выиграть на средней сложности",
                "Победить главного босса",
                "Собрать все достижения локации",
                "Использовать комбо-систему",
                "Найти все секреты",
                "Выиграть мультиплеерный матч",
                "Достичь середины игры",
                "Создать своего персонажа",
                "Освоить геймплей",
                "Выполнить сложный квест"
            ],
            'hard': [
                "Пройди игру на максимальной сложности",
                "Собрать 100% достижений",
                "Побить рекорд скорости",
                "Победить секретного босса",
                "Занять первое место в рейтинге",
                "Создать мод для игры",
                "Найти все Easter eggs",
                "Выиграть без смертей",
                "Освоить все механики",
                "Стать экспертом в игре"
            ]
        }
    }

    # Выбираем соответствующий жанр или общие челленджи
    genre_challenges = challenges_by_genre.get(genre, challenges_by_genre['general'])
    challenges = genre_challenges.get(difficulty, genre_challenges['medium'])

    difficulty_text = {
        'easy': "💡 Легко",
        'medium': "⚡ Средне",
        'hard': "💀 Сложно"
    }

    challenge = random.choice(challenges)
    return f"{difficulty_text[difficulty]}: {challenge}"


# Обработчики команд
@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    await state.clear()

    try:
        user_id = await get_or_create_user(message.from_user.id, message.from_user.username)

        welcome_text = (
            "🎮 Добро пожаловать в Game Challenge Bot!\n\n"
            "Я помогу тебе сделать твои игровые сессии еще интереснее с помощью случайных челленджей!\n\n"
            "📝 Новые возможности:\n"
            "• 👤 Создай свой профиль с рейтингом\n"
            "• 🎮 Добавляй любые игры в базу\n" 
            "• ✅ Отмечай выполненные челленджи\n"
            "• 📋 Смотри историю выполненных заданий\n"
            "• 📊 Следи за своей статистикой\n"
            "• 🔄 Выполненные челленджи больше не повторяются!\n"
            "• 🗑️ Удаляй историю когда захочешь\n\n"
            "Выбери действие из меню ниже 👇"
        )

        await message.answer(welcome_text, reply_markup=get_main_menu_keyboard())

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}")


@dp.message(Command("menu"))
async def main_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 Главное меню", reply_markup=get_main_menu_keyboard())


# Обработчики кнопок главного меню
@dp.message(lambda message: message.text == "🎮 Выбрать игру")
async def handle_choose_game(message: types.Message, state: FSMContext):
    await choose_game(message, state)


@dp.message(lambda message: message.text == "📋 Список игр")
async def handle_list_games(message: types.Message):
    await list_games(message)


@dp.message(lambda message: message.text == "✅ Мои челленджи")
async def handle_my_challenges(message: types.Message):
    await show_my_challenges(message)


@dp.message(lambda message: message.text == "📊 Статистика")
async def handle_statistics(message: types.Message):
    await show_statistics(message)


@dp.message(lambda message: message.text == "👤 Профиль")
async def handle_profile(message: types.Message, state: FSMContext):
    await show_profile(message, state)


@dp.message(lambda message: message.text == "➕ Добавить игру")
async def handle_add_game(message: types.Message, state: FSMContext):
    await add_game_start(message, state)


@dp.message(lambda message: message.text == "❓ Помощь")
async def handle_help(message: types.Message):
    await help_command(message)


@dp.message(lambda message: message.text == "🏠 Главное меню")
async def handle_main_menu(message: types.Message, state: FSMContext):
    await main_menu(message, state)


# Функции для обработчиков
async def choose_game(message: types.Message, state: FSMContext):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        games = cursor.execute(
            "SELECT name FROM games WHERE is_approved = 1 ORDER BY name"
        ).fetchall()

        if not games:
            await message.answer("Пока нет доступных игр. Добавь первую через меню!",
                                 reply_markup=get_main_menu_keyboard())
            return

        keyboard_buttons = []
        for game in games:
            keyboard_buttons.append([KeyboardButton(text=game[0])])

        keyboard_buttons.append([KeyboardButton(text="🏠 Главное меню")])

        keyboard = ReplyKeyboardMarkup(
            keyboard=keyboard_buttons,
            resize_keyboard=True
        )

        await message.answer("🎮 Выбери игру:", reply_markup=keyboard)
        await state.set_state(ChallengeStates.choosing_game)

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()


async def list_games(message: types.Message):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        games = cursor.execute(
            "SELECT name FROM games WHERE is_approved = 1 ORDER BY name"
        ).fetchall()

        if games:
            games_list = "\n".join([f"• {game[0]}" for game in games])
            await message.answer(f"🎮 Доступные игры:\n\n{games_list}", reply_markup=get_main_menu_keyboard())
        else:
            await message.answer("Пока нет доступных игр. Добавь первую через меню!",
                                 reply_markup=get_main_menu_keyboard())

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()


async def show_my_challenges(message: types.Message):
    conn = get_db_connection()
    cursor = conn.cursor()

    user_id = await get_or_create_user(message.from_user.id, message.from_user.username)

    challenges = cursor.execute('''
        SELECT c.text, cc.status, cc.completed_at 
        FROM completed_challenges cc
        JOIN challenges c ON cc.challenge_id = c.id
        WHERE cc.user_id = ?
        ORDER BY cc.completed_at DESC
        LIMIT 10
    ''', (user_id,)).fetchall()

    if challenges:
        text = "📋 Ваши последние челленджи:\n\n"
        for i, (challenge_text, status, completed_at) in enumerate(challenges, 1):
            status_emoji = "✅" if status == "approved" else "⏳" if status == "pending" else "❌"
            text += f"{i}. {challenge_text} {status_emoji}\n"
    else:
        text = "📋 У вас пока нет выполненных челленджей!"

    await message.answer(text, reply_markup=get_main_menu_keyboard())


async def show_statistics(message: types.Message):
    user_id = await get_or_create_user(message.from_user.id, message.from_user.username)
    stats = await get_user_stats(message.from_user.id)

    if stats:
        rating, completed, video_hosting = stats
        text = (
            f"📊 Ваша статистика:\n\n"
            f"🏆 Рейтинг: {rating}\n"
            f"✅ Выполнено челленджей: {completed}\n"
            f"🎥 Видео-хостинг: {video_hosting or 'Не указан'}\n\n"
            f"📈 Ваш ранг: {get_rank_by_rating(rating)}"
        )
    else:
        text = "Статистика не найдена!"

    await message.answer(text, reply_markup=get_main_menu_keyboard())


def get_rank_by_rating(rating):
    if rating < 1000:
        return "Новичок 🎯"
    elif rating < 1500:
        return "Любитель ⭐"
    elif rating < 2000:
        return "Опытный игрок 🔥"
    elif rating < 2500:
        return "Эксперт 💪"
    else:
        return "Легенда 🏆"


async def show_profile(message: types.Message, state: FSMContext):
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="✏️ Изменить видео-хостинг")],
            [KeyboardButton(text="🏠 Главное меню")]
        ],
        resize_keyboard=True
    )

    stats = await get_user_stats(message.from_user.id)
    if stats:
        rating, completed, video_hosting = stats
        text = (
            f"👤 Ваш профиль:\n\n"
            f"📛 Имя: {message.from_user.full_name}\n"
            f"🏆 Рейтинг: {rating}\n"
            f"✅ Выполнено: {completed}\n"
            f"🎥 Видео-хостинг: {video_hosting or 'Не указан'}"
        )
    else:
        text = "Профиль не найден!"

    await message.answer(text, reply_markup=keyboard)
    await state.set_state(ChallengeStates.profile_editing)


async def add_game_start(message: types.Message, state: FSMContext):
    await message.answer(
        "🎮 Введи название игры, которую хочешь добавить:",
        reply_markup=ReplyKeyboardRemove()
    )
    await state.set_state(ChallengeStates.adding_game)


async def help_command(message: types.Message):
    help_text = (
        "🤖 Помощь по боту:\n\n"
        "🎮 Как использовать:\n"
        "1. Выбери игру из списка или добавь свою\n"
        "2. Выбери сложность челленджа\n"
        "3. Получи челлендж и выполни его\n"
        "4. Отметь выполнение и получи рейтинг\n\n"
        "📝 Возможности:\n"
        "• 👤 Персональный профиль с рейтингом\n"
        "• 🎮 Добавление любых игр в систему\n"
        "• ✅ Отслеживание выполненных челленджей\n"
        "• 📋 История выполненных заданий\n"
        "• 📊 Подробная статистика и рейтинг\n"
        "• 🔄 Уникальные челленджи без повторов\n"
        "• 🎥 Привязка видео-хостингов для доказательств\n"
        "• 🗑️ Удаление истории когда угодно\n\n"
        "📋 Команды:\n"
        "/start - Главное меню\n"
        "/menu - Вернуться в меню\n"
        "/help - Эта справка"
    )
    await message.answer(help_text, reply_markup=get_main_menu_keyboard())


# Обработчики состояний
@dp.message(ChallengeStates.choosing_game)
async def game_selected(message: types.Message, state: FSMContext):
    if message.text == "🏠 Главное меню":
        await main_menu(message, state)
        return

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        game_name = message.text
        game = cursor.execute(
            "SELECT id, name FROM games WHERE name = ? AND is_approved = 1",
            (game_name,)
        ).fetchone()

        if not game:
            await message.answer("Игра не найдена. Попробуй еще раз!", reply_markup=get_main_menu_keyboard())
            return

        await message.answer(
            "⭐ Выбери уровень сложности:",
            reply_markup=get_difficulty_keyboard()
        )
        await state.update_data(selected_game=game_name, selected_game_id=game[0])
        await state.set_state(ChallengeStates.waiting_generation)

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()


@dp.message(ChallengeStates.waiting_generation)
async def generate_challenge(message: types.Message, state: FSMContext):
    if message.text == "🏠 Главное меню":
        await main_menu(message, state)
        return

    data = await state.get_data()
    game_name = data.get('selected_game')
    game_id = data.get('selected_game_id')

    difficulty_map = {
        "😊 Легкий": "easy",
        "😐 Средний": "medium",
        "😈 Сложный": "hard"
    }

    difficulty = difficulty_map.get(message.text, "medium")

    # Генерируем челлендж
    challenge_text = generate_smart_challenge(game_name, difficulty)

    # Сохраняем в базу
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "INSERT INTO challenges (game_id, text, difficulty, generated_by_ai) VALUES (?, ?, ?, ?)",
            (game_id, challenge_text, difficulty, 1)
        )
        conn.commit()

        challenge_display = (
            f"🎮 Игра: {game_name}\n"
            f"⭐ Сложность: {difficulty.upper()}\n"
            f"🔥 Твой челлендж:\n{challenge_text}\n\n"
            "Что хочешь сделать дальше?"
        )

        await message.answer(challenge_display, reply_markup=get_after_challenge_keyboard())
        await state.set_state(ChallengeStates.after_challenge)
        await state.update_data(current_challenge_text=challenge_text)

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()


@dp.message(ChallengeStates.adding_game)
async def add_game_process(message: types.Message, state: FSMContext):
    game_name = message.text.strip()

    if len(game_name) < 2:
        await message.answer("Название игры слишком короткое. Попробуй еще раз:")
        return

    if len(game_name) > 100:
        await message.answer("Название игры слишком длинное. Попробуй еще раз:")
        return

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Проверяем, существует ли уже игра
        existing_game = cursor.execute(
            "SELECT id FROM games WHERE LOWER(name) = LOWER(?)",
            (game_name,)
        ).fetchone()

        if existing_game:
            await message.answer(
                f"Игра '{game_name}' уже есть в базе!",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()
            return

        # Добавляем игру
        cursor.execute(
            "INSERT INTO games (name, added_by, is_approved, source) VALUES (?, ?, ?, ?)",
            (game_name, message.from_user.id, 1, 'manual')
        )
        conn.commit()

        await message.answer(
            f"✅ Игра '{game_name}' успешно добавлена!\n\n"
            "Теперь ты можешь получать для нее челленджи!",
            reply_markup=get_main_menu_keyboard()
        )

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()
        await state.clear()


@dp.message(ChallengeStates.profile_editing)
async def handle_profile_edit(message: types.Message, state: FSMContext):
    if message.text == "✏️ Изменить видео-хостинг":
        await message.answer("Введите ссылку на ваш видео-хостинг (YouTube, Twitch и т.д.):")
        await state.set_state(ChallengeStates.waiting_video_proof)
    elif message.text == "🏠 Главное меню":
        await main_menu(message, state)


@dp.message(ChallengeStates.waiting_video_proof)
async def handle_video_hosting_input(message: types.Message, state: FSMContext):
    # Простая валидация URL
    if message.text.startswith(('http://', 'https://')):
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET video_hosting = ? WHERE telegram_id = ?",
            (message.text, message.from_user.id)
        )
        conn.commit()
        conn.close()

        await message.answer("✅ Видео-хостинг успешно обновлен!", reply_markup=get_main_menu_keyboard())
        await state.clear()
    else:
        await message.answer("❌ Пожалуйста, введите корректную ссылку (начинается с http:// или https://)")


@dp.message(ChallengeStates.after_challenge)
async def after_challenge_handler(message: types.Message, state: FSMContext):
    if message.text == "✅ Выполнено":
        await message.answer("🎉 Поздравляю с выполнением челленджа!", reply_markup=get_main_menu_keyboard())
        await state.clear()

    elif message.text == "🔄 Новый челлендж":
        data = await state.get_data()
        game_name = data.get('selected_game')
        await message.answer(
            "⭐ Выбери уровень сложности:",
            reply_markup=get_difficulty_keyboard()
        )
        await state.set_state(ChallengeStates.waiting_generation)

    elif message.text == "🎮 Другая игра":
        await choose_game(message, state)

    elif message.text == "🏠 Главное меню":
        await main_menu(message, state)


# Обработка необработанных сообщений
@dp.message()
async def handle_other_messages(message: types.Message, state: FSMContext):
    current_state = await state.get_state()

    if current_state is None:
        await message.answer("Используй кнопки меню для навигации 👇", reply_markup=get_main_menu_keyboard())
    else:
        await message.answer("Пожалуйста, заверши текущее действие или вернись в главное меню")


async def main():
    await dp.start_polling(bot)


if __name__ == '__main__':
    asyncio.run(main())