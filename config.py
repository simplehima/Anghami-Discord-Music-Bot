import os

from dotenv import load_dotenv

load_dotenv()

# Token comes from .env (DISCORD_TOKEN). Never hardcode it.
TOKEN = os.getenv("DISCORD_TOKEN", "")
PREFIX = os.getenv("DISCORD_PREFIX", "$")

_owner = os.getenv("DISCORD_OWNER_ID", "").strip()
ADMINS = [int(_owner)] if _owner.isdigit() else []
ONLY_ADMINS = os.getenv("ONLY_ADMINS", "False").lower() == "true"
