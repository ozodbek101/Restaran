"""Ilova sozlamalari. Hammasi muhit o'zgaruvchilaridan (yoki .env faylidan) o'qiladi."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Oddiy .env o'quvchi: KEY=VALUE qatorlari. Mavjud muhit o'zgaruvchilari ustun turadi."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "ha", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        _load_dotenv()
        self.app_name = os.getenv("APP_NAME", "Ombor hisobi")
        self.data_dir = Path(os.getenv("DATA_DIR") or BASE_DIR / "data").resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        default_db = f"sqlite:///{(self.data_dir / 'restaran.db').as_posix()}"
        self.database_url = os.getenv("DATABASE_URL") or default_db
        self.backup_dir = Path(os.getenv("BACKUP_DIR") or self.data_dir / "backups").resolve()
        self.backup_keep_days = _env_int("BACKUP_KEEP_DAYS", 60)
        self.auto_backup = _env_bool("AUTO_BACKUP", True)
        self.timezone = os.getenv("APP_TIMEZONE", "Asia/Tashkent")
        # Filial admini necha kun orqaga sana bilan yozuv kirita oladi / bekor qila oladi.
        self.backdate_days = _env_int("BACKDATE_DAYS", 3)
        self.session_hours = _env_int("SESSION_HOURS", 12)
        self.cookie_secure = _env_bool("COOKIE_SECURE", False)
        self.superuser_username = os.getenv("SUPERUSER_USERNAME", "superadmin")
        self.superuser_password = os.getenv("SUPERUSER_PASSWORD", "admin12345")
        self.initial_branches = _env_int("INITIAL_BRANCHES", 10)
        self.seed_products = _env_bool("SEED_PRODUCTS", True)
        self.secret_key = os.getenv("SECRET_KEY") or self._load_secret()

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def _load_secret(self) -> str:
        """SECRET_KEY berilmagan bo'lsa, bir marta yaratib data/ papkasida saqlaymiz."""
        path = self.data_dir / "secret_key"
        if path.exists():
            key = path.read_text().strip()
            if key:
                return key
        key = secrets.token_urlsafe(48)
        path.write_text(key)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return key


settings = Settings()
