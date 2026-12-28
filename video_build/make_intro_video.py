import os
import math
import wave
import random
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import imageio_ffmpeg

W, H = 1080, 1920
FPS = 30
SEG_SEC = 10.0
FRAMES = int(FPS * SEG_SEC)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(BASE, "assets")
BUILD = os.path.join(BASE, "video_build")
DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
os.makedirs(BUILD, exist_ok=True)


def pick_font(size, bold=True):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\Dengb.ttf",
        r"C:\Windows\Fonts\msyh.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


FONT_TITLE = pick_font(68, True)
FONT_SUBTITLE = pick_font(44, True)
FONT_BIG = pick_font(82, True)
FONT_BADGE = pick_font(34, True)
FONT_TAG = pick_font(28, True)
FONT_SMALL = pick_font(26, False)


def load_sprite(name, target_h=1020):
    p = os.path.join(ASSETS, f"{name}.png")
    im = Image.open(p).convert("RGBA")
    r = target_h / im.height
    return im.resize((int(round(im.width * r)), target_h), Image.Resampling.LANCZOS)


SPRITES = {
    k: load_sprite(k, 1020 if not k.startswith("walk_") else 1040)
    for k in ("idle", "happy", "shy", "angry", "thinking", "sleepy", "stomp", "sway", "walk_1", "walk_2", "walk_3", "walk_4")
}

# Pre-build rich gradient base RGB array (super fast per-frame compositing!)
yy = np.linspace(0.0, 1.0, H)[:, None]
xx = np.linspace(0.0, 1.0, W)[None, :]
bg_r = np.clip(14 + 34 * yy + 22 * (yy ** 2) + 12 * np.sin(xx * math.pi), 0, 255)
bg_g = np.clip(18 + 14 * yy + 8 * np.sin(xx * math.pi), 0, 255)
bg_b = np.clip(48 + 56 * yy + 18 * np.cos(xx * math.pi * 0.8), 0, 255)
BASE_BG = np.stack([bg_r, bg_g, bg_b], axis=2).astype(np.uint8)

# Pre-generate drifting stars & bokeh particles
rng = random.Random(20261229)
STARS = [
    (rng.uniform(0, W), rng.uniform(0, H), rng.uniform(6, 22), rng.uniform(0.3, 1.2), rng.uniform(0, 6.28),
     rng.choice([(147, 197, 253), (196, 181, 253), (249, 168, 212), (103, 232, 249), (254, 240, 138)]))
    for _ in range(42)
]
BOKEH = [
    (rng.uniform(60, W - 60), rng.uniform(120, H - 200), rng.uniform(110, 240), rng.uniform(0, 6.28),
     rng.choice([(59, 130, 246, 40), (139, 92, 246, 42), (236, 72, 153, 30), (6, 182, 212, 32)]))
    for _ in range(7)
]


def draw_four_point_star(draw, cx, cy, r, fill):
    pts = []
    for i in range(8):
        ang = i * math.pi / 4.0 - math.pi / 2.0
        rad = r if i % 2 == 0 else r * 0.28
        pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
    draw.polygon(pts, fill=fill)


def draw_heart(draw, cx, cy, s, fill):
    pts = []
    for i in range(24):
        t = i / 24.0 * math.pi * 2.0
        x = 16 * (math.sin(t) ** 3)
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * s / 16.0, cy + y * s / 16.0))
    draw.polygon(pts, fill=fill)


def ease_out_back(t):
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * ((t - 1) ** 3) + c1 * ((t - 1) ** 2)


def ease_out_cubic(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def draw_pill(draw, cx, cy, text, font, bg_rgba, border_rgba, text_rgba=(255, 255, 255, 255), pad_x=34, pad_y=16):
    bb = draw.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x0, y0 = cx - tw // 2 - pad_x, cy - th // 2 - pad_y
    x1, y1 = cx + tw // 2 + pad_x, cy + th // 2 + pad_y
    draw.rounded_rectangle([x0, y0, x1, y1], radius=(y1 - y0) // 2, fill=bg_rgba, outline=border_rgba, width=3)
    draw.text((cx - tw // 2, cy - th // 2 - bb[1] // 2), text, font=font, fill=text_rgba)


def draw_centered_text(draw, cx, cy, text, font, fill, stroke_fill=(35, 20, 72, 230), stroke_w=5):
    bb = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.text((cx - tw // 2, cy - th // 2), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def make_bg_frame(t_global):
    canvas = Image.fromarray(BASE_BG, "RGB").convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Soft drifting nebula bokeh orbs
    for bx, by, br, ph, col in BOKEH:
        ox = bx + math.sin(t_global * 0.45 + ph) * 38
        oy = by + math.cos(t_global * 0.35 + ph) * 28
        od.ellipse([ox - br, oy - br, ox + br, oy + br], fill=col)

    # Twinkling Gemini 4-point stars
    for sx, sy, sr, spd, ph, col in STARS:
        tw = 0.45 + 0.55 * abs(math.sin(t_global * spd * 1.8 + ph))
        yy_s = (sy - t_global * spd * 18.0) % H
        draw_four_point_star(od, sx, yy_s, sr * tw, (*col, int(215 * tw)))

    # Rotating magic-circle halo behind Gemini-chan
    hcx, hcy = W // 2, 1020
    hr = 390
    od.ellipse([hcx - hr, hcy - hr, hcx + hr, hcy + hr], outline=(167, 139, 250, 85), width=4)
    od.ellipse([hcx - hr + 28, hcy - hr + 28, hcx + hr - 28, hcy + hr - 28], outline=(96, 165, 250, 65), width=2)
    for i in range(6):
        ang = t_global * 0.5 + i * math.pi / 3.0
        px = hcx + math.cos(ang) * hr
        py = hcy + math.sin(ang) * hr
        draw_four_point_star(od, px, py, 16, (249, 168, 212, 185))

    # Glossy stage floor line & subtle horizon glow
    floor_y = 1525
    od.rectangle([0, floor_y, W, H], fill=(18, 16, 44, 110))
    od.line([(0, floor_y), (W, floor_y)], fill=(139, 92, 246, 150), width=3)

    # Subtle top bar (zero tofu boxes!)
    draw_pill(od, W // 2, 118, "GEMINI 娘 · 桌面星光伙伴 v4.0", FONT_TAG,
              (26, 22, 64, 210), (167, 139, 250, 200), (224, 231, 255, 255), pad_x=48, pad_y=14)
    draw_four_point_star(od, 240, 118, 13, (196, 181, 253, 240))
    draw_four_point_star(od, W - 240, 118, 13, (249, 168, 212, 240))

    return Image.alpha_composite(canvas, overlay)


def paste_sprite(canvas, sp, cx, foot_y, scale=1.0, rot=0.0, flip=False, ground_ring=0.0):
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # Ground contact shadow
    od.ellipse([cx - 140 * scale, foot_y - 22, cx + 140 * scale, foot_y + 20], fill=(14, 10, 40, 120))
    if ground_ring > 0.0:
        t = ground_ring
        al = int(220 * (1.0 - t))
        od.ellipse([cx - 110 - t * 180, foot_y - 18 - t * 32, cx + 110 + t * 180, foot_y + 18 + t * 32],
                   outline=(196, 181, 253, al), width=5)

    img = sp.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip else sp
    if abs(scale - 1.0) > 0.005:
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    if abs(rot) > 0.2:
        img = img.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)

    px = int(cx - img.width // 2)
    py = int(foot_y - img.height)
    overlay.alpha_composite(img, (px, py))
    return Image.alpha_composite(canvas, overlay)


def add_confetti(draw, t, cx, cy, count=14, hearts=True, seed=7):
    rr = random.Random(seed)
    cols = [(244, 114, 182), (96, 165, 250), (192, 132, 252), (103, 232, 249), (253, 224, 71)]
    for i in range(count):
        ang = rr.uniform(0, math.pi * 2)
        # Push burst outward past face/head radius so her smiling face is NEVER blocked!
        base_r = rr.uniform(220, 330)
        spd = rr.uniform(110, 230)
        sz = rr.uniform(14, 26)
        lt = (t * 0.95 + rr.uniform(0, 0.35)) % 1.4
        al = int(235 * max(0.0, 1.0 - lt / 1.4))
        x = cx + math.cos(ang) * (base_r + spd * lt)
        y = cy + math.sin(ang) * (base_r * 0.72 + spd * lt * 0.55) - 60 * lt
        col = (*rr.choice(cols), al)
        if hearts and i % 2 == 0:
            draw_heart(draw, x, y, sz, col)
        else:
            draw_four_point_star(draw, x, y, sz * 0.9, col)


def draw_subtitle(draw, text):
    if not text:
        return
    cy = 1715
    bb = draw.textbbox((0, 0), text, font=FONT_SUBTITLE)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = 44, 22
    draw.rounded_rectangle([W // 2 - tw // 2 - pad_x, cy - th // 2 - pad_y,
                            W // 2 + tw // 2 + pad_x, cy + th // 2 + pad_y],
                           radius=34, fill=(20, 16, 48, 228), outline=(167, 139, 250, 210), width=3)
    draw.text((W // 2 - tw // 2, cy - th // 2 - bb[1] // 2), text, font=FONT_SUBTITLE, fill=(255, 255, 255, 255))


def render_part1_frame(t):
    frame = make_bg_frame(t)
    floor_y = 1525

    if t < 2.5:
        u = ease_out_back(min(1.0, t / 0.55))
        breath = 1.0 + math.sin(t * 4.5) * 0.015
        sp = SPRITES["happy" if t > 0.7 else "idle"]
        od_bg = ImageDraw.Draw(frame)
        add_confetti(od_bg, t, W // 2, 920, count=16, hearts=True, seed=11)
        frame = paste_sprite(frame, sp, W // 2, floor_y, scale=0.92 * u * breath, rot=math.sin(t * 2.8) * 2.2)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 290, "嗨！我是 Gemini 娘", FONT_BIG, (254, 249, 195, 255))
        draw_pill(od, W // 2, 415, "住进你电脑桌面的星光猫娘", FONT_BADGE,
                  (49, 28, 96, 220), (244, 114, 182, 220))
        draw_four_point_star(od, 240, 415, 14, (253, 224, 71, 240))
        draw_four_point_star(od, W - 240, 415, 14, (103, 232, 249, 240))
        draw_subtitle(od, "嗨！我是住进你电脑里的 Gemini 娘喵！")
    elif t < 4.8:
        lt = t - 2.5
        sp = SPRITES["sway" if lt < 1.25 else "shy"]
        rot = math.sin(lt * 5.2) * 5.0
        od_bg = ImageDraw.Draw(frame)
        add_confetti(od_bg, lt, W // 2, 900, count=12, hearts=True, seed=22)
        frame = paste_sprite(frame, sp, W // 2, floor_y, scale=0.98, rot=rot)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 290, "7 大分部位专属反应", FONT_TITLE, (196, 181, 253, 255))
        draw_pill(od, W // 2, 410, "摸猫耳 · 开心呼噜 · 害羞撒娇", FONT_BADGE,
                  (42, 24, 84, 230), (244, 114, 182, 220))
        draw_subtitle(od, "摸猫耳会害羞，背手眨眼超粘人～")
    elif t < 7.0:
        lt = t - 4.8
        stomp_hop = -abs(math.sin(lt * 6.5)) * 22 if lt < 0.8 else 0
        ring = ((lt - 0.25) / 0.55) if 0.25 <= lt <= 0.8 else (
               ((lt - 0.75) / 0.55) if 0.75 <= lt <= 1.3 else 0.0)
        sp = SPRITES["stomp" if (lt % 1.0) < 0.6 else "angry"]
        frame = paste_sprite(frame, sp, W // 2, floor_y + stomp_hop, scale=0.98,
                             rot=math.sin(lt * 8.0) * 3.5, ground_ring=ring)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 290, "傲娇炸毛 · 抬脚跺脚", FONT_TITLE, (251, 146, 60, 255))
        draw_pill(od, W // 2, 410, "踩靴子 / 拽尾巴 · 跺脚抗议！", FONT_BADGE,
                  (76, 24, 52, 230), (251, 113, 133, 230))
        draw_subtitle(od, "踩靴子会鼓腮跺脚抗议哦！")
    else:
        lt = t - 7.0
        u = lt / 3.0
        cx = 260 + 560 * (0.5 - 0.5 * math.cos(u * math.pi * 1.15))
        flip = math.sin(u * math.pi * 1.15) < 0
        widx = (int(lt * 7.5) % 4) + 1
        sp = SPRITES[f"walk_{widx}"]
        frame = paste_sprite(frame, sp, cx, floor_y, scale=0.95, flip=flip)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 290, "真 · 4 帧无缝迈步巡逻", FONT_TITLE, (103, 232, 249, 255))
        draw_pill(od, W // 2, 410, "沿任务栏欢快漫步 · 点击自动回角", FONT_BADGE,
                  (16, 42, 74, 230), (56, 189, 248, 225))
        draw_subtitle(od, "还会自己迈步巡逻桌面哦！下段更精彩 →")

    # Smooth fade in/out for seamless concatenation
    if t < 0.2:
        frame = Image.blend(Image.new("RGBA", (W, H), (14, 18, 48, 255)), frame, t / 0.2)
    return frame.convert("RGB")


def render_part2_frame(t):
    frame = make_bg_frame(t + 10.0)
    floor_y = 1525

    if t < 2.8:
        # Scene 1: Real Gemini AI Brain + Action Calling!
        sp = SPRITES["thinking" if t < 1.2 else "happy"]
        frame = paste_sprite(frame, sp, W // 2, floor_y, scale=0.94, rot=math.sin(t * 2.5) * 2.0)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 275, "接入真实 Gemini 大脑", FONT_TITLE, (147, 197, 253, 255))
        # Glass chat card
        od.rounded_rectangle([120, 355, W - 120, 520], radius=28, fill=(22, 20, 58, 230), outline=(96, 165, 250, 220), width=3)
        od.text((165, 382), "你：给我走！顺便看下屏幕～", font=FONT_BADGE, fill=(103, 232, 249, 255))
        od.text((165, 444), "Gemini 娘：好咧！立刻出发喵！", font=FONT_BADGE, fill=(244, 180, 255, 255))
        draw_subtitle(od, "接上真实 Gemini 大脑，能听懂指令！")
    elif t < 5.3:
        lt = t - 2.8
        sp = SPRITES["shy" if lt < 1.2 else "sway"]
        frame = paste_sprite(frame, sp, W // 2, floor_y, scale=0.96, rot=math.sin(lt * 3.8) * 3.2)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 275, "看屏吐槽 · 甜妹语音", FONT_TITLE, (249, 168, 212, 255))
        draw_pill(od, 300, 425, "多模态看屏吐槽", FONT_BADGE, (42, 24, 84, 230), (96, 165, 250, 220), pad_x=30, pad_y=14)
        draw_pill(od, 775, 425, "微软甜妹神经音", FONT_BADGE, (66, 24, 72, 230), (244, 114, 182, 220), pad_x=30, pad_y=14)
        draw_pill(od, W // 2, 520, "Ctrl+Alt+G 一键唤醒 · 开机自启", FONT_TAG, (24, 34, 72, 230), (103, 232, 249, 210), pad_x=34, pad_y=12)
        draw_subtitle(od, "能看屏吐槽，还有超甜神经网络语音！")
    elif t < 7.8:
        lt = t - 5.3
        sp = SPRITES["happy"]
        frame = paste_sprite(frame, sp, W // 2, floor_y, scale=0.92, rot=math.sin(lt * 4.5) * 2.5)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 265, "66 项星光百宝箱", FONT_TITLE, (253, 224, 71, 255))
        draw_four_point_star(od, 220, 265, 20, (253, 224, 71, 245))
        draw_four_point_star(od, W - 220, 265, 20, (196, 181, 253, 245))
        pills = [
            (285, 385, "番茄专注钟"), (795, 385, "今日星运签"),
            (285, 475, "猜拳小游戏"), (795, 475, "剪贴板 AI"),
            (285, 565, "待办与便签"), (795, 565, "CPU 监控"),
        ]
        for i, (px, py, txt) in enumerate(pills):
            if lt >= i * 0.14:
                draw_pill(od, px, py, txt, FONT_BADGE, (28, 24, 68, 232), (167, 139, 250, 215), pad_x=38, pad_y=14)
        draw_subtitle(od, "番茄钟、猜拳和六十六项百宝箱全都有！")
    else:
        lt = t - 7.8
        zoom = 0.96 + 0.08 * ease_out_cubic(min(1.0, lt / 0.8))
        od_bg = ImageDraw.Draw(frame)
        add_confetti(od_bg, lt, W // 2, 920, count=18, hearts=True, seed=99)
        frame = paste_sprite(frame, SPRITES["happy"], W // 2, floor_y, scale=zoom)
        od = ImageDraw.Draw(frame)
        draw_centered_text(od, W // 2, 295, "快来把我领回家喵", FONT_BIG, (254, 240, 138, 255))
        draw_four_point_star(od, 150, 295, 22, (249, 168, 212, 245))
        draw_four_point_star(od, W - 150, 295, 22, (103, 232, 249, 245))
        draw_pill(od, W // 2, 435, "Gemini 娘桌面伙伴 · Python / PySide6 打造", FONT_BADGE,
                  (49, 28, 96, 232), (244, 114, 182, 230), pad_x=38, pad_y=14)
        draw_subtitle(od, "快来把我领回家吧～")

    if t > 9.6:
        fade = (10.0 - t) / 0.4
        frame = Image.blend(Image.new("RGBA", (W, H), (14, 18, 48, 255)), frame, max(0.0, fade))
    return frame.convert("RGB")


def make_bgm_wav(out_path, duration=10.0, offset=0.0, sr=44100):
    """Synthesize a soft kawaii starry music-box arpeggio BGM (copyright-free!)."""
    n = int(duration * sr)
    t = np.arange(n, dtype=np.float32) / sr + offset
    # Pentatonic cute progression (C5, E5, G5, A5, B5, D6, G5, E5...)
    notes = [523.25, 659.25, 783.99, 987.77, 880.00, 783.99, 659.25, 587.33]
    sig = np.zeros(n, dtype=np.float32)
    step = 0.25  # 120 BPM eighth notes
    for i in range(int(duration / step)):
        f = notes[(i + int(offset * 4)) % len(notes)]
        s0 = int(i * step * sr)
        ln = min(int(0.45 * sr), n - s0)
        if ln <= 0:
            break
        lt = np.arange(ln, dtype=np.float32) / sr
        env = np.exp(-lt * 6.2) * (1.0 - np.exp(-lt * 160.0))
        sig[s0:s0 + ln] += env * (np.sin(2 * math.pi * f * lt) * 0.7 + np.sin(4 * math.pi * f * lt) * 0.22)
    # Soft warm chord pad
    pad_freqs = [261.63, 329.63, 392.00]
    pad = sum(np.sin(2 * math.pi * pf * t) for pf in pad_freqs) * 0.045
    mix = np.clip((sig * 0.14 + pad) * 0.85, -0.95, 0.95)
    pcm = (mix * 32767.0).astype(np.int16)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def encode_segment(name, render_fn, voice_mp3, bgm_wav, out_mp4, preview_t):
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    # Save a preview PNG at key moment for visual inspection
    prev_png = os.path.join(BUILD, f"preview_{name}.png")
    render_fn(preview_t).save(prev_png)

    cmd = [
        ff, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
        "-i", voice_mp3,
        "-i", bgm_wav,
        "-filter_complex",
        "[1:a]adelay=250|250,volume=1.15[v];[2:a]volume=0.45[m];[v][m]amix=inputs=2:duration=longest:dropout_transition=0,apad=whole_dur=10[a]",
        "-map", "0:v", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", "10",
        "-movflags", "+faststart",
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    for fi in range(FRAMES):
        fr = render_fn(fi / FPS)
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {name}: {err[-600:]}")
    print(f"[OK] {out_mp4} ({os.path.getsize(out_mp4) / 1024 / 1024:.2f} MB)")


def main():
    bgm1 = os.path.join(BUILD, "bgm1.wav")
    bgm2 = os.path.join(BUILD, "bgm2.wav")
    make_bgm_wav(bgm1, 10.0, 0.0)
    make_bgm_wav(bgm2, 10.0, 10.0)

    out1 = os.path.join(DESKTOP, "Gemini娘介绍视频_第1段_10s.mp4")
    out2 = os.path.join(DESKTOP, "Gemini娘介绍视频_第2段_10s.mp4")
    out_full = os.path.join(DESKTOP, "Gemini娘介绍视频_完整版_20s.mp4")

    encode_segment("part1", render_part1_frame, os.path.join(BUILD, "part1.mp3"), bgm1, out1, 1.4)
    encode_segment("part2", render_part2_frame, os.path.join(BUILD, "part2.mp3"), bgm2, out2, 6.6)

    # Concatenate into seamless 20s full video!
    list_txt = os.path.join(BUILD, "concat.txt")
    with open(list_txt, "w", encoding="utf-8") as f:
        f.write(f"file '{out1}'\nfile '{out2}'\n")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-c", "copy", "-movflags", "+faststart", out_full],
                   check=True, stderr=subprocess.PIPE)
    print(f"[OK] {out_full} ({os.path.getsize(out_full) / 1024 / 1024:.2f} MB)")


if __name__ == "__main__":
    main()
