"""用 renju.net 真实赛事棋谱预训练贪心权重。

数据来源：国际连珠联盟 RenjuNet 对局数据库（https://www.renju.net/game/），
历年来全球锦标赛的真实对局，日更。使用条款要求非商业、仅限离线使用、
禁止用于任何网站或在线系统——所以棋谱原文只落在本机 .tmp/renju_data/
（已被 .gitignore 排除，不进仓库），随应用发布的只有训练产出的 12 个权重
（模型参数，不是棋谱内容）。

流程：下载 XML 数据库 → 抽取指定规则的对局 → 重放校验 → 喂给 tuning.train()。
训练直接落盘 data/greedy_model.json，与页面上的「训练」按钮同一出口。

    python tools/import_renju.py                # 默认下载 3000 盘 Classic 规则
    python tools/import_renju.py --games 500    # 少喂一点，跑得快
    python tools/import_renju.py --rule 1       # Classic；其它连珠规则变体同样带禁手

下载产物约 8 MB（gzip）+ 45 MB（解压），只会下载一次，之后复用本地缓存。
"""

from __future__ import annotations

import argparse
import gzip
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.gomoku import tuning  # noqa: E402
from server.gomoku.tuning import _alpha, baseline_params, get_model  # noqa: E402

DOWNLOAD_URL = "https://www.renju.net/game/download/"
DATA_DIR = ROOT / ".tmp" / "renju_data"
GZ_FILE = DATA_DIR / "renjunet.xml.gz"
XML_FILE = DATA_DIR / "renjunet.xml"


def download(force: bool = False) -> None:
    """下载或复用本地缓存。renju.net 的库日更，force=True 可强制重下。"""
    if GZ_FILE.exists() and XML_FILE.exists() and not force:
        age_days = (time.time() - GZ_FILE.stat().st_mtime) / 86400
        print(f"复用本地缓存（{age_days:.1f} 天前下载，--force 可重下）")
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print(f"下载 {DOWNLOAD_URL} ...")
    started = time.time()
    req = urllib.request.Request(DOWNLOAD_URL, headers={"User-Agent": "gomoku-match-lab/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read()
    GZ_FILE.write_bytes(body)
    XML_FILE.write_bytes(gzip.decompress(body))
    print(f"完成：{len(body) // 1024} KB 压缩 / {len(XML_FILE.read_bytes()) // 1024} KB 解压"
          f"（{time.time() - started:.1f}s）")


def parse_move(token: str) -> list[int]:
    """'h8' -> [7, 7]：字母列 a..o，数字行 1..15。"""
    return [ord(token[0].lower()) - ord("a"), int(token[1:]) - 1]


def load_games(rule: str) -> list[list[int]]:
    xml = XML_FILE.read_text(encoding="utf-8")
    blocks = re.findall(
        r'<game [^>]*rule="%s"[^>]*>\s*<move>([^<]+)</move>' % rule, xml
    )
    games = []
    for text in blocks:
        tokens = text.split()
        coords = [parse_move(t) for t in tokens]
        if all(0 <= x < 15 and 0 <= y < 15 for x, y in coords):
            games.append(coords)
    return games


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--games", type=int, default=3000, help="取多少盘（默认 3000）")
    ap.add_argument("--rule", default="1", help="renju.net 规则编号（1=Classic）")
    ap.add_argument("--force", action="store_true", help="忽略缓存重新下载")
    args = ap.parse_args()

    download(force=args.force)
    games = load_games(args.rule)
    print(f"rule={args.rule} 可用对局 {len(games)} 盘，取 {min(args.games, len(games))} 盘")
    if not games:
        print("没有可用对局，检查 --rule 是否正确")
        return 1

    records = [{"moves": g, "name": "renjunet"} for g in games[: args.games]]
    started = time.time()
    result = tuning.train(records)
    model = get_model()

    print(f"\n耗时 {time.time() - started:.1f}s | 样本 {result['samples']}"
          f" | 训练 {result['train_samples']} 验证 {result['eval_samples']}")
    ev, before = result["eval"], result["eval_before"]
    print("验证集（末 1/5 局面）：")
    print(f"  top-1 {before['top1']:.3f} -> {ev['top1']:.3f}"
          f" | top-3 {before['top3']:.3f} -> {ev['top3']:.3f}"
          f" | 平均排名 {before['rank']:.2f} -> {ev['rank']:.2f}")
    print(f"防守系数 alpha：手写 {_alpha(baseline_params()):.3f} -> {model.alpha:.3f}")
    print(f"\n权重已落盘 data/greedy_model.json（棋谱原文留在 .tmp/renju_data/，不入仓库）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
