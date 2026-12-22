"""白銀之城 咖啡工坊 自動調製套件。"""

__all__ = ["Bot", "Settings", "Screen", "config", "paths"]


def __getattr__(name):
    # 延遲匯入，避免純設定/辨識工具連帶載入螢幕擷取與鍵鼠控制套件。
    if name in ("Bot", "Settings"):
        from .bot import Bot, Settings
        return {"Bot": Bot, "Settings": Settings}[name]
    if name == "Screen":
        from .screen import Screen
        return Screen
    if name in ("config", "paths"):
        from importlib import import_module
        return import_module(f".{name}", __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
