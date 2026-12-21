#!/usr/bin/env python3
"""README, bilingual mirror and visual-asset checks (stdlib only).

Run from the repository root:  python scripts/check_readme.py
"""

from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if (ROOT / "src" / "regtools").is_dir():
    REPO = "regtools"
elif (ROOT / "app" / "services" / "backtest_service.py").is_file():
    REPO = "stock-ai-lab"
else:
    REPO = ROOT.name

MAX_GIF_BYTES = 3_000_000
MAX_STATIC_PNG_BYTES = 320_000
MAX_SCREENSHOT_BYTES = 900_000
MAX_HANDBOOK_BYTES = 400_000

CONFIGS = {
    "regtools": {
        "static_pngs": [
            "architecture.png",
            "architecture.zh-CN.png",
            "excel-input-preview.png",
            "excel-input-preview.zh-CN.png",
            "generated-rtl-preview.png",
            "generated-rtl-preview.zh-CN.png",
        ],
        "gifs": ["demo.gif", "demo.zh-CN.gif"],
        "handbook": ["handbook-preview.png"],
        "screenshots": [],
        "zh_required": ["architecture.zh-CN.png", "excel-input-preview.zh-CN.png", "generated-rtl-preview.zh-CN.png", "demo.zh-CN.gif"],
        "en_required": ["architecture.png", "excel-input-preview.png", "generated-rtl-preview.png", "demo.gif"],
        "ai_files": ["llms.zh-CN.txt", "llms.txt", "AGENTS.zh-CN.md", "AGENTS.md"],
    },
    "stock-ai-lab": {
        "static_pngs": ["architecture.png", "architecture.zh-CN.png"],
        "gifs": ["demo.gif", "demo.zh-CN.gif"],
        "handbook": [],
        "screenshots": ["screenshot-lists.png", "screenshot-analysis.png", "screenshot-backtest.png"],
        "zh_required": ["architecture.zh-CN.png", "demo.zh-CN.gif"],
        "en_required": ["architecture.png", "demo.gif"],
        "ai_files": ["llms.zh-CN.txt", "llms.txt", "AGENTS.zh-CN.md", "AGENTS.md"],
    },
}

EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]"
)
MD_IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
HTML_IMG_RE = re.compile(r'<img[^>]+src="([^"]+)"', re.IGNORECASE)
RAW_PREFIX = f"https://raw.githubusercontent.com/Zhangfan-io/{REPO}/main/"


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    return struct.unpack(">II", head[16:24])


def gif_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as fh:
        head = fh.read(10)
    if head[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("not a GIF")
    return struct.unpack("<HH", head[6:10])


def extract_images(text: str) -> list[str]:
    refs = MD_IMG_RE.findall(text) + HTML_IMG_RE.findall(text)
    return [r.strip() for r in refs]


def local_path(ref: str) -> Path | None:
    if ref.startswith(("http://", "https://")):
        if ref.startswith(RAW_PREFIX):
            return ROOT / ref[len(RAW_PREFIX):].split("?")[0]
        return None
    return ROOT / ref.split("?")[0]


def check() -> list[str]:
    cfg = CONFIGS.get(REPO)
    if cfg is None:
        return [f"unknown repository name: {REPO} (expected one of {sorted(CONFIGS)})"]
    errors: list[str] = []

    zh = ROOT / "README.md"
    en = ROOT / "README.en.md"
    for p in (zh, en):
        if not p.is_file():
            errors.append(f"missing {p.name}")
    if errors:
        return errors
    zh_text = zh.read_text(encoding="utf-8")
    en_text = en.read_text(encoding="utf-8")

    # Language switch
    if "README.en.md" not in zh_text:
        errors.append("README.md must link to README.en.md (language switch)")
    if "README.md" not in en_text:
        errors.append("README.en.md must link to README.md (language switch)")

    # Required files
    for name in cfg["ai_files"] + ["LICENSE"]:
        if not (ROOT / name).is_file():
            errors.append(f"missing required file: {name}")

    # H2 mirror count
    zh_h2 = [l for l in zh_text.splitlines() if l.startswith("## ")]
    en_h2 = [l for l in en_text.splitlines() if l.startswith("## ")]
    if len(zh_h2) != len(en_h2):
        errors.append(f"H2 section count differs: README.md={len(zh_h2)} vs README.en.md={len(en_h2)}")

    # AI sections
    if "给 AI 的说明" not in zh_text:
        errors.append("README.md missing '## 给 AI 的说明' section")
    if "For AI assistants" not in en_text:
        errors.append("README.en.md missing '## For AI assistants' section")

    # Writing hygiene: no bold/backticks inside tables, no bold spam, no keyword dumping
    for label, text in (("README.md", zh_text), ("README.en.md", en_text)):
        for line in text.splitlines():
            if line.lstrip().startswith("|"):
                if "`" in line:
                    errors.append(f"{label}: inline code is not allowed inside tables: {line[:70]}")
                if "**" in line:
                    errors.append(f"{label}: bold is not allowed inside tables: {line[:70]}")
        bold_spans = re.findall(r"\*\*[^*\n]+\*\*", text)
        if len(bold_spans) > 3:
            errors.append(f"{label}: too many bold spans ({len(bold_spans)} > 3)")
        for banned in ("<sub>", "关键词：", "Keywords:", "Keywords :"):
            if banned in text:
                errors.append(f"{label}: avoid keyword dumping / decorative tag: {banned}")
        table_count = sum(1 for l in text.splitlines() if l.lstrip().startswith("|"))
        if table_count > 0:
            # count contiguous tables (header + separator + rows)
            tables = len(re.findall(r"\n\s*\|[^\n]*\|\s*\n\s*\|[\s:|-]+\|\s*\n", text))
            if tables > 2:
                errors.append(f"{label}: too many tables ({tables} > 2)")
        code_fences = text.count("```")
        if code_fences > 20:
            errors.append(f"{label}: too many code fences ({code_fences // 2})")

    # Improper doc references
    for label, text in (("README.md", zh_text), ("README.en.md", en_text)):
        if "README.zh-CN" in text:
            errors.append(f"{label} still references removed README.zh-CN")

    # Emoji anywhere in headings; decorative symbols discouraged
    for label, text in (("README.md", zh_text), ("README.en.md", en_text)):
        for line in text.splitlines():
            if line.startswith("#") and EMOJI_RE.search(line):
                errors.append(f"{label}: emoji in heading: {line[:60]}")

    # Images
    zh_refs = extract_images(zh_text)
    en_refs = extract_images(en_text)
    for label, refs in (("README.md", zh_refs), ("README.en.md", en_refs)):
        for ref in refs:
            lp = local_path(ref)
            if lp is not None and not lp.is_file():
                errors.append(f"{label}: image not found -> {ref}")

    zh_names = {Path(r).name for r in zh_refs}
    en_names = {Path(r).name for r in en_refs}
    for name in cfg["zh_required"]:
        if name not in zh_names:
            errors.append(f"README.md (Chinese primary) must reference {name}")
        if name in en_names:
            errors.append(f"README.en.md must not use Chinese-only visual {name}")
    for name in cfg["en_required"]:
        if name not in en_names:
            errors.append(f"README.en.md must reference {name}")
        if name in zh_names:
            errors.append(f"README.md must use Chinese localized visual, not {name}")
    for name in cfg["screenshots"]:
        if name not in zh_names or name not in en_names:
            errors.append(f"screenshot {name} must be referenced in both READMEs")

    # English localized diagrams/GIFs must use raw absolute URLs (works on PyPI too)
    for ref in en_refs:
        name = Path(ref).name
        if name in cfg["en_required"] and not ref.startswith(RAW_PREFIX):
            errors.append(f"README.en.md image should use raw.githubusercontent.com absolute URL: {ref}")

    img_dir = ROOT / "docs" / "images"
    for name in cfg["static_pngs"]:
        p = img_dir / name
        if not p.is_file():
            errors.append(f"missing generated PNG: docs/images/{name}")
            continue
        try:
            w, h = png_size(p)
        except Exception as exc:
            errors.append(f"bad PNG docs/images/{name}: {exc}")
            continue
        if w != 1600:
            errors.append(f"docs/images/{name}: width must be 1600, got {w}")
        if h > 1000:
            errors.append(f"docs/images/{name}: height {h} exceeds 1000")
        if p.stat().st_size > MAX_STATIC_PNG_BYTES:
            errors.append(f"docs/images/{name}: {p.stat().st_size} bytes > {MAX_STATIC_PNG_BYTES}")

    for name in cfg["handbook"]:
        p = img_dir / name
        if p.is_file():
            w, h = png_size(p)
            if w > 1600:
                errors.append(f"docs/images/{name}: width {w} > 1600")
            if p.stat().st_size > MAX_HANDBOOK_BYTES:
                errors.append(f"docs/images/{name}: too large ({p.stat().st_size} bytes)")

    for name in cfg["gifs"]:
        p = img_dir / name
        if not p.is_file():
            errors.append(f"missing GIF: docs/images/{name}")
            continue
        try:
            w, h = gif_size(p)
        except Exception as exc:
            errors.append(f"bad GIF docs/images/{name}: {exc}")
            continue
        if (w, h) != (1280, 720):
            errors.append(f"docs/images/{name}: must be 1280x720, got {w}x{h}")
        if p.stat().st_size > MAX_GIF_BYTES:
            errors.append(f"docs/images/{name}: {p.stat().st_size} bytes > {MAX_GIF_BYTES}")

    for name in cfg["screenshots"]:
        p = img_dir / name
        if not p.is_file():
            errors.append(f"missing screenshot: docs/images/{name}")
            continue
        w, h = png_size(p)
        if w > 1100:
            errors.append(f"docs/images/{name}: screenshot width {w} > 1100")
        if p.stat().st_size > MAX_SCREENSHOT_BYTES:
            errors.append(f"docs/images/{name}: screenshot too large ({p.stat().st_size} bytes)")

    return errors


def main() -> int:
    errors = check()
    if errors:
        print("README check FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"README check OK ({REPO}): bilingual mirror, localized assets, sizes and AI files verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
