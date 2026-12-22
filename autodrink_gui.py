"""控制面板相容啟動入口（供 start.bat 與直接執行 python autodrink_gui.py 使用）。"""
from autodrink.gui import App, load_settings, main, request_admin

__all__ = ["App", "load_settings", "main", "request_admin"]

if __name__ == "__main__":
    main(script_path=__file__)
