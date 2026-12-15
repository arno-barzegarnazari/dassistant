"""All settings live here. Values come from the .env file (never from code)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")


def _get(name, default=""):
    return os.getenv(name, default).strip()


# Telegram
TELEGRAM_TOKEN = _get("TELEGRAM_BOT_TOKEN")
# Optional: only these Telegram user IDs may use the bot (comma separated).
ALLOWED_USERS = {int(x) for x in _get("ALLOWED_USER_IDS").replace(" ", "").split(",") if x.isdigit()}

# Local model (llama.cpp or vLLM: both speak the same OpenAI-style API)
LLM_BASE_URL = _get("LLM_BASE_URL", "http://127.0.0.1:8080/v1").rstrip("/")
LLM_MODEL = _get("LLM_MODEL", "gemma-3-4b-it-Q4_K_M")
LLM_TIMEOUT = float(_get("LLM_TIMEOUT_SECONDS", "900"))

# Email
SMTP_HOST = _get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(_get("SMTP_PORT", "587"))
SMTP_USER = _get("SMTP_USER")
SMTP_PASSWORD = _get("SMTP_APP_PASSWORD").replace(" ", "")  # Gmail shows it with spaces
SENDER_NAME = _get("SENDER_NAME", "Dassistant")
# true = save the email to runs/outbox instead of sending it
EMAIL_DRY_RUN = _get("EMAIL_DRY_RUN", "true").lower() != "false"

# Files the bot creates while running (ignored by git)
RUNS = ROOT / "runs"
MAX_FILE_MB = 20  # Telegram bots cannot download anything bigger
