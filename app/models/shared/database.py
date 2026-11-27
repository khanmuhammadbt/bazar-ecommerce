import os
import re
import sqlite3
import sys
from contextlib import closing

from app.config import (
    DATABASE_PATH,
    DB_TYPE,
    MYSQL_CHARSET,
    MYSQL_DB,
    MYSQL_HOST,
    MYSQL_PASSWORD,
    MYSQL_PORT,
    MYSQL_USER,
    Config,
)

try:
    import mysql.connector
    from mysql.connector.pooling import MySQLConnectionPool
except ImportError:  # pragma: no cover - optional dependency
    mysql = None
    MySQLConnectionPool = None

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional dependency
    psycopg = None
    dict_row = None

DB_PATH = DATABASE_PATH
PRODUCT_DB_PATH = DB_PATH
ORDERS_DB_PATH = DB_PATH
DB_TYPE = DB_TYPE

MYSQL_POOL = None
MYSQL_POOL_SIZE = int(os.environ.get('MYSQL_POOL_SIZE') or '10')
MYSQL_POOL_NAME = os.environ.get('MYSQL_POOL_NAME') or 'banta_bazar_pool'


class CompatConnection:
    def __init__(self, raw_conn, db_type):
        self._raw_conn = raw_conn
        self._db_type = db_type

    def execute(self, operation, params=()):
        if self._db_type == 'mysql':
            normalized = operation.strip().replace('INSERT OR IGNORE', 'INSERT IGNORE')
            normalized = normalized.replace('?', '%s')
            cursor = self._raw_conn.cursor(dictionary=True)
            cursor.execute(normalized, params)
            return cursor

        if self._db_type in ('postgres', 'postgresql'):
            normalized = operation.strip()
            ignore_insert = normalized.upper().startswith('INSERT OR IGNORE')
            if ignore_insert:
                normalized = normalized.replace('INSERT OR IGNORE', 'INSERT', 1)
            normalized = normalized.replace('?', '%s')
            returns_id = False
            if normalized.upper().startswith('INSERT INTO') and 'RETURNING' not in normalized.upper():
                match = re.match(r'INSERT INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)', normalized, re.IGNORECASE)
                returns_id = bool(match and match.group(1).lower() in {'categories', 'products', 'customers', 'orders', 'product_images', 'hero_images'})
                if returns_id:
                    normalized += ' RETURNING id'
            if ignore_insert and 'ON CONFLICT' not in normalized.upper():
                normalized = normalized.replace(' RETURNING id', ' ON CONFLICT DO NOTHING RETURNING id')
                if 'RETURNING id' not in normalized:
                    normalized += ' ON CONFLICT DO NOTHING'
            cursor = self._raw_conn.execute(normalized, params)
            return CompatCursor(cursor, fetch_insert_id=returns_id)

        return self._raw_conn.execute(operation, params)

    def executemany(self, operation, seq_of_params):
        if self._db_type == 'mysql':
            normalized = operation.strip().replace('?', '%s')
            cursor = self._raw_conn.cursor(dictionary=True)
            cursor.executemany(normalized, seq_of_params)
            return cursor

        if self._db_type in ('postgres', 'postgresql'):
            normalized = operation.strip().replace('?', '%s')
            return self._raw_conn.cursor().executemany(normalized, seq_of_params)

        return self._raw_conn.executemany(operation, seq_of_params)

    def executescript(self, script):
        if self._db_type == 'mysql':
            statements = [statement.strip() for statement in script.split(';') if statement.strip()]
            for statement in statements:
                self.execute(statement)
            return None

        if self._db_type in ('postgres', 'postgresql'):
            for statement in script.split(';'):
                if statement.strip():
                    self.execute(statement)
            return None

        return self._raw_conn.executescript(script)

    def commit(self):
        self._raw_conn.commit()

    def rollback(self):
        self._raw_conn.rollback()

    def close(self):
        self._raw_conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


class CompatCursor:
    def __init__(self, cursor, fetch_insert_id=False):
        self._cursor = cursor
        self._cached_row = cursor.fetchone() if fetch_insert_id else None
        self.lastrowid = self._cached_row['id'] if self._cached_row else None

    def fetchone(self):
        if self._cached_row is not None:
            row, self._cached_row = self._cached_row, None
            return row
        return self._cursor.fetchone()

    def fetchall(self):
        rows = self._cursor.fetchall()
        if self._cached_row is not None:
            rows.insert(0, self._cached_row)
            self._cached_row = None
        return rows

    def __iter__(self):
        if self._cached_row is not None:
            yield self.fetchone()
        yield from self._cursor


def _resolve_runtime_db_path():
    shared_module = sys.modules.get('app.models.shared')
    if shared_module is not None:
        candidate = getattr(shared_module, 'DB_PATH', None)
        if candidate:
            return str(candidate)
    return DB_PATH


def _open_connection():
    if DB_TYPE == 'mysql':
        if mysql is None or MySQLConnectionPool is None:
            raise RuntimeError('Install mysql-connector-python to use MySQL.')

        global MYSQL_POOL
        if MYSQL_POOL is None:
            MYSQL_POOL = MySQLConnectionPool(
                pool_name=MYSQL_POOL_NAME,
                pool_size=MYSQL_POOL_SIZE,
                host=MYSQL_HOST,
                port=MYSQL_PORT,
                user=MYSQL_USER,
                password=MYSQL_PASSWORD,
                database=MYSQL_DB,
                charset=MYSQL_CHARSET,
                autocommit=False,
            )

        raw_conn = MYSQL_POOL.get_connection()
        return CompatConnection(raw_conn, 'mysql')

    if DB_TYPE in ('postgres', 'postgresql'):
        if psycopg is None:
            raise RuntimeError('Install psycopg[binary] to use PostgreSQL.')

        if Config.DATABASE_URL:
            raw_conn = psycopg.connect(Config.DATABASE_URL, row_factory=dict_row)
        else:
            raw_conn = psycopg.connect(
                host=Config.POSTGRES_HOST,
                port=Config.POSTGRES_PORT,
                user=Config.POSTGRES_USER,
                password=Config.POSTGRES_PASSWORD or None,
                dbname=Config.POSTGRES_DB,
                row_factory=dict_row,
            )
        return CompatConnection(raw_conn, 'postgres')

    db_path = _resolve_runtime_db_path()
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def get_connection():
    return _open_connection()


def _slugify(value):
    return re.sub(r'[^a-z0-9]+', '-', value.lower()).strip('-') or 'general'


__all__ = [
    'DB_PATH',
    'PRODUCT_DB_PATH',
    'ORDERS_DB_PATH',
    'CompatConnection',
    'CompatCursor',
    'get_connection',
    '_slugify',
]

