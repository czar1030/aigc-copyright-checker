from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from PIL import Image, ImageDraw, ImageFont

try:
    from rapidocr_onnxruntime import RapidOCR
except Exception:  # OCR is optional so metadata checks still work if the model is unavailable.
    RapidOCR = None


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SAMPLE_DIR = DATA_DIR / "samples"
REGISTRY_PATH = DATA_DIR / "registry.json"
REGISTRY_DB_PATH = DATA_DIR / "registry.sqlite3"
REGISTRY_FIELDS = ["id", "created_at", "title", "creator", "source", "license", "status", "marker_check", "notes"]
SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

MARKER_TERMS = [
    "人工智能生成",
    "人工智能合成",
    "豆包生成",
    "即梦生成",
    "AI生成",
    "AI生成内容",
    "AIGC",
    "AI-generated",
    "AI generated",
    "AI-generated content",
    "synthetic media",
]
MARKER_TERMS_COMPACT = [re.sub(r"\s+", "", t).lower() for t in MARKER_TERMS]
OCR_ENGINE = None


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _open_registry_db() -> sqlite3.Connection:
    connection = sqlite3.connect(REGISTRY_DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS records (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            creator TEXT NOT NULL,
            source TEXT NOT NULL,
            license TEXT NOT NULL,
            status TEXT NOT NULL,
            marker_check TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT ''
        )
        """
    )
    connection.commit()
    return connection


def _read_registry_json() -> list[dict]:
    if not REGISTRY_PATH.exists():
        return []
    try:
        value = json.loads(REGISTRY_PATH.read_text("utf-8"))
        return value if isinstance(value, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def load_registry() -> list[dict]:
    with _open_registry_db() as connection:
        rows = [dict(row) for row in connection.execute("SELECT * FROM records ORDER BY rowid DESC")]
        # Import older JSON-only projects once, so existing demos keep their records.
        if not rows:
            legacy = _read_registry_json()
            if legacy:
                save_registry(legacy)
                return legacy
        return rows


def save_registry(items: list[dict]) -> None:
    normalized = [{field: str(item.get(field, "")) for field in REGISTRY_FIELDS} for item in items]
    with _open_registry_db() as connection:
        connection.execute("DELETE FROM records")
        connection.executemany(
            "INSERT INTO records (id, created_at, title, creator, source, license, status, marker_check, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [tuple(item[field] for field in REGISTRY_FIELDS) for item in normalized],
        )
        connection.commit()
    # Keep a human-readable mirror for portability and existing validation scripts.
    REGISTRY_PATH.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")


def read_metadata(image: Image.Image) -> dict:
    result: dict[str, str] = {}
    for key, value in (image.info or {}).items():
        if isinstance(value, bytes):
            try:
                value = value.decode("utf-8", errors="replace")
            except Exception:
                value = repr(value[:80])
        if isinstance(value, (str, int, float)):
            result[str(key)] = str(value)
    try:
        exif = image.getexif()
        for tag, value in exif.items():
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            if isinstance(value, (str, int, float)):
                label = "EXIF:UserComment" if tag == 37510 else f"EXIF:{tag}"
                result[label] = str(value)
    except Exception:
        pass
    return result


def normalize_ocr_text(text: str) -> str:
    return re.sub(r"[\s\u3000\-_:：|·•.,，。/\\]+", "", text).lower()


def get_ocr_engine():
    global OCR_ENGINE
    if OCR_ENGINE is None and RapidOCR is not None:
        OCR_ENGINE = RapidOCR()
    return OCR_ENGINE


def run_ocr(image: Image.Image) -> tuple[str, list[dict]]:
    engine = get_ocr_engine()
    if engine is None:
        return "", []
    # Corner crops catch the common bottom-right / bottom-left notice while keeping OCR fast.
    rgb = np.array(image.convert("RGB"))
    height, width = rgb.shape[:2]
    crops = [
        ("全图", rgb),
        ("底部", rgb[int(height * 0.68) :, :]),
        ("右下角", rgb[int(height * 0.62) :, int(width * 0.50) :]),
        ("左下角", rgb[int(height * 0.62) :, : int(width * 0.50)]),
    ]
    all_text: list[str] = []
    details: list[dict] = []
    seen = set()
    for region, crop in crops:
        try:
            result, _ = engine(crop)
        except Exception:
            continue
        if not result:
            continue
        for line in result:
            if len(line) < 2:
                continue
            text = str(line[1]).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            score = float(line[2]) if len(line) > 2 else 0.0
            all_text.append(text)
            details.append({"text": text, "confidence": round(score, 3), "region": region})
    return " ".join(all_text), details


def corner_text_score(image: Image.Image) -> float:
    """Fallback visual signal for a corner notice when OCR cannot read tiny text."""
    rgb = np.array(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    scores = []
    for y0, y1, x0, x1 in [
        (0, int(h * 0.28), 0, w),
        (int(h * 0.72), h, 0, w),
        (int(h * 0.60), h, int(w * 0.55), w),
    ]:
        crop = gray[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        edges = cv2.Canny(crop, 80, 180)
        density = float(np.count_nonzero(edges)) / float(edges.size)
        # Text notices tend to have a compact but non-trivial edge density.
        scores.append(min(1.0, max(0.0, (density - 0.025) / 0.18)))
    return round(max(scores or [0.0]), 3)


def marker_match(text: str) -> tuple[list[str], str]:
    haystack = normalize_ocr_text(text)
    # OCR engines can confuse the capital I in AI-generated with a lowercase l or 1.
    aliases = {
        haystack,
        haystack.replace("algenerated", "aigenerated"),
        haystack.replace("a1generated", "aigenerated"),
    }
    hits = []
    for term, compact in zip(MARKER_TERMS, MARKER_TERMS_COMPACT):
        if compact and any(compact in alias for alias in aliases):
            hits.append(term)
    return hits, haystack


def inspect_image(image_bytes: bytes, filename: str) -> dict:
    image = Image.open(io.BytesIO(image_bytes))
    image.load()
    metadata = read_metadata(image)
    ocr_text, ocr_details = run_ocr(image)
    hits, normalized = marker_match(ocr_text)
    visual_signal = corner_text_score(image)
    if hits:
        status = "已发现显式标识"
        level = "confirmed"
        confidence = min(0.99, 0.88 + min(0.1, len(hits) * 0.03))
        explanation = f"识别到标识词：{'、'.join(hits)}。建议保留原图并登记来源。"
    elif visual_signal >= 0.58:
        status = "疑似存在显式标识"
        level = "review"
        confidence = 0.55 + visual_signal * 0.25
        explanation = "角落出现高对比文字样式，但 OCR 未能确认标识词，请放大图片人工复核。"
    else:
        status = "未发现显式标识"
        level = "missing"
        confidence = max(0.52, 0.84 - visual_signal * 0.3)
        explanation = "当前图片未识别到常见 AI 标识词，仍需结合原图和发布场景复核。"
    metadata_hits = [
        k for k, v in metadata.items()
        if any(t.lower() in v.lower() for t in MARKER_TERMS)
        or any(token in k.upper() for token in ("AIGC", "PROVENANCE", "USERCOMMENT", "COMMENT", "9286", "37510"))
    ]
    return {
        "filename": filename,
        "format": image.format or Path(filename).suffix.replace(".", "").upper(),
        "resolution": f"{image.width} × {image.height}",
        "mode": image.mode,
        "status": status,
        "level": level,
        "confidence": round(confidence, 2),
        "explanation": explanation,
        "marker_hits": hits,
        "metadata": metadata,
        "metadata_hits": metadata_hits,
        "ocr_text": ocr_text,
        "ocr_details": ocr_details,
        "visual_signal": visual_signal,
        "checked_at": now_text(),
    }


def ensure_samples() -> None:
    font = None
    for candidate in [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    ]:
        if candidate.exists():
            try:
                font = ImageFont.truetype(str(candidate), 30)
                break
            except Exception:
                pass
    samples = [
        ("sample-marked.png", "带显式标识", True, False),
        ("sample-unmarked.png", "不带标识", False, False),
        ("sample-metadata.png", "带隐式标识", False, True),
    ]
    for filename, title, visible, implicit in samples:
        path = SAMPLE_DIR / filename
        image = Image.new("RGB", (1200, 800), (34, 49, 61))
        draw = ImageDraw.Draw(image)
        for y in range(800):
            color = (34 + y // 18, 49 + y // 20, 61 + y // 24)
            draw.line((0, y, 1200, y), fill=color)
        draw.rounded_rectangle((90, 115, 1110, 620), radius=24, fill=(240, 244, 238), outline=(110, 143, 150), width=4)
        draw.text((135, 170), "作品标识自查演示", fill=(25, 50, 62), font=font)
        draw.text((135, 250), title, fill=(56, 78, 88), font=font)
        draw.rectangle((160, 340, 1040, 390), fill=(181, 222, 216))
        draw.text((190, 350), "LOCAL CHECK · ORIGINAL SOURCE", fill=(25, 75, 75), font=font)
        if visible:
            draw.rounded_rectangle((770, 650, 1110, 748), radius=14, fill=(255, 247, 208), outline=(184, 147, 48), width=3)
            draw.text((798, 681), "AI生成内容", fill=(110, 75, 12), font=font)
        image.save(path, format="PNG", pnginfo=None)
        if implicit:
            from PIL.PngImagePlugin import PngInfo

            pnginfo = PngInfo()
            pnginfo.add_text("AIGC_Provenance", "generated_by=local-demo; source=synthetic-sample")
            image.save(path, format="PNG", pnginfo=pnginfo)


ensure_samples()


@app.get("/")
def index():
    samples = [
        {"name": "带显式标识", "filename": "sample-marked.png"},
        {"name": "不带标识", "filename": "sample-unmarked.png"},
        {"name": "带隐式标识", "filename": "sample-metadata.png"},
    ]
    return render_template("index.html", samples=samples)


@app.get("/samples/<path:name>")
def sample_file(name: str):
    return send_from_directory(SAMPLE_DIR, name)


@app.post("/api/inspect")
def api_inspect():
    uploaded = request.files.get("image")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "请先选择图片"}), 400
    try:
        data = uploaded.read()
        if not data:
            raise ValueError("文件为空")
        result = inspect_image(data, uploaded.filename)
    except Exception as exc:
        return jsonify({"error": f"图片读取失败：{exc}"}), 400
    return jsonify(result)


@app.post("/api/metadata/write")
def api_metadata_write():
    uploaded = request.files.get("image")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "请先选择图片"}), 400
    try:
        payload = request.form.get("payload", "")
        try:
            payload_obj = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            return jsonify({"error": "隐式标识内容必须是合法 JSON"}), 400
        raw = uploaded.read()
        image = Image.open(io.BytesIO(raw))
        image.load()
        fmt = (image.format or Path(uploaded.filename).suffix.replace(".", "")).upper()
        out = io.BytesIO()
        if fmt == "PNG":
            from PIL.PngImagePlugin import PngInfo

            info = PngInfo()
            for key, value in read_metadata(image).items():
                if not key.startswith("EXIF:"):
                    info.add_text(key, value)
            info.add_text("AIGC_Provenance", json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")))
            image.save(out, format="PNG", pnginfo=info)
            download_name = f"{Path(uploaded.filename).stem}-已写入隐式标识.png"
        elif fmt in {"JPEG", "JPG"}:
            exif = image.getexif()
            # EXIF UserComment is byte-oriented in Pillow. ASCII escapes keep Chinese payloads readable after round-trip.
            exif[0x9286] = json.dumps(payload_obj, ensure_ascii=True, separators=(",", ":"))
            image.convert("RGB").save(out, format="JPEG", quality=95, exif=exif.tobytes())
            download_name = f"{Path(uploaded.filename).stem}-已写入隐式标识.jpg"
        else:
            return jsonify({"error": "当前支持 PNG、JPG/JPEG 的隐式标识写入"}), 400
        out.seek(0)
        return send_file(out, as_attachment=True, download_name=download_name, mimetype=f"image/{fmt.lower()}")
    except Exception as exc:
        return jsonify({"error": f"写入失败：{exc}"}), 400


@app.post("/api/metadata/read")
def api_metadata_read():
    uploaded = request.files.get("image")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "请先选择图片"}), 400
    try:
        image = Image.open(io.BytesIO(uploaded.read()))
        metadata = read_metadata(image)
        candidates = {k: v for k, v in metadata.items() if "AIGC" in k.upper() or "PROVENANCE" in k.upper() or "COMMENT" in k.upper() or "9286" in k or "37510" in k}
        return jsonify({"filename": uploaded.filename, "format": image.format, "metadata": metadata, "candidates": candidates})
    except Exception as exc:
        return jsonify({"error": f"读取失败：{exc}"}), 400


@app.get("/api/records")
def api_records():
    return jsonify(load_registry())


@app.post("/api/records")
def api_records_create():
    payload = request.get_json(silent=True) or {}
    required = ["title", "creator", "source", "license", "status"]
    missing = [key for key in required if not str(payload.get(key, "")).strip()]
    if missing:
        return jsonify({"error": f"请补全字段：{'、'.join(missing)}"}), 400
    items = load_registry()
    row = {
        "id": f"AIGC-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
        "created_at": now_text(),
        "title": str(payload.get("title", "")).strip(),
        "creator": str(payload.get("creator", "")).strip(),
        "source": str(payload.get("source", "")).strip(),
        "license": str(payload.get("license", "")).strip(),
        "status": str(payload.get("status", "")).strip(),
        "notes": str(payload.get("notes", "")).strip(),
        "marker_check": str(payload.get("marker_check", "")).strip(),
    }
    items.insert(0, row)
    save_registry(items)
    return jsonify(row), 201


@app.get("/api/records/export")
def api_records_export():
    items = load_registry()
    output = io.StringIO(newline="")
    fields = ["id", "created_at", "title", "creator", "source", "license", "status", "marker_check", "notes"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(items)
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), as_attachment=True, download_name="AIGC作品素材登记.csv", mimetype="text/csv")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8766, debug=False)
