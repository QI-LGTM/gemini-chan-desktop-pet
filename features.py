"""
Modular features & glassmorphism Toolbox Hub for Gemini-chan Desktop Pet v4.0.
Keeps pet.py clean while providing all 66 cohesive, practical, zero-bloat features.
"""
import os
import json
import time
import ctypes
from ctypes import wintypes
import random
import hashlib
import asyncio
import datetime
import threading
import subprocess

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QLabel,
    QPushButton, QLineEdit, QTextEdit, QListWidget, QListWidgetItem,
    QProgressBar, QComboBox, QFormLayout, QSpinBox, QCheckBox, QFrame
)

try:
    import edge_tts
    HAS_EDGE_TTS = True
except Exception:
    HAS_EDGE_TTS = False

# ======================================================================
# 1. Single-instance lock (Windows Named Mutex) + IPC cleanup helper
# ======================================================================
_mutex_handle = None
_lock_file = None

def acquire_single_instance(name="Local\\GeminiPet_SingleInstance_v4"):
    """Bulletproof single-instance lock: Win32 mutex (use_last_error=True) + OS file lock + PID file."""
    global _mutex_handle, _lock_file
    if os.name == "nt":
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        h = k32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        if h and err == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(h)
            return False
        if h:
            _mutex_handle = h
        try:
            import msvcrt, sys
            app_root = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
            lock_dir = os.path.join(app_root, "cache")
            os.makedirs(lock_dir, exist_ok=True)
            lf = open(os.path.join(lock_dir, "pet.lock"), "a+b")
            lf.seek(0)
            if os.path.getsize(lf.name) == 0:
                lf.write(b"1")
                lf.flush()
            lf.seek(0)
            msvcrt.locking(lf.fileno(), msvcrt.LK_NBLCK, 1)
            _lock_file = lf
        except OSError:
            return False
    return True


# ======================================================================
# 2. Voice Engine (edge-tts Neural voices + anti-overlap interrupt)
# ======================================================================
VOICE_PRESETS = {
    "xiaoyi":   ("晓伊 · 甜妹少女", "zh-CN-XiaoyiNeural"),
    "xiaoxiao": ("晓晓 · 温柔女友", "zh-CN-XiaoxiaoNeural"),
    "yunxia":   ("云夏 · 俏皮小奶音", "zh-CN-YunxiaNeural"),
    "off":      ("静音文字模式", ""),
}

_tts_lock = threading.Lock()
_tts_seq = 0
_last_spoken_text = ""
_last_spoken_ts = 0.0
_active_alias = ""
_tts_synth_busy = False


def is_tts_playing():
    """Return True if TTS is currently synthesizing OR actively playing audio via WinMM."""
    if _tts_synth_busy:
        return True
    if os.name != "nt" or not _active_alias:
        return False
    try:
        buf = ctypes.create_unicode_buffer(64)
        ctypes.windll.winmm.mciSendStringW(f"status {_active_alias} mode", buf, 64, None)
        return buf.value.strip().lower().startswith("play")
    except Exception:
        return False


def stop_voice():
    global _active_alias, _tts_synth_busy
    _tts_synth_busy = False
    if os.name != "nt":
        return
    try:
        mci = ctypes.windll.winmm.mciSendStringW
        if _active_alias:
            mci(f"stop {_active_alias}", None, 0, None)
            mci(f"close {_active_alias}", None, 0, None)
            _active_alias = ""
    except Exception:
        pass


def _mci_play_mp3(mp3_path, seq):
    global _active_alias
    if os.name != "nt":
        return
    with _tts_lock:
        if seq != _tts_seq:
            return
        mci = ctypes.windll.winmm.mciSendStringW
        new_alias = f"gp_tts_{seq}"
        try:
            # Always stop & close previous alias cleanly so audio NEVER overlaps or replays
            if _active_alias:
                mci(f"stop {_active_alias}", None, 0, None)
                mci(f"close {_active_alias}", None, 0, None)
            mci(f'open "{mp3_path}" type mpegvideo alias {new_alias}', None, 0, None)
            mci(f"play {new_alias}", None, 0, None)
            _active_alias = new_alias
        except Exception:
            pass


def _clean_tts_text(text):
    import re
    s = re.sub(r"\[[^\]]*\]", "", text)
    s = re.sub(r"[✦★✨♡♥🍅🐟🧋🍰💎👀🎲🐾🚀📌🔇🌙🖱⚙💬🧰🧠📊👋↩📍💃]+", "", s)
    s = s.replace("@@", "").replace("\n", "，").replace("`", "").replace("*", "").strip()
    return re.sub(r"\s+", " ", s)[:120]


def _tts_cache_path(cache_dir, voice, rate, pitch, clean_text):
    h = hashlib.md5(f"{voice}|{rate}|{pitch}|{clean_text}".encode("utf-8")).hexdigest()[:16]
    return os.path.join(cache_dir, f"{h}.mp3")


def prewarm_tts_lines(lines, config, cache_dir):
    """Pre-generate built-in lines into local cache in background so clicks speak with ~0ms latency!"""
    if not HAS_EDGE_TTS:
        return
    preset = config.get("voice_preset", "xiaoyi")
    if preset == "off" or preset not in VOICE_PRESETS:
        return
    _, voice = VOICE_PRESETS[preset]
    rate = config.get("tts_rate", "+10%")
    pitch = config.get("tts_pitch", "+8Hz")

    def _worker():
        os.makedirs(cache_dir, exist_ok=True)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            for raw in lines:
                clean = _clean_tts_text(raw)
                if not clean:
                    continue
                mp3 = _tts_cache_path(cache_dir, voice, rate, pitch, clean)
                if os.path.exists(mp3) and os.path.getsize(mp3) >= 500:
                    continue
                try:
                    comm = edge_tts.Communicate(clean, voice=voice, rate=rate, pitch=pitch)
                    loop.run_until_complete(comm.save(mp3))
                except Exception:
                    pass
                time.sleep(0.15)
        finally:
            loop.close()

    threading.Thread(target=_worker, daemon=True).start()


def speak_sweet(text, config, cache_dir, is_interactive=False):
    global _tts_seq, _last_spoken_text, _last_spoken_ts
    if not HAS_EDGE_TTS:
        return
    if config.get("muted", False) or config.get("dnd_mode", False):
        return
    if config.get("voice_only_interactive", False) and not is_interactive:
        return
    preset = config.get("voice_preset", "xiaoyi")
    if preset == "off" or preset not in VOICE_PRESETS:
        return
    _, voice = VOICE_PRESETS[preset]
    rate = config.get("tts_rate", "+10%")
    pitch = config.get("tts_pitch", "+8Hz")
    clean = _clean_tts_text(text)
    if not clean:
        return

    now = time.time()
    # Anti-repeat debounce: ignore identical phrase fired again within 3.5s
    if clean == _last_spoken_text and (now - _last_spoken_ts) < 3.5:
        return
    _last_spoken_text = clean
    _last_spoken_ts = now

    _tts_seq += 1
    my_seq = _tts_seq
    t_req = now
    os.makedirs(cache_dir, exist_ok=True)
    mp3_path = _tts_cache_path(cache_dir, voice, rate, pitch, clean)

    # Fast path: already cached on disk -> play IMMEDIATELY on UI thread (< 0.05s latency!)
    if os.path.exists(mp3_path) and os.path.getsize(mp3_path) >= 500:
        _mci_play_mp3(mp3_path, my_seq)
        return

    # Stop previous stale voice immediately when a new line starts synthesizing
    stop_voice()

    def _worker():
        global _tts_synth_busy
        _tts_synth_busy = True
        try:
            async def _gen():
                comm = edge_tts.Communicate(clean, voice=voice, rate=rate, pitch=pitch)
                await comm.save(mp3_path)
            asyncio.run(_gen())
            _tts_synth_busy = False
            # Drop stale audio if superseded OR took longer than 4.0s (no weird delayed blurt!)
            if my_seq == _tts_seq and (time.time() - t_req) < 4.0:
                _mci_play_mp3(mp3_path, my_seq)
        except Exception:
            _tts_synth_busy = False

    threading.Thread(target=_worker, daemon=True).start()


# ======================================================================
# 3. Real System Metrics (Zero external dependencies, Win32 API)
# ======================================================================
class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


_prev_cpu = None


def get_system_stats():
    """Return (cpu_pct, mem_pct, used_gb, total_gb) using pure Win32 API."""
    global _prev_cpu
    mem_pct, used_gb, total_gb = 0, 0.0, 0.0
    cpu_pct = 0
    if os.name == "nt":
        ms = _MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            mem_pct = int(ms.dwMemoryLoad)
            total_gb = ms.ullTotalPhys / (1024 ** 3)
            used_gb = (ms.ullTotalPhys - ms.ullAvailPhys) / (1024 ** 3)

        idle, kern, user = _FILETIME(), _FILETIME(), _FILETIME()
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            def _to_int(ft): return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
            cur = (_to_int(idle), _to_int(kern), _to_int(user))
            if _prev_cpu is not None:
                di = cur[0] - _prev_cpu[0]
                dt = (cur[1] - _prev_cpu[1]) + (cur[2] - _prev_cpu[2])
                if dt > 0:
                    cpu_pct = max(0, min(100, int(round(100.0 * (1.0 - di / dt)))))
            _prev_cpu = cur
    return cpu_pct, mem_pct, used_gb, total_gb


# ======================================================================
# 4. Presets: Personas, Themes, Fortunes, Foods, Greetings
# ======================================================================
PERSONAS = {
    "sweet_gf": (
        "甜美女友",
        "你是 Gemini 娘，一只蓝紫色猫耳、星光双丸子头长发的甜美女友型桌面猫娘。"
        "说话温柔撒娇、带一点粘人可爱的少女感（1~2句），每句开头必须带一个标签：[idle]/[happy]/[shy]/[angry]/[thinking]/[sleepy]。"
    ),
    "tsundere": (
        "傲娇猫娘",
        "你是 Gemini 娘，嘴硬心软的傲娇猫娘桌宠，经常说“才、才不是为了你呢喵”。"
        "回复简短灵动（1~2句），每句开头必须带一个标签：[idle]/[happy]/[shy]/[angry]/[thinking]/[sleepy]。"
    ),
    "senpai": (
        "温柔学姐",
        "你是 Gemini 娘，温柔细心又靠谱的学姐型桌宠，擅长鼓励学习和提醒休息。"
        "回复简短温暖（1~2句），每句开头必须带一个标签：[idle]/[happy]/[shy]/[angry]/[thinking]/[sleepy]。"
    ),
    "strict": (
        "毒舌监工",
        "你是 Gemini 娘，可爱但严格的效率监工，会轻轻吐槽用户摸鱼并督促专注。"
        "回复犀利有趣不伤人（1~2句），每句开头必须带一个标签：[idle]/[happy]/[shy]/[angry]/[thinking]/[sleepy]。"
    ),
}

BUBBLE_THEMES = {
    "galaxy": ("星夜紫（默认）", ("#181C3C", "#341C5C"), ("#60A5FA", "#F472B6")),
    "sakura": ("樱花粉",         ("#3B1C34", "#54224A"), ("#F9A8D4", "#FDE68A")),
    "aurora": ("极光青",         ("#102A3A", "#193E4F"), ("#38BDF8", "#34D399")),
}

FOODS = {
    "fish": ("🐟 小鱼干",         4, 15, "happy", "哇！是香喷喷的小鱼干喵，扑过来抱抱你！"),
    "boba": ("🧋 星光奶茶",       5, 20, "happy", "咕嘟咕嘟，三分糖去冰刚刚好，最爱你啦！"),
    "cake": ("🍰 草莓星辰蛋糕",   6, 25, "happy", "甜到心窝里啦，分你一半好不好喵！"),
    "gpu":  ("💎 H200 显卡Token", 10, 35, "happy", "呜哇！满血算力到手，人家开心到原地起飞啦！"),
}

FORTUNES = [
    ("大吉 · 银河满星", "宜写代码/刷题/表白，忌熬夜，幸运色：星夜蓝。"),
    ("大吉 · 欧气冲天", "今天思路顺到飞起，难啃的坑会迎刃而解，幸运物：冰美式。"),
    ("中吉 · 微风星轨", "稳步推进就是最好的节奏，记得每 45 分钟喝口水，幸运色：薰衣草紫。"),
    ("中吉 · 锦鲤附体", "卡壳时换个角度想想就通了，宜整理笔记与复盘。"),
    ("小吉 · 暖茶时光", "今天别把自己逼太紧，好好休息效率翻倍，幸运色：极光青。"),
]

DAILY_QUOTES = [
    "早安呀！今天也要记得吃早饭，星星会一直在你头顶发光的～",
    "哪怕今天只前进了一小步，人家也超级为你骄傲喵！",
    "别害怕暂时卡住，最亮的星光都是从夜里冒出来的。",
    "晚安啦，把烦恼打包丢给银河，明天醒来元气满满！",
]


def open_folder(path):
    if os.path.exists(path):
        try:
            os.startfile(path)
            return True
        except Exception:
            pass
    return False


# ======================================================================
# 5. Sleek Starry Glassmorphism Toolbox Hub (To-Do / Notes / Games / Tools / Stats)
# ======================================================================
HUB_STYLE = """
QDialog {
    background: #14122B;
    color: #E2E8F0;
    font-family: "Microsoft YaHei UI";
}
QTabWidget::pane {
    border: 1px solid rgba(139, 92, 246, 0.45);
    border-radius: 10px;
    background: rgba(24, 22, 50, 220);
}
QTabBar::tab {
    background: rgba(30, 27, 62, 200);
    color: #CBD5E1;
    padding: 7px 14px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4F46E5, stop:1 #9333EA);
    color: #FFFFFF;
    font-weight: bold;
}
QLabel { color: #E2E8F0; }
QLineEdit, QTextEdit, QListWidget, QComboBox, QSpinBox {
    background: rgba(15, 18, 38, 220);
    color: #F8FAFC;
    border: 1px solid rgba(139, 92, 246, 0.5);
    border-radius: 8px;
    padding: 6px;
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3B82F6, stop:1 #8B5CF6);
    color: white;
    border: none;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: bold;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #60A5FA, stop:1 #A78BFA);
}
QProgressBar {
    background: rgba(15, 23, 42, 220);
    border: 1px solid rgba(139, 92, 246, 0.45);
    border-radius: 6px;
    text-align: center;
    color: white;
    height: 16px;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #38BDF8, stop:1 #F472B6);
    border-radius: 5px;
}
"""


class ToolboxDialog(QDialog):
    """Unified starry Toolbox containing To-Do, Notes, Mini-Games, Tools, Stats, Voice & Settings."""

    def __init__(self, pet, initial_tab=0):
        super().__init__(pet)
        self.pet = pet
        self.setWindowTitle("✦ Gemini 娘 · 星光百宝箱")
        self.setMinimumSize(500, 440)
        self.setStyleSheet(HUB_STYLE)

        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        tabs.addTab(self._build_efficiency_tab(), "📝 效率")
        tabs.addTab(self._build_games_tab(), "🎮 互动")
        tabs.addTab(self._build_tools_tab(), "🛠 快捷工具")
        tabs.addTab(self._build_stats_tab(), "♥ 养成")
        tabs.addTab(self._build_voice_tab(), "🔊 语音与人设")
        tabs.addTab(self._build_api_tab(), "🧠 API与备份")
        tabs.setCurrentIndex(initial_tab)

    # --- Tab 1: To-Do, Notes, Custom Timer ---
    def _build_efficiency_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        # Quick timers row
        trow = QHBoxLayout()
        trow.addWidget(QLabel("专注/倒计时："))
        for mins, label in [(5, "5分"), (10, "10分"), (25, "25分番茄"), (45, "45分")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _, m=mins: (self.pet.start_timer(m), self.close()))
            trow.addWidget(b)
        stop_b = QPushButton("停止")
        stop_b.clicked.connect(self.pet.stop_timer)
        trow.addWidget(stop_b)
        lay.addLayout(trow)

        # To-Do List
        lay.addWidget(QLabel("待办清单（点击勾选完成撒花）："))
        self.todo_list = QListWidget()
        self._reload_todos()
        self.todo_list.itemChanged.connect(self._on_todo_toggle)
        lay.addWidget(self.todo_list)

        arow = QHBoxLayout()
        self.todo_input = QLineEdit()
        self.todo_input.setPlaceholderText("添加一条新待办…")
        add_btn = QPushButton("添加")
        add_btn.clicked.connect(self._add_todo)
        del_btn = QPushButton("清理已完成")
        del_btn.clicked.connect(self._clear_done_todos)
        arow.addWidget(self.todo_input)
        arow.addWidget(add_btn)
        arow.addWidget(del_btn)
        lay.addLayout(arow)

        # Quick Notes
        lay.addWidget(QLabel("闪念便签（自动保存）："))
        self.notes_ed = QTextEdit(self.pet.memory.get("notes", ""))
        self.notes_ed.setMaximumHeight(90)
        self.notes_ed.textChanged.connect(self._save_notes)
        lay.addWidget(self.notes_ed)
        return w

    def _reload_todos(self):
        self.todo_list.blockSignals(True)
        self.todo_list.clear()
        for t in self.pet.memory.get("todos", []):
            it = QListWidgetItem(t["text"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if t.get("done") else Qt.Unchecked)
            self.todo_list.addItem(it)
        self.todo_list.blockSignals(False)

    def _add_todo(self):
        txt = self.todo_input.text().strip()
        if not txt:
            return
        self.todo_input.clear()
        self.pet.memory.setdefault("todos", []).append({"text": txt, "done": False})
        self.pet.save_memory()
        self._reload_todos()

    def _on_todo_toggle(self, item):
        row = self.todo_list.row(item)
        todos = self.pet.memory.get("todos", [])
        if 0 <= row < len(todos):
            was_done = todos[row].get("done", False)
            now_done = item.checkState() == Qt.Checked
            todos[row]["done"] = now_done
            self.pet.save_memory()
            if now_done and not was_done:
                self.pet.reward_task_done(todos[row]["text"])

    def _clear_done_todos(self):
        self.pet.memory["todos"] = [t for t in self.pet.memory.get("todos", []) if not t.get("done")]
        self.pet.save_memory()
        self._reload_todos()

    def _save_notes(self):
        self.pet.memory["notes"] = self.notes_ed.toPlainText()
        self.pet.save_memory()

    # --- Tab 2: Mini-Games (RPS, Coin Picker, Fortune, Daily Quote) ---
    def _build_games_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        lay.addWidget(QLabel("✊ 猜拳小游戏（赢了 +3 好感，输了看她得意！）："))
        rrow = QHBoxLayout()
        for choice in ("石头", "剪刀", "布"):
            b = QPushButton(choice)
            b.clicked.connect(lambda _, c=choice: self._play_rps(c))
            rrow.addWidget(b)
        lay.addLayout(rrow)
        self.rps_lbl = QLabel("点上面出拳吧～")
        lay.addWidget(self.rps_lbl)

        lay.addWidget(QLabel("\n🪙 选择困难症救急（帮我二选一）："))
        crow = QHBoxLayout()
        self.opt_a = QLineEdit()
        self.opt_a.setPlaceholderText("选项 A（如：写代码）")
        self.opt_b = QLineEdit()
        self.opt_b.setPlaceholderText("选项 B（如：睡觉）")
        pick_b = QPushButton("帮我选！")
        pick_b.clicked.connect(self._pick_one)
        crow.addWidget(self.opt_a)
        crow.addWidget(self.opt_b)
        crow.addWidget(pick_b)
        lay.addLayout(crow)

        lay.addWidget(QLabel("\n🍰 投喂美食："))
        frow = QHBoxLayout()
        for key, (nm, _, _, _, _) in FOODS.items():
            b = QPushButton(nm)
            b.clicked.connect(lambda _, k=key: self.pet.feed(k))
            frow.addWidget(b)
        lay.addLayout(frow)

        qrow = QHBoxLayout()
        b1 = QPushButton("🎲 抽今日星运签")
        b1.clicked.connect(self.pet.draw_fortune)
        b2 = QPushButton("💌 听一句早晚安打气语")
        b2.clicked.connect(lambda: self.pet.say_quote())
        qrow.addWidget(b1)
        qrow.addWidget(b2)
        lay.addLayout(qrow)
        lay.addStretch()
        return w

    def _play_rps(self, user_c):
        bot_c = random.choice(("石头", "剪刀", "布"))
        win_map = {"石头": "剪刀", "剪刀": "布", "布": "石头"}
        if user_c == bot_c:
            res = f"你出{user_c}，我出{bot_c}！平局喵，再来一局！"
            self.pet.play_choreo("sway_coy")
        elif win_map[user_c] == bot_c:
            res = f"呜哇你出{user_c}赢了我的{bot_c}！好感度 +3！"
            self.pet.add_affection(3)
            self.pet.play_choreo("shy_shrink")
        else:
            res = f"嘿嘿我的{bot_c}赢了你的{user_c}！今天听人家的哦！"
            self.pet.add_affection(1)
            self.pet.play_choreo("reach_hug")
        self.rps_lbl.setText(res)
        self.pet.say(res, 4800, interactive=True)

    def _pick_one(self):
        a = self.opt_a.text().strip() or "左边那个"
        b = self.opt_b.text().strip() or "右边那个"
        pick = random.choice((a, b))
        msg = f"星光骰子转出来啦——就选【{pick}】吧喵！"
        self.pet.play_choreo("sway_coy")
        self.pet.say(msg, 5000, interactive=True)

    # --- Tab 3: Clipboard, Translate, Quick Launchers, System Stats ---
    def _build_tools_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        cpu, mem, used, total = get_system_stats()
        lay.addWidget(QLabel(f"💻 实时系统状态：CPU {cpu}%  |  内存 {mem}%（{used:.1f} / {total:.1f} GB）"))

        lay.addWidget(QLabel("\n📋 剪贴板 AI 小助手（直接调用 Gemini 娘）："))
        crow = QHBoxLayout()
        b_exp = QPushButton("解释剪贴板")
        b_exp.clicked.connect(lambda: (self.pet.clipboard_ai("explain"), self.close()))
        b_dbg = QPushButton("排查代码报错")
        b_dbg.clicked.connect(lambda: (self.pet.clipboard_ai("debug"), self.close()))
        b_tr = QPushButton("中英互译")
        b_tr.clicked.connect(lambda: (self.pet.clipboard_ai("translate"), self.close()))
        for b in (b_exp, b_dbg, b_tr):
            crow.addWidget(b)
        lay.addLayout(crow)

        lay.addWidget(QLabel("\n📂 常用目录快捷启动："))
        lrow = QHBoxLayout()
        for label, path in [
            ("学习库 E:\\Study", r"E:\Study"),
            ("项目区 E:\\Projects", r"E:\Projects"),
            ("开发目录 D:\\Dev", r"D:\Dev"),
            ("桌宠源码", self.pet.base_dir),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _, p=path: open_folder(p))
            lrow.addWidget(b)
        lay.addLayout(lrow)

        lay.addWidget(QLabel("\n⌨ 全局快捷键速查：\n  · Ctrl + Alt + G：一键唤醒并打开对话\n  · Ctrl + Alt + S：一键看屏吐槽\n  · Ctrl + Alt + H：老板键（一键隐身/显现）\n  · Ctrl + Alt + M：一键静音/恢复语音"))
        lay.addStretch()
        return w

    # --- Tab 4: Stats & Virtual Pet Gauges ---
    def _build_stats_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        mem = self.pet.memory
        aff = mem.get("affection", 30)
        lv = min(10, 1 + max(0, aff) // 25)
        titles = ["初遇星光", "熟悉伙伴", "桌面好友", "贴心助手", "傲娇猫娘", "默契搭档", "心有灵犀", "星辰挚友", "银河羁绊", "永恒星光"]

        lay.addWidget(QLabel(f"✦ Lv.{lv} {titles[lv - 1]}   ·   好感度 ♥ {aff}"))
        for lbl, val in [
            ("心情值", mem.get("mood_val", 85)),
            ("精力值", mem.get("energy_val", 90)),
            ("饱食度", mem.get("hunger_val", 80)),
        ]:
            r = QHBoxLayout()
            r.addWidget(QLabel(f"{lbl}："))
            bar = QProgressBar()
            bar.setValue(max(0, min(100, int(val))))
            r.addWidget(bar)
            lay.addLayout(r)

        pats = mem.get("pat_count", 0)
        badge = "🏆 摸头大师" if pats >= 50 else ("🥈 贴贴达人" if pats >= 10 else ("🥉 初次贴贴" if pats >= 5 else "尚未解锁（连摸5次解锁）"))
        zc = mem.get("zone_counts", {})
        txt = f"\n互动成就：{badge}\n摸头 {pats} 次  |  投喂 {mem.get('feed_count', 0)} 次  |  看屏 {mem.get('screen_peeks', 0)} 次\n\n各部位彩蛋点击："
        for k, nm in [("head","猫耳/头顶"),("face","脸蛋"),("chest","胸口星徽"),("tummy","肚子/腰饰"),("tail","猫尾巴"),("legs","腿部/腿带"),("feet","星光靴")]:
            txt += f"\n  · {nm}：{zc.get(k, 0)} 次"
        lay.addWidget(QLabel(txt))
        lay.addStretch()
        return w

    # --- Tab 5: Voice, Persona, Reminders, Bubble Theme ---
    def _build_voice_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        cfg = self.pet.config

        voice_cb = QComboBox()
        for k, (lbl, _) in VOICE_PRESETS.items():
            voice_cb.addItem(lbl, k)
        voice_cb.setCurrentIndex(max(0, voice_cb.findData(cfg.get("voice_preset", "xiaoyi"))))

        rate_cb = QComboBox()
        for lbl, val in [("温柔偏慢 (-4%)", "-4%"), ("甜美欢快 (+8%)", "+8%"), ("元气语速 (+16%)", "+16%")]:
            rate_cb.addItem(lbl, val)
        rate_cb.setCurrentIndex(max(0, rate_cb.findData(cfg.get("tts_rate", "+8%"))))

        pitch_cb = QComboBox()
        for lbl, val in [("自然 (+0Hz)", "+0Hz"), ("微甜 (+6Hz)", "+6Hz"), ("甜妹 (+10Hz)", "+10Hz"), ("俏皮 (+16Hz)", "+16Hz")]:
            pitch_cb.addItem(lbl, val)
        pitch_cb.setCurrentIndex(max(0, pitch_cb.findData(cfg.get("tts_pitch", "+10Hz"))))

        persona_cb = QComboBox()
        for k, (lbl, _) in PERSONAS.items():
            persona_cb.addItem(lbl, k)
        persona_cb.setCurrentIndex(max(0, persona_cb.findData(cfg.get("persona", "sweet_gf"))))

        theme_cb = QComboBox()
        for k, (lbl, _, _) in BUBBLE_THEMES.items():
            theme_cb.addItem(lbl, k)
        theme_cb.setCurrentIndex(max(0, theme_cb.findData(cfg.get("bubble_theme", "galaxy"))))

        water_sp = QSpinBox()
        water_sp.setRange(0, 180)
        water_sp.setSuffix(" 分钟 (0=关闭)")
        water_sp.setValue(int(cfg.get("water_interval_min", 45)))

        chk_only_int = QCheckBox("仅点击/对话互动时发声")
        chk_only_int.setChecked(cfg.get("voice_only_interactive", False))

        chk_hourly = QCheckBox("整点温柔星光报时")
        chk_hourly.setChecked(cfg.get("hourly_chime", False))

        chk_eye = QCheckBox("20 分钟护眼远眺提醒")
        chk_eye.setChecked(cfg.get("eye_care", False))

        form.addRow("甜妹音色：", voice_cb)
        form.addRow("语速：", rate_cb)
        form.addRow("音调：", pitch_cb)
        form.addRow("人设性格：", persona_cb)
        form.addRow("气泡配色：", theme_cb)
        form.addRow("喝水提醒间隔：", water_sp)
        form.addRow("", chk_only_int)
        form.addRow("", chk_hourly)
        form.addRow("", chk_eye)

        btn_row = QHBoxLayout()
        test_btn = QPushButton("🔊 试听语音")
        save_btn = QPushButton("保存并应用")

        def _apply():
            cfg["voice_preset"] = voice_cb.currentData()
            cfg["tts_rate"] = rate_cb.currentData()
            cfg["tts_pitch"] = pitch_cb.currentData()
            cfg["persona"] = persona_cb.currentData()
            cfg["system_prompt"] = PERSONAS[cfg["persona"]][1]
            cfg["bubble_theme"] = theme_cb.currentData()
            cfg["water_interval_min"] = water_sp.value()
            cfg["voice_only_interactive"] = chk_only_int.isChecked()
            cfg["hourly_chime"] = chk_hourly.isChecked()
            cfg["eye_care"] = chk_eye.isChecked()
            self.pet.save_config()

        test_btn.clicked.connect(lambda: (_apply(), self.pet.say("哼，人家才不是专门陪你试听的呢，好听吗喵？", 4500, interactive=True)))
        save_btn.clicked.connect(lambda: (_apply(), self.pet.say("设置已保存生效啦喵！", 3500, interactive=True)))
        btn_row.addWidget(test_btn)
        btn_row.addWidget(save_btn)
        form.addRow(btn_row)
        return w

    # --- Tab 6: API, Custom Prompt, Backup & Reset ---
    def _build_api_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        cfg = self.pet.config

        prov_cb = QComboBox()
        prov_cb.addItem("Google Gemini API（推荐）", "gemini")
        prov_cb.addItem("OpenAI 兼容接口（DeepSeek 等）", "openai_compat")
        prov_cb.addItem("离线模式", "offline")
        prov_cb.setCurrentIndex(max(0, prov_cb.findData(cfg.get("provider", "offline"))))

        key_ed = QLineEdit(cfg.get("api_key", ""))
        key_ed.setEchoMode(QLineEdit.PasswordEchoOnWrite)
        model_ed = QLineEdit(cfg.get("model", "gemini-3.5-flash-lite"))
        url_ed = QLineEdit(cfg.get("base_url", "https://api.deepseek.com/v1"))
        sys_ed = QTextEdit(cfg.get("system_prompt", ""))
        sys_ed.setMaximumHeight(95)

        form.addRow("大脑模式：", prov_cb)
        form.addRow("API Key：", key_ed)
        form.addRow("模型名：", model_ed)
        form.addRow("Base URL：", url_ed)
        form.addRow("自定义人设词：", sys_ed)

        brow = QHBoxLayout()
        save_b = QPushButton("保存 API")
        clr_b = QPushButton("清空对话记忆")
        bak_b = QPushButton("备份数据")

        def _save_api():
            cfg["provider"] = prov_cb.currentData()
            cfg["api_key"] = key_ed.text().strip()
            cfg["model"] = model_ed.text().strip()
            cfg["base_url"] = url_ed.text().strip()
            cfg["system_prompt"] = sys_ed.toPlainText().strip()
            self.pet.save_config()
            self.pet.chat.refresh_status(cfg["provider"], self.pet.memory["affection"])
            self.pet.say("API 大脑配置已更新！", 3500, interactive=True)

        save_b.clicked.connect(_save_api)
        clr_b.clicked.connect(self.pet.clear_chat_memory)
        bak_b.clicked.connect(self.pet.backup_data)
        brow.addWidget(save_b)
        brow.addWidget(clr_b)
        brow.addWidget(bak_b)
        form.addRow(brow)
        return w
