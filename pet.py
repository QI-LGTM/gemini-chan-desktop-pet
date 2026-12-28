import os
import sys
import json
import math
import time
import shutil
import base64
import random
import ctypes
from ctypes import wintypes
import datetime
import threading
import subprocess
import requests

from PySide6.QtCore import (
    Qt, QPoint, QPointF, QRectF, QTimer, Signal, QObject,
    QAbstractNativeEventFilter, QBuffer, QIODevice
)
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QFont, QIcon, QPainterPath,
    QLinearGradient, QPen, QBrush, QAction, QGuiApplication
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QMenu, QSystemTrayIcon,
    QVBoxLayout, QHBoxLayout, QTextEdit, QLineEdit, QPushButton, QFrame
)

from features import (
    acquire_single_instance, VOICE_PRESETS, speak_sweet, stop_voice, is_tts_playing, prewarm_tts_lines,
    get_system_stats, PERSONAS, BUBBLE_THEMES, FOODS, FORTUNES, DAILY_QUOTES,
    ToolboxDialog, open_folder
)
from voice_input import (
    WinMMRecorder, check_mic_permission, open_mic_privacy_settings, offline_windows_stt
)

IS_FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
BASE_DIR = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BUNDLE_DIR, "assets")
CACHE_DIR = os.path.join(BASE_DIR, "cache", "tts")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
MEMORY_PATH = os.path.join(BASE_DIR, "memory.json")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
IPC_NAME = "GeminiPet_IPC_v4"
STARTUP_LNK = os.path.join(
    os.environ.get("APPDATA", ""),
    r"Microsoft\Windows\Start Menu\Programs\Startup\Gemini娘桌宠.lnk"
)

ALL_MOODS = (
    "idle", "happy", "shy", "angry", "thinking", "sleepy",
    "stomp", "reach", "sway", "walk_1", "walk_2", "walk_3", "walk_4",
    "sit_1", "sit_2"
)

DEFAULT_CONFIG = {
    "provider": "offline",
    "api_key": "",
    "model": "gemini-3.5-flash-lite",
    "base_url": "https://api.deepseek.com/v1",
    "persona": "sweet_gf",
    "system_prompt": PERSONAS["sweet_gf"][1],
    "scale": 0.54,
    "opacity": 1.0,
    "always_on_top": True,
    "click_through": False,
    "dnd_mode": False,
    "muted": False,
    "wander_enabled": True,
    "wander_speed": 4,
    "auto_corner_retreat": True,
    "voice_preset": "xiaoyi",
    "tts_rate": "+8%",
    "tts_pitch": "+10Hz",
    "voice_only_interactive": False,
    "bubble_theme": "galaxy",
    "water_interval_min": 45,
    "eye_care": False,
    "hourly_chime": False,
    "show_sys_pill": False,
    "pos_x": -1,
    "pos_y": -1,
}

DEFAULT_MEMORY = {
    "affection": 30,
    "mood_val": 88,
    "energy_val": 90,
    "hunger_val": 82,
    "pat_count": 0,
    "feed_count": 0,
    "screen_peeks": 0,
    "fortune_date": "",
    "fortune_text": "",
    "notes": "",
    "todos": [],
    "zone_counts": {},
    "history": [],
}

# Grounded choreographies! (duration_s, dx, dy, rot_deg, sx, sy, mood, ground_ring)
# Key art principle: feet stay PLANTED on the ground (dy=0) during sway/hug/shy/tickle
# so she NEVER looks like a floating rigid wooden statue! Only deliberate jumps/stomps leave ground.
CHOREOGRAPHIES = {
    "sway_coy": [
        (0.16,  0,  0, -5.5, 0.99, 1.02, "sway",  False),
        (0.24,  0,  0,  5.5, 1.01, 0.99, "sway",  False),
        (0.22,  0,  0, -4.5, 1.00, 1.01, "happy", False),
        (0.22,  0,  0,  3.5, 1.00, 1.00, "shy",   False),
        (0.20,  0,  0,  0.0, 1.00, 1.00, "sway",  False),
    ],
    "reach_hug": [
        (0.12,  0,  0,  0.0, 1.04, 0.95, "happy", False),  # gentle crouch on floor
        (0.22,  0,  0,  0.0, 1.11, 1.09, "happy", False),  # lean closer toward screen
        (0.20,  0,  0, -4.0, 1.10, 1.08, "happy", False),  # nuzzle left
        (0.20,  0,  0,  4.0, 1.10, 1.08, "happy", False),  # nuzzle right
        (0.22,  0,  0,  0.0, 1.04, 1.03, "shy",   False),
        (0.18,  0,  0,  0.0, 1.00, 1.00, "happy", False),
    ],
    "stomp": [
        (0.14,  0, -14, -4.0, 0.97, 1.04, "stomp", False), # lift slightly
        (0.08,  0,   0,  2.0, 1.08, 0.91, "angry", True),  # FIRM STOMP + shockwave ring!
        (0.14,  0, -12,  4.0, 0.97, 1.04, "stomp", False),
        (0.08,  0,   0, -2.0, 1.08, 0.91, "angry", True),  # FIRM STOMP #2 + ring!
        (0.20,  0,   0, -4.0, 1.01, 0.99, "stomp", False),
        (0.20,  0,   0,  3.0, 1.00, 1.00, "shy",   False),
        (0.22,  0,   0,  0.0, 1.00, 1.00, "shy",   False),
    ],
    "shy_shrink": [
        (0.14,  0,  0, -2.5, 0.95, 0.94, "shy",   False),  # squat shyly grounded
        (0.12, -2,  0, -4.5, 0.95, 0.94, "shy",   False),
        (0.12,  2,  0,  4.0, 0.95, 0.94, "shy",   False),
        (0.12, -2,  0, -3.0, 0.97, 0.96, "shy",   False),
        (0.24,  0,  0,  0.0, 1.00, 1.00, "shy",   False),
    ],
    "tickle_dance": [
        (0.11, -3,  0, -6.5, 1.05, 0.95, "happy", False),
        (0.11,  3,  0,  6.5, 0.96, 1.04, "happy", False),
        (0.11, -3,  0, -6.0, 1.05, 0.95, "shy",   False),
        (0.11,  3,  0,  6.0, 0.96, 1.04, "happy", False),
        (0.16,  0,  0,  0.0, 1.00, 1.00, "happy", False),
    ],
    "tail_freakout": [
        (0.09,  0,   0,  0.0, 1.08, 0.90, "angry", False), # crouch coil
        (0.20,  0, -36, -5.0, 0.94, 1.08, "angry", False), # crisp cat jump!
        (0.10,  0,   0,  3.0, 1.09, 0.90, "angry", True),  # firm land + ring!
        (0.14,  0, -14, -4.0, 0.97, 1.04, "angry", False),
        (0.10,  0,   0,  2.0, 1.05, 0.94, "angry", True),
        (0.22,  0,   0,  0.0, 1.00, 1.00, "shy",   False),
    ],
    "jump_joy": [
        (0.10,  0,   0,  0.0, 1.07, 0.92, "happy", False),
        (0.22,  0, -32,  0.0, 0.95, 1.07, "happy", False),
        (0.10,  0,   0,  0.0, 1.08, 0.91, "happy", True),
        (0.20,  0,   0,  0.0, 1.00, 1.00, "happy", False),
    ],
    "dizzy_spin": [
        (0.14, -4,  0, -11.0, 1.01, 0.98, "angry", False),
        (0.14,  4,  0,  11.0, 1.01, 0.98, "angry", False),
        (0.14, -3,  0,  -8.0, 1.00, 1.00, "shy",   False),
        (0.14,  3,  0,   8.0, 1.00, 1.00, "shy",   False),
        (0.20,  0,  0,   0.0, 1.00, 1.00, "sleepy",False),
    ],
}

ZONE_REACTIONS = {
    "head": {
        "name": "猫耳/头顶", "aff": 2, "particle": "heart_star", "choreo": "sway_coy",
        "lines": [
            "呼噜噜，摸猫耳好舒服呀，再多摸两下嘛喵！",
            "嘿嘿，被你这样歪头摸着，尾巴都要晃起来啦！",
            "唔，人家才没有因为你摸头就特别开心呢！",
        ],
    },
    "face": {
        "name": "脸蛋", "aff": 1, "particle": "heart_star", "choreo": "reach_hug",
        "lines": [
            "呜！别捏脸啦，伸手要抱抱抵消一下嘛！",
            "脸颊烫烫的啦，你是不是故意逗人家的？",
        ],
    },
    "chest": {
        "name": "胸口星徽", "aff": 0, "particle": "blush_bang", "choreo": "shy_shrink",
        "angry_after": 3, "angry_choreo": "stomp",
        "lines": [
            "喂、喂！那里是星光核心，不许乱戳啦！",
            "呜哇！笨蛋，手往哪儿放呢！再戳我就跺脚啦！",
        ],
        "angry_lines": [
            "哼！跺脚抗议！不许再戳人家胸口啦喵！",
            "生气啦！除非你给我投喂奶茶！",
        ],
    },
    "tummy": {
        "name": "肚子/腰饰", "aff": 1, "particle": "star", "choreo": "tickle_dance",
        "lines": [
            "哈哈哈好痒好痒！别挠肚子啦我要笑趴了！",
            "呀！腰上的星星扣都要晃掉啦！",
        ],
    },
    "tail": {
        "name": "猫尾巴", "aff": -1, "particle": "bang", "choreo": "tail_freakout",
        "lines": [
            "喵呜！绝对不许拽尾巴，吓得人家跳起来了！",
            "炸毛警告！再拽尾巴我就把你鼠标藏起来哼！",
        ],
    },
    "legs": {
        "name": "腿部/星环腿带", "aff": 0, "particle": "blush_bang", "choreo": "shy_shrink",
        "angry_after": 3, "angry_choreo": "stomp",
        "lines": [
            "呀！大腿上的星星腿带不是按钮啦！",
            "干嘛突然点腿呀，害羞得人家想躲起来了！",
        ],
        "angry_lines": [
            "哼！跺脚警告！再乱戳腿就不理你了喵！",
        ],
    },
    "feet": {
        "name": "星光靴/脚", "aff": 0, "particle": "bang", "choreo": "stomp",
        "lines": [
            "哇！踩到人家刚擦亮的紫色丝带靴啦，跺脚！",
            "痛痛痛！快赔我一根小鱼干！",
        ],
    },
}


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = dict(default)
            merged.update(data)
            return merged
        except Exception:
            pass
    return dict(default)


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_level(affection):
    lv = min(10, 1 + max(0, affection) // 25)
    titles = ["初遇星光", "熟悉伙伴", "桌面好友", "贴心助手", "傲娇猫娘", "默契搭档", "心有灵犀", "星辰挚友", "银河羁绊", "永恒星光"]
    return lv, titles[lv - 1]


def is_startup_enabled():
    return os.path.exists(STARTUP_LNK)


def set_startup_enabled(enable):
    if enable:
        try:
            if IS_FROZEN:
                target_exe = sys.executable
                args_str = ""
            else:
                py_dir = os.path.dirname(sys.executable)
                pyw = os.path.join(py_dir, "pythonw.exe")
                target_exe = pyw if os.path.exists(pyw) else sys.executable
                args_str = f'\\"{os.path.join(BASE_DIR, "pet.py")}\\"'
            ps = (
                "$w = New-Object -ComObject WScript.Shell; "
                f"$l = $w.CreateShortcut('{STARTUP_LNK}'); "
                f"$l.TargetPath = '{target_exe}'; "
                f"$l.Arguments = '{args_str}'; "
                f"$l.WorkingDirectory = '{BASE_DIR}'; "
                "$l.Description = 'Gemini 娘桌面宠物（开机自启）'; "
                "$l.Save()"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            return True
        except Exception:
            return False
    else:
        try:
            if os.path.exists(STARTUP_LNK):
                os.remove(STARTUP_LNK)
            return True
        except Exception:
            return False


def make_sparkle_icon(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#3B82F6"))
    grad.setColorAt(0.5, QColor("#8B5CF6"))
    grad.setColorAt(1.0, QColor("#EC4899"))
    cx, cy = size / 2, size / 2
    r = size * 0.44
    path = QPainterPath()
    path.moveTo(cx, cy - r)
    path.quadTo(cx, cy, cx + r, cy)
    path.quadTo(cx, cy, cx, cy + r)
    path.quadTo(cx, cy, cx - r, cy)
    path.quadTo(cx, cy, cx, cy - r)
    p.fillPath(path, QBrush(grad))
    p.end()
    return QIcon(pm)


ACTION_INSTRUCTION = (
    "\n\n【非常重要：你是能真正执行桌面动作的智能桌宠！】"
    "1. 回复最开头放一个情绪标签：[idle]/[happy]/[shy]/[angry]/[thinking]/[sleepy]；"
    "2. **严禁**在句子中间或末尾插入任何方括号情绪标签！每条回复最多只在最开头出现一次情绪标签；"
    "3. 如果用户在指挥你做动作（如“给我走”“走起来”“在屏幕上走”“停下”“坐下”“站起来”“发呆”“打盹”“回角落”“跳一下”“跺脚”“抱抱”“变大”“变小”“看屏幕”“抽签”“静音”“去左边/右边/左上/右上”），"
    "必须**顺从或可爱地配合并执行**，并在回复最末尾附上对应指令标签（用户看不到）："
    "[ACT:WALK] [ACT:STOP] [ACT:SIT] [ACT:STAND] [ACT:DAYDREAM] [ACT:DOZE] [ACT:CORNER] [ACT:LEFT] [ACT:RIGHT] [ACT:TOP_LEFT] [ACT:TOP_RIGHT] "
    "[ACT:JUMP] [ACT:STOMP] [ACT:SWAY] [ACT:HUG] [ACT:BIG] [ACT:SMALL] [ACT:NORMAL] [ACT:PEEK] [ACT:FORTUNE] [ACT:POMO_25] [ACT:MUTE]"
)


def parse_emotion_and_actions(text):
    """Extract first mood + all [ACT:...] codes, and strip EVERY bracket tag from visible text!"""
    import re
    raw = text.strip()
    actions = re.findall(r"\[ACT:([A-Z0-9_]+)\]", raw)
    mood_match = re.search(r"\[(idle|happy|shy|angry|thinking|sleepy)\]", raw)
    mood = mood_match.group(1) if mood_match else "happy"
    # Strip EVERY mood/action bracket tag anywhere in the reply so zero ugly leaks appear!
    clean = re.sub(r"\[(?:idle|happy|shy|angry|thinking|sleepy|ACT:[A-Z0-9_]+)\]", "", raw)
    clean = re.sub(r"\s{2,}", " ", clean).strip()
    return mood, clean, actions


def parse_instant_command(text):
    """Fast local intent router: executes direct commands instantaneously instead of arguing."""
    t = text.strip().lower()
    if any(k in t for k in ["坐下", "坐会", "坐一会", "歇脚", "歇会", "坐着"]):
        return ("SIT", "happy", "呼～召唤星云软垫，坐下来晃晃小腿歇一会儿喵！")
    if any(k in t for k in ["站起来", "起来吧", "起立"]):
        return ("STAND", "happy", "嘿咻！满血复活站好啦喵！")
    if any(k in t for k in ["发呆", "放空", "数星星"]):
        return ("DAYDREAM", "thinking", "唔…托着腮帮子发会儿呆，偷偷想想小鱼干…")
    if any(k in t for k in ["打盹", "打瞌睡", "犯困", "眯一会"]):
        return ("DOZE", "sleepy", "呼哇…眼皮有点沉，人家稍微打个小盹哦…")
    if any(k in t for k in ["别走", "停下", "站住", "别动", "停止走", "停一下"]):
        return ("STOP", "shy", "好哒，人家立刻刹车站稳咯！")
    if any(k in t for k in ["给我走", "走起来", "走在屏幕", "走两步", "散步", "漫步", "溜达", "快走", "跑起来", "动起来"]):
        return ("WALK_FAST" if any(k in t for k in ["快", "跑"]) else "WALK", "happy", "好咧！本喵这就踏着星光在屏幕上走起来咯！")
    if any(k in t for k in ["回角落", "回右下", "回去", "别挡", "让开", "躲一边", "去角落"]):
        return ("CORNER", "shy", "哎呀挡到你啦，马上小跑回右下角乖乖站好！")
    if any(k in t for k in ["去左边", "到左边", "左下角"]):
        return ("LEFT", "happy", "嗖——出发去左下角报到！")
    if any(k in t for k in ["去右边", "到右边", "右下角"]):
        return ("RIGHT", "happy", "嗖——回到右下角啦！")
    if any(k in t for k in ["左上角", "去左上"]):
        return ("TOP_LEFT", "happy", "冲呀，去左上角蹲着看你！")
    if any(k in t for k in ["右上角", "去右上"]):
        return ("TOP_RIGHT", "happy", "飞到右上角待命啦！")
    if any(k in t for k in ["跳一下", "蹦一下", "跳起来"]):
        return ("JUMP", "happy", "看人家跳高高喵！")
    if any(k in t for k in ["跺脚", "生气", "哼"]):
        return ("STOMP", "stomp", "哼！给你示范一下超标准的跺脚撒娇！")
    if any(k in t for k in ["抱抱", "扑过来", "贴贴"]):
        return ("HUG", "happy", "扑过来抱住你蹭蹭喵！")
    if any(k in t for k in ["卖萌", "撒娇", "wink", "眨眼", "晃一晃"]):
        return ("SWAY", "sway", "嘻嘻，歪头眨眼——可爱到你心坎里没呀？")
    if any(k in t for k in ["变大", "大一点"]):
        return ("BIG", "happy", "星光放大镜！变成大只猫娘啦！")
    if any(k in t for k in ["变小", "小一点", "迷你"]):
        return ("SMALL", "shy", "缩成迷你小可爱，不挡你干活咯！")
    if any(k in t for k in ["恢复大小", "正常大小", "中号"]):
        return ("NORMAL", "idle", "恢复标准身材啦！")
    if any(k in t for k in ["看屏幕", "看我屏幕", "看看我在干嘛", "吐槽"]):
        return ("PEEK", "thinking", "")
    if any(k in t for k in ["抽签", "运势", "星运"]):
        return ("FORTUNE", "sway", "")
    if any(k in t for k in ["番茄钟", "开始专注", "25分钟"]):
        return ("POMO_25", "thinking", "")
    if any(k in t for k in ["静音", "闭嘴", "别说话"]):
        return ("MUTE", "shy", "好哒，先进入安静文字模式咯。")
    if any(k in t for k in ["开声音", "恢复语音", "说话"]):
        return ("UNMUTE", "happy", "语音重新开启啦喵！")
    if any(k in t for k in ["打开学习", "学习目录"]):
        return ("OPEN_STUDY", "happy", "这就帮你打开学习资料库！")
    if any(k in t for k in ["打开项目", "项目目录"]):
        return ("OPEN_PROJECTS", "happy", "这就帮你打开项目目录！")
    return None


def call_llm(user_msg, config, memory, image_b64=None, use_history=True):
    provider = config.get("provider", "offline")
    api_key = config.get("api_key", "").strip()
    if provider == "offline" or not api_key:
        if image_b64:
            return "thinking", "离线模式下我还看不到屏幕哦，去百宝箱 API 设置里启用 Gemini 吧！", []
        return "happy", "收到你的星光信号啦！试试对我说“给我走”“回角落”“跳一下”“变小”！", []

    sys_prompt = (config.get("system_prompt") or PERSONAS["sweet_gf"][1]) + ACTION_INSTRUCTION
    history = memory.get("history", [])[-10:] if (use_history and not image_b64) else []

    try:
        if provider == "gemini":
            model = config.get("model", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            contents = []
            for h in history:
                role = "user" if h["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": h["content"]}]})
            parts = [{"text": user_msg}]
            if image_b64:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": image_b64}})
            contents.append({"role": "user", "parts": parts})
            payload = {
                "system_instruction": {"parts": [{"text": sys_prompt}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.78, "maxOutputTokens": 260},
            }
            resp = requests.post(url, json=payload, timeout=35)
            resp.raise_for_status()
            data = resp.json()
            out_parts = data["candidates"][0]["content"].get("parts", [])
            txt = "".join(p.get("text", "") for p in out_parts if not p.get("thought")).strip()
            return parse_emotion_and_actions(txt)

        elif provider == "openai_compat":
            base_url = config.get("base_url", "https://api.deepseek.com/v1").rstrip("/")
            model = config.get("model", "deepseek-chat").strip() or "deepseek-chat"
            url = f"{base_url}/chat/completions"
            messages = [{"role": "system", "content": sys_prompt}]
            for h in history:
                messages.append({"role": h["role"], "content": h["content"]})
            if image_b64:
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": user_msg},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                ]})
            else:
                messages.append({"role": "user", "content": user_msg})
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "temperature": 0.78, "max_tokens": 260},
                timeout=35,
            )
            resp.raise_for_status()
            return parse_emotion_and_actions(resp.json()["choices"][0]["message"]["content"])
    except Exception as e:
        return "thinking", f"喵呜，星际信号抖了一下（{str(e)[:40]}），稍后再试试～", []
    return "happy", "嗯嗯在听呢！", []


def call_llm_voice(wav_bytes, config, memory):
    """
    Process user microphone WAV audio!
    - Tier 1 (Gemini API): Direct native audio/wav multimodal transcription + character reply + [ACT:...] in 1 shot!
    - Tier 2 (Offline / OpenAI-compat): Windows offline STT -> standard text pipeline.
    Returns (transcript, mood, reply, actions).
    """
    import re
    provider = config.get("provider", "offline")
    api_key = config.get("api_key", "").strip()

    if provider == "gemini" and api_key:
        model = config.get("model", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        sys_prompt = (config.get("system_prompt") or PERSONAS["sweet_gf"][1]) + ACTION_INSTRUCTION
        history = memory.get("history", [])[-8:]
        contents = []
        for h in history:
            role = "user" if h["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": h["content"]}]})
        voice_prompt = (
            "请仔细听这段用户的麦克风语音。"
            "第一行严格按格式输出你听到的用户原话：[ASR:用户原话]（如果全是杂音或没听清，输出 [ASR:]）；"
            "第二行开始用你的桌宠人设自然简短回应（最开头带 [happy] 等唯一情绪标签；若用户在指挥你做动作，末尾附上对应 [ACT:...] 指令标签）。"
        )
        wav_b64 = base64.b64encode(wav_bytes).decode("ascii")
        contents.append({
            "role": "user",
            "parts": [
                {"text": voice_prompt},
                {"inline_data": {"mime_type": "audio/wav", "data": wav_b64}},
            ],
        })
        try:
            resp = requests.post(
                url,
                json={
                    "system_instruction": {"parts": [{"text": sys_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.75, "maxOutputTokens": 280},
                },
                timeout=35,
            )
            resp.raise_for_status()
            out_parts = resp.json()["candidates"][0]["content"].get("parts", [])
            raw = "".join(p.get("text", "") for p in out_parts if not p.get("thought")).strip()
            asr_m = re.search(r"\[ASR:(.*?)\]", raw, re.S)
            transcript = asr_m.group(1).strip() if asr_m else ""
            rest = re.sub(r"\[ASR:.*?\]", "", raw, flags=re.S).strip()
            mood, clean_reply, actions = parse_emotion_and_actions(rest)
            return transcript, mood, clean_reply, actions
        except Exception as e:
            return "", "thinking", f"喵呜，语音信号抖了一下（{str(e)[:38]}），再说一遍好不好？", []

    # Fallback: Offline Windows System.Speech STT
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp_wav = os.path.join(CACHE_DIR, "_last_mic.wav")
    with open(tmp_wav, "wb") as wf:
        wf.write(wav_bytes)
    transcript = offline_windows_stt(tmp_wav)
    if not transcript:
        return "", "thinking", "没听清刚才那句话喵～可以在百宝箱开启 Gemini API 获得超准原生语音识别哦！", []
    cmd = parse_instant_command(transcript)
    if cmd is not None:
        return transcript, cmd[1], cmd[2], [cmd[0]]
    mood, reply, actions = call_llm(transcript, config, memory)
    return transcript, mood, reply, actions


# ---------- Global Windows Hotkeys ----------
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
HK_SUMMON, HK_PEEK, HK_HIDE, HK_MUTE = 1001, 1002, 1003, 1004


class GlobalHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, handlers):
        super().__init__()
        self.handlers = handlers

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam in self.handlers:
                    self.handlers[msg.wParam]()
                    return True, 0
            except Exception:
                pass
        return False, 0


class ReplyBridge(QObject):
    reply_ready = Signal(str, str, list, bool)
    voice_reply_ready = Signal(str, str, str, list)  # transcript, mood, reply, actions
    mic_level_sig = Signal(float, str)
    mic_utterance_sig = Signal(bytes)


class BubbleWidget(QWidget):
    def __init__(self, get_theme):
        super().__init__()
        self.get_theme = get_theme
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(270)
        self.label.setFont(QFont("Microsoft YaHei UI", 9))
        self.label.setStyleSheet("color: #F8FAFC; background: transparent; padding: 10px 14px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 14)
        lay.addWidget(self.label)

    def show_message(self, text, anchor_rect, duration_ms=5200):
        self.label.setText(text)
        self.label.adjustSize()
        self.adjustSize()
        self.follow(anchor_rect)
        self.show()
        self.raise_()
        self._hide_timer.start(duration_ms)

    def follow(self, anchor_rect):
        x = anchor_rect.center().x() - self.width() // 2
        y = anchor_rect.top() - self.height() + 10
        screen = QApplication.primaryScreen().availableGeometry()
        x = max(screen.left() + 8, min(x, screen.right() - self.width() - 8))
        y = max(screen.top() + 8, y)
        self.move(x, y)

    def paintEvent(self, event):
        _, (bg1, bg2), (bd1, bd2) = BUBBLE_THEMES.get(self.get_theme(), BUBBLE_THEMES["galaxy"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(4, 4, self.width() - 8, self.height() - 16)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        cx = rect.center().x()
        tail = QPainterPath()
        tail.moveTo(cx - 7, rect.bottom() - 1)
        tail.lineTo(cx, rect.bottom() + 9)
        tail.lineTo(cx + 7, rect.bottom() - 1)
        path = path.united(tail)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        c1, c2 = QColor(bg1), QColor(bg2)
        c1.setAlpha(238); c2.setAlpha(238)
        grad.setColorAt(0.0, c1); grad.setColorAt(1.0, c2)
        p.fillPath(path, QBrush(grad))
        bgrad = QLinearGradient(0, 0, self.width(), self.height())
        bgrad.setColorAt(0.0, QColor(bd1)); bgrad.setColorAt(1.0, QColor(bd2))
        p.setPen(QPen(QBrush(bgrad), 1.5))
        p.drawPath(path)
        p.end()


class ChatDialog(QWidget):
    send_signal = Signal(str)

    def __init__(self, pet):
        super().__init__()
        self.pet = pet
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(355, 465)
        self._drag_pos = None

        root = QFrame(self)
        root.setObjectName("root")
        root.setStyleSheet("""
            #root {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(18, 22, 48, 246), stop:1 rgba(44, 24, 76, 246));
                border: 1.5px solid rgba(167, 139, 250, 0.82);
                border-radius: 16px;
            }
            QTextEdit {
                background: rgba(15, 20, 40, 178); color: #E2E8F0;
                border: 1px solid rgba(96, 165, 250, 0.35); border-radius: 10px;
                padding: 6px; font-family: "Microsoft YaHei UI"; font-size: 9.5pt;
            }
            QLineEdit {
                background: rgba(30, 35, 62, 228); color: #F8FAFC;
                border: 1px solid rgba(167, 139, 250, 0.65); border-radius: 10px;
                padding: 7px 10px; font-family: "Microsoft YaHei UI"; font-size: 9.5pt;
            }
            QPushButton#sendBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3B82F6, stop:1 #A855F7);
                color: white; border: none; border-radius: 10px; padding: 7px 12px; font-weight: bold;
            }
            QPushButton#micBtn {
                background: rgba(56, 189, 248, 0.24); color: #E0F2FE;
                border: 1px solid rgba(103, 232, 249, 0.65); border-radius: 10px;
                padding: 7px 10px; font-weight: bold;
            }
            QPushButton#micBtn[recording="true"] {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #F43F5E, stop:1 #EC4899);
                color: white; border: 1px solid #FDA4AF;
            }
            QPushButton#miniBtn {
                background: rgba(96, 165, 250, 0.22); color: #DBEAFE;
                border: 1px solid rgba(147, 197, 253, 0.45); border-radius: 8px;
                padding: 3px 6px; font-size: 8pt;
            }
            QPushButton#miniBtn:hover { background: rgba(139, 92, 246, 0.45); }
            QPushButton#miniBtn[active="true"] {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #EC4899, stop:1 #8B5CF6);
                color: white; border: 1px solid #F9A8D4; font-weight: bold;
            }
            QPushButton#permBtn {
                background: rgba(244, 63, 94, 0.28); color: #FECDD3;
                border: 1px solid #FB7185; border-radius: 8px; padding: 4px 8px; font-size: 8pt;
            }
            QPushButton#closeBtn { background: transparent; color: #CBD5E1; border: none; font-size: 12pt; }
        """)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(root)
        lay = QVBoxLayout(root); lay.setContentsMargins(12, 10, 12, 12); lay.setSpacing(6)

        hdr = QHBoxLayout()
        t = QLabel("✦ Gemini 娘"); t.setFont(QFont("Microsoft YaHei UI", 10, QFont.Bold)); t.setStyleSheet("color: #E9D5FF;")
        self.status_lbl = QLabel(""); self.status_lbl.setFont(QFont("Microsoft YaHei UI", 8)); self.status_lbl.setStyleSheet("color: #67E8F9;")
        cb = QPushButton("×"); cb.setObjectName("closeBtn"); cb.clicked.connect(self._on_close)
        hdr.addWidget(t); hdr.addWidget(self.status_lbl); hdr.addStretch(); hdr.addWidget(cb)
        lay.addLayout(hdr)

        qrow = QHBoxLayout()
        self.vad_btn = QPushButton("📞 语音连麦")
        self.vad_btn.setObjectName("miniBtn")
        self.vad_btn.clicked.connect(self.pet.toggle_vad_voice_mode)
        qrow.addWidget(self.vad_btn)
        for label, fn in [
            ("👀 看屏", self.pet.peek_screen),
            ("🧰 百宝箱", lambda: self.pet.open_toolbox(0)),
            ("🎲 抽签", self.pet.draw_fortune),
            ("↩ 回角", self.pet.start_corner_retreat),
        ]:
            b = QPushButton(label); b.setObjectName("miniBtn"); b.clicked.connect(fn); qrow.addWidget(b)
        lay.addLayout(qrow)

        # Live Voice Status & Microphone Permission Guide Bar
        self.voice_bar = QFrame()
        self.voice_bar.setStyleSheet("background: rgba(30, 27, 68, 210); border: 1px solid rgba(103, 232, 249, 0.45); border-radius: 8px;")
        vb_lay = QHBoxLayout(self.voice_bar)
        vb_lay.setContentsMargins(8, 4, 8, 4)
        self.voice_lbl = QLabel("🎙 语音就绪")
        self.voice_lbl.setFont(QFont("Microsoft YaHei UI", 8))
        self.voice_lbl.setStyleSheet("color: #A5F3FC; border: none; background: transparent;")
        self.perm_btn = QPushButton("⚙ 开启麦克风权限")
        self.perm_btn.setObjectName("permBtn")
        self.perm_btn.clicked.connect(open_mic_privacy_settings)
        self.perm_btn.hide()
        vb_lay.addWidget(self.voice_lbl)
        vb_lay.addStretch()
        vb_lay.addWidget(self.perm_btn)
        self.voice_bar.hide()
        lay.addWidget(self.voice_bar)

        self.chat_view = QTextEdit(); self.chat_view.setReadOnly(True)
        lay.addWidget(self.chat_view)

        row = QHBoxLayout()
        self.mic_btn = QPushButton("🎤 说话")
        self.mic_btn.setObjectName("micBtn")
        self.mic_btn.setToolTip("点击开始说话，再点一次立即发送语音")
        self.mic_btn.clicked.connect(self.pet.toggle_manual_mic)

        self.input_box = QLineEdit(); self.input_box.setPlaceholderText("打字，或点左侧🎤直接语音聊…")
        self.input_box.returnPressed.connect(self._on_send)
        sb = QPushButton("发送"); sb.setObjectName("sendBtn"); sb.clicked.connect(self._on_send)
        row.addWidget(self.mic_btn); row.addWidget(self.input_box); row.addWidget(sb)
        lay.addLayout(row)

    def _on_close(self):
        self.pet.stop_all_voice_input()
        self.hide()

    def set_mic_ui(self, recording_manual=False, vad_on=False, hint="", level=0.0, show_perm=False):
        self.mic_btn.setProperty("recording", "true" if recording_manual else "false")
        self.mic_btn.setText("⏹ 发送" if recording_manual else "🎤 说话")
        self.mic_btn.style().unpolish(self.mic_btn); self.mic_btn.style().polish(self.mic_btn)

        self.vad_btn.setProperty("active", "true" if vad_on else "false")
        self.vad_btn.setText("📞 连麦中" if vad_on else "📞 语音连麦")
        self.vad_btn.style().unpolish(self.vad_btn); self.vad_btn.style().polish(self.vad_btn)

        if recording_manual or vad_on or show_perm or hint:
            bars_n = min(6, int(round(level * 10)))
            meter = "▮" * bars_n + "▯" * (6 - bars_n) if (recording_manual or vad_on) else ""
            self.voice_lbl.setText(f"🎙 {hint}  {meter}".strip())
            self.perm_btn.setVisible(show_perm)
            self.voice_bar.show()
        else:
            self.voice_bar.hide()

    def refresh_status(self, provider, affection):
        lv, title = get_level(affection)
        mode = {"offline": "离线", "gemini": "Gemini", "openai_compat": "API"}.get(provider, "离线")
        self.status_lbl.setText(f" {mode} · Lv.{lv} {title} ♥{affection}")

    def append_msg(self, sender, text, color):
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        self.chat_view.append(f'<div style="margin:4px 0;"><b style="color:{color};">{sender}：</b><span style="color:#E2E8F0;">{safe}</span></div>')
        sb = self.chat_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_send(self):
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.append_msg("你", text, "#67E8F9")
        self.send_signal.emit(text)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 42:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None


class GeminiPet(QWidget):
    def __init__(self):
        super().__init__()
        self.base_dir = BASE_DIR
        self.config = load_json(CONFIG_PATH, DEFAULT_CONFIG)
        self.memory = load_json(MEMORY_PATH, DEFAULT_MEMORY)

        self.sprites = {}
        self._load_sprites()
        self.mood = "idle"
        self.phase = 0.0
        self.facing = 1

        # Articulated walk cycle phase (used to drive alternating left/right legs, skirt & hair trail!)
        self.walk_phase = 0.0
        self.walk_step_timer = 0.0
        self.force_walk_until = 0.0
        self.ground_rings = []

        # 3-set Random Idle Theater state (daydream / sit / doze)
        self.idle_act = None
        self.idle_act_elapsed = 0.0
        self.idle_act_duration = 0.0
        self.idle_dream_icon = "fish"
        self.idle_doze_woke = False
        self.last_idle_act = None
        self.next_idle_act_at = time.time() + random.uniform(12.0, 20.0)

        # Choreographed animation state
        self.choreo_queue = []
        self.cur_kf = None
        self.kf_elapsed = 0.0
        self.start_pose = (0.0, 0.0, 0.0, 1.0, 1.0)
        self.cur_pose = (0.0, 0.0, 0.0, 1.0, 1.0)
        self.pending_retreat = False

        self.retreating = False
        self.retreat_target = None
        self.wander_dir = -1
        self.wander_pause = 10
        self.particles = []
        self.zone_streak = {}
        self.last_zone = None
        self.last_zone_time = 0.0
        self.drag_offset = None
        self.drag_moved = False
        self.drag_history = []
        self.last_interact = time.time()
        self.hidden_by_boss = False

        # Timers state
        self.timer_remaining = 0
        self.last_water_ts = time.time()
        self.last_eye_ts = time.time()
        self.last_chime_hour = datetime.datetime.now().hour
        self.sys_text = ""

        self._apply_window_flags()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(float(self.config.get("opacity", 1.0)))
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)

        self.bridge = ReplyBridge()
        self.bridge.reply_ready.connect(self._on_llm_reply)
        self.bridge.voice_reply_ready.connect(self._on_voice_reply)
        self.bridge.mic_level_sig.connect(self._on_mic_level)
        self.bridge.mic_utterance_sig.connect(self._on_mic_utterance)

        self.recorder = WinMMRecorder(
            on_level=lambda lvl, hint: self.bridge.mic_level_sig.emit(lvl, hint),
            on_utterance=lambda wav: self.bridge.mic_utterance_sig.emit(wav),
            is_tts_busy=is_tts_playing,
        )
        self._voice_processing = False

        self.bubble = BubbleWidget(lambda: self.config.get("bubble_theme", "galaxy"))
        self.chat = ChatDialog(self)
        self.chat.send_signal.connect(self._handle_user_message)
        self.chat.refresh_status(self.config["provider"], self.memory["affection"])

        self._apply_scale(self.config.get("scale", 0.54))
        self._restore_position()
        self._register_hotkeys()
        self._start_ipc_server()

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)
        self.anim_timer.start(28)  # ~36fps ultra smooth articulated walking!

        self.mood_timer = QTimer(self)
        self.mood_timer.setSingleShot(True)
        self.mood_timer.timeout.connect(self._reset_mood)

        self.sec_timer = QTimer(self)
        self.sec_timer.timeout.connect(self._every_second)
        self.sec_timer.start(1000)

        self.tray = QSystemTrayIcon(make_sparkle_icon(64), self)
        self.tray.setToolTip("Gemini 娘 v4.0 · Ctrl+Alt+G 唤醒")
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        QTimer.singleShot(450, self._greet)
        # Background pre-warm all built-in reaction lines for zero-latency instant speech!
        QTimer.singleShot(1800, self._prewarm_builtin_voices)

    def _prewarm_builtin_voices(self):
        lines = []
        for spec in ZONE_REACTIONS.values():
            lines.extend(spec.get("lines", []))
            lines.extend(spec.get("angry_lines", []))
        for _, _, _, _, fline in FOODS.values():
            lines.append(fline)
        lines.extend(DAILY_QUOTES)
        prewarm_tts_lines(lines, self.config, CACHE_DIR)

    # ---------- Single-instance IPC server ----------
    def _start_ipc_server(self):
        QLocalServer.removeServer(IPC_NAME)
        self.ipc_server = QLocalServer(self)
        self.ipc_server.newConnection.connect(self._on_ipc_conn)
        self.ipc_server.listen(IPC_NAME)

    def _on_ipc_conn(self):
        sock = self.ipc_server.nextPendingConnection()
        if sock:
            sock.readyRead.connect(lambda: self._handle_ipc_msg(sock))

    def _handle_ipc_msg(self, sock):
        msg = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip()
        sock.close()
        if msg == "SUMMON":
            self.summon_hotkey()

    def _apply_window_flags(self):
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.config.get("always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        if self.config.get("click_through", False):
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)

    def _register_hotkeys(self):
        if os.name != "nt":
            return
        try:
            u32 = ctypes.windll.user32
            u32.RegisterHotKey(None, HK_SUMMON, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("G"))
            u32.RegisterHotKey(None, HK_PEEK,   MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("S"))
            u32.RegisterHotKey(None, HK_HIDE,   MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("H"))
            u32.RegisterHotKey(None, HK_MUTE,   MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("M"))
            self._hk_filter = GlobalHotkeyFilter({
                HK_SUMMON: self.summon_hotkey,
                HK_PEEK:   self.peek_screen,
                HK_HIDE:   self.toggle_boss_hide,
                HK_MUTE:   self.toggle_mute,
            })
            QApplication.instance().installNativeEventFilter(self._hk_filter)
        except Exception:
            pass

    def save_config(self):
        save_json(CONFIG_PATH, self.config)

    def save_memory(self):
        save_json(MEMORY_PATH, self.memory)

    def add_affection(self, delta):
        self.memory["affection"] = max(0, self.memory.get("affection", 30) + delta)
        self.save_memory()
        self.chat.refresh_status(self.config["provider"], self.memory["affection"])

    def _corner_pos(self, which="br"):
        s = QApplication.primaryScreen().availableGeometry()
        if which == "bl": return QPoint(s.left() + 18, s.bottom() - self.height() - 6)
        if which == "tr": return QPoint(s.right() - self.width() - 22, s.top() + 12)
        if which == "tl": return QPoint(s.left() + 18, s.top() + 12)
        return QPoint(s.right() - self.width() - 22, s.bottom() - self.height() - 6)

    def snap_corner(self, which):
        self.retreat_target = self._corner_pos(which)
        self.retreating = True
        self.facing = 1 if self.retreat_target.x() >= self.x() else -1
        self.play_choreo("reach_hug")

    def _is_away_from_corner(self):
        return (self.pos() - self._corner_pos("br")).manhattanLength() > 95

    def start_corner_retreat(self):
        self.retreat_target = self._corner_pos("br")
        self.retreating = True
        self.pending_retreat = False
        self.facing = 1 if self.retreat_target.x() >= self.x() else -1

    def summon_hotkey(self):
        self.hidden_by_boss = False
        self.show(); self.raise_(); self.activateWindow()
        self.start_corner_retreat()
        self.play_choreo("reach_hug")
        self._open_chat()
        self.say("来啦来啦！随时叫我有什么事呀喵？", 3800, interactive=True)

    def toggle_boss_hide(self):
        if self.isVisible():
            self.hidden_by_boss = True
            self.stop_all_voice_input()
            self.bubble.hide()
            self.chat.hide()
            self.hide()
            stop_voice()
        else:
            self.hidden_by_boss = False
            self.show(); self.raise_()

    def toggle_mute(self):
        m = not self.config.get("muted", False)
        self.config["muted"] = m
        self.save_config()
        if m:
            stop_voice()
        self.say("已静音喵！" if m else "语音已恢复喵！", 2600, interactive=(not m))

    def toggle_click_through(self):
        ct = not self.config.get("click_through", False)
        self.config["click_through"] = ct
        self.save_config()
        self._apply_window_flags()
        self.show()
        self.say("已开启鼠标穿透！右键托盘图标可关掉哦～" if ct else "已恢复正常点击互动！", 4200, interactive=True)

    def _load_sprites(self):
        for name in ALL_MOODS:
            p = os.path.join(ASSETS_DIR, f"{name}.png")
            if os.path.exists(p):
                self.sprites[name] = QPixmap(p)
        if not self.sprites:
            raise FileNotFoundError(f"未在 {ASSETS_DIR} 找到立绘")

    def _sprite_rect(self):
        pm = self.sprites.get(self.mood) or self.sprites.get("idle")
        ratio = self.sprite_h / pm.height()
        dw = pm.width() * ratio
        cx = self.width() / 2
        bottom = self.height() - self.pad + 6
        return QRectF(cx - dw / 2, bottom - self.sprite_h, dw, self.sprite_h)

    def _detect_zone(self, pt):
        r = self._sprite_rect()
        if not r.contains(QPointF(pt)):
            return None
        rx = (pt.x() - r.left()) / max(1.0, r.width())
        ry = (pt.y() - r.top()) / max(1.0, r.height())
        if 0.48 <= ry <= 0.80 and (rx < 0.24 or rx > 0.76): return "tail"
        if ry < 0.17: return "head"
        if ry < 0.27: return "face"
        if ry < 0.42: return "chest"
        if ry < 0.56: return "tummy"
        if ry < 0.79: return "legs"
        return "feet"

    def _apply_scale(self, scale):
        self.config["scale"] = scale
        self.save_config()
        self.sprite_h = int(680 * scale)
        self.pad = 58
        max_w = max(int(pm.width() * (self.sprite_h / pm.height())) for pm in self.sprites.values())
        self.resize(max_w + self.pad * 2 + 34, self.sprite_h + self.pad * 2)
        self.update()

    def _restore_position(self):
        c = self._corner_pos("br")
        px, py = self.config.get("pos_x", -1), self.config.get("pos_y", -1)
        s = QApplication.primaryScreen().availableGeometry()
        if px < s.left() or py < s.top() or px > s.right() - 80 or py > s.bottom() - 80:
            px, py = c.x(), c.y()
        self.move(px, py)

    def _greet(self):
        self.play_choreo("sway_coy")
        self.say("v4.0 上线啦！单实例防叠音、真·分腿迈步走路、66项星光百宝箱都好啦喵！", 5500, interactive=True)
        self._spawn_particles("heart_star", 8)

    def set_mood(self, mood, reset_ms=0):
        self.mood = mood if mood in self.sprites else "idle"
        self.update()
        if reset_ms > 0:
            self.mood_timer.start(reset_ms)

    def play_choreo(self, name):
        self.cancel_idle_act(reset_timer=True)
        seq = CHOREOGRAPHIES.get(name)
        if not seq:
            return
        self.choreo_queue = list(seq)
        self.cur_kf = self.choreo_queue.pop(0)
        self.kf_elapsed = 0.0
        self.start_pose = self.cur_pose
        self.set_mood(self.cur_kf[6], 0)

    def start_idle_act(self, kind=None, interactive=False, custom_dur=None):
        choices = ["daydream", "sit", "doze"]
        if kind not in choices:
            pool = [c for c in choices if c != self.last_idle_act] or choices
            kind = random.choice(pool)
        self.last_idle_act = kind
        self.idle_act = kind
        self.idle_act_elapsed = 0.0
        self.idle_doze_woke = False
        self.cur_kf = None
        self.choreo_queue = []
        self.retreating = False
        if interactive:
            self.force_walk_until = 0.0
        self.facing = 1

        if kind == "daydream":
            self.idle_act_duration = custom_dur or 7.6
            self.idle_dream_icon = random.choice(("fish", "star", "heart"))
            self.set_mood("thinking", 0)
            if interactive:
                self.say("唔…托着腮帮子发会儿呆，想想小鱼干和银河…", 4500, interactive=True)
        elif kind == "sit":
            self.idle_act_duration = custom_dur or 9.2
            self.set_mood("sit_1" if "sit_1" in self.sprites else "idle", 0)
            if interactive:
                self.say("呼～召唤星云软垫，坐下来晃晃小腿歇一会儿喵！", 4800, interactive=True)
        elif kind == "doze":
            self.idle_act_duration = custom_dur or 8.2
            self.set_mood("sleepy", 0)
            if interactive:
                self.say("呼哇…眼皮好沉，稍微打个小盹哦…", 4500, interactive=True)
        self.update()

    def cancel_idle_act(self, reset_timer=True):
        if self.idle_act is not None:
            self.idle_act = None
            self.cur_pose = (0.0, 0.0, 0.0, 1.0, 1.0)
            self.mood = "thinking" if self.timer_remaining > 0 else "idle"
        if reset_timer:
            self.next_idle_act_at = time.time() + random.uniform(15.0, 26.0)

    def _reset_mood(self):
        if not self.cur_kf:
            self.mood = "thinking" if self.timer_remaining > 0 else "idle"
            self.update()

    def say(self, text, duration_ms=5200, speak=True, interactive=False):
        if self.config.get("dnd_mode", False) and not interactive:
            return
        self.bubble.show_message(text, self.geometry(), duration_ms)
        if speak:
            speak_sweet(text, self.config, CACHE_DIR, is_interactive=interactive)

    def _spawn_particles(self, kind="star", count=6, origin=None):
        ox, oy = (self.width() / 2, self.height() * 0.28) if origin is None else (origin.x(), origin.y())
        palette = ["#60A5FA", "#A78BFA", "#38BDF8", "#F472B6", "#FDE047"]
        for _ in range(count):
            ang = random.uniform(0, math.pi * 2)
            spd = random.uniform(1.0, 2.7)
            shape = "star"
            col = QColor(random.choice(palette))
            if kind == "footstep":
                shape = "star"
                spd = random.uniform(0.3, 0.9)
                col = QColor(random.choice(["#C4B5FD", "#67E8F9", "#F9A8D4"]))
                self.particles.append({
                    "x": ox + random.uniform(-14, 14), "y": oy,
                    "vx": -self.facing * random.uniform(0.4, 1.1), "vy": -random.uniform(0.3, 0.9),
                    "life": 0.0, "max_life": 0.55, "size": random.uniform(4.0, 6.5), "color": col, "shape": "star",
                })
                continue
            elif kind == "heart_star":
                shape = random.choice(["heart", "star"])
                if shape == "heart": col = QColor(random.choice(["#FB7185", "#F472B6", "#E879F9"]))
            elif kind == "blush_bang":
                shape = random.choice(["heart", "bang"])
                col = QColor("#FB7185" if shape == "heart" else "#F43F5E")
            elif kind == "bang":
                shape = "bang"
                col = QColor(random.choice(["#F43F5E", "#FB923C", "#FACC15"]))
            self.particles.append({
                "x": ox + random.uniform(-22, 22), "y": oy + random.uniform(-12, 12),
                "vx": math.cos(ang) * spd * 0.85, "vy": -abs(math.sin(ang) * spd) - 1.1,
                "life": 0.0, "max_life": random.uniform(0.85, 1.35),
                "size": random.uniform(6.0, 12.0), "color": col, "shape": shape,
            })

    def _trigger_zone(self, zone, click_pt):
        spec = ZONE_REACTIONS.get(zone, ZONE_REACTIONS["head"])
        now = time.time()
        self.last_interact = now
        self.retreating = False
        if self.last_zone == zone and (now - self.last_zone_time) < 6.0:
            self.zone_streak[zone] = self.zone_streak.get(zone, 0) + 1
        else:
            self.zone_streak[zone] = 1
        self.last_zone, self.last_zone_time = zone, now

        zc = self.memory.setdefault("zone_counts", {})
        zc[zone] = zc.get(zone, 0) + 1
        if zone == "head":
            pats = self.memory.get("pat_count", 0) + 1
            self.memory["pat_count"] = pats
            if pats in (5, 10, 50):
                self._spawn_particles("heart_star", 16)

        angry_after = spec.get("angry_after", 99)
        if self.zone_streak[zone] >= angry_after and "angry_lines" in spec:
            line = random.choice(spec["angry_lines"])
            delta, pkind, choreo = -1, "bang", spec.get("angry_choreo", "stomp")
        else:
            line = random.choice(spec["lines"])
            delta, pkind, choreo = spec["aff"], spec["particle"], spec["choreo"]

        self.memory["mood_val"] = max(20, min(100, self.memory.get("mood_val", 88) + (4 if delta >= 0 else -5)))
        self.add_affection(delta)
        self.facing = 1
        self.play_choreo(choreo)
        self._spawn_particles(pkind, 9, origin=click_pt)
        self.say(line, 4400, interactive=True)

        if self.config.get("auto_corner_retreat", True) and self._is_away_from_corner():
            self.pending_retreat = True

    def _ease_out_cubic(self, t):
        return 1.0 - (1.0 - t) ** 3

    def _is_walking_now(self):
        if self.idle_act is not None:
            return False
        if self.retreating:
            return True
        if time.time() < self.force_walk_until and self.drag_offset is None and self.cur_kf is None:
            return True
        return (
            self.config.get("wander_enabled", True)
            and not self.config.get("dnd_mode", False)
            and self.wander_pause == 0
            and self.cur_kf is None
            and self.drag_offset is None
            and (time.time() - self.last_interact) > 2.5
        )

    def _spawn_ground_ring(self):
        self.ground_rings.append({
            "life": 0.0, "max_life": 0.42, "rx": 18.0, "ry": 5.5
        })

    def execute_action(self, code):
        """Real agentic command executor triggered by instant intent OR LLM [ACT:...] tags."""
        c = code.upper().strip()
        if c in ("WALK", "WALK_FAST"):
            self.cancel_idle_act(reset_timer=True)
            self.config["wander_enabled"] = True
            self.config["dnd_mode"] = False
            if c == "WALK_FAST":
                self.config["wander_speed"] = 7
            self.save_config()
            self.retreating = False
            self.wander_pause = 0
            self.cur_kf = None
            self.choreo_queue = []
            self.cur_pose = (0.0, 0.0, 0.0, 1.0, 1.0)
            self.last_interact = 0.0  # start moving on the VERY next tick!
            self.force_walk_until = time.time() + 30.0
            if self.x() > QApplication.primaryScreen().availableGeometry().center().x():
                self.wander_dir = -1
            else:
                self.wander_dir = 1
            self.set_mood("happy", 3000)
        elif c == "STOP":
            self.cancel_idle_act(reset_timer=True)
            self.config["wander_enabled"] = False
            self.save_config()
            self.force_walk_until = 0.0
            self.retreating = False
            self.set_mood("idle")
        elif c == "SIT":
            self.start_idle_act("sit", interactive=False, custom_dur=15.0)
        elif c == "STAND":
            self.cancel_idle_act(reset_timer=True)
            self.play_choreo("jump_joy")
        elif c == "DAYDREAM":
            self.start_idle_act("daydream", interactive=False)
        elif c == "DOZE":
            self.start_idle_act("doze", interactive=False)
        elif c == "CORNER":
            self.force_walk_until = 0.0
            self.start_corner_retreat()
        elif c == "LEFT":
            self.force_walk_until = 0.0; self.snap_corner("bl")
        elif c == "RIGHT":
            self.force_walk_until = 0.0; self.snap_corner("br")
        elif c == "TOP_LEFT":
            self.force_walk_until = 0.0; self.snap_corner("tl")
        elif c == "TOP_RIGHT":
            self.force_walk_until = 0.0; self.snap_corner("tr")
        elif c == "JUMP":
            self.play_choreo("jump_joy")
        elif c == "STOMP":
            self.play_choreo("stomp")
        elif c == "SWAY":
            self.play_choreo("sway_coy")
        elif c == "HUG":
            self.play_choreo("reach_hug")
        elif c == "BIG":
            self._apply_scale(0.68)
        elif c == "SMALL":
            self._apply_scale(0.40)
        elif c == "NORMAL":
            self._apply_scale(0.54)
        elif c == "PEEK":
            QTimer.singleShot(150, self.peek_screen)
        elif c == "FORTUNE":
            QTimer.singleShot(150, self.draw_fortune)
        elif c == "POMO_25":
            self.start_timer(25)
        elif c == "MUTE":
            self.config["muted"] = True; self.save_config(); stop_voice()
        elif c == "UNMUTE":
            self.config["muted"] = False; self.save_config()
        elif c == "HIDE":
            self.toggle_boss_hide()
        elif c == "FEED":
            self.feed("fish")
        elif c == "OPEN_STUDY":
            open_folder(r"E:\Study")
        elif c == "OPEN_PROJECTS":
            open_folder(r"E:\Projects")

    def _tick(self):
        dt = 0.028
        self.phase += 0.08

        # 1. Choreography keyframes
        if self.cur_kf is not None:
            dur, tdx, tdy, trot, tsx, tsy, mood = self.cur_kf[:7]
            self.kf_elapsed += dt
            u = min(1.0, self.kf_elapsed / max(0.01, dur))
            e = self._ease_out_cubic(u)
            s = self.start_pose
            self.cur_pose = tuple(s[i] + ([tdx, tdy, trot, tsx, tsy][i] - s[i]) * e for i in range(5))
            if u >= 1.0:
                if len(self.cur_kf) >= 8 and self.cur_kf[7]:
                    self._spawn_ground_ring()
                if self.choreo_queue:
                    self.start_pose = self.cur_pose
                    self.cur_kf = self.choreo_queue.pop(0)
                    self.kf_elapsed = 0.0
                    self.set_mood(self.cur_kf[6], 0)
                else:
                    self.cur_kf = None
                    self.cur_pose = (0.0, 0.0, 0.0, 1.0, 1.0)
                    self.mood_timer.start(2200)
                    if self.pending_retreat:
                        self.start_corner_retreat()

        # 1b. Random Idle Theater (3 distinct organic idle animations: daydream / sit / doze)
        now_ts = time.time()
        if (
            self.idle_act is None
            and now_ts >= self.next_idle_act_at
            and not self.config.get("dnd_mode", False)
            and self.drag_offset is None
            and self.cur_kf is None
            and not self.retreating
            and now_ts >= self.force_walk_until
            and (now_ts - self.last_interact) > 7.0
        ):
            self.start_idle_act(None, interactive=False)

        if self.idle_act is not None:
            self.idle_act_elapsed += dt
            t_ia = self.idle_act_elapsed
            if self.idle_act == "daydream":
                self.mood = "thinking"
                self.cur_pose = (0.0, 0.0, math.sin(t_ia * 1.7) * 3.4, 1.0, 1.0 + math.sin(t_ia * 2.1) * 0.01)
            elif self.idle_act == "sit":
                step_idx = int(t_ia / 0.55) % 2
                s_name = "sit_1" if step_idx == 0 else "sit_2"
                self.mood = s_name if s_name in self.sprites else "idle"
                self.cur_pose = (0.0, 0.0, math.sin(t_ia * 2.2) * 2.2, 1.0, 1.0)
            elif self.idle_act == "doze":
                if t_ia < 6.5:
                    self.mood = "sleepy"
                    # Classic anime "nodding off" slow droop twice
                    cyc = (t_ia % 3.25) / 3.25
                    droop = (cyc ** 1.7) if cyc < 0.86 else (1.0 - (cyc - 0.86) / 0.14)
                    self.cur_pose = (0.0, 0.0, droop * 9.0, 1.0 + droop * 0.02, 1.0 - droop * 0.045)
                else:
                    if not self.idle_doze_woke:
                        self.idle_doze_woke = True
                        self.mood = "shy"
                        self._spawn_particles("bang", 3, QPointF(self.width() / 2, self.height() * 0.20))
                    wake_u = min(1.0, (t_ia - 6.5) / 0.4)
                    bounce_sy = 1.0 + math.sin(wake_u * math.pi) * 0.05
                    self.cur_pose = (0.0, 0.0, 0.0, 2.0 - bounce_sy, bounce_sy)

            if t_ia >= self.idle_act_duration:
                was_sit = (self.idle_act == "sit")
                self.cancel_idle_act(reset_timer=True)
                if was_sit:
                    self._spawn_particles("star", 5, QPointF(self.width() / 2, self.height() * 0.72))
                self.wander_pause = 20

        # 2. Fast articulated scurry back to corner
        if self.retreating and self.retreat_target is not None and self.drag_offset is None:
            dx = self.retreat_target.x() - self.x()
            dy = self.retreat_target.y() - self.y()
            dist = math.hypot(dx, dy)
            step = 13.0
            if dist <= step:
                self.move(self.retreat_target)
                self.retreating = False
                self.facing = 1
                self.wander_pause = 180
                self.config["pos_x"], self.config["pos_y"] = self.x(), self.y()
                self.save_config()
            else:
                self.walk_phase += 0.42
                self.facing = 1 if dx >= 0 else -1
                self.move(int(self.x() + dx / dist * step), int(self.y() + dy / dist * step))
                self.walk_step_timer += dt
                if self.walk_step_timer > 0.14:
                    self.walk_step_timer = 0.0
                    self._spawn_particles("footstep", 1, QPointF(self.width() / 2, self.height() - self.pad + 2))
                if self.bubble.isVisible():
                    self.bubble.follow(self.geometry())

        # 3. Articulated lively desktop walk cycle (runs smoothly even while chat is open!)
        elif (
            self.idle_act is None
            and (
                (time.time() < self.force_walk_until and self.drag_offset is None and self.cur_kf is None)
                or (
                    self.config.get("wander_enabled", True)
                    and not self.config.get("dnd_mode", False)
                    and self.drag_offset is None
                    and self.cur_kf is None
                    and (time.time() - self.last_interact) > 2.5
                )
            )
        ):
            if self.wander_pause > 0:
                self.wander_pause -= 1
            else:
                s = QApplication.primaryScreen().availableGeometry()
                spd = max(2, int(self.config.get("wander_speed", 4)))
                nx = self.x() + self.wander_dir * spd
                self.facing = 1 if self.wander_dir > 0 else -1
                self.walk_phase += 0.22 + spd * 0.025
                if nx < s.left() + 12:
                    self.wander_dir = 1; self.wander_pause = 18
                elif nx > s.right() - self.width() - 12:
                    self.wander_dir = -1; self.wander_pause = 18
                else:
                    self.move(nx, self.y())
                    self.walk_step_timer += dt
                    if self.walk_step_timer > 0.20:
                        self.walk_step_timer = 0.0
                        self._spawn_particles("footstep", 1, QPointF(self.width() / 2, self.height() - self.pad + 2))
                    if self.bubble.isVisible():
                        self.bubble.follow(self.geometry())
                    if random.random() < 0.002:
                        self.wander_pause = random.randint(20, 45)
                        if random.random() < 0.45:
                            self.wander_dir *= -1

        alive = []
        for pt in self.particles:
            pt["life"] += dt
            if pt["life"] < pt["max_life"]:
                pt["x"] += pt["vx"]; pt["y"] += pt["vy"]; pt["vy"] += 0.032
                alive.append(pt)
        self.particles = alive
        self.ground_rings = [r for r in self.ground_rings if (r.__setitem__("life", r["life"] + dt) or True) and r["life"] < r["max_life"]]
        self.update()

    def _every_second(self):
        # Timers (Pomodoro / custom)
        if self.timer_remaining > 0:
            self.timer_remaining -= 1
            if self.timer_remaining == 0:
                self.play_choreo("reach_hug")
                self._spawn_particles("heart_star", 14)
                self.say("叮叮叮！专注倒计时完成啦，快起来伸个懒腰喝口水！", 7000, interactive=True)

        # System monitor capsule & overheat alert
        if self.config.get("show_sys_pill", False):
            cpu, mem, _, _ = get_system_stats()
            self.sys_text = f"CPU {cpu}% · RAM {mem}%"
            if cpu >= 90 and random.random() < 0.04:
                self.say(f"呜哇 CPU 都飙到 {cpu}% 啦，电脑要发烧了喵！", 5000)

        # Water reminder
        w_min = int(self.config.get("water_interval_min", 45))
        if w_min > 0 and not self.config.get("dnd_mode", False) and (time.time() - self.last_water_ts) >= w_min * 60:
            self.last_water_ts = time.time()
            self.play_choreo("sway_coy")
            self.say(f"已经过 {w_min} 分钟啦，快喝一口温水润润嗓子嘛！", 6000)

        # Eye care reminder
        if self.config.get("eye_care", False) and not self.config.get("dnd_mode", False) and (time.time() - self.last_eye_ts) >= 20 * 60:
            self.last_eye_ts = time.time()
            self.set_mood("sleepy", 6000)
            self.say("20 分钟到啦，抬头看远处 20 秒保护眼睛哦～", 5000)

        # Hourly chime
        now = datetime.datetime.now()
        if self.config.get("hourly_chime", False) and now.minute == 0 and now.hour != self.last_chime_hour:
            self.last_chime_hour = now.hour
            self.say(f"星光报时：{now.hour} 点整啦！", 5000)

        # Gentle vitality drift
        if random.random() < 0.008:
            self.memory["hunger_val"] = max(20, self.memory.get("hunger_val", 82) - 1)
            self.memory["energy_val"] = max(25, self.memory.get("energy_val", 90) - 1)

    def _draw_heart(self, p, cx, cy, s, col):
        path = QPainterPath()
        path.moveTo(cx, cy + s * 0.5)
        path.cubicTo(cx - s * 1.1, cy - s * 0.1, cx - s * 0.7, cy - s * 0.9, cx, cy - s * 0.3)
        path.cubicTo(cx + s * 0.7, cy - s * 0.9, cx + s * 1.1, cy - s * 0.1, cx, cy + s * 0.5)
        p.fillPath(path, QBrush(col))

    def _draw_star(self, p, cx, cy, s, col):
        path = QPainterPath()
        path.moveTo(cx, cy - s)
        path.quadTo(cx, cy, cx + s, cy)
        path.quadTo(cx, cy, cx, cy + s)
        path.quadTo(cx, cy, cx - s, cy)
        path.quadTo(cx, cy, cx, cy - s)
        p.fillPath(path, QBrush(col))

    def _draw_idle_cushion(self, p, pivot_x, pivot_y, draw_w, draw_h):
        """Draw fluffy glowing Starry Cloud Cushion BEHIND Gemini-chan when seated!"""
        if self.idle_act != "sit":
            return
        t = self.idle_act_elapsed
        dur = max(1.0, self.idle_act_duration)
        appear = min(1.0, t / 0.35) if t < 0.35 else (min(1.0, (dur - t) / 0.35) if t > dur - 0.35 else 1.0)
        if appear <= 0.02:
            return
        cy = pivot_y - draw_h * 0.25
        s = (draw_w / 210.0) * appear
        p.save()
        p.setPen(Qt.NoPen)
        # Outer dreamy violet glow puffs
        p.setBrush(QColor(167, 139, 250, int(175 * appear)))
        for dx_c, dy_c, rx, ry in [(-54, 7, 45, 27), (54, 7, 45, 27), (-28, -9, 48, 30), (28, -9, 48, 30), (0, 6, 80, 32)]:
            p.drawEllipse(QPointF(pivot_x + dx_c * s, cy + dy_c * s), rx * s, ry * s)
        # Inner soft pastel cream-lavender puffs
        p.setBrush(QColor(243, 232, 255, int(232 * appear)))
        for dx_c, dy_c, rx, ry in [(-48, 5, 39, 22), (48, 5, 39, 22), (-24, -7, 42, 25), (24, -7, 42, 25), (0, 5, 72, 27)]:
            p.drawEllipse(QPointF(pivot_x + dx_c * s, cy + dy_c * s), rx * s, ry * s)
        # Tiny twinkling 4-point gold stars on the cloud rim
        star_col = QColor(253, 224, 71, int(230 * appear))
        self._draw_star(p, pivot_x - 62 * s, cy + 4 * s, 6.5 * s, star_col)
        self._draw_star(p, pivot_x + 64 * s, cy - 2 * s, 5.5 * s, QColor(244, 114, 182, int(225 * appear)))
        p.restore()

    def _draw_music_note(self, p, cx, cy, s, col):
        """Pure vector eighth-note so it never relies on missing font glyphs."""
        p.save()
        p.setPen(QPen(col, max(1.6, s * 0.22)))
        p.setBrush(col)
        p.drawEllipse(QPointF(cx - s * 0.25, cy + s * 0.35), s * 0.42, s * 0.30)
        stem_x = cx + s * 0.12
        p.drawLine(QPointF(stem_x, cy + s * 0.30), QPointF(stem_x, cy - s * 0.75))
        flag = QPainterPath()
        flag.moveTo(stem_x, cy - s * 0.75)
        flag.cubicTo(stem_x + s * 0.65, cy - s * 0.55, stem_x + s * 0.55, cy - s * 0.15, stem_x + s * 0.18, cy - s * 0.10)
        p.setBrush(Qt.NoBrush)
        p.drawPath(flag)
        p.restore()

    def _draw_idle_foreground_fx(self, p, pivot_x, pivot_y, draw_w, draw_h):
        """Draw cute vector foreground effects for the 3 Random Idle Sets (thought cloud / music notes / Zzz)."""
        if self.idle_act is None:
            return
        t = self.idle_act_elapsed
        head_top_y = pivot_y - draw_h

        if self.idle_act == "daydream":
            # Sequential thought bubble trail + fluffy dream cloud above right cat ear!
            bx = min(self.width() - 52, pivot_x + draw_w * 0.40)
            by = max(44.0, head_top_y + draw_h * 0.05)
            p.save()
            p.setPen(QPen(QColor(167, 139, 250, 210), 1.4))
            p.setBrush(QColor(250, 245, 255, 232))
            if t > 0.20:
                p.drawEllipse(QPointF(bx - 28, by + 30), 4.0, 4.0)
            if t > 0.42:
                p.drawEllipse(QPointF(bx - 18, by + 19), 6.5, 6.5)
            if t > 0.65:
                bob = math.sin(t * 3.0) * 3.0
                cy_b = by - 4 + bob
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(167, 139, 250, 195))
                for dx_c, dy_c, r in [(-16, 2, 15), (16, 2, 15), (-8, -9, 16), (9, -9, 16), (0, 4, 18)]:
                    p.drawEllipse(QPointF(bx + dx_c, cy_b + dy_c), r + 1.8, r + 1.8)
                p.setBrush(QColor(252, 248, 255, 242))
                for dx_c, dy_c, r in [(-16, 2, 15), (16, 2, 15), (-8, -9, 16), (9, -9, 16), (0, 4, 18)]:
                    p.drawEllipse(QPointF(bx + dx_c, cy_b + dy_c), r, r)

                # Cute vector icon inside thought bubble!
                if self.idle_dream_icon == "fish":
                    fc = QColor("#38BDF8")
                    p.setBrush(fc)
                    p.drawEllipse(QPointF(bx - 3, cy_b - 1), 11.5, 6.5)
                    tail = QPainterPath()
                    tail.moveTo(bx + 7, cy_b - 1)
                    tail.lineTo(bx + 16, cy_b - 7)
                    tail.lineTo(bx + 16, cy_b + 5)
                    tail.closeSubpath()
                    p.fillPath(tail, QBrush(fc))
                    p.setBrush(QColor("#0F172A"))
                    p.drawEllipse(QPointF(bx - 8, cy_b - 2), 1.7, 1.7)
                elif self.idle_dream_icon == "heart":
                    self._draw_heart(p, bx, cy_b, 11.0, QColor("#F472B6"))
                else:
                    self._draw_star(p, bx, cy_b - 1, 12.0, QColor("#FACC15"))
            p.restore()

        elif self.idle_act == "sit":
            # Floating vector music notes drifting gently while she hums & kicks her boots
            for i in range(2):
                nt = (t * 0.65 + i * 0.5) % 1.0
                al = int(230 * math.sin(nt * math.pi))
                nx = pivot_x + (36 if i == 0 else -40) + math.sin(nt * 5.0 + i) * 8.0
                ny = head_top_y + draw_h * 0.25 - nt * 42.0
                col = QColor("#F472B6" if i == 0 else "#67E8F9")
                col.setAlpha(al)
                self._draw_music_note(p, nx, ny, 10.5, col)

        elif self.idle_act == "doze" and t < 6.5:
            # Pure vector rounded "Z z z" letters rising softly (zero font/tofu issues!)
            p.save()
            for i, sz in enumerate((8.0, 11.0, 14.5)):
                zt = ((t * 0.55) - i * 0.28) % 1.2
                if 0.0 <= zt <= 1.0:
                    al = int(235 * math.sin(zt * math.pi))
                    zx = pivot_x + draw_w * 0.24 + zt * 26.0 + i * 8.0
                    zy = head_top_y + draw_h * 0.14 - zt * 44.0
                    col = QColor("#C4B5FD")
                    col.setAlpha(al)
                    pen = QPen(col, max(1.8, sz * 0.20), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    zp = QPainterPath()
                    zp.moveTo(zx - sz * 0.45, zy - sz * 0.45)
                    zp.lineTo(zx + sz * 0.45, zy - sz * 0.45)
                    zp.lineTo(zx - sz * 0.45, zy + sz * 0.45)
                    zp.lineTo(zx + sz * 0.45, zy + sz * 0.45)
                    p.drawPath(zp)
            p.restore()

    def _draw_articulated_sprite(self, p, pm, draw_w, draw_h, walking):
        """
        Smooth, zero-seam cohesive motion!
        When walking, uses a silky 3/4-perspective skip-glide (gentle bounce, subtle
        forward lean toward travel direction, squash-on-land & stretch-on-lift) with
        NO choppy horizontal image slicing seams.
        (If walk_1..walk_4 side-profile frames exist in assets/, plays them natively!)
        """
        sw, sh = pm.width(), pm.height()
        if walking:
            # Support native multi-frame walk cycle assets if dropped into assets/
            walk_frames = [self.sprites[k] for k in ("walk_1", "walk_2", "walk_3", "walk_4") if k in self.sprites]
            if walk_frames:
                idx = int(abs(self.walk_phase) * 0.65) % len(walk_frames)
                fpm = walk_frames[idx]
                fw = fpm.width() * (draw_h / fpm.height())
                p.drawPixmap(QRectF(-fw / 2, -draw_h, fw, draw_h), fpm, QRectF(0, 0, fpm.width(), fpm.height()))
                return

            wp = self.walk_phase
            # Smooth rhythmic skip-hop (never tears the image!)
            s = math.sin(wp)
            hop = -abs(s) * (14.0 if self.retreating else 10.0)
            squash = 1.0 - (1.0 - abs(s)) * 0.045
            stretch = 1.0 + abs(s) * 0.045
            # Slight 3/4 lean into travel direction while smiling toward viewer
            lean = (5.5 if self.retreating else 3.8) + math.cos(wp) * 1.8
            p.save()
            p.translate(0, hop)
            p.rotate(lean)
            p.scale(0.95 * squash, stretch)
            p.drawPixmap(QRectF(-draw_w / 2, -draw_h, draw_w, draw_h), pm, QRectF(0, 0, sw, sh))
            p.restore()
            return

        p.drawPixmap(QRectF(-draw_w / 2, -draw_h, draw_w, draw_h), pm, QRectF(0, 0, sw, sh))

    def paintEvent(self, event):
        pm = self.sprites.get(self.mood) or self.sprites.get("idle")
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        dx, dy, rot, sx, sy = self.cur_pose
        walking = self._is_walking_now()
        # GROUNDED! Zero ghost floating when standing still — boots stay firmly planted on floor!
        idle_breath = 1.0 + math.sin(self.phase * 0.85) * 0.012 if (not walking and self.cur_kf is None) else 1.0

        ratio = self.sprite_h / pm.height()
        draw_w = pm.width() * ratio
        draw_h = self.sprite_h

        pivot_x = self.width() / 2 + dx
        pivot_y = self.height() - self.pad + 6

        # Crisp grounded contact shadow anchored on floor (shrinks & softens only when airborne)
        air_factor = max(0.0, -dy / 45.0)
        shadow_s = max(0.55, 1.0 - air_factor * 0.42)
        shadow_alpha = int(95 * (1.0 - air_factor * 0.48))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(22, 18, 58, shadow_alpha))
        p.drawEllipse(QPointF(pivot_x, pivot_y), draw_w * 0.30 * shadow_s, 7.5 * shadow_s)

        # Expanding starry impact rings on stomp / jump landing
        for gr in self.ground_rings:
            t = gr["life"] / gr["max_life"]
            alpha = int(200 * (1.0 - t))
            col = QColor("#C084FC"); col.setAlpha(alpha)
            p.setPen(QPen(col, 2.0 * (1.0 - t * 0.5)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(pivot_x, pivot_y), gr["rx"] + t * 52.0, gr["ry"] + t * 14.0)

        # Draw Starry Cloud Cushion behind her when seated!
        self._draw_idle_cushion(p, pivot_x, pivot_y, draw_w, draw_h)

        p.save()
        p.translate(pivot_x, pivot_y + dy)
        p.rotate(rot)
        p.scale(sx * self.facing, sy * idle_breath)
        if self.idle_act == "sit" and pm.width() > 300:
            # Preserve un-squished aspect ratio for padded sit_1 / sit_2 frames
            sw_dst = pm.width() * (draw_h / pm.height())
            p.drawPixmap(QRectF(-sw_dst / 2, -draw_h, sw_dst, draw_h), pm, QRectF(0, 0, pm.width(), pm.height()))
        else:
            self._draw_articulated_sprite(p, pm, draw_w, draw_h, walking)
        p.restore()

        # Foreground idle visuals (daydream thought cloud / music notes / Zzz)
        self._draw_idle_foreground_fx(p, pivot_x, pivot_y, draw_w, draw_h)

        # Mini top badge (Pomodoro OR System stats)
        badge_txt = ""
        if self.timer_remaining > 0:
            mm, ss = divmod(self.timer_remaining, 60)
            badge_txt = f"🍅 {mm:02d}:{ss:02d}"
        elif self.config.get("show_sys_pill", False) and self.sys_text:
            badge_txt = self.sys_text
        if badge_txt:
            badge = QRectF(self.width() / 2 - 58, 8, 116, 22)
            p.setBrush(QColor(24, 22, 60, 228))
            p.setPen(QPen(QColor("#A78BFA"), 1.2))
            p.drawRoundedRect(badge, 10, 10)
            p.setPen(QColor("#FDE68A"))
            p.setFont(QFont("Microsoft YaHei UI", 8, QFont.Bold))
            p.drawText(badge, Qt.AlignCenter, badge_txt)

        for pt in self.particles:
            t = pt["life"] / pt["max_life"]
            alpha = int(255 * (1.0 - t) * min(1.0, t * 4.5))
            col = QColor(pt["color"]); col.setAlpha(alpha)
            s = pt["size"] * (1.0 - 0.3 * t)
            if pt["shape"] == "heart": self._draw_heart(p, pt["x"], pt["y"], s, col)
            elif pt["shape"] == "bang":
                p.setPen(col); p.setFont(QFont("Microsoft YaHei UI", int(s * 1.45), QFont.Bold))
                p.drawText(QPointF(pt["x"] - 4, pt["y"] + 4), "!")
            else: self._draw_star(p, pt["x"], pt["y"], s, col)
        p.end()

    # ---------- Feature handlers ----------
    def start_timer(self, mins):
        self.timer_remaining = int(mins) * 60
        self.set_mood("thinking")
        self.say(f"{mins} 分钟倒计时开始啦，我在头顶帮你盯表哦！", 4200, interactive=True)
        self.update()

    def stop_timer(self):
        self.timer_remaining = 0
        self.set_mood("idle")
        self.say("倒计时已停止啦～", 2600, interactive=True)

    def reward_task_done(self, task_text):
        self.add_affection(5)
        self.play_choreo("reach_hug")
        self._spawn_particles("heart_star", 14)
        self.say(f"太棒啦！完成了【{task_text}】，好感度 +5 喵！", 5000, interactive=True)

    def feed(self, food_key):
        nm, gain, h_gain, mood, line = FOODS[food_key]
        self.last_interact = time.time()
        self.memory["feed_count"] = self.memory.get("feed_count", 0) + 1
        self.memory["hunger_val"] = min(100, self.memory.get("hunger_val", 80) + h_gain)
        self.memory["mood_val"] = min(100, self.memory.get("mood_val", 85) + 8)
        self.add_affection(gain)
        self.play_choreo("reach_hug")
        self._spawn_particles("heart_star", 12)
        self.say(line, 4800, interactive=True)
        if self.chat.isVisible():
            self.chat.append_msg("Gemini 娘", f"（收到了{nm}）{line}", "#F0ABFC")

    def draw_fortune(self):
        self.last_interact = time.time()
        today = datetime.date.today().isoformat()
        if self.memory.get("fortune_date") != today:
            t, d = random.choice(FORTUNES)
            self.memory["fortune_date"] = today
            self.memory["fortune_text"] = f"{t}：{d}"
            self.save_memory()
        msg = f"今日星运签：{self.memory['fortune_text']}"
        self.play_choreo("sway_coy")
        self._spawn_particles("star", 10)
        self.say(msg, 7200, interactive=True)

    def say_quote(self):
        q = random.choice(DAILY_QUOTES)
        self.play_choreo("reach_hug")
        self._spawn_particles("heart_star", 8)
        self.say(q, 6000, interactive=True)

    def peek_screen(self):
        self.last_interact = time.time()
        self.memory["screen_peeks"] = self.memory.get("screen_peeks", 0) + 1
        self.save_memory()
        self.set_mood("thinking", 0)
        self.say("凑过来瞄一眼你的屏幕哦…", 3500, speak=False, interactive=True)
        try:
            shot = QGuiApplication.primaryScreen().grabWindow(0).toImage().scaledToWidth(1024, Qt.SmoothTransformation)
            buf = QBuffer(); buf.open(QIODevice.WriteOnly); shot.save(buf, "JPEG", 72)
            img_b64 = base64.b64encode(bytes(buf.data())).decode("ascii")
        except Exception as e:
            self.say(f"截屏失败：{str(e)[:30]}", 3500, interactive=True)
            return
        prompt = "请瞄一眼用户当前的电脑屏幕，用你作为甜美傲娇 Gemini 猫娘女友桌宠的口吻，简短吐槽或鼓励一下（1~2句，只在最开头带一个情绪标签）。"
        threading.Thread(target=lambda: self.bridge.reply_ready.emit(*call_llm(prompt, self.config, self.memory, image_b64=img_b64, use_history=False), False), daemon=True).start()

    def clipboard_ai(self, mode):
        txt = QApplication.clipboard().text().strip()[:1200]
        if not txt:
            self.say("剪贴板是空的呀，先复制一段文字或报错再来点我吧！", 4000, interactive=True)
            return
        prompts = {
            "explain": f"请用简洁通俗的两句话解释这段内容（只在最开头带一个情绪标签）：\n{txt}",
            "debug":   f"请快速指出这段代码/报错最可能的原因和修法（2~3句，只在最开头带一个情绪标签）：\n{txt}",
            "translate": f"请将下面内容自然地进行中英互译（直接给结果，只在最开头带一个情绪标签）：\n{txt}",
        }
        self.set_mood("thinking", 0)
        self.say("正在帮你看剪贴板哦…", 3500, speak=False, interactive=True)
        threading.Thread(target=lambda: self.bridge.reply_ready.emit(*call_llm(prompts[mode], self.config, self.memory, use_history=False), False), daemon=True).start()

    def clear_chat_memory(self):
        self.memory["history"] = []
        self.save_memory()
        self.chat.chat_view.clear()
        self.say("对话记录已清空啦，我们重新开始聊天吧！", 3600, interactive=True)

    def backup_data(self):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        for p in (CONFIG_PATH, MEMORY_PATH):
            if os.path.exists(p):
                shutil.copy2(p, os.path.join(BACKUP_DIR, f"{ts}_{os.path.basename(p)}"))
        self.say(f"配置与养成记忆已备份到 {BACKUP_DIR}！", 4500, interactive=True)

    # ---------- Microphone Voice Input & Hands-Free Continuous Call Mode ----------
    def stop_all_voice_input(self):
        self.recorder.stop(emit_manual=False)
        self.chat.set_mic_ui(False, False, "")

    def toggle_manual_mic(self):
        self.last_interact = time.time()
        # If currently recording manual -> stop & send!
        if self.recorder.is_running and self.recorder.mode == "manual":
            wav = self.recorder.stop_manual_and_get_wav()
            self.chat.set_mic_ui(False, False, "")
            if not wav:
                self.chat.set_mic_ui(False, False, "说话时间太短啦，点🎤多说半秒哦～")
                return
            self._dispatch_voice_wav(wav)
            return

        # Otherwise stop TTS / VAD and start manual recording
        stop_voice()
        ok, msg = self.recorder.start_manual()
        if not ok:
            self.chat.set_mic_ui(False, False, msg, show_perm=True)
            self.say(msg, 5000, speak=False, interactive=True)
            return
        self.set_mood("thinking", 0)
        self.chat.set_mic_ui(True, False, "正在聆听… 说完再点【⏹ 发送】", level=0.1)

    def toggle_vad_voice_mode(self):
        self.last_interact = time.time()
        if self.recorder.is_running and self.recorder.mode == "vad":
            self.recorder.stop(emit_manual=False)
            self.chat.set_mic_ui(False, False, "")
            self.say("已结束连续语音连麦啦～", 3200, interactive=True)
            return

        stop_voice()
        ok, msg = self.recorder.start_vad()
        if not ok:
            self.chat.set_mic_ui(False, False, msg, show_perm=True)
            self.say(msg, 5000, speak=False, interactive=True)
            return
        self.chat.set_mic_ui(False, True, "连麦待命：直接开口说话即可")
        self.say("连续语音连麦开启啦！直接对着麦克风说话就行喵～", 4200, interactive=True)

    def _on_mic_level(self, lvl, hint):
        is_man = (self.recorder.is_running and self.recorder.mode == "manual")
        is_vad = (self.recorder.is_running and self.recorder.mode == "vad")
        if is_man or is_vad:
            self.chat.set_mic_ui(is_man, is_vad, hint, level=lvl)

    def _on_mic_utterance(self, wav_bytes):
        is_vad = (self.recorder.is_running and self.recorder.mode == "vad")
        if not is_vad:
            self.chat.set_mic_ui(False, False, "")
        self._dispatch_voice_wav(wav_bytes)

    def _dispatch_voice_wav(self, wav_bytes):
        if self._voice_processing or not wav_bytes:
            return
        self._voice_processing = True
        self.last_interact = time.time()
        self.set_mood("thinking", 0)
        is_vad = (self.recorder.is_running and self.recorder.mode == "vad")
        self.chat.set_mic_ui(False, is_vad, "正在听辨思考中…")
        self.say("听到了，让本喵想想哦…", 3800, speak=False, interactive=True)

        def _worker():
            transcript, mood, reply, actions = call_llm_voice(wav_bytes, self.config, self.memory)
            self.bridge.voice_reply_ready.emit(transcript, mood, reply, actions)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_voice_reply(self, transcript, mood, reply, actions):
        self._voice_processing = False
        is_vad = (self.recorder.is_running and self.recorder.mode == "vad")
        self.chat.set_mic_ui(False, is_vad, "连麦待命：直接开口说话即可" if is_vad else "")

        if transcript:
            self.chat.append_msg("🎤 你", transcript, "#38BDF8")
            self.memory.setdefault("history", []).append({"role": "user", "content": transcript})
            # Also check local instant command on transcript in case LLM forgot an [ACT:...] tag!
            local_cmd = parse_instant_command(transcript)
            if local_cmd and local_cmd[0] not in (actions or []):
                actions = list(actions or []) + [local_cmd[0]]

        for act in (actions or []):
            self.execute_action(act)

        if reply:
            self.memory.setdefault("history", []).append({"role": "assistant", "content": reply})
            self.memory["history"] = self.memory["history"][-20:]
            self.add_affection(2)
            if not actions:
                cm = {"happy": "reach_hug", "shy": "shy_shrink", "angry": "stomp", "sleepy": "sway_coy"}.get(mood)
                if cm:
                    self.play_choreo(cm)
                else:
                    self.set_mood(mood, 6000)
            self.chat.append_msg("Gemini 娘", reply, "#E9D5FF")
            self.say(reply, 6800, interactive=True)

    def open_toolbox(self, tab=0):
        ToolboxDialog(self, initial_tab=tab).exec()

    def _open_chat(self):
        self.last_interact = time.time()
        self.chat.refresh_status(self.config["provider"], self.memory["affection"])
        if not self.chat.isVisible():
            s = QApplication.primaryScreen().availableGeometry()
            x = self.x() - self.chat.width() - 8
            if x < s.left() + 8: x = self.x() + self.width() + 8
            y = max(s.top() + 8, min(self.y() + self.height() - self.chat.height(), s.bottom() - self.chat.height() - 8))
            self.chat.move(x, y)
            self.chat.show()
        self.chat.raise_(); self.chat.activateWindow(); self.chat.input_box.setFocus()

    def _handle_user_message(self, text):
        self.last_interact = time.time()
        # 1. Record USER turn properly in multi-turn memory!
        self.memory.setdefault("history", []).append({"role": "user", "content": text})
        self.memory["history"] = self.memory["history"][-20:]
        self.save_memory()

        # 2. Fast local command router (executes "给我走" / "回角落" / "跳一下" INSTANTLY!)
        cmd = parse_instant_command(text)
        if cmd is not None:
            action_code, mood, reply = cmd
            self.execute_action(action_code)
            if reply:
                self.memory["history"].append({"role": "assistant", "content": reply})
                self.add_affection(1)
                self.chat.append_msg("Gemini 娘", reply, "#E9D5FF")
                self.say(reply, 5200, interactive=True)
            return

        # 3. Otherwise send full multi-turn context to Gemini with [ACT:...] tool protocol
        self.set_mood("thinking", 0)
        self.say("让本喵想想哦…", 4500, speak=False, interactive=True)
        threading.Thread(
            target=lambda: self.bridge.reply_ready.emit(*call_llm(text, self.config, self.memory), True),
            daemon=True,
        ).start()

    def _on_llm_reply(self, mood, reply, actions, record_history):
        # Always run any [ACT:...] tool actions returned by Gemini!
        for act in (actions or []):
            self.execute_action(act)
        if record_history and reply:
            self.memory.setdefault("history", []).append({"role": "assistant", "content": reply})
            self.memory["history"] = self.memory["history"][-20:]
            self.add_affection(1)
        if not actions:
            cm = {"happy": "reach_hug", "shy": "shy_shrink", "angry": "stomp", "sleepy": "sway_coy"}.get(mood)
            if cm: self.play_choreo(cm)
            else: self.set_mood(mood, 6000)
        if reply:
            self.chat.append_msg("Gemini 娘", reply, "#E9D5FF")
            self.say(reply, 6800, interactive=True)

    def _toggle_opt(self, key, msg_on, msg_off):
        cur = not self.config.get(key, False)
        self.config[key] = cur
        self.save_config()
        if key == "always_on_top":
            self._apply_window_flags(); self.show()
        self.say(msg_on if cur else msg_off, 3400, interactive=True)

    def _set_val(self, key, val, msg=""):
        self.config[key] = val
        self.save_config()
        if key == "opacity":
            self.setWindowOpacity(float(val))
        if msg:
            self.say(msg, 2800, interactive=True)

    def _build_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: #1B1838; color: #F1F5F9; border: 1.5px solid #8B5CF6; border-radius: 10px; padding: 6px; font-family: "Microsoft YaHei UI"; font-size: 9pt; }
            QMenu::item { padding: 6px 18px; border-radius: 6px; }
            QMenu::item:selected { background: rgba(139, 92, 246, 0.55); }
            QMenu::separator { height: 1px; background: rgba(167, 139, 250, 0.3); margin: 4px 8px; }
        """)
        menu.addAction("💬 星光对话  (Ctrl+Alt+G)", self._open_chat)
        menu.addAction("📞 开启语音连麦对话", lambda: (self._open_chat(), self.toggle_vad_voice_mode() if not (self.recorder.is_running and self.recorder.mode == "vad") else None))
        menu.addAction("👀 看屏吐槽  (Ctrl+Alt+S)", self.peek_screen)
        menu.addAction("🧰 星光百宝箱（66项功能中心）", lambda: self.open_toolbox(0))
        menu.addSeparator()

        act_m = menu.addMenu("💃 撒娇动作秀")
        act_m.addAction("跺脚撒娇", lambda: (self.play_choreo("stomp"), self.say("哼！跺脚给你看喵！", interactive=True)))
        act_m.addAction("背手 Wink 晃悠", lambda: (self.play_choreo("sway_coy"), self.say("嘻嘻，人家可爱吗？", interactive=True)))
        act_m.addAction("伸手扑抱", lambda: (self.play_choreo("reach_hug"), self.say("抱抱人家嘛！", interactive=True)))
        act_m.addAction("怕痒扭扭", lambda: (self.play_choreo("tickle_dance"), self.say("哈哈哈好痒！", interactive=True)))

        idle_m = menu.addMenu("🌙 待机小剧场（3套随机）")
        idle_m.addAction("💭 托腮发呆（想小鱼干/星星）", lambda: self.start_idle_act("daydream", interactive=True))
        idle_m.addAction("☁ 坐星云软垫晃小腿", lambda: self.start_idle_act("sit", interactive=True, custom_dur=14.0))
        idle_m.addAction("💤 犯困小鸡啄米打盹", lambda: self.start_idle_act("doze", interactive=True))
        idle_m.addSeparator()
        idle_m.addAction("🎲 随机演一套待机", lambda: self.start_idle_act(None, interactive=True))

        feed_m = menu.addMenu("🍰 投喂美食")
        for k, (nm, g, _, _, _) in FOODS.items():
            feed_m.addAction(f"{nm} (+{g})", lambda _, fk=k: self.feed(fk))

        pos_m = menu.addMenu("📍 角落 / 外观 / 速度")
        pos_m.addAction("右下角", lambda: self.snap_corner("br"))
        pos_m.addAction("左下角", lambda: self.snap_corner("bl"))
        pos_m.addAction("右上角", lambda: self.snap_corner("tr"))
        pos_m.addAction("左上角", lambda: self.snap_corner("tl"))
        pos_m.addSeparator()
        for label, sc in [("迷你", 0.34), ("小号", 0.44), ("中号", 0.54), ("大号", 0.68), ("超大", 0.80)]:
            pos_m.addAction(f"大小：{label}", lambda _, v=sc: self._apply_scale(v))
        pos_m.addSeparator()
        for label, op in [("透明 60%", 0.60), ("透明 80%", 0.80), ("不透明 100%", 1.00)]:
            pos_m.addAction(label, lambda _, v=op: self._set_val("opacity", v))
        pos_m.addSeparator()
        for label, sp in [("漫步：慢悠悠", 2), ("漫步：欢快", 4), ("漫步：飞奔", 7)]:
            pos_m.addAction(label, lambda _, v=sp: self._set_val("wander_speed", v, "换档加速出发咯！"))

        opt_m = menu.addMenu("⚙ 开关设置")
        for key, label, on_m, off_m in [
            ("wander_enabled",      "🐾 自动迈步漫步",      "开始散步咯！", "乖乖停下来～"),
            ("auto_corner_retreat", "↩ 遮挡点击回角落",     "演完自动回角落！", "已关闭自动回角落"),
            ("show_sys_pill",       "💻 显示CPU/内存胶囊",  "已显示状态胶囊", "已隐藏状态胶囊"),
            ("dnd_mode",            "🌙 睡眠勿扰模式",      "安静挂机中…", "恢复元气啦！"),
            ("muted",               "🔇 静音 (Ctrl+Alt+M)", "已静音", "语音已恢复"),
            ("always_on_top",       "📌 窗口置顶",          "已置顶", "已取消置顶"),
        ]:
            a = QAction(label, self, checkable=True)
            a.setChecked(bool(self.config.get(key, False)))
            a.triggered.connect(lambda _, k=key, om=on_m, fm=off_m: self._toggle_opt(k, om, fm))
            opt_m.addAction(a)

        ct_a = QAction("🖱 鼠标穿透模式", self, checkable=True)
        ct_a.setChecked(bool(self.config.get("click_through", False)))
        ct_a.triggered.connect(self.toggle_click_through)
        opt_m.addAction(ct_a)

        st_a = QAction("🚀 开机自启动", self, checkable=True)
        st_a.setChecked(is_startup_enabled())
        st_a.triggered.connect(lambda: (set_startup_enabled(not is_startup_enabled()), self.say("开机自启状态已更新！", interactive=True)))
        opt_m.addAction(st_a)

        menu.addAction("🔊 语音 / 人设 / 气泡主题", lambda: self.open_toolbox(4))
        menu.addAction("🧠 API 与备份", lambda: self.open_toolbox(5))
        menu.addSeparator()
        menu.addAction("🙈 隐藏/老板键 (Ctrl+Alt+H)", self.toggle_boss_hide)
        menu.addAction("👋 退出桌宠", self._quit)
        return menu

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.summon_hotkey()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.cancel_idle_act(reset_timer=True)
            self.drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.drag_moved = False
            self.retreating = False
            self.drag_history = [(time.time(), e.globalPosition().x())]
            self.setCursor(Qt.ClosedHandCursor)
        elif e.button() == Qt.RightButton:
            self._build_menu().exec(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.drag_offset is not None and (e.buttons() & Qt.LeftButton):
            np = e.globalPosition().toPoint() - self.drag_offset
            if (np - self.pos()).manhattanLength() > 5: self.drag_moved = True
            self.move(np)
            self.drag_history.append((time.time(), e.globalPosition().x()))
            self.drag_history = self.drag_history[-10:]
            if self.bubble.isVisible(): self.bubble.follow(self.geometry())
        else:
            self.setCursor(Qt.PointingHandCursor if self._detect_zone(e.position()) else Qt.OpenHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setCursor(Qt.OpenHandCursor)
            self.drag_offset = None
            if self.drag_moved:
                if len(self.drag_history) >= 5:
                    xs = [pt[1] for pt in self.drag_history]
                    dt = max(0.05, self.drag_history[-1][0] - self.drag_history[0][0])
                    if (max(xs) - min(xs)) > 170 and dt < 0.6:
                        self.play_choreo("dizzy_spin")
                        self._spawn_particles("star", 9)
                        self.say("呜哇哇别甩啦，眼睛变成转圈圈了喵！", 4500, interactive=True)
                self.config["pos_x"], self.config["pos_y"] = self.x(), self.y()
                self.save_config()
            else:
                self._trigger_zone(self._detect_zone(e.position()) or "head", e.position())

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._open_chat()

    def _quit(self):
        self.stop_all_voice_input()
        stop_voice()
        if os.name == "nt":
            for hk in (HK_SUMMON, HK_PEEK, HK_HIDE, HK_MUTE):
                try: ctypes.windll.user32.UnregisterHotKey(None, hk)
                except Exception: pass
        self.config["pos_x"], self.config["pos_y"] = self.x(), self.y()
        self.save_config()
        self.tray.hide()
        QApplication.quit()


def main():
    # Single-instance check BEFORE creating QApplication!
    if not acquire_single_instance():
        sock = QLocalSocket()
        sock.connectToServer(IPC_NAME)
        if sock.waitForConnected(400):
            sock.write(b"SUMMON")
            sock.flush()
            sock.waitForBytesWritten(300)
            sock.disconnectFromServer()
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(make_sparkle_icon(64))
    pet = GeminiPet()
    pet.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
