from functools import lru_cache
from pathlib import Path

from PIL import ImageOps
from rapidocr_onnxruntime import RapidOCR


@lru_cache(maxsize=1)
def engine():
    reader = RapidOCR(
        rec_model_path=str(Path(__file__).with_name("handwriting.onnx")),
        intra_op_num_threads=2,
        inter_op_num_threads=1,
    )
    reader.text_rec.rec_image_shape = [3, 48, 640]
    return reader


def recognize(photo):
    image = ImageOps.exif_transpose(photo).convert("RGB")
    reader = engine()
    boxes, _ = reader(image, use_rec=False, use_cls=False)
    if not boxes:
        raise ValueError("Текст не найден. Попробуйте более чёткий снимок.")

    # Детектор иногда делит слово на несколько рамок. Читаем строку целиком.
    bands = []
    for box in sorted(boxes, key=lambda points: min(y for _, y in points)):
        top = min(y for _, y in box)
        bottom = max(y for _, y in box)
        if bands and bands[-1][1] - top > 0.35 * min(bottom - top, bands[-1][1] - bands[-1][0]):
            bands[-1][1] = max(bands[-1][1], bottom)
        else:
            bands.append([top, bottom])
    text = []
    for top, bottom in bands:
        pad = max(3, round((bottom - top) * 0.12))
        strip = image.crop((0, max(0, int(top) - pad), image.width, min(image.height, int(bottom) + pad)))
        result, _ = reader(strip, use_det=False, use_cls=False)
        if result and result[0][0].strip():
            text.append(result[0][0].strip())
    if not text:
        raise ValueError("Не удалось разобрать текст на снимке.")
    return "\n".join(text)
