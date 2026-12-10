import os
from functools import lru_cache
from pathlib import Path

def _load_dotenv() -> None:
    """Load KEY=VALUE from backend/.env or repo-root .env (real env vars win). Never prints secrets."""
    here = Path(__file__).resolve()
    for candidate in (here.parent.parent / ".env", here.parent.parent.parent / ".env"):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break

_load_dotenv()

class Settings:
    # Serverless (Vercel) filesystem is read-only except /tmp — use ephemeral SQLite there.
    database_url: str = os.getenv("DATABASE_URL", "sqlite:////tmp/aegis.db" if os.getenv("VERCEL") else "sqlite:///./aegis.db")
    redis_url: str = os.getenv("REDIS_URL", "")
    jwt_secret: str = os.getenv("JWT_SECRET", "aegis-swarm-dev-secret-change-in-production")
    jwt_alg: str = "HS256"
    openweather_api_key: str = os.getenv("OPENWEATHER_API_KEY", "")
    admin_email: str = os.getenv("ADMIN_EMAIL", "admin@aegis.local")
    cors_origins: list[str] = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
