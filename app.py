import os
import sys
import json
import time
import threading
import subprocess
import logging
import ctypes
import winreg
from pathlib import Path

import psutil
import pystray
from pystray import MenuItem as item
from PIL import Image

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "SteamAutoShutdown"
BASE_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")

# =========================
# Logger
# =========================
def setup_logger():
    os.makedirs(LOG_DIR, exist_ok=True)
    logging.basicConfig(
        filename=LOG_FILE,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    logging.info("===== 프로그램 시작 =====")

# =========================
# Config
# =========================
DEFAULT_CONFIG = {
    "SteamAppsPath": "",
    "TrafficThresholdMBps": 10,
    "TrafficDurationMinutes": 30,
    "UserIdleMinutes": 30,
    "ShutdownDelaySeconds": 60,
    "CheckIntervalSeconds": 10,
    "AutoStart": True
}

def load_config():
    if not os.path.exists(CONFIG_FILE):
        save_config(DEFAULT_CONFIG)
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=4, ensure_ascii=False)

# =========================
# Steam Path
# =========================
def auto_find_steamapps():
    candidates = [
        r"C:\Program Files (x86)\Steam\steamapps",
        r"C:\Program Files\Steam\steamapps"
    ]
    for c in candidates:
        if os.path.isdir(c):
            return c
    return None

def is_downloading(steamapps_path):
    if not steamapps_path or not os.path.isdir(steamapps_path):
        return False

    for f in os.listdir(steamapps_path):
        if f.endswith(".acf"):
            try:
                with open(os.path.join(steamapps_path, f), "r", encoding="utf-8", errors="ignore") as af:
                    if "StateFlags" in af.read():
                        return True
            except:
                pass
    return False

# =========================
# User Idle
# =========================
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

def get_idle_seconds():
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
    millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
    return millis / 1000

# =========================
# Auto Start
# =========================
def set_autostart(enable):
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as reg:
        if enable:
            winreg.SetValueEx(reg, APP_NAME, 0, winreg.REG_SZ, sys.executable)
        else:
            try:
                winreg.DeleteValue(reg, APP_NAME)
            except:
                pass

# =========================
# Monitor Thread
# =========================
def monitor_loop():
    logging.info("Steam 다운로드 감시 시작")

    while True:
        try:
            cfg = load_config()
            downloading = is_downloading(cfg["SteamAppsPath"])
            idle = get_idle_seconds()

            logging.info(f"상태 | downloading={downloading}, idle={idle}s")

            if not downloading and idle >= cfg["UserIdleMinutes"] * 60:
                logging.info("종료 조건 충족 → 시스템 종료 예약")
                subprocess.run(
                    ["shutdown", "/s", "/t", str(cfg["ShutdownDelaySeconds"])],
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                break

            time.sleep(cfg["CheckIntervalSeconds"])

        except Exception:
            logging.exception("감시 루프 오류")
            time.sleep(5)

# =========================
# GUI
# =========================
class ConfigGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("500x320")
        self.resizable(False, False)

        self.cfg = load_config()

        ttk.Label(self, text="SteamApps 경로").pack(anchor="w", padx=10)
        self.path_var = tk.StringVar(value=self.cfg["SteamAppsPath"])
        ttk.Entry(self, textvariable=self.path_var).pack(fill="x", padx=10)
        ttk.Button(self, text="찾기", command=self.browse).pack(pady=5)

        self.idle_var = tk.IntVar(value=self.cfg["UserIdleMinutes"])
        ttk.Label(self, text="사용자 입력 없음 (분)").pack(anchor="w", padx=10)
        ttk.Entry(self, textvariable=self.idle_var).pack(padx=10)

        self.auto_var = tk.BooleanVar(value=self.cfg["AutoStart"])
        ttk.Checkbutton(self, text="시작 프로그램 등록", variable=self.auto_var).pack(pady=10)

        ttk.Button(self, text="저장", command=self.save).pack(pady=10)

        self.protocol("WM_DELETE_WINDOW", self.hide)

    def browse(self):
        p = filedialog.askdirectory()
        if p:
            self.path_var.set(p)

    def save(self):
        self.cfg["SteamAppsPath"] = self.path_var.get()
        self.cfg["UserIdleMinutes"] = self.idle_var.get()
        self.cfg["AutoStart"] = self.auto_var.get()

        save_config(self.cfg)
        set_autostart(self.cfg["AutoStart"])
        logging.info("설정 저장 완료")
        messagebox.showinfo(APP_NAME, "설정이 저장되었습니다")

    def hide(self):
        self.withdraw()
        messagebox.showinfo(
            APP_NAME,
            f"{APP_NAME}이/가 백그라운드에서 실행중입니다.\n종료하려면 시스템 트레이에서 종료하세요."
        )

# =========================
# Tray
# =========================
def tray_run(gui):
    def show():
        gui.deiconify()

    def exit_app():
        logging.info("트레이에서 종료")
        os._exit(0)

    image = Image.new("RGB", (64, 64), color="black")
    menu = (
        item("창 열기", show),
        item("종료", exit_app)
    )
    pystray.Icon(APP_NAME, image, APP_NAME, menu).run()

# =========================
# Main
# =========================
if __name__ == "__main__":
    setup_logger()

    cfg = load_config()
    if not cfg["SteamAppsPath"]:
        auto = auto_find_steamapps()
        if auto:
            cfg["SteamAppsPath"] = auto
            save_config(cfg)
            logging.info(f"Steam 경로 자동 설정: {auto}")
        else:
            logging.warning("Steam 경로 자동 탐색 실패")

    if "--autostart" in sys.argv:
        logging.info("자동 실행 감지")
        ctypes.windll.user32.MessageBoxW(
            0,
            f"{APP_NAME}이/가 스팀 다운로드 진행률확인을 시작합니다",
            APP_NAME,
            0x40
        )

    gui = ConfigGUI()

    threading.Thread(target=monitor_loop, daemon=True).start()
    threading.Thread(target=tray_run, args=(gui,), daemon=True).start()

    gui.mainloop()
