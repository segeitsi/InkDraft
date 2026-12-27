from dataclasses import dataclass
import argparse
import math
import os
import re
from functools import lru_cache
from pathlib import Path
import random
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont

# ====== ВСТАВЛЯЙ ЛЮБОЙ ТЕКСТ ВОТ СЮДА МЕЖДУ ТРОЙНЫМИ КАВЫЧКАМИ ======
TEXT = """фасонная пряжа фп п получ путем смешения по цвету и качву вн а также п изготовл по особой технологии напр лентовидная п н которой не спрядены а связаны или сотканы для получения фп натуральные вна часто смешивают с синтетическими внами или металлизированными н

фп отличается от обычной цветовыми структурными и др внешними или функциональными признаками в составе в различных пропорциях могут сочетаться шерсть хлопок акрил вискоза кашемир ангора альпака мохер шелк лен лайкра и тд

назначение фп используется не только ради внешних этов но и для придания ткани таких свв как мягкость объемность комфортность жатость при применении фп в виде просновок в сочетании с обычной кп на повти ткани получаются рельефные полосы и клетки с цветными или структурными этами далеко не все виды фп требуют спец обя для прва многих видов достаточно модернизации обычного прядильного и крутильного обя"""

PAGE_WIDTH = 1654
MARGIN_X = 80
MARGIN_Y = 80
CELL_STEP = 45
GLOBAL_SCALE = 0.85       # единый масштаб для всех букв
LETTER_SPACING = -2       # расстояние между буквами (от -5 до +2)
SPACE_WIDTH = 30          # ширина пробела между словами

LOWER_CHARS = list("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")


SAMPLE_CHARS = LOWER_CHARS + [ch.upper() for ch in LOWER_CHARS]


def extract_from_green_boxes(img_path, chars, *, template=False):
    img = cv2.imdecode(np.fromfile(img_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Не найден файл {img_path}!")

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    lower_green = np.array([35, 50, 50])
    upper_green = np.array([85, 255, 255])
    green_mask = cv2.inRange(hsv, lower_green, upper_green)

    contours, _ = cv2.findContours(green_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes = []
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w > 30 and h > 25:
            boxes.append((x, y, w, h))

    boxes.sort(key=lambda b: b[1])
    rows = []
    for b in boxes:
        if not rows or abs(b[1] - rows[-1][0][1]) > b[3] * 0.5:
            rows.append([b])
        else:
            rows[-1].append(b)
    for r in rows:
        r.sort(key=lambda b: b[0])

    if template and (len(rows) != len(chars) or any(len(row) != 5 for row in rows)):
        raise ValueError(f"{Path(img_path).name}: ожидается {len(chars)} строк по 5 зелёных рамок. Проверьте тип листа и кадрирование.")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dark_mask = (gray < 180) & (green_mask == 0)

    result = {}
    for idx, ch in enumerate(chars):
        if idx >= len(rows):
            break
        variants = []
        for (x, y, w, h) in rows[idx]:
            pad = max(2, round(h * 0.05)) if template else 6
            crop = dark_mask[y + pad:y + h - pad, x + pad:x + w - pad].astype(np.uint8) * 255
            coords = cv2.findNonZero(crop)
            if coords is None:
                continue
            bx, by, bw, bh = cv2.boundingRect(coords)
            if bw < 2 and bh < 2:
                continue

            patch = crop[by:by + bh, bx:bx + bw]
            rgba = np.zeros((bh, bw, 4), dtype=np.uint8)
            rgba[patch > 0] = [0, 0, 0, 255]  # чисто чёрный и 100% непрозрачный
            glyph = Image.fromarray(rgba)
            if template:
                scale = 180 / w
                glyph = glyph.resize((max(1, round(bw * scale)), max(1, round(bh * scale))), Image.Resampling.LANCZOS)
            variants.append(glyph)

        if variants:
            result[ch] = variants

    return result


@lru_cache(maxsize=1)
def fallback_font():
    if os.name == "nt":
        path = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "timesi.ttf"
    else:
        path = Path("/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf")
    if not path.is_file():
        import matplotlib
        path = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSerif-Italic.ttf"
    return ImageFont.truetype(str(path), 50)


@lru_cache(maxsize=32)
def supported_characters(path):
    with TTFont(path, fontNumber=0) as face:
        return frozenset(map(chr, face.getBestCmap()))


@lru_cache(maxsize=1024)
def font_glyph(ch, font):
    if ch not in supported_characters(font.path):
        font = fallback_font()
    left, top, right, bottom = font.getbbox(ch)
    img = Image.new("RGBA", (max(1, right-left), max(1, bottom-top)))
    ImageDraw.Draw(img).text((-left, -top), ch, font=font, fill="black")
    return img


@dataclass(frozen=True)
class Writing:
    size: int = 100
    spacing: int = 90
    deviation: int = 6
    roughness: int = 35

    @property
    def factor(self):
        return self.roughness / 35


def prepare_word_glyphs(word, glyph_bank, font=None, style=Writing()):
    items = []
    total_w = 0
    variation = style.factor
    word_scale = style.size / 100 * (1 + variation * random.uniform(-0.02, 0.02))
    word_slant = random.uniform(-0.045, 0.045)
    word_ink = random.randint(234, 250)
    for ch in word:
        variants = glyph_bank.get(ch)
        glyph = (random.choice(variants) if variation else variants[0]) if variants else font_glyph(ch, font or fallback_font())

        scale = GLOBAL_SCALE * word_scale * (1 + variation * random.uniform(-0.025, 0.025))
        new_w = max(4, round(glyph.width * scale * (1 + variation * random.uniform(-0.04, 0.04))))
        new_h = max(4, int(glyph.height * scale))
        glyph = glyph.resize((new_w, new_h), Image.Resampling.LANCZOS)

        # Смещаем верх буквы относительно основания, сохраняя весь штрих.
        slant = variation * (word_slant + random.uniform(-0.025, 0.025))
        shift = slant * new_h
        glyph = glyph.transform(
            (new_w + math.ceil(abs(shift)), new_h), Image.Transform.AFFINE,
            (1, slant, -max(0, shift), 0, 1, 0), Image.Resampling.BICUBIC,
        )
        angle = variation * random.uniform(-1.4, 1.4)
        glyph = glyph.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        ink = min(255, round(245 + variation * (word_ink - 245 + random.randint(-4, 4))))
        glyph.putalpha(glyph.getchannel("A").point(lambda a: a * ink / 255))

        glyph = glyph.crop(glyph.getbbox())
        items.append((ch, glyph))
        total_w += glyph.width + LETTER_SPACING
    return items, total_w


def text_lines(text, bank, font, width, style=Writing()):
    line = []
    x = 0
    for word in text.split():
        items, _ = prepare_word_glyphs(word, bank, font, style)
        steps = [max(1, glyph.width + LETTER_SPACING + round(style.factor * random.randint(-1, 2))) for _, glyph in items]
        if x and x + sum(steps) + 4 > width:
            yield line
            line, x = [], 0
        for (ch, glyph), step in zip(items, steps):
            if glyph.width > width:
                ratio = width / glyph.width
                glyph = glyph.resize((width, max(1, round(glyph.height * ratio))))
                step = width
            if line and x + glyph.width > width:
                yield line
                line, x = [], 0
            line.append((ch, glyph, x))
            x += step
        x += round(SPACE_WIDTH * style.size / 100 + style.factor * random.randint(-4, 7))
    if line:
        yield line


def place_line(line, x, y, style, in_table=False):
    phase = random.uniform(0, math.tau)
    frequency = random.uniform(0.003, 0.007)
    indent = 0 if in_table else round(random.uniform(-1, 1) * min(14, style.deviation))
    for ch, glyph, offset in line:
        wave = math.sin(offset * frequency + phase)
        drift = round(style.deviation * (0.8 * wave + random.uniform(-0.2, 0.2)))
        baseline = y + 55 + drift
        if ch in "руфцщдgjpqy":
            baseline += round(14 * GLOBAL_SCALE * style.size / 100)
        yield glyph, x + offset + indent, baseline - glyph.height


def pen_line(draw, start, end, wobble=2.5):
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    length = max(1, math.hypot(dx, dy))
    steps = max(3, round(length / 18))
    phase = random.uniform(0, math.tau)
    points = []
    for i in range(steps + 1):
        t = i / steps
        offset = wobble * math.sin(t * length / 94 + phase) + random.uniform(-0.65, 0.65)
        points.append((round(x + t * dx - dy * offset / length),
                       round(y + t * dy + dx * offset / length)))
    draw.line(points, fill=(12, 14, 22, random.randint(205, 245)), width=random.choice([2, 3, 3]))


def table_image(rows, bank, font, width, style=Writing()):
    rows = [[cell.strip() for cell in row.strip()[1:-1].split("|")] for row in rows]
    if len(rows) > 1 and all(re.fullmatch(r":?-{3,}:?", c) for c in rows[1]):
        rows.pop(1)
    cols = len(rows[0])
    if any(len(row) != cols for row in rows):
        raise ValueError("В строках таблицы должно быть одинаковое число ячеек.")
    column_width = width // cols
    if column_width < 48:
        raise ValueError("Слишком много столбцов для ширины страницы.")
    layout = []
    borders = [0]
    for row in rows:
        height = style.spacing
        for col, cell in enumerate(row):
            lines = list(text_lines(cell, bank, font, column_width - 24, style))
            cell_y = borders[-1] + 8
            for line in lines:
                placed = list(place_line(line, col * column_width + 12, cell_y, style, True))
                shift = max(0, cell_y - min(y for _, _, y in placed))
                layout.extend((g, x, y + shift) for g, x, y in placed)
                cell_y = max(cell_y + style.spacing, max(y + shift + g.height for g, _, y in placed) + 8)
            height = max(height, cell_y - borders[-1])
        borders.append(borders[-1] + height)
    inset = 8
    right = column_width * cols - 1
    bottom = borders[-1]
    img = Image.new("RGBA", (right + 1, bottom + 2 * inset))
    pen = ImageDraw.Draw(img)
    for col in range(cols + 1):
        x = round(inset + (right - 2 * inset) * col / cols)
        pen_line(pen, (x, random.randint(2, 9)), (x + random.randint(-4, 4), bottom + 12))
    for y in borders:
        pen_line(pen, (random.randint(1, 8), y + inset), (right - 3, y + inset + random.randint(-4, 4)))
    for glyph, x, y in layout:
        img.alpha_composite(glyph, (x, y + inset))
    return img


def formula_image(source, width, bank=None, font=None, style=Writing()):
    from matplotlib.mathtext import MathTextParser
    from matplotlib.font_manager import FontProperties
    if not source.strip():
        raise ValueError("Пустая формула между $$.")
    # MathText задаёт координаты индексов и дробей. Символы рисуем из почерка.
    layout = MathTextParser("path").parse(f"${source}$", dpi=72, prop=FontProperties(size=48 * style.size / 100))
    baseline = round(layout.height - layout.depth) + 20
    img = Image.new("RGBA", (int(layout.width) + 40, int(layout.height) + 40))
    pen = ImageDraw.Draw(img)
    aliases = dict(zip("aceopxyABCEHKMOPTXY", "асеорхуАВСЕНКМОРТХУ"))
    bank = bank or {}
    for face, size, code, *indices, x, y in layout.glyphs:
        ch = chr(code)
        if ch.isspace():
            continue
        reference = ImageFont.truetype(face.fname, max(1, round(size)))
        left, top, right, bottom = reference.getbbox(ch, anchor="ls")
        if ch in "=+−":
            x0 = round(x + left + 24)
            x1 = round(x + right + 16)
            middle = round(baseline - y + (top + bottom) / 2)
            gap = max(2, round(size * 0.09))
            for offset in (-gap, gap) if ch == "=" else (0,):
                pen_line(pen, (x0, middle + offset), (x1, middle + offset - 1), 0.5)
            if ch == "+":
                center = (x0 + x1) // 2
                pen_line(pen, (center, middle - 3 * gap), (center + 1, middle + 3 * gap), 0.5)
            continue
        key = ch if ch in bank else aliases.get(ch, ch)
        if key in bank:
            glyph = random.choice(bank[key]) if style.roughness else bank[key][0]
        elif ch.isalnum() and (not font or ch in supported_characters(font.path)):
            glyph = font_glyph(ch, font or fallback_font())
        else:
            glyph = font_glyph(ch, reference)
        glyph = glyph.resize((max(2, right - left), max(2, bottom - top)), Image.Resampling.LANCZOS)
        glyph = glyph.rotate(style.factor * random.uniform(-2, 2), resample=Image.Resampling.BICUBIC)
        img.alpha_composite(glyph, (round(x + left + 20), round(baseline - y + top) + round(style.factor * random.randint(-1, 1))))
    for x, y, length, thickness in layout.rects:
        line_y = round(baseline - y - thickness / 2)
        pen_line(pen, (x + 19, line_y), (x + 21 + length, line_y), 0.5)
    img = img.crop(img.getbbox())
    img.thumbnail((width, img.height), Image.Resampling.LANCZOS)
    return img


def paper(width, height, background, style):
    page = Image.new("RGB", (width, height), "#fff8e8" if background == "Кремовый" else "white")
    draw = ImageDraw.Draw(page)
    if background in ("Клетка", "Линейка"):
        step = 45 if background == "Клетка" else style.spacing
        for y in range(0 if background == "Клетка" else MARGIN_Y + 55, height, step):
            draw.line((0, y, width, y), fill="#c3d6ee", width=2)
        if background == "Клетка":
            for x in range(0, width, step):
                draw.line((x, 0, x, height), fill="#c3d6ee", width=2)
    elif background == "Точки":
        for x in range(22, width, 45):
            for y in range(22, height, 45):
                draw.ellipse((x-2, y-2, x+2, y+2), fill="#adc0d5")
    return page


def render_pages(text, glyph_bank, font=None, size=(PAGE_WIDTH, 0), background="Клетка", style=Writing()):
    page_width, page_height = size
    width = page_width - 2 * MARGIN_X
    available = page_height - 2 * MARGIN_Y
    pages = []
    layout = []
    y = MARGIN_Y

    def finish_page():
        nonlocal y
        page = paper(page_width, page_height or max(1000, y + MARGIN_Y + 40), background, style)
        for glyph, px, py in layout:
            page.paste(glyph, (px, py), glyph)
        pages.append(page)
        layout.clear()
        y = MARGIN_Y

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            y += style.spacing
            continue
        if line.startswith("|") and line.endswith("|"):
            rows = [line]
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                rows.append(lines[i])
                i += 1
            block = table_image(rows, glyph_bank, font, width, style)
        elif line.startswith("$$"):
            source = line[2:]
            while not source.rstrip().endswith("$$") and i < len(lines):
                source += " " + lines[i].strip()
                i += 1
            if not source.rstrip().endswith("$$"):
                raise ValueError("В конце формулы пропущено $$.")
            block = formula_image(source.rstrip()[:-2].strip(), width, glyph_bank, font, style)
        else:
            for items in text_lines(line, glyph_bank, font, width - 16, style):
                if page_height and y + 55 + style.deviation + round(12 * style.size / 100) > page_height - MARGIN_Y:
                    finish_page()
                placed = list(place_line(items, MARGIN_X, y, style))
                layout.extend(placed)
                y += style.spacing
            continue
        if page_height:
            if block.height > available:
                block.thumbnail((width, available), Image.Resampling.LANCZOS)
            if y + block.height > page_height - MARGIN_Y:
                finish_page()
        layout.append((block, MARGIN_X, y))
        y += block.height + max(24, round(style.size * 0.55) - 30)
        if background in ("Клетка", "Линейка"):
            step = CELL_STEP if background == "Клетка" else style.spacing
            y = MARGIN_Y + math.ceil((y - MARGIN_Y) / step) * step

    finish_page()
    return pages


def render_page(text, glyph_bank, font=None):
    return render_pages(text, glyph_bank, font)[0]


def generate_page(text, glyph_bank, out_path="test_result.png", font=None):
    render_page(text, glyph_bank, font).save(out_path)
    print(f"Готово! Открывай {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Рукописная страница в клетку")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--input", type=Path, help="текстовый файл UTF-8")
    inputs.add_argument("--ocr", type=Path, help="фото печатного или рукописного текста")
    parser.add_argument("--font", type=Path, help="шрифт TTF или OTF")
    parser.add_argument("--samples", type=Path, help="лист букв в зелёных рамках")
    parser.add_argument("--output", default="test_result.png")
    args = parser.parse_args()
    try:
        text = TEXT
        if args.input:
            text = args.input.read_text(encoding="utf-8-sig")
        elif args.ocr:
            from recognition import recognize
            with Image.open(args.ocr) as photo:
                text = recognize(photo)
        if not text.strip():
            parser.error("Нет текста для отрисовки.")
        samples = args.samples or Path(__file__).with_name("filled_1.jpg")
        bank = extract_from_green_boxes(str(samples), SAMPLE_CHARS) if args.samples or (samples.exists() and not args.font) else {}
        if args.samples and not bank:
            parser.error("На листе образцов не найдены буквы в зелёных рамках.")
        font = ImageFont.truetype(str(args.font), 50) if args.font else None
        generate_page(text, bank, args.output, font)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
