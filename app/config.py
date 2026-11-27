import hashlib
import os
import secrets
from datetime import timedelta
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional dependency, fallback for local env files
    def load_dotenv():
        env_path = Path(__file__).resolve().parent.parent / '.env'
        if not env_path.exists():
            return False

        for raw_line in env_path.read_text(encoding='utf-8').splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
        return True


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_ROOT = Path(__file__).resolve().parent


def ensure_env_defaults(env_path=None):
    env_path = Path(env_path) if env_path else PROJECT_ROOT / '.env'
    existing_values = {}

    if env_path.exists():
        for raw_line in env_path.read_text(encoding='utf-8-sig').splitlines():
            line = raw_line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                existing_values[key.strip()] = value.strip().strip('"').strip("'")

    defaults = {
        'SECRET_KEY': os.environ.get('SECRET_KEY') or secrets.token_urlsafe(48),
        'ADMIN_PASSWORD': os.environ.get('ADMIN_PASSWORD') or secrets.token_urlsafe(24),
        'LOGIN_MAX_ATTEMPTS': '5',
        'LOGIN_LOCKOUT_MINUTES': '15',
        'DB_TYPE': os.environ.get('DB_TYPE') or (
            'PostgreSQL'
            if os.environ.get('DATABASE_URL') or os.environ.get('POSTGRES_URL')
            else 'SQLite'
        ),
        'DATABASE_PATH': str(PROJECT_ROOT / 'shop.db'),
        'MYSQL_HOST': 'localhost',
        'MYSQL_PORT': '3306',
        'MYSQL_USER': 'root',
        'MYSQL_DB': 'ecommerce_db',
        'MYSQL_CHARSET': 'utf8mb4',
        'POSTGRES_HOST': 'localhost',
        'POSTGRES_PORT': '5432',
        'POSTGRES_USER': 'postgres',
        'POSTGRES_PASSWORD': '',
        'POSTGRES_DB': 'ecommerce_db',
        'UPLOAD_FOLDER': str(PACKAGE_ROOT / 'static' / 'images' / 'uploads'),
        'SESSION_LIFETIME_DAYS': '10',
    }

    missing = {
        key: value
        for key, value in defaults.items()
        if not existing_values.get(key)
    }

    # Vercel functions cannot persist generated defaults into the deployment root.
    if missing and os.environ.get('VERCEL') != '1':
        env_path.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        if env_path.exists():
            lines = env_path.read_text(encoding='utf-8-sig').splitlines()

        appended_keys = set()
        for index, raw_line in enumerate(lines):
            line = raw_line.strip()
            if line and not line.startswith('#') and '=' in line:
                key = line.split('=', 1)[0].strip()
                if key in missing:
                    lines[index] = f'{key}={missing[key]}'
                    appended_keys.add(key)

        absent_keys = [key for key in missing if key not in appended_keys]
        if absent_keys:
            if lines and lines[-1].strip():
                lines.append('')
            lines.append('# Automatically generated defaults')
            for key in absent_keys:
                lines.append(f'{key}={missing[key]}')

        env_path.write_text('\n'.join(lines).rstrip() + '\n', encoding='utf-8')

    for key, value in existing_values.items():
        os.environ.setdefault(key, value)
    for key, value in defaults.items():
        os.environ.setdefault(key, value)

    return missing


load_dotenv()
ensure_env_defaults()


class Config:
    fallback_secret = os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY")
    if not fallback_secret:
        fallback_secret = hashlib.sha256(str(PROJECT_ROOT).encode("utf-8")).hexdigest()
    SECRET_KEY = fallback_secret
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS") or "5")
    LOGIN_LOCKOUT_MINUTES = int(os.environ.get("LOGIN_LOCKOUT_MINUTES") or "15")

    DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    DB_TYPE = (os.environ.get("DB_TYPE") or ("PostgreSQL" if DATABASE_URL else "SQLite")).lower()
    DATABASE_PATH = os.environ.get("DATABASE_PATH") or str(PROJECT_ROOT / "shop.db")

    POSTGRES_HOST = os.environ.get("POSTGRES_HOST") or "localhost"
    POSTGRES_PORT = int(os.environ.get("POSTGRES_PORT") or "5432")
    POSTGRES_USER = os.environ.get("POSTGRES_USER") or "postgres"
    POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD")
    POSTGRES_DB = os.environ.get("POSTGRES_DB") or "ecommerce_db"

    MYSQL_HOST = os.environ.get("MYSQL_HOST") or "localhost"
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT") or "3306")
    MYSQL_USER = os.environ.get("MYSQL_USER") or "root"
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD")
    MYSQL_DB = os.environ.get("MYSQL_DB") or "ecommerce_db"
    MYSQL_CHARSET = os.environ.get("MYSQL_CHARSET") or "utf8mb4"

    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or str(PACKAGE_ROOT / "static" / "images" / "uploads")
    PERMANENT_SESSION_LIFETIME = timedelta(days=int(os.environ.get("SESSION_LIFETIME_DAYS") or 10))
    SESSION_REFRESH_EACH_REQUEST = True


DATABASE_PATH = Config.DATABASE_PATH
SECRET_KEY = Config.SECRET_KEY
UPLOAD_FOLDER = Config.UPLOAD_FOLDER
DB_TYPE = Config.DB_TYPE
MYSQL_HOST = Config.MYSQL_HOST
MYSQL_PORT = Config.MYSQL_PORT
MYSQL_USER = Config.MYSQL_USER
MYSQL_PASSWORD = Config.MYSQL_PASSWORD
MYSQL_DB = Config.MYSQL_DB
MYSQL_CHARSET = Config.MYSQL_CHARSET
ADMIN_PASSWORD = Config.ADMIN_PASSWORD

