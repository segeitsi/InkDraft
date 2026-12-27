from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from PIL import Image, PngImagePlugin
from main import LOWER_CHARS, extract_from_green_boxes

SHEETS = ("".join(LOWER_CHARS), "".join(LOWER_CHARS).upper(), '0123456789.,!?-:;()"')
ALPHABET = "".join(SHEETS)
# Each row stores the variants for one character as grayscale ink masks.
CELL = 192
COLS = 5


def import_sheets(paths, directory, name):
    atlas = Image.new("L", (COLS * CELL, len(ALPHABET) * CELL))
    count = 0
    for index, path in paths.items():
        bank = extract_from_green_boxes(path, SHEETS[index], template=True)
        if not bank:
            raise ValueError(f"{Path(path).name}: в рамках не найдены образцы.")
        for ch, variants in bank.items():
            y = ALPHABET.index(ch) * CELL
            for col, glyph in enumerate(variants):
                mask = glyph.getchannel("A")
                mask.thumbnail((CELL, CELL), Image.Resampling.LANCZOS)
                atlas.paste(mask, (col * CELL, y))
                count += 1
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid4().hex}.png"
    info = PngImagePlugin.PngInfo()
    info.add_text("profile", name)
    temp = path.with_suffix(".tmp")
    try:
        atlas.save(temp, format="PNG", pnginfo=info)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path, count


@lru_cache(maxsize=3)
def load_bank(path):
    bank = {}
    with Image.open(path) as atlas:
        if atlas.mode != "L" or atlas.size != (CELL * COLS, CELL * len(ALPHABET)):
            raise ValueError("Повреждён файл почерка.")
        for row, ch in enumerate(ALPHABET):
            for col in range(COLS):
                x, y = col * CELL, row * CELL
                mask = atlas.crop((x, y, x + CELL, y + CELL))
                bbox = mask.getbbox()
                if bbox:
                    mask = mask.crop(bbox)
                    glyph = Image.new("RGBA", mask.size)
                    glyph.putalpha(mask)
                    bank.setdefault(ch, []).append(glyph)
    return bank
