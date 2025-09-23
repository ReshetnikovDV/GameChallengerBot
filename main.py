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

API_TOKEN = '8240517801:AAGfSi69jroo-jXK9Iaekn-ZVvPNL_QA6cs'  # Токен бота от BotFather

bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class ChallengeStates(StatesGroup):
    choosing_game = State()
    after_challenge = State()
    adding_game = State()
    waiting_generation = State()
    waiting_video_proof = State()
    profile_editing = State()
    waiting_completion_proof = State()
    # Новое состояние для изменения видео-хостинга в профиле
    editing_video_hosting = State()


def get_db_connection():
    return sqlite3.connect('challenges.db', timeout=30, check_same_thread=False)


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
            "INSERT INTO users (telegram_id, username, rating, completed_challenges) VALUES (?, ?, ?, ?)",
            (telegram_id, username or 'Unknown', 1000, 0)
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
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE users SET rating = rating + ?, completed_challenges = completed_challenges + 1 WHERE id = ?",
                (change, user_id)
            )
            conn.commit()
    except sqlite3.OperationalError as e:
        logger.error(f"Ошибка при обновлении рейтинга: {e}")
        # Можно добавить повторную попытку
        await asyncio.sleep(0.1)
        await update_user_rating(user_id, change)  # Рекурсивный повтор

async def get_user_stats(telegram_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    user = cursor.execute(
        "SELECT rating, completed_challenges, video_hosting FROM users WHERE telegram_id = ?",
        (telegram_id,)
    ).fetchone()
    conn.close()
    return user


async def save_completed_challenge(user_id, challenge_id, video_proof=None):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()

            # Получаем сложность челленджа
            challenge = cursor.execute(
                "SELECT difficulty FROM challenges WHERE id = ?",
                (challenge_id,)
            ).fetchone()

            rating_change = {
                'easy': 10,
                'medium': 25,
                'hard': 50
            }.get(challenge[0] if challenge else 'medium', 20)

            cursor.execute(
                """INSERT INTO completed_challenges 
                (user_id, challenge_id, video_proof, status, rating_change) 
                VALUES (?, ?, ?, ?, ?)""",
                (user_id, challenge_id, video_proof, 'pending', rating_change)
            )

            # Обновляем рейтинг в той же транзакции
            cursor.execute(
                "UPDATE users SET rating = rating + ?, completed_challenges = completed_challenges + 1 WHERE id = ?",
                (rating_change, user_id)
            )

            conn.commit()
            return rating_change

    except sqlite3.OperationalError as e:
        logger.error(f"Ошибка при сохранении челленджа: {e}")
        raise


async def get_current_challenge_id(challenge_text):
    """Получаем ID челленджа по тексту"""
    conn = get_db_connection()
    cursor = conn.cursor()

    challenge = cursor.execute(
        "SELECT id FROM challenges WHERE text = ? ORDER BY id DESC LIMIT 1",
        (challenge_text,)
    ).fetchone()

    conn.close()
    return challenge[0] if challenge else None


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


def get_completion_keyboard():
    """Клавиатура после выполнения челленджа"""
    keyboard = [
        [KeyboardButton(text="🎥 Прикрепить видео-подтверждение")],
        [KeyboardButton(text="📝 Без подтверждения"), KeyboardButton(text="🏠 Главное меню")]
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
        SELECT c.text, cc.status, cc.completed_at, cc.video_proof, cc.rating_change
        FROM completed_challenges cc
        JOIN challenges c ON cc.challenge_id = c.id
        WHERE cc.user_id = ?
        ORDER BY cc.completed_at DESC
        LIMIT 10
    ''', (user_id,)).fetchall()

    if challenges:
        text = "📋 Ваши последние челленджи:\n\n"
        for i, (challenge_text, status, completed_at, video_proof, rating_change) in enumerate(challenges, 1):
            status_emoji = "✅" if status == "approved" else "⏳" if status == "pending" else "❌"

            # Форматируем видео-подтверждение
            video_info = ""
            if video_proof and video_proof != 'none':
                if video_proof.startswith(('http://', 'https://')):
                    # Создаем кликабельную ссылку
                    video_info = f"\n   🎥 [Смотреть видео]({video_proof})"
                else:
                    video_info = f"\n   🎥 {video_proof}"

            text += f"{i}. {challenge_text} {status_emoji} (+{rating_change}){video_info}\n\n"
    else:
        text = "📋 У вас пока нет выполненных челленджей!"

    await message.answer(text, reply_markup=get_main_menu_keyboard(), parse_mode="Markdown")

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
        await state.update_data(current_challenge=challenge_text)
        await state.set_state(ChallengeStates.after_challenge)

    except Exception as e:
        await message.answer(f"Произошла ошибка: {str(e)}", reply_markup=get_main_menu_keyboard())
    finally:
        conn.close()


@dp.message(ChallengeStates.after_challenge)
async def after_challenge_handler(message: types.Message, state: FSMContext):
    if message.text == "✅ Выполнено":
        await message.answer(
            "🎉 Отлично! Как хочешь подтвердить выполнение?",
            reply_markup=get_completion_keyboard()
        )
        await state.set_state(ChallengeStates.waiting_completion_proof)

    elif message.text == "🔄 Новый челлендж":
        data = await state.get_data()
        game_name = data.get('selected_game')
        await generate_challenge_for_game(message, state, game_name)

    elif message.text == "🎮 Другая игра":
        await choose_game(message, state)

    elif message.text == "🏠 Главное меню":
        await main_menu(message, state)


@dp.message(ChallengeStates.waiting_completion_proof)
async def handle_completion_proof(message: types.Message, state: FSMContext):
    if message.text == "🎥 Прикрепить видео-подтверждение":
        await message.answer(
            "📹 Отлично! Теперь введи ссылку на видео с подтверждением выполнения челленджа.\n\n"
            "💡 Поддерживаемые платформы:\n"
            "• YouTube\n• Twitch\n• VK Video\n• Rutube\n• Vimeo\n\n"
            "Просто отправь ссылку в чат:",
            reply_markup=ReplyKeyboardMarkup(
                keyboard=[[KeyboardButton(text="🏠 Главное меню")]],
                resize_keyboard=True
            )
        )
        await state.set_state(ChallengeStates.waiting_video_proof)

    elif message.text == "📝 Без подтверждения":
        await complete_challenge_without_proof(message, state)

    elif message.text == "🏠 Главное меню":
        await main_menu(message, state)


@dp.message(ChallengeStates.waiting_video_proof)
async def handle_video_proof(message: types.Message, state: FSMContext):
    if message.text == "🏠 Главное меню":
        await main_menu(message, state)
        return

    # Проверяем, что это ссылка
    url_pattern = re.compile(r'https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+')
    if not url_pattern.match(message.text):
        await message.answer(
            "❌ Это не похоже на ссылку. Пожалуйста, введи корректную ссылку на видео:",
            reply_markup=ReplyKeyboardMarkup(
                keyboard=[[KeyboardButton(text="🏠 Главное меню")]],
                resize_keyboard=True
            )
        )
        return

    # Сохраняем челлендж с видео-подтверждением
    data = await state.get_data()
    challenge_text = data.get('current_challenge')
    game_name = data.get('selected_game')

    user_id = await get_or_create_user(message.from_user.id, message.from_user.username)
    challenge_id = await get_current_challenge_id(challenge_text)

    if challenge_id:
        try:
            rating_change = await save_completed_challenge(
                user_id, challenge_id, message.text
            )

            await message.answer(
                f"✅ Челлендж выполнен!\n"
                f"🎮 Игра: {game_name}\n"
                f"🔥 Челлендж: {challenge_text}\n"
                f"📹 Подтверждение: {message.text}\n"
                f"🏆 +{rating_change} к рейтингу!\n\n"
                f"Теперь твой рейтинг обновлен!",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()

        except Exception as e:
            await message.answer(
                f"❌ Произошла ошибка при сохранении: {str(e)}",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()
    else:
        await message.answer(
            "❌ Не удалось найти челлендж. Попробуй еще раз!",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()


async def complete_challenge_without_proof(message: types.Message, state: FSMContext):
    data = await state.get_data()
    challenge_text = data.get('current_challenge')
    game_name = data.get('selected_game')

    user_id = await get_or_create_user(message.from_user.id, message.from_user.username)
    challenge_id = await get_current_challenge_id(challenge_text)

    if challenge_id:
        try:
            rating_change = await save_completed_challenge(user_id, challenge_id, 'none')

            await message.answer(
                f"✅ Челлендж выполнен!\n"
                f"🎮 Игра: {game_name}\n"
                f"🔥 Челлендж: {challenge_text}\n"
                f"🏆 +{rating_change} к рейтингу!\n\n"
                f"Теперь твой рейтинг обновлен!",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()

        except Exception as e:
            await message.answer(
                f"❌ Произошла ошибка при сохранении: {str(e)}",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()
    else:
        await message.answer(
            "❌ Не удалось найти челлендж. Попробуй еще раз!",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()


@dp.message(ChallengeStates.adding_game)
async def add_game_process(message: types.Message, state: FSMContext):
    game_name = message.text.strip()

    if len(game_name) < 2:
        await message.answer("❌ Название игры слишком короткое. Попробуй еще раз:")
        return

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Проверяем, существует ли уже игра
        existing_game = cursor.execute(
            "SELECT name FROM games WHERE LOWER(name) = LOWER(?)",
            (game_name,)
        ).fetchone()

        if existing_game:
            await message.answer(
                f"❌ Игра '{game_name}' уже есть в базе!",
                reply_markup=get_main_menu_keyboard()
            )
            await state.clear()
            return

        # Добавляем игру
        cursor.execute(
            "INSERT INTO games (name, is_approved) VALUES (?, ?)",
            (game_name, 1)
        )
        conn.commit()

        await message.answer(
            f"✅ Игра '{game_name}' успешно добавлена!",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()

    except Exception as e:
        await message.answer(
            f"❌ Произошла ошибка при добавлении игры: {str(e)}",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()
    finally:
        conn.close()


@dp.message(ChallengeStates.profile_editing)
async def handle_profile_editing(message: types.Message, state: FSMContext):
    if message.text == "✏️ Изменить видео-хостинг":
        await message.answer(
            "🎥 Выбери или введи свой видео-хостинг для подтверждений:\n\n"
            "Доступные варианты:\n"
            "• YouTube\n• Twitch\n• VK Video\n• Rutube\n• Vimeo\n• Другой\n\n"
            "Введи название платформы:",
            reply_markup=ReplyKeyboardMarkup(
                keyboard=[
                    [KeyboardButton(text="YouTube"), KeyboardButton(text="Twitch")],
                    [KeyboardButton(text="VK Video"), KeyboardButton(text="Rutube")],
                    [KeyboardButton(text="Vimeo"), KeyboardButton(text="Другой")],
                    [KeyboardButton(text="🏠 Главное меню")]
                ],
                resize_keyboard=True
            )
        )
        await state.set_state(ChallengeStates.editing_video_hosting)

    elif message.text == "🏠 Главное меню":
        await main_menu(message, state)


@dp.message(ChallengeStates.editing_video_hosting)
async def handle_video_hosting_change(message: types.Message, state: FSMContext):
    if message.text == "🏠 Главное меню":
        await main_menu(message, state)
        return

    video_hosting = message.text.strip()

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE users SET video_hosting = ? WHERE telegram_id = ?",
            (video_hosting, message.from_user.id)
        )
        conn.commit()

        await message.answer(
            f"✅ Видео-хостинг изменен на: {video_hosting}",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()

    except Exception as e:
        await message.answer(
            f"❌ Ошибка при изменении видео-хостинга: {str(e)}",
            reply_markup=get_main_menu_keyboard()
        )
        await state.clear()
    finally:
        conn.close()


async def generate_challenge_for_game(message: types.Message, state: FSMContext, game_name: str):
    await message.answer(
        "⭐ Выбери уровень сложности:",
        reply_markup=get_difficulty_keyboard()
    )
    await state.update_data(selected_game=game_name)
    await state.set_state(ChallengeStates.waiting_generation)


if __name__ == '__main__':
    # Инициализация базы данных
    conn = sqlite3.connect('challenges.db', check_same_thread=False)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id INTEGER UNIQUE NOT NULL,
            username TEXT,
            rating INTEGER DEFAULT 1000,
            completed_challenges INTEGER DEFAULT 0,
            video_hosting TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            is_approved BOOLEAN DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS challenges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            difficulty TEXT DEFAULT 'medium',
            generated_by_ai BOOLEAN DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (game_id) REFERENCES games (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS completed_challenges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            challenge_id INTEGER NOT NULL,
            video_proof TEXT,
            status TEXT DEFAULT 'pending',
            rating_change INTEGER DEFAULT 20,
            completed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (challenge_id) REFERENCES challenges (id)
        )
    ''')

    conn.commit()
    conn.close()

    print("Бот запущен...")
    asyncio.run(dp.start_polling(bot))