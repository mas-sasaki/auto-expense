"""Pillow で system architecture PNG を生成する。

推奨サイズ 880x495px (ハッカソン応募フォーム推奨)。日本語フォントを検索して使用。
"""

from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

WIDTH = 880
HEIGHT = 495
OUT_PATH = "/workspaces/auto-expense/docs/system-architecture.png"


def _find_jp_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Locate a Japanese-capable TTF font in the container."""
    candidates = [
        "/tmp/fonts/NotoSansJP-regular.ttf",
        "/tmp/fonts/NotoSansJP-Regular.otf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    # nix profile fallback
    for base in ("/nix/store",):
        if os.path.isdir(base):
            for root, _dirs, files in os.walk(base):
                for f in files:
                    if f.endswith((".ttc", ".ttf", ".otf")) and (
                        "NotoSansCJK" in f
                        or "IPAGothic" in f
                        or "Meiryo" in f
                        or "TakaoGothic" in f
                        or "SourceHanSans" in f
                    ):
                        candidates.append(os.path.join(root, f))
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _find_jp_font_bold(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Bold variant if available; fall back to regular."""
    candidates = [
        "/tmp/fonts/NotoSansJP-bold.ttf",
        "/tmp/fonts/NotoSansJP-Bold.otf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto-cjk/NotoSansCJK-Bold.ttc",
    ]
    for base in ("/nix/store",):
        if os.path.isdir(base):
            for root, _dirs, files in os.walk(base):
                for f in files:
                    if f.endswith((".ttc", ".ttf", ".otf")) and (
                        "NotoSansCJK-Bold" in f
                        or "IPAGothic-Bold" in f
                        or "SourceHanSansJP-Bold" in f
                    ):
                        candidates.append(os.path.join(root, f))
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return _find_jp_font(size)


def _text_center(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text((xy[0] - w / 2, xy[1] - h / 2 - bbox[1]), text, font=font, fill=fill)


def _text_left(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
) -> None:
    draw.text(xy, text, font=font, fill=fill)


def _rounded_rect(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float, float, float],
    radius: int,
    fill: str,
    outline: str,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[float, float],
    end: tuple[float, float],
    color: str,
    width: int = 2,
) -> None:
    draw.line([start, end], fill=color, width=width)
    # arrowhead
    import math

    dx, dy = end[0] - start[0], end[1] - start[1]
    ang = math.atan2(dy, dx)
    size = 8
    p1 = (
        end[0] - size * math.cos(ang - math.pi / 7),
        end[1] - size * math.sin(ang - math.pi / 7),
    )
    p2 = (
        end[0] - size * math.cos(ang + math.pi / 7),
        end[1] - size * math.sin(ang + math.pi / 7),
    )
    draw.polygon([end, p1, p2], fill=color)


def main() -> None:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#f7f8fa")
    draw = ImageDraw.Draw(img)

    f_title = _find_jp_font_bold(18)
    f_h1 = _find_jp_font_bold(13)
    f_h2 = _find_jp_font_bold(12)
    f_body = _find_jp_font(11)
    f_small = _find_jp_font(10)
    f_tiny = _find_jp_font(9)

    # Title
    _text_center(draw, (WIDTH / 2, 22), "auto-expense — 自律型経費精算AIエージェント システム構成", f_title, "#202124")

    # --- User (left) ---
    _rounded_rect(draw, (20, 180, 140, 270), 10, "#e8f0fe", "#4285f4", 2)
    _text_center(draw, (80, 208), "ユーザー", f_h1, "#1a73e8")
    _text_center(draw, (80, 230), "ブラウザ", f_body, "#3c4043")
    _text_center(draw, (80, 250), "(領収書アップロード)", f_small, "#5f6368")

    # --- Google Cloud outer box (dashed) ---
    # Pillow doesn't easily draw dashed rounded rects. Use a thin regular border.
    draw.rounded_rectangle((170, 60, 680, 465), radius=14, outline="#dadce0", width=1)
    _text_center(draw, (425, 75), "Google Cloud (auto-expense-501305)", f_body, "#5f6368")

    # --- Cloud Run box ---
    _rounded_rect(draw, (190, 100, 490, 300), 10, "#fef7e0", "#f9ab00", 2)
    _text_center(draw, (340, 118), "Cloud Run", f_h1, "#e37400")
    _text_center(draw, (340, 135), "auto-expense-api-prod", f_small, "#5f6368")

    # Frontend
    _rounded_rect(draw, (205, 152, 335, 212), 6, "#ffffff", "#4285f4", 1)
    _text_center(draw, (270, 170), "Frontend", f_h2, "#1a73e8")
    _text_center(draw, (270, 188), "React + TypeScript", f_small, "#3c4043")
    _text_center(draw, (270, 202), "Tailwind CSS", f_small, "#3c4043")

    # Backend
    _rounded_rect(draw, (345, 152, 475, 212), 6, "#ffffff", "#0f9d58", 1)
    _text_center(draw, (410, 170), "Backend", f_h2, "#137333")
    _text_center(draw, (410, 188), "FastAPI (Python)", f_small, "#3c4043")
    _text_center(draw, (410, 202), "Google ADK", f_small, "#3c4043")

    # Agent
    _rounded_rect(draw, (205, 225, 475, 285), 6, "#f3e8fd", "#a142f4", 1)
    _text_center(draw, (340, 241), "AI Agent (Gemini 3 Flash Preview)", f_h2, "#8430ce")
    _text_center(draw, (340, 258), "経費科目判定 / 日当計算 / タイトル生成", f_tiny, "#3c4043")
    _text_center(draw, (340, 272), "領収書 OCR / Freee API 動的呼出", f_tiny, "#3c4043")

    # --- Vertex AI (Agent Platform) ---
    _rounded_rect(draw, (510, 105, 660, 190), 8, "#f3e8fd", "#a142f4", 2)
    _text_center(draw, (585, 122), "Agent Platform", f_h2, "#8430ce")
    _text_center(draw, (585, 138), "(Vertex AI)", f_small, "#5f6368")
    _text_center(draw, (585, 158), "Gemini 3 Flash", f_body, "#3c4043")
    _text_center(draw, (585, 174), "LLM 推論", f_body, "#3c4043")

    # --- Firestore ---
    _rounded_rect(draw, (510, 200, 660, 270), 8, "#fff8e1", "#f9ab00", 2)
    _text_center(draw, (585, 217), "Cloud Firestore", f_h2, "#e37400")
    _text_center(draw, (585, 235), "Job / Token / Session", f_small, "#3c4043")
    _text_center(draw, (585, 250), "Staging 画像 (Blob)", f_small, "#3c4043")

    # --- Cloud Storage ---
    _rounded_rect(draw, (510, 280, 660, 345), 8, "#e6f4ea", "#0f9d58", 2)
    _text_center(draw, (585, 297), "Cloud Storage", f_h2, "#137333")
    _text_center(draw, (585, 315), "社内規約 (Markdown)", f_small, "#3c4043")
    _text_center(draw, (585, 329), "動的注入", f_small, "#3c4043")

    # --- Secret Manager ---
    _rounded_rect(draw, (510, 355, 660, 415), 8, "#fce8e6", "#d93025", 2)
    _text_center(draw, (585, 372), "Secret Manager", f_h2, "#c5221f")
    _text_center(draw, (585, 390), "Freee client_id/secret", f_small, "#3c4043")

    # --- Freee API (external, right) ---
    _rounded_rect(draw, (710, 180, 860, 320), 10, "#fdecec", "#d93025", 2)
    _text_center(draw, (785, 200), "Freee API", f_h1, "#c5221f")
    _text_center(draw, (785, 217), "(外部 SaaS)", f_small, "#5f6368")
    draw.line((725, 232, 845, 232), fill="#d93025", width=1)
    _text_center(draw, (785, 246), "OAuth 2.0", f_small, "#3c4043")
    _text_center(draw, (785, 261), "/api/1/receipts", f_small, "#3c4043")
    _text_center(draw, (785, 276), "/api/1/expense_applications", f_small, "#3c4043")
    _text_center(draw, (785, 291), "経費科目テンプレート", f_small, "#3c4043")
    _text_center(draw, (785, 306), "部門・税区分マスタ", f_small, "#3c4043")

    # --- Arrows ---
    _arrow(draw, (140, 225), (188, 200), "#5f6368")
    _text_center(draw, (164, 195), "HTTPS", f_small, "#5f6368")

    _arrow(draw, (475, 240), (510, 180), "#a142f4")  # Agent -> Vertex AI
    _arrow(draw, (475, 200), (510, 220), "#f9ab00")  # Backend -> Firestore
    _arrow(draw, (475, 270), (510, 300), "#0f9d58")  # Agent -> GCS (rules)

    # Backend -> Freee (Vertex AI と Firestore を避けるため上をぐるっと迂回)
    freee_pts = [(490, 145), (490, 92), (700, 92), (700, 195)]
    for i in range(len(freee_pts) - 1):
        draw.line([freee_pts[i], freee_pts[i + 1]], fill="#d93025", width=3)
    # arrowhead at end
    import math

    ex, ey = freee_pts[-1]
    sx, sy = freee_pts[-2]
    ang = math.atan2(ey - sy, ex - sx)
    size = 8
    p1 = (ex - size * math.cos(ang - math.pi / 7), ey - size * math.sin(ang - math.pi / 7))
    p2 = (ex - size * math.cos(ang + math.pi / 7), ey - size * math.sin(ang + math.pi / 7))
    draw.polygon([(ex, ey), p1, p2], fill="#d93025")
    _text_center(draw, (585, 82), "経費申請 / 証憑登録", f_small, "#c5221f")

    # --- Bottom callout boxes ---
    _rounded_rect(draw, (20, 380, 140, 465), 8, "#ffffff", "#dadce0", 1)
    _text_center(draw, (80, 398), "主な処理フロー", f_small, "#3c4043")
    _text_left(draw, (30, 416), "1. 領収書アップロード", f_tiny, "#3c4043")
    _text_left(draw, (30, 430), "2. Gemini で OCR", f_tiny, "#3c4043")
    _text_left(draw, (30, 444), "3. 社内規約参照", f_tiny, "#3c4043")
    _text_left(draw, (30, 458), "4. Freee 登録", f_tiny, "#3c4043")

    _rounded_rect(draw, (150, 380, 370, 465), 8, "#ffffff", "#dadce0", 1)
    _text_center(draw, (260, 398), "設計原則", f_small, "#3c4043")
    _text_left(draw, (160, 416), "• ハードコード禁止 (規約は GCS)", f_tiny, "#3c4043")
    _text_left(draw, (160, 430), "• Freee OpenAPI 動的解釈", f_tiny, "#3c4043")
    _text_left(draw, (160, 444), "• Prompt Injection 対策", f_tiny, "#3c4043")
    _text_left(draw, (160, 458), "• 呼出 API ホワイトリスト", f_tiny, "#3c4043")

    _rounded_rect(draw, (380, 380, 680, 465), 8, "#ffffff", "#dadce0", 1)
    _text_center(draw, (530, 398), "堅牢化・特徴", f_small, "#3c4043")
    _text_left(draw, (390, 416), "• Firestore-backed Session (スケールアウト対応)", f_tiny, "#3c4043")
    _text_left(draw, (390, 430), "• 指数バックオフ retry (429 / 5xx)", f_tiny, "#3c4043")
    _text_left(draw, (390, 444), "• 証憑 → 経費申請 のアトミック処理 (ロールバック)", f_tiny, "#3c4043")
    _text_left(draw, (390, 458), "• PDF / 画像 / 和暦・2桁年号 の日付解釈", f_tiny, "#3c4043")

    img.save(OUT_PATH, "PNG")
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
    sys.exit(0)
