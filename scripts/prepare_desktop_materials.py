"""Prepare a fresh 30-image manual test set and copy it to the Desktop."""
from __future__ import annotations

import io
import json
import os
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

OUT = ROOT / "data" / "manual_test_set_30"
DOWNLOADS = OUT / "downloads"
WRITTEN = OUT / "metadata_written"
DESKTOP = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
DESKTOP_ROOT = DESKTOP / "素材"

GROUPS = {
    "01_显式AI标识": "显式AI标识",
    "02_无标识": "无标识",
    "03_隐式元数据标识": "隐式元数据标识",
}


def source_url(seed: int) -> str:
    return f"https://picsum.photos/seed/aigc-manual-{seed:02d}/1200/800"


def get_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), 34)
    return ImageFont.load_default()


def download_one(seed: int) -> Path:
    path = DOWNLOADS / f"source_{seed:02d}.jpg"
    request = urllib.request.Request(source_url(seed), headers={"User-Agent": "AIGC-manual-test/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        path.write_bytes(response.read())
    return path


def add_visible_marker(source: Path, destination: Path, label: str) -> None:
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

    seeds = list(range(31, 61))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(download_one, seeds))

    client = app.test_client()
    rows = []
    marker_labels = ["豆包生成", "即梦生成", "AI生成内容", "人工智能生成", "AIGC"]
    for offset, seed in enumerate(seeds):
        source = DOWNLOADS / f"source_{seed:02d}.jpg"
        position = offset + 1
        if position <= 10:
            label = marker_labels[(position - 1) % len(marker_labels)]
            path = OUT / f"显式_{position:02d}.png"
            add_visible_marker(source, path, label)
            expected_visible = True
            expected_implicit = False
            group = GROUPS["01_显式AI标识"]
        elif position <= 20:
            path = OUT / f"无标识_{position - 10:02d}.jpg"
            path.write_bytes(source.read_bytes())
            expected_visible = False
            expected_implicit = False
            group = GROUPS["02_无标识"]
        else:
            filename = f"隐式_{position - 20:02d}.jpg"
            payload = {
                "generated_by": "manual-web-test",
                "source": source_url(seed),
                "created_at": "2026-12-19",
            }
            written = write_metadata(client, source.read_bytes(), filename, payload)
            path = WRITTEN / filename
            path.write_bytes(written)
            expected_visible = False
            expected_implicit = True
            group = GROUPS["03_隐式元数据标识"]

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
                "status": result["status"],
                "metadata_hits": result["metadata_hits"],
            }
        )

    visible_correct = sum(row["expected_visible"] == row["predicted_visible"] for row in rows)
    implicit_correct = sum(row["expected_implicit"] == row["predicted_implicit"] for row in rows)
    report = {
        "source": "Picsum Photos public image service",
        "seed_range": "31-60",
        "total": 30,
        "visible_marker_correct": visible_correct,
        "visible_marker_accuracy": round(visible_correct / 30, 3),
        "implicit_metadata_correct": implicit_correct,
        "implicit_metadata_accuracy": round(implicit_correct / 30, 3),
        "passed": visible_correct >= 27 and implicit_correct == 30,
        "desktop_copy": False,
        "rows": rows,
    }

    if not report["passed"]:
        (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        raise SystemExit(f"测试未通过，显式 {visible_correct}/30，隐式 {implicit_correct}/30")

    for folder in GROUPS:
        (DESKTOP_ROOT / folder).mkdir(parents=True, exist_ok=True)
    for row in rows:
        source_path = OUT / row["file"]
        if row["group"] == GROUPS["03_隐式元数据标识"]:
            source_path = WRITTEN / row["file"]
        target_folder = next(key for key, value in GROUPS.items() if value == row["group"])
        shutil.copy2(source_path, DESKTOP_ROOT / target_folder / row["file"])

    manifest = {
        "说明": "全新网络图片测试集，已由本地工具先行测试",
        "来源": "Picsum Photos",
        "显式AI标识": "10张，包含豆包生成、即梦生成、AI生成内容等可见文字",
        "无标识": "10张，未写入显式或隐式AI标识",
        "隐式元数据标识": "10张，已写入AIGC_Provenance或EXIF UserComment",
        "来源链接": {row["file"]: row["source_url"] for row in rows},
    }
    DESKTOP_ROOT.joinpath("来源清单.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    report["desktop_copy"] = True
    report["desktop_root"] = str(DESKTOP_ROOT)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in report if key not in {"rows", "desktop_root"}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
