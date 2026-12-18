"""Run a fresh 60-image web batch test, 20 images in each acceptance group."""
from __future__ import annotations

import io
import json
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as app_module

app = app_module.app
inspect_image = app_module.inspect_image
OUT = ROOT / "data" / "validation_web_60_new"
DOWNLOADS = OUT / "downloads"
WRITTEN = OUT / "metadata_written"


def source_url(seed: int) -> str:
    return f"https://picsum.photos/seed/aigc-round2-{seed:03d}/1200/800"


def get_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), 34)
    return ImageFont.load_default()


def download_one(seed: int) -> Path:
    path = DOWNLOADS / f"source_{seed:03d}.jpg"
    request = urllib.request.Request(source_url(seed), headers={"User-Agent": "AIGC-round2-test/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        path.write_bytes(response.read())
    return path


def add_marker(source: Path, destination: Path, label: str) -> None:
    image = Image.open(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = get_font()
    box = (image.width - 420, image.height - 100, image.width - 28, image.height - 26)
    draw.rounded_rectangle(box, radius=12, fill=(255, 247, 210), outline=(184, 140, 36), width=3)
    draw.text((box[0] + 22, box[1] + 19), label, fill=(108, 72, 10), font=font)
    image.save(destination, format="PNG")


def write_metadata(client, raw: bytes, filename: str, payload: dict) -> bytes:
    response = client.post(
        "/api/metadata/write",
        data={"image": (io.BytesIO(raw), filename), "payload": json.dumps(payload, ensure_ascii=False)},
        content_type="multipart/form-data",
    )
    if response.status_code != 200:
        raise RuntimeError(response.get_data(as_text=True))
    return response.data


def read_metadata(client, raw: bytes, filename: str) -> dict:
    response = client.post(
        "/api/metadata/read",
        data={"image": (io.BytesIO(raw), filename)},
        content_type="multipart/form-data",
    )
    if response.status_code != 200:
        raise RuntimeError(response.get_data(as_text=True))
    return response.get_json()


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    DOWNLOADS.mkdir(parents=True)
    WRITTEN.mkdir(parents=True)
    seeds = list(range(61, 121))
    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(download_one, seeds))

    client = app.test_client()
    labels = ["豆包生成", "即梦生成", "AI生成内容", "人工智能生成", "AIGC", "AI-generated"]
    rows = []
    readback_ok = 0
    for offset, seed in enumerate(seeds):
        number = offset + 1
        source = DOWNLOADS / f"source_{seed:03d}.jpg"
        if number <= 20:
            path = OUT / f"显式_{number:02d}.png"
            add_marker(source, path, labels[(number - 1) % len(labels)])
            group = "显式AI标识"
            expected_visible = True
            expected_implicit = False
            metadata_read = True
        elif number <= 40:
            path = OUT / f"无标识_{number - 20:02d}.jpg"
            path.write_bytes(source.read_bytes())
            group = "无标识"
            expected_visible = False
            expected_implicit = False
            metadata_read = True
        else:
            name = f"隐式_{number - 40:02d}.jpg"
            payload = {"generated_by": "web-round2-test", "source": source_url(seed), "created_at": "2026-12-19"}
            path = WRITTEN / name
            path.write_bytes(write_metadata(client, source.read_bytes(), name, payload))
            readback = read_metadata(client, path.read_bytes(), name)
            metadata_read = bool(readback.get("candidates"))
            readback_ok += int(metadata_read)
            group = "隐式元数据标识"
            expected_visible = False
            expected_implicit = True

        result = inspect_image(path.read_bytes(), path.name)
        predicted_visible = result["level"] == "confirmed"
        predicted_implicit = bool(result["metadata_hits"])
        rows.append(
            {
                "file": path.name,
                "group": group,
                "source_url": source_url(seed),
                "expected_visible": expected_visible,
                "predicted_visible": predicted_visible,
                "expected_implicit": expected_implicit,
                "predicted_implicit": predicted_implicit,
                "metadata_readback": metadata_read,
                "status": result["status"],
                "marker_hits": result["marker_hits"],
                "metadata_hits": result["metadata_hits"],
            }
        )

    registry_path = OUT / "registry.json"
    app_module.REGISTRY_PATH = registry_path
    for index, row in enumerate(rows, start=1):
        response = client.post(
            "/api/records",
            json={
                "title": f"第二轮网络测试作品 {index:02d}",
                "creator": "公开网络测试集",
                "source": row["source_url"],
                "license": "测试用途，来源链接已记录",
                "status": row["status"],
                "notes": f"{row['group']} · {row['file']}",
            },
        )
        if response.status_code != 201:
            raise RuntimeError(response.get_data(as_text=True))
    export = client.get("/api/records/export")
    (OUT / "AIGC作品素材登记-web60.csv").write_bytes(export.data)

    visible_correct = sum(row["expected_visible"] == row["predicted_visible"] for row in rows)
    implicit_correct = sum(row["expected_implicit"] == row["predicted_implicit"] for row in rows)
    report = {
        "source": "Picsum Photos public image service",
        "seed_range": "61-120",
        "total": 60,
        "groups": {"显式AI标识": 20, "无标识": 20, "隐式元数据标识": 20},
        "visible_marker_correct": visible_correct,
        "visible_marker_accuracy": round(visible_correct / 60, 3),
        "implicit_metadata_correct": implicit_correct,
        "implicit_metadata_accuracy": round(implicit_correct / 60, 3),
        "metadata_readback": readback_ok,
        "registered": len(rows),
        "csv_exported": export.status_code == 200,
        "passed": visible_correct >= 54 and implicit_correct == 60 and readback_ok == 20 and export.status_code == 200,
        "rows": rows,
    }
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, ensure_ascii=False))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
