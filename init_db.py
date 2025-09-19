import sqlite3

def init_database():
    conn = sqlite3.connect('challenges.db')
    cursor = conn.cursor()

    # Таблица пользователей
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        telegram_id INTEGER UNIQUE,
        username TEXT,
        rating INTEGER DEFAULT 1000,
        completed_challenges INTEGER DEFAULT 0,
        video_hosting TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Таблица игр
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS games (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        added_by INTEGER,
        is_approved INTEGER DEFAULT 1,
        source TEXT DEFAULT 'manual',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Таблица челленджей
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS challenges (
        id INTEGER PRIMARY KEY,
        game_id INTEGER,
        text TEXT NOT NULL,
        difficulty TEXT DEFAULT 'medium',
        generated_by_ai INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Таблица выполненных челленджей
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS completed_challenges (
        id INTEGER PRIMARY KEY,
        user_id INTEGER,
        challenge_id INTEGER,
        video_proof TEXT,
        status TEXT DEFAULT 'pending', -- pending, approved, rejected
        moderator_id INTEGER,
        rating_change INTEGER,
        completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Таблица модераторов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS moderators (
        id INTEGER PRIMARY KEY,
        user_id INTEGER UNIQUE,
        is_active INTEGER DEFAULT 1,
        approved_count INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Тестовые игры
    games_data = [
        ('CS:GO', 1, 1, 'manual'),
        ('Dota 2', 1, 1, 'manual'),
        ('Minecraft', 1, 1, 'manual'),
        ('Valorant', 1, 1, 'manual'),
        ('GTA V', 1, 1, 'manual')
    ]

    cursor.executemany(
        "INSERT OR IGNORE INTO games (name, added_by, is_approved, source) VALUES (?, ?, ?, ?)",
        games_data
    )

    # Тестовые челленджи
    challenges_data = [
        (1, 'Выиграть раунд без брони', 'easy'),
        (1, 'Сделать 5 хедшотов подряд', 'medium'),
        (2, 'Сыграть матч за поддержку', 'easy'),
        (2, 'Ни разу не умереть в матче', 'hard'),
        (3, 'Найти алмазы за 30 минут', 'medium'),
        (3, 'Победить Эндер Дракона', 'hard'),
        (4, 'Выиграть раунд пистолетом только в голову', 'medium'),
        (5, 'Уйти от полиции на 5 звезд', 'medium')
    ]

    cursor.executemany(
        "INSERT OR IGNORE INTO challenges (game_id, text, difficulty) VALUES (?, ?, ?)",
        challenges_data
    )

    conn.commit()
    conn.close()

    print("✅ База данных успешно инициализирована!")
    print("📊 Добавлено тестовых данных:")
    print("   • 5 игр")
    print("   • 8 челленджей")

if __name__ == '__main__':
    init_database()