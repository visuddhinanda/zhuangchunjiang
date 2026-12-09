#!/usr/bin/env python3
"""
01_download.py
==============
从 agama.buddhason.org 下载指定经典的汉巴对照 HTML 页面，
保存至 html/{corpus}/ 目录，并生成 meta.toml 供后续对齐使用。

用法：
    python src/01_download.py --corpus milinda --start 1 --end 36
    python src/01_download.py --corpus note --start 1 --end 10 --digits 2
"""

import argparse
import logging
import sys
import time
from pathlib import Path
import json

import requests

log = logging.getLogger(__name__)


# ── 常量 ──────────────────────────────────────────────────────────────────────
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://agama.buddhason.org/",
    "Accept": "text/html,application/xhtml+xml",
}

# 已知经典的 URL 模板与 WikiPali book_id
# n_digits: 章节编号的位数，0 表示不补零（原样使用），>0 表示补零到指定位数
CORPUS_CONFIG = {
    "dn": {
        "url_template": "https://agama.buddhason.org/DN/DN{n}.htm",
        "book_id": 93,
        "n_digits": 2,
    },
    "dn3": {
        # DN 第三卷 24–34 经，html/dn3 是从 html/dn 分出的
        "url_template": "https://agama.buddhason.org/DN/DN{n}.htm",
        "book_id": 95,
        "n_digits": 2,
    },
    "mn": {
        "url_template": "https://agama.buddhason.org/MN/MN{n}.htm",
        "book_id": 164,
        "book_ids": [164, 165, 166],
        "n_digits": 3,
    },
    "sn": {
        "url_template": "https://agama.buddhason.org/SN/SN{n}.htm",
        "book_id": 167,
        "book_ids": [167, 168, 169, 170, 171],
        "n_digits": 4,
    },
    "an": {
        "url_template": "https://agama.buddhason.org/AN/AN{n}.htm",
        # 跨十一卷：1–9 集 = 84–92，10 集 = 82，11 集 = 83
        "book_id": 84,
        "book_ids": [84, 85, 86, 87, 88, 89, 90, 91, 92, 82, 83],
        "n_digits": 4,
        "end": 1764,
    },
    "dhammapada": {
        "url_template": "https://agama.buddhason.org/Dh/Dh{n}.htm",
        "book_id": 156,
        "n_digits": 0,
        "end": 26,
    },
    "udana": {
        "url_template": "https://agama.buddhason.org/Ud/Ud{n}.htm",
        "book_id": 157,
        "n_digits": 2,
        "end": 80,
    },
    "itivuttaka": {
        "url_template": "https://agama.buddhason.org/It/It{n}.htm",
        "book_id": 158,
        "n_digits": 3,
        "end": 112,
    },
    "vimanavatthu": {
        "url_template": "https://agama.buddhason.org/Vi/Vi{n}.htm",
        "book_id": 160,
        "n_digits": 0,
        "end": 85,
    },
    "petavatthu": {
        "url_template": "https://agama.buddhason.org/Pv/Pv{n}.htm",
        "book_id": 161,
        "n_digits": 0,
        "end": 51,
    },
    "theragatha": {
        "url_template": "https://agama.buddhason.org/Th/Th{n}.htm",
        "book_id": 162,
        "n_digits": 0,
        "end": 112,
    },
    "therigatha": {
        "url_template": "https://agama.buddhason.org/Ti/Ti{n}.htm",
        "book_id": 163,
        "n_digits": 0,
        "end": 73,
    },
    "apadana": {
        "url_template": "https://agama.buddhason.org/Ap/Ap{n}.htm",
        # 跨两卷：143、144
        "book_id": 143,
        "book_ids": [143, 144],
        "n_digits": 0,
        "end": 603,
    },
    "buddhavamsa": {
        "url_template": "https://agama.buddhason.org/Bv/Bv{n}.htm",
        "book_id": 145,
        "n_digits": 0,
        "end": 29,
    },
    "cariyapitaka": {
        "url_template": "https://agama.buddhason.org/Cp/Cp{n}.htm",
        "book_id": 146,
        "n_digits": 0,
        "end": 35,
    },
    "jataka": {
        # 网站有 117 页，只有 Ja1–11 有汉译
        "url_template": "https://agama.buddhason.org/Ja/Ja{n}.htm",
        "book_id": 148,
        "book_ids": [148, 147],
        "n_digits": 0,
        "end": 11,
    },
    "milinda": {
        "url_template": "https://agama.buddhason.org/Mi/Mi{n}.htm",
        "book_id": 152,
        "n_digits": 0,  # 不补零，原本就是 1, 2, 3...
    },
    "nidesa": {
        "url_template": "https://agama.buddhason.org/Ni/Ni{n}.htm",
        "book_id": 149,
        "book_ids": [149, 150],
        "n_digits": 0,  # 不补零，原本就是 1, 2, 3...
    },
    "suttanipata": {
        "url_template": "https://agama.buddhason.org/Su/Su{n}.htm",
        "book_id": 159,
        "n_digits": 0,  # 不补零，原本就是 1, 2, 3...
    },
    "khuddakapatha": {
        "url_template": "https://agama.buddhason.org/Kh/Kh{n}.htm",
        "book_id": 154,
        "n_digits": 0,  # 不补零，原本就是 1, 2, 3...
    },
    "patisambhidamagga": {
        "url_template": "https://agama.buddhason.org/Ps/Ps{n}.htm",
        "book_id": 151,
        "n_digits": 0,  # 不补零，原本就是 1, 2, 3...
        "end": 30,
    },
    "note": {
        "url_template": "https://agama.buddhason.org/note/note{n}.htm",
        "book_id": 93,
        "n_digits": 0,
    },
}

# 根目录：脚本所在的 src/ 上一层
ROOT = Path(__file__).resolve().parent.parent.parent.parent


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="下载汉巴对照 HTML 页面")
    p.add_argument("--corpus", required=True, help="语料库名称，如 milinda")
    p.add_argument("--start", type=int, default=1, help="起始章节编号")
    p.add_argument("--end", type=int, required=True, help="结束章节编号")
    p.add_argument(
        "--delay", type=float, default=1.0, help="每次请求间隔秒数（默认 1.0）"
    )
    p.add_argument(
        "--digits",
        type=int,
        default=None,
        help="章节编号位数，0=不补零，>0=补零到指定位数，不指定则使用配置文件默认值",
    )
    return p.parse_args()


def format_chapter_num(n: int, digits: int) -> str:
    """
    根据位数格式化章节编号

    Args:
        n: 章节编号
        digits: 位数，0 表示不补零，返回原数字字符串

    Returns:
        格式化后的字符串
    """
    if digits <= 0:
        return str(n)
    return str(n).zfill(digits)


def build_url(template: str, n: int, digits: int) -> str:
    """
    构建 URL，支持两种替换模式：
    - {n}: 使用格式化后的编号
    - {n_raw}: 使用原始编号（不补零）

    例如：template = "https://example.com/page{n}.htm" 配合 digits=3
          n=5 -> "https://example.com/page005.htm"
    """
    formatted_n = format_chapter_num(n, digits)
    # 为了兼容，同时也提供原始编号的替换（如果有需要）
    raw_n = str(n)
    return template.format(n=formatted_n, n_raw=raw_n)


def get_filename(n: int, digits: int) -> str:
    """生成 HTML 文件名，如 001.html, 002.html..."""
    formatted_n = format_chapter_num(n, digits)
    return f"{formatted_n}.html"


def fetch_page(url: str, delay: float) -> str:
    """抓取单页 HTML，失败时抛出异常。"""
    log.info("GET %s", url)
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    # 确保编码正确：网站声明 charset=utf-8
    resp.encoding = "utf-8"
    time.sleep(delay)
    return resp.text


def save_html(out_dir: Path, filename: str, html: str) -> None:
    """将 HTML 写入文件，使用 UTF-8 编码。"""
    out_path = out_dir / filename
    out_path.write_text(html, encoding="utf-8")
    log.info("  已保存 → %s", out_path)


def write_meta(
    out_dir: Path, corpus: str, book_id: int, start: int, end: int, n_digits: int
) -> None:
    """生成 meta.toml，供 02_align.py 读取。"""
    meta = {
        "corpus": corpus,
        "book_id": book_id,
        "chapter_start": start,
        "chapter_end": end,
        "n_digits": n_digits,  # 保存位数信息供后续处理
        # para_start / para_end 由 02_align.py 在对齐后回填
        # 这里先写占位值 0
        "para_start": 0,
        "para_end": 0,
    }
    meta_path = out_dir / "meta.toml"
    with meta_path.with_suffix(".json").open("w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    log.info("meta.toml 已写入 → %s", meta_path)


def launch(corpus, start, end):
    # 每次请求间隔秒数
    delay = 1.0

    log.info("download %s start %d end %d", corpus, start, end)
    # args = parse_args()

    if corpus not in CORPUS_CONFIG:
        log.error("未知 corpus: %s，支持: %s", corpus, list(CORPUS_CONFIG))
        sys.exit(1)

    cfg = CORPUS_CONFIG[corpus]

    # 确定位数：优先使用命令行参数，否则使用配置文件
    n_digits = cfg.get("n_digits", 0)

    log.info(
        "语料: %s, 编号位数: %s %s",
        corpus,
        n_digits,
        "(不补零)" if n_digits <= 0 else f"(补零到 {n_digits} 位)",
    )

    out_dir = ROOT / "html" / corpus
    out_dir.mkdir(parents=True, exist_ok=True)

    failed = []

    for n in range(start, end + 1):
        url = build_url(cfg["url_template"], n, n_digits)
        filename = get_filename(n, n_digits)
        if (out_dir / filename).exists():
            # 已下载的不重抓，便于断点续跑
            continue

        try:
            html = fetch_page(url, delay)
            save_html(out_dir, filename, html)
        except requests.HTTPError as e:
            log.error("HTTP 错误 n=%d (url=%s): %s", n, url, e)
            failed.append(n)
        except Exception as e:
            log.error("下载失败 n=%d (url=%s): %s", n, url, e)
            failed.append(n)

    # 写入 meta.toml（即使有失败也写，方便重试）
    write_meta(out_dir, corpus, cfg["book_id"], start, end, n_digits)

    if failed:
        log.warning("以下章节下载失败，请手动重试: %s", failed)
        sys.exit(1)
    else:
        log.info("全部 %d 章节下载完毕。", end - start + 1)
