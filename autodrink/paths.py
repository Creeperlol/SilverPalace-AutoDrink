"""專案共用路徑集中管理。"""
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
SCREENS_DIR = ASSETS_DIR / "screens"
TEMPLATES_DIR = ASSETS_DIR / "templates"
DIGITS_DIR = ASSETS_DIR / "digits"
LOGS_DIR = ROOT_DIR / "logs"
RECORDINGS_DIR = ROOT_DIR / "recordings"
SETTINGS_FILE = ROOT_DIR / "settings.json"
