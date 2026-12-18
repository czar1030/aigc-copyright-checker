"""Download 30 public web images and exercise the three acceptance workflows."""
from __future__ import annotations

import io
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as app_module

app = app_module.app
inspect_image = app_module.inspect_image

OUT = ROOT / "data" / "validation_web_30"
DOWNLOADS = OUT / "downloads"
WRITTEN = OUT / "metadata_written"


def font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), 34)
    return ImageFont.load_default()


def source_url(index: int) -> str:
    return f"https://picsum.photos/seed/aigc-check-{index:02d}/1200/800"


def download_one(index: int) -> Path:
    path = DOWNLOADS / f"source_{index:02d}.jpg"
    request = urllib.request.Request(source_url(index), headers={"User-Agent": "AIGC-local-acceptance-test/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        path.write_bytes(response.read())
    return path


def mark_visible(source: Path, destination: Path) -> None:
    image = Image.open(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    label = "AI生成内容"
    f = font()
    box = (image.width - 370, image.height - 100, image.width - 28, image.height - 26)
    draw.rounded_rectangle(box, radius=12, fill=(255, 247, 210), outline=(184, 140, 36), width=3)
    draw.text((box[0] + 24, box[1] + 19), label, fill=(108, 72, 10), font=f)
    image.save(destination, format="PNG")


def write_metadata(client, raw: bytes, filename: str, payload: dict) -> bytes:
    response = client.post(
        "/api/metadata/write",
        data={
            "image": (io.BytesIO(raw), filename),
            "payload": json.dumps(payload, ensure_ascii=False),
        },
        content_type="multipart/form-data",
    )
    if response.status_code != 200:
        raise RuntimeError(response.get_data(as_text=True))
    return response.data


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    DOWNLOADS.mkdir(parents=True)
    WRITTEN.mkdir(parents=True)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(download_one, range(1, 31)))

    client = app.test_client()
    rows = []
    for index in range(1, 31):
        source = DOWNLOADS / f"source_{index:02d}.jpg"
        if index <= 10:
            path = OUT / f"marked_{index:02d}.png"
            mark_visible(source, path)
            expected_visible = True
            expected_implicit = False
            expected_type = "显式标识"
        elif index <= 20:
            path = OUT / f"plain_{index:02d}.jpg"
            path.write_bytes(source.read_bytes())
            expected_visible = False
            expected_implicit = False
            expected_type = "无标识"
        else:
            filename = f"implicit_{index:02d}.jpg"
            payload = {
                "generated_by": "web-batch-test",
                "source": source_url(index),
                "created_at": "2026-12-19",
            }
            written = write_metadata(client, source.read_bytes(), filename, payload)
            path = WRITTEN / filename
            path.write_bytes(written)
            expected_visible = False
            expected_implicit = True
            expected_type = "隐式标识"

        result = inspect_image(path.read_bytes(), path.name)
        predicted_visible = result["level"] == "confirmed"
        predicted_implicit = bool(result["metadata_hits"])
        rows.append(
            {
                "file": path.name,
                "source_url": source_url(index),
                "expected_type": expected_type,
                "expected_visible": expected_visible,
                "predicted_visible": predicted_visible,
                "expected_implicit": expected_implicit,
                "predicted_implicit": predicted_implicit,
                "status": result["status"],
                "metadata_hits": result["metadata_hits"],
            }
        )

    registry_path = OUT / "registry.json"
    app_module.REGISTRY_PATH = registry_path
    registry_rows = []
    for index, row in enumerate(rows, start=1):
        response = client.post(
            "/api/records",
            json={
                "title": f"网络测试作品 {index:02d}",
                "creator": "公开网络测试集",
                "source": row["source_url"],
                "license": "测试用途，来源链接已记录",
                "status": row["status"],
                "notes": f"{row['expected_type']} · {row['file']}",
            },
        )
        if response.status_code != 201:
            raise RuntimeError(response.get_data(as_text=True))
        registry_rows.append(response.get_json())

    export = client.get("/api/records/export")
    if export.status_code != 200:
        raise RuntimeError("登记表导出失败")
    (OUT / "AIGC作品素材登记-web30.csv").write_bytes(export.data)

    visible_correct = sum(row["expected_visible"] == row["predicted_visible"] for row in rows)
    implicit_correct = sum(row["expected_implicit"] == row["predicted_implicit"] for row in rows)
    report = {
        "source": "Picsum Photos public image service",
        "total": len(rows),
        "visible_marker_correct": visible_correct,
        "visible_marker_accuracy": round(visible_correct / len(rows), 3),
        "implicit_metadata_correct": implicit_correct,
        "implicit_metadata_accuracy": round(implicit_correct / len(rows), 3),
        "registered": len(registry_rows),
        "csv_exported": export.status_code == 200,
        "passed": visible_correct >= 27 and implicit_correct == len(rows) and len(registry_rows) == 30,
        "rows": rows,
    }
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in report if key != "rows"}, ensure_ascii=False))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
