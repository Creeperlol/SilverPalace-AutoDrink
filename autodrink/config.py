"""座標設定。所有座標以 1280x720 為基準，執行時依實際解析度等比例換算（限 16:9）。"""

BASE_W, BASE_H = 1280, 720

RESOLUTIONS = {
    "2560x1440": (2560, 1440),
    "1920x1080": (1920, 1080),
    "1600x900": (1600, 900),
    "1280x720": (1280, 720),
}
DEFAULT_RESOLUTION = "2560x1440"

# 訂單卡品項格中心（第 0 格為客人頭像，不列入）
ORDER_SLOTS_X = [135, 202, 269, 336]
ORDER_SLOT_Y = 185
ORDER_SLOT_R = 26

# 右側面板按鈕
PANEL_STEP1 = {
    "bean_fruit": (1007, 185),
    "bean_wine": (1102, 185),
    "bean_wood": (1200, 185),
    "cup_s": (1007, 335),
    "cup_m": (1102, 335),
    "cup_l": (1200, 335),
}
PANEL_STEP2 = {
    "milk": (1005, 185),
    "ice": (1100, 185),
    "water": (1198, 185),
    "syrup_vanilla": (1005, 335),
    "syrup_hazelnut": (1100, 335),
    "syrup_caramel": (1198, 335),
    "snow": (1005, 485),
}
STEP1_ITEMS = set(PANEL_STEP1)
STEP2_ITEMS = set(PANEL_STEP2)

# 面板標題區（用以判斷目前是 Step1 或 Step2）
PANEL_TITLE_BOX = (962, 98, 1062, 122)

# 結算畫面
# 分數頁：「點選空白處繼續」
CONTINUE_TEXT_BOX = (585, 655, 695, 682)
CONTINUE_CLICK = (640, 669)
# 獎勵頁（三鍵）：跳過並退出／重新挑戰／領取獎勵
CLAIM_BTN_BOX = (760, 642, 971, 677)
CLAIM_BTN = (865, 659)
REWARD_RETRY_BTN = (640, 659)
# 無獎勵頁（兩鍵）：退出／重新挑戰
RETRY_BTN_BOX = (705, 640, 915, 680)
RETRY_BTN = (808, 659)

# 訂單卡擷取範圍
ORDER_BOX = (20, 120, 400, 350)

# 計量條擷取範圍（僅擷取此區以提高幀率）
GAUGE_CAPTURE_BOX = (790, 160, 910, 550)

# 輪詢時擷取的區域（訂單卡、面板標題、重新挑戰按鈕、計量條）
POLL_BOXES = [
    ORDER_BOX,
    PANEL_TITLE_BOX,
    RETRY_BTN_BOX,
    CONTINUE_TEXT_BOX,
    CLAIM_BTN_BOX,
    GAUGE_CAPTURE_BOX,
    (1140, 22, 1260, 60),  # 右上角分數
]

# 牛奶打發計量條
GAUGE_BAR_X = 852
GAUGE_TOP, GAUGE_BOTTOM = 180, 530
GAUGE_ARROW_BOX = (800, 175, 850, 535)

# 標籤
LABELS = {
    "bean_fruit": "果香型", "bean_wine": "酒香型", "bean_wood": "木香型",
    "cup_s": "小杯", "cup_m": "中杯", "cup_l": "大杯",
    "milk": "牛奶", "ice": "冰塊", "water": "熱水",
    "syrup_vanilla": "經典香草", "syrup_hazelnut": "馥郁榛果", "syrup_caramel": "琥珀焦糖",
    "snow": "雪頂",
}
