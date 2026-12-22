"""專案共用路徑集中管理。"""
import sys
from pathlib import Path

# PyInstaller 單檔執行時，唯讀資源解壓至 sys._MEIPASS，設定與日誌留在 .exe 同目錄。
if getattr(sys, "frozen", False):
    ROOT_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR))
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = ROOT_DIR

ASSETS_DIR = BUNDLE_DIR / "assets"
SCREENS_DIR = ASSETS_DIR / "screens"
TEMPLATES_DIR = ASSETS_DIR / "templates"
DIGITS_DIR = ASSETS_DIR / "digits"
LOGS_DIR = ROOT_DIR / "logs"
RECORDINGS_DIR = ROOT_DIR / "recordings"
SETTINGS_FILE = ROOT_DIR / "settings.json"
