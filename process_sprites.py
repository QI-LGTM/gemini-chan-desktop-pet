import os
import sys
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

def remove_green_screen(in_path, out_path, target_height=512):
    """Clean chroma-key green (#00FF00) removal with despill and edge feathering."""
    img = Image.open(in_path).convert("RGBA")
    arr = np.array(img, dtype=np.float32)

    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]

    # Sample corner background color to handle slight shade variations
    h, w = r.shape
    corners = np.concatenate([
        arr[:12, :12, :3].reshape(-1, 3),
        arr[:12, -12:, :3].reshape(-1, 3),
        arr[-12:, :12, :3].reshape(-1, 3),
        arr[-12:, -12:, :3].reshape(-1, 3),
    ], axis=0)
    bg = np.median(corners, axis=0)
    br, bg_g, bb = bg[0], bg[1], bg[2]

    # Detect if background is green-dominant chroma key or near-white/gray
    is_green_bg = (bg_g > br + 40) and (bg_g > bb + 40)

    if is_green_bg:
        # Remove ALL chroma-key green pockets globally (including enclosed gaps between hair & arms)
        # Safe because Gemini-chan's palette is blue/violet/cyan/pink/navy/white with zero neon green.
        green_excess = g - np.maximum(r, b)
        dist_bg = np.sqrt((r - br) ** 2 + (g - bg_g) ** 2 + (b - bb) ** 2)
        # Also catch slightly darker shadowed green inside hair loops
        pure_green_key = (green_excess > 28) | ((dist_bg < 95) & (g > r + 15) & (g > b + 15))
        outside_bg = pure_green_key

        # Soft alpha matte near background transition (2px anti-aliased edge)
        dilated = ndimage.binary_dilation(outside_bg, iterations=2)
        edge_band = dilated & (~outside_bg)

        alpha = np.where(outside_bg, 0.0, 255.0)
        edge_alpha = np.clip((1.0 - (green_excess - 8.0) / 55.0), 0.0, 1.0) * 255.0
        alpha = np.where(edge_band & (green_excess > 8.0), np.minimum(alpha, edge_alpha), alpha)

        # Despill any residual green bounce near edges
        spill_band = ndimage.binary_dilation(outside_bg, iterations=4)
        max_rb = np.maximum(r, b)
        spill = np.maximum(0.0, g - max_rb)
        g_clean = np.where(spill_band, g - spill * 0.92, g)
        arr[:, :, 1] = np.clip(g_clean, 0, 255)
        arr[:, :, 3] = np.clip(alpha, 0, 255)
    else:
        # Fallback: border-connected near-background color removal
        dist_bg = np.sqrt((r - br) ** 2 + (g - bg_g) ** 2 + (b - bb) ** 2)
        bg_candidate = dist_bg < 36
        labeled, _ = ndimage.label(bg_candidate)
        border_labels = np.unique(np.concatenate([
            labeled[0, :], labeled[-1, :], labeled[:, 0], labeled[:, -1]
        ]))
        border_labels = border_labels[border_labels > 0]
        outside_bg = np.isin(labeled, border_labels)
        alpha = np.where(outside_bg, 0.0, 255.0)
        edge_band = ndimage.binary_dilation(outside_bg, iterations=2) & (~outside_bg)
        alpha = np.where(edge_band, np.clip((dist_bg - 15.0) / 35.0, 0.0, 1.0) * 255.0, alpha)
        arr[:, :, 3] = alpha

    # Clean tiny disconnected orphan dust specks (< 150 pixels)
    fg = arr[:, :, 3] > 20
    lbl, num = ndimage.label(fg)
    if num > 1:
        sizes = ndimage.sum(fg, lbl, range(1, num + 1))
        for i, sz in enumerate(sizes, start=1):
            if sz < 150:
                arr[:, :, 3][lbl == i] = 0

    out = Image.fromarray(arr.astype(np.uint8), "RGBA")

    # Tight crop with small padding
    bbox = out.getbbox()
    if bbox:
        pad = 16
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(out.width, bbox[2] + pad)
        y1 = min(out.height, bbox[3] + pad)
        out = out.crop((x0, y0, x1, y1))

    # Resize cleanly to uniform target height
    if target_height and out.height > 0:
        ratio = target_height / out.height
        new_w = max(1, int(round(out.width * ratio)))
        out = out.resize((new_w, target_height), Image.Resampling.LANCZOS)

    # Slightly soften alpha edge once to eliminate jaggies
    alpha_ch = out.split()[3]
    out.putalpha(alpha_ch)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path, "PNG")
    print(f"[OK] {os.path.basename(in_path)} -> {out_path} ({out.width}x{out.height}, green_bg={is_green_bg})")

if __name__ == "__main__":
    raw_dir = sys.argv[1]
    out_dir = sys.argv[2]
    for name in ["idle", "happy", "shy", "angry", "thinking", "sleepy", "stomp", "reach", "sway"]:
        for ext in [".png", ".jpg", ".jpeg", ".webp"]:
            p = os.path.join(raw_dir, name + ext)
            if os.path.exists(p):
                remove_green_screen(p, os.path.join(out_dir, name + ".png"), target_height=680)
                break
