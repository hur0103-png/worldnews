import sqlite3
import os
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

def now_kst():
    return datetime.now(KST)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False


DB_URL = os.environ.get("DATABASE_URL")
DB_FILE = os.path.join(os.path.dirname(__file__), 'worldnews.db')
_sqlite_initialized = False

def _ensure_sqlite_table(conn):
    global _sqlite_initialized
    if not _sqlite_initialized:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS news (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_title TEXT NOT NULL,
                original_url TEXT NOT NULL,
                translated_title TEXT NOT NULL,
                summary TEXT NOT NULL,
                category TEXT NOT NULL,
                published_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                impact_analysis TEXT DEFAULT '',
                region TEXT DEFAULT 'global'
            )
        """)
        cur.execute("PRAGMA table_info(news)")
        cols = [r[1] for r in cur.fetchall()]
        if 'region' not in cols:
            cur.execute("ALTER TABLE news ADD COLUMN region TEXT DEFAULT 'global'")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS weekly_briefings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week_start TEXT NOT NULL,
                week_end TEXT NOT NULL,
                global_summary TEXT NOT NULL,
                korea_summary TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
        _sqlite_initialized = True

def get_connection():
    if DB_URL and PSYCOPG2_AVAILABLE:
        try:
            return psycopg2.connect(DB_URL, connect_timeout=5)
        except Exception as e:
            print(f"[DB WARNING] PostgreSQL connection failed ({e}). Falling back to local SQLite.")
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    _ensure_sqlite_table(conn)
    return conn

def execute_query(conn, query, params=(), is_select=False):
    is_pg = not isinstance(conn, sqlite3.Connection)
    
    if is_pg:
        query = query.replace('?', '%s')
        query = query.replace('INTEGER PRIMARY KEY AUTOINCREMENT', 'SERIAL PRIMARY KEY')
        query = query.replace('substr(', 'substring(')
        cursor = conn.cursor(cursor_factory=RealDictCursor) if is_select else conn.cursor()
    else:
        if is_select:
            conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
    cursor.execute(query, params)
    return cursor

def init_db():
    conn = get_connection()
    is_pg = not isinstance(conn, sqlite3.Connection)
    execute_query(conn, """
        CREATE TABLE IF NOT EXISTS news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_title TEXT NOT NULL,
            original_url TEXT NOT NULL,
            translated_title TEXT NOT NULL,
            summary TEXT NOT NULL,
            category TEXT NOT NULL,
            published_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            impact_analysis TEXT DEFAULT '',
            region TEXT DEFAULT 'global'
        )
    """)
    if is_pg:
        execute_query(conn, "ALTER TABLE news ADD COLUMN IF NOT EXISTS region TEXT DEFAULT 'global'")
    else:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(news)")
        cols = [r[1] for r in cur.fetchall()]
        if 'region' not in cols:
            cur.execute("ALTER TABLE news ADD COLUMN region TEXT DEFAULT 'global'")

    execute_query(conn, """
        CREATE TABLE IF NOT EXISTS weekly_briefings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_start TEXT NOT NULL,
            week_end TEXT NOT NULL,
            global_summary TEXT NOT NULL,
            korea_summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

def get_recent_urls(days=2, region=None):
    conn = get_connection()
    cutoff = (now_kst() - timedelta(days=days)).strftime('%Y-%m-%d')
    if region:
        cursor = execute_query(conn, """
            SELECT original_url FROM news
            WHERE substr(created_at, 1, 10) >= ?
              AND COALESCE(region, 'global') = ?
        """, (cutoff, region), is_select=True)
    else:
        cursor = execute_query(conn, """
            SELECT original_url FROM news
            WHERE substr(created_at, 1, 10) >= ?
        """, (cutoff,), is_select=True)
    rows = cursor.fetchall()
    conn.close()
    return {row['original_url'] for row in rows if row['original_url']}

def insert_news(news_list, region='global'):
    if not news_list:
        return
    existing_urls = get_recent_urls(days=2, region=region)
    conn = get_connection()
    for item in news_list:
        url = item.get('original_url', '')
        if url and url in existing_urls:
            continue
        if url:
            existing_urls.add(url)
        execute_query(conn, """
            INSERT INTO news (original_title, original_url, translated_title, summary, category, published_date, created_at, impact_analysis, region)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            item.get('original_title', ''),
            item.get('original_url', ''),
            item.get('translated_title', ''),
            item.get('summary', ''),
            item.get('category', ''),
            item.get('published_date', ''),
            now_kst().strftime('%Y-%m-%d %H:%M:%S'),
            item.get('impact_analysis', ''),
            region
        ))
    conn.commit()
    conn.close()

def get_news_by_date(date_str, region='global'):
    conn = get_connection()
    cursor = execute_query(conn, """
        SELECT * FROM news 
        WHERE substr(created_at, 1, 10) = ?
          AND COALESCE(region, 'global') = ?
        ORDER BY id DESC
    """, (date_str, region), is_select=True)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_available_dates(region='global'):
    conn = get_connection()
    cursor = execute_query(conn, """
        SELECT DISTINCT substr(created_at, 1, 10) as date
        FROM news
        WHERE COALESCE(region, 'global') = ?
        ORDER BY date DESC
    """, (region,), is_select=True)
    rows = cursor.fetchall()
    conn.close()
    return [row['date'] for row in rows]

def get_news_range(start_date, end_date, region='global'):
    conn = get_connection()
    cursor = execute_query(conn, """
        SELECT substr(created_at, 1, 10) as date, translated_title, summary, category
        FROM news
        WHERE substr(created_at, 1, 10) >= ?
          AND substr(created_at, 1, 10) <= ?
          AND COALESCE(region, 'global') = ?
        ORDER BY created_at DESC, id DESC
    """, (start_date, end_date, region), is_select=True)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def save_weekly_briefing(week_start, week_end, global_summary, korea_summary):
    conn = get_connection()
    now_str = now_kst().strftime('%Y-%m-%d %H:%M:%S')
    execute_query(conn, """
        DELETE FROM weekly_briefings
        WHERE week_start = ? AND week_end = ?
    """, (week_start, week_end))
    execute_query(conn, """
        INSERT INTO weekly_briefings (week_start, week_end, global_summary, korea_summary, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (week_start, week_end, global_summary, korea_summary, now_str))
    conn.commit()
    conn.close()

def get_weekly_briefings(limit=12):
    conn = get_connection()
    cursor = execute_query(conn, """
        SELECT * FROM weekly_briefings
        ORDER BY week_end DESC, id DESC
        LIMIT ?
    """, (limit,), is_select=True)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]
