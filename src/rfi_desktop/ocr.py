"""Local-only OCR. Document recognition never performs network requests.

Model downloads are a separate, explicit setup operation. The pinned hashes come
from RapidAI/RapidOCR's official default_models.yaml (ONNX Runtime models).
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import threading
from dataclasses import dataclass, field
from typing import Callable
import urllib.request


MODEL_SOURCE = "https://github.com/RapidAI/RapidOCR/blob/main/python/rapidocr/default_models.yaml"
MODEL_MANIFEST = {
    "det": ("ch_PP-OCRv4_det_mobile.onnx", "PP-OCRv4/det", "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9"),
    "cls": ("ch_ppocr_mobile_v2.0_cls_mobile.onnx", "PP-OCRv4/cls", "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c"),
    "rec": ("cyrillic_PP-OCRv5_rec_mobile.onnx", "PP-OCRv5/rec", "90f761b4bfcce0c8c561c0cb5c887b0971d3ec01c32164bdf7374a35b0982711"),
}
MODEL_BASE_URL = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"


class OCRUnavailable(RuntimeError):
    pass


class OCRCancelled(RuntimeError):
    pass


@dataclass
class OCRWord:
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float


@dataclass
class OCRResult:
    words: list[OCRWord] = field(default_factory=list)
    engine: str = "RapidOCR/ONNX/cyrillic-PP-OCRv5"
    warnings: list[str] = field(default_factory=list)


def default_model_dir() -> Path:
    """Locate bundled models without depending on the current working folder."""
    override = os.environ.get("RFI_OCR_MODELS")
    if override:
        return Path(override).expanduser().resolve()
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "models" / "ocr")
        candidates.append(Path(sys.executable).parent / "models" / "ocr")
    candidates.append(Path(__file__).resolve().parents[2] / "models" / "ocr")
    return next((p for p in candidates if p.is_dir()), candidates[0])


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_models(destination: str | Path | None = None, *,
                    progress: Callable[[int, int, str], None] | None = None,
                    cancel_event: threading.Event | None = None) -> Path:
    """Explicit setup download; writes verified files atomically, no documents."""
    directory = Path(destination) if destination else default_model_dir()
    directory.mkdir(parents=True, exist_ok=True)
    for index, (filename, route, expected) in enumerate(MODEL_MANIFEST.values(), 1):
        if cancel_event is not None and cancel_event.is_set():
            raise OCRCancelled("Загрузка моделей отменена")
        target = directory / filename
        if target.is_file() and file_sha256(target) == expected:
            if progress:
                progress(index, len(MODEL_MANIFEST), f"Модель проверена: {filename}")
            continue
        temporary = target.with_suffix(".onnx.part")
        try:
            request = urllib.request.Request(f"{MODEL_BASE_URL}/{route}/{filename}", headers={"User-Agent": "RFI-Desktop-model-setup/1.0"})
            with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as stream:
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    if cancel_event is not None and cancel_event.is_set():
                        raise OCRCancelled("Загрузка моделей отменена")
                    stream.write(chunk)
            if file_sha256(temporary) != expected:
                raise OCRUnavailable(f"Контрольная сумма модели не совпадает: {filename}")
            temporary.replace(target)
        finally:
            if temporary.exists():
                temporary.unlink()
        if progress:
            progress(index, len(MODEL_MANIFEST), f"Модель сохранена: {filename}")
    return directory


class LocalOCREngine:
    supports_page_screen = True
    """Lazy CPU engine; all model paths are explicit and verified before use."""

    def __init__(self, model_dir: str | Path | None = None):
        self.model_dir = Path(model_dir) if model_dir else default_model_dir()
        self._engine = None
        self._lock = threading.RLock()
        self._verified = False
        self._status = ""

    @property
    def status(self) -> str:
        self._check_available()
        return self._status

    @property
    def available(self) -> bool:
        return self._check_available()

    def _check_available(self) -> bool:
        if self._verified:
            self._status = "Локальное OCR готово (русский/английский, CPU)"
            return True
        for module in ("rapidocr", "onnxruntime"):
            if importlib.util.find_spec(module) is None:
                self._status = f"OCR недоступно: не установлен пакет {module}"
                return False
        for filename, _, expected in MODEL_MANIFEST.values():
            target = self.model_dir / filename
            if not target.is_file():
                self._status = f"OCR недоступно: нет локальной модели {filename}"
                return False
            if file_sha256(target) != expected:
                self._status = f"OCR недоступно: неверная контрольная сумма {filename}"
                return False
        self._verified = True
        self._status = "Локальное OCR готово (русский/английский, CPU)"
        return True

    def _initialize(self):
        if not self._check_available():
            raise OCRUnavailable(self._status)
        if self._engine is None:
            from rapidocr import RapidOCR, EngineType, ModelType, OCRVersion
            params = {
                "Global.use_cls": True,
                "Global.text_score": 0.35,
                "Global.max_side_len": 2000,
                "Global.log_level": "warning",
                "Det.ocr_version": OCRVersion.PPOCRV4, "Det.model_type": ModelType.MOBILE,
                "Det.limit_side_len": 1280, "Det.limit_type": "max",
                "Cls.ocr_version": OCRVersion.PPOCRV4, "Cls.model_type": ModelType.MOBILE,
                "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
                "Rec.lang_type": "cyrillic",
                "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            }
            for key, (filename, _, _) in MODEL_MANIFEST.items():
                params[f"{key.title()}.model_path"] = str((self.model_dir / filename).resolve())
                params[f"{key.title()}.engine_type"] = EngineType.ONNXRUNTIME
            self._engine = RapidOCR(params=params)

    def recognize(self, image: bytes, *, cancel_event: threading.Event | None = None) -> OCRResult:
        if cancel_event is not None and cancel_event.is_set():
            raise OCRCancelled("Распознавание отменено")
        from PIL import Image
        import numpy as np
        with Image.open(io.BytesIO(image)) as source:
            # RapidOCR numpy input follows OpenCV BGR convention.
            pixels = np.asarray(source.convert("RGB"))[:, :, ::-1].copy()
        with self._lock:
            self._initialize()
            # RapidOCR retains call flags. A prior line-only pass sets use_det=False.
            output = self._engine(pixels, use_det=True, use_cls=True, use_rec=True)
        if cancel_event is not None and cancel_event.is_set():
            raise OCRCancelled("Распознавание отменено")
        result = OCRResult()
        texts = getattr(output, "txts", None)
        boxes = getattr(output, "boxes", None)
        scores = getattr(output, "scores", None)
        if texts is None or boxes is None or scores is None:
            result.warnings.append("OCR не обнаружило читаемого текста в данном фрагменте")
            return result
        for text, points, confidence in zip(texts, boxes, scores):
            xs, ys = [float(p[0]) for p in points], [float(p[1]) for p in points]
            if str(text).strip():
                result.words.append(OCRWord(str(text).strip(), (min(xs), min(ys), max(xs), max(ys)), float(confidence)))
        low = sum(word.confidence < 0.8 for word in result.words)
        if low:
            result.warnings.append(f"OCR: {low} фрагм. с оценкой ниже 0,8; оценка модели не гарантирует правильность")
        return result

    def recognize_line(self, image: bytes, *, cancel_event=None) -> OCRResult:
        """Read an isolated printed line directly, without whole-page detection."""
        if cancel_event is not None and cancel_event.is_set():
            raise OCRCancelled("Распознавание отменено")
        from PIL import Image
        import numpy as np
        with Image.open(io.BytesIO(image)) as source:
            pixels = np.asarray(source.convert("RGB"))[:, :, ::-1].copy()
        with self._lock:
            self._initialize()
            output = self._engine(pixels, use_det=False, use_cls=True, use_rec=True)
        return OCRResult([OCRWord(str(text), (0,0,pixels.shape[1],pixels.shape[0]),float(score))
                          for text,score in zip(getattr(output,"txts",()) or (),getattr(output,"scores",()) or ()) if str(text).strip()])

    def detect_rotation(self, image: bytes, *, cancel_event: threading.Event | None = None, fallback_angle: int = 0) -> int:
        """Choose a reading direction on a small preview, never alter the PDF.

        Compare actual page directions without rotating individual text lines.
        Returned angle is PIL's counterclockwise image rotation; layout uses it too.
        """
        from PIL import Image
        import numpy as np
        import re
        with Image.open(io.BytesIO(image)) as source:
            preview = source.convert("RGB")
        preview.thumbnail((1000, 1000))
        best_angle, best_score = 0, -1.0
        with self._lock:
            self._initialize()
            for angle in (0, 90, 180, 270):
                if cancel_event is not None and cancel_event.is_set():
                    raise OCRCancelled("Проверка ориентации отменена")
                rotated = preview.rotate(angle, expand=True) if angle else preview
                pixels = np.asarray(rotated)[:, :, ::-1].copy()
                output = self._engine(pixels, use_det=True, use_cls=False, use_rec=True)
                texts, boxes, scores = getattr(output, "txts", None), getattr(output, "boxes", None), getattr(output, "scores", None)
                score, horizontal, count = 0.0, 0, 0
                if texts is not None and boxes is not None and scores is not None:
                    for text, box, confidence in zip(texts, boxes, scores):
                        width = max(p[0] for p in box) - min(p[0] for p in box)
                        height = max(p[1] for p in box) - min(p[1] for p in box)
                        letters = len(re.findall(r"[A-Za-zА-Яа-яЁё]", text))
                        if letters < 3:
                            continue
                        count += 1
                        if width > height * 1.4:
                            horizontal += 1
                            if confidence >= .65:
                                score += letters * float(confidence) ** 3
                if score > best_score:
                    best_angle, best_score = angle, score
                # A readable, horizontal original needs no additional probes.
                if score >= 150 and horizontal >= max(5, count * .85):
                    break
        return fallback_angle if best_score < 25 else best_angle


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Отдельная загрузка локальных OCR-моделей")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--model-dir", default=None)
    args = parser.parse_args()
    if args.download:
        print(download_models(args.model_dir, progress=lambda done, total, message: print(f"{done}/{total}: {message}")))
    else:
        print(LocalOCREngine(args.model_dir).status)
