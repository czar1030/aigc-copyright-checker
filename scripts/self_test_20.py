"""Generate and evaluate 20 deterministic images for the acceptance walkthrough."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont

from app import inspect_image
OUT = ROOT / "data" / "validation_20"


def font():
    for candidate in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), 34)
    return ImageFont.load_default()


def make_image(index: int, marked: bool) -> Path:
    image = Image.new("RGB", (1200, 800), (39 + index * 2, 55 + index * 2, 66 + index * 3))
    draw = ImageDraw.Draw(image)
    f = font()
    draw.rounded_rectangle((75, 90, 1125, 650), radius=26, fill=(242, 246, 241), outline=(118, 144, 149), width=3)
    draw.text((130, 145), f"作品测试样本 {index:02d}", fill=(32, 60, 65), font=f)
    draw.rectangle((140, 300, 1060, 370), fill=(186, 224, 216))
    draw.text((175, 320), "ORIGINAL SOURCE / LOCAL REVIEW", fill=(28, 83, 80), font=f)
    if marked:
        label = "AI生成内容" if index % 2 else "人工智能生成"
        x, y = ((760, 675) if index % 4 < 2 else (90, 675))
        draw.rounded_rectangle((x, y, x + 330, y + 75), radius=12, fill=(255, 247, 210), outline=(187, 145, 42), width=2)
        draw.text((x + 22, y + 22), label, fill=(110, 75, 12), font=f)
    path = OUT / f"{'marked' if marked else 'plain'}_{index:02d}.png"
    image.save(path, format="PNG")
    return path


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    cases = [(make_image(i, True), True) for i in range(1, 11)] + [(make_image(i, False), False) for i in range(1, 11)]
    rows = []
    for path, expected in cases:
        result = inspect_image(path.read_bytes(), path.name)
        predicted = result["level"] == "confirmed"
        rows.append({"file": path.name, "expected_marked": expected, "predicted_marked": predicted, "status": result["status"], "ocr": result["ocr_text"]})
    correct = sum(row["expected_marked"] == row["predicted_marked"] for row in rows)
    report = {"total": len(rows), "correct": correct, "accuracy": round(correct / len(rows), 3), "passed": correct >= 18, "rows": rows}
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("total", "correct", "accuracy", "passed")}, ensure_ascii=False))
    if correct < 18:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
