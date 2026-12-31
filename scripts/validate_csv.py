#!/usr/bin/env python3
"""独立验收脚本：只读 particles.csv / summary.json，不导入 granpack 任何模块。

检查项（任一项失败退出码 1，输入格式错误退出码 2，全部通过退出码 0）：
  1. CSV 表头为 id,x,y,z,r，数值有限，半径 > 0，id 唯一且连续（从 0 开始）。
  2. 每个球完全位于箱体内：r <= x <= Lx-r（y、z 同理），容差 tol*max(box)。
  3. 任意两球不重叠：球心距 >= r_i + r_j - tol*max(box)。

用法：
  python scripts/validate_csv.py runs/demo/particles.csv [--summary runs/demo/summary.json]
  python scripts/validate_csv.py particles.csv --box 10 10 10
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="颗粒堆积 CSV 独立校验器")
    parser.add_argument("csv_path", help="particles.csv 路径")
    parser.add_argument("--summary", help="summary.json 路径（默认取同目录 summary.json）")
    parser.add_argument("--box", nargs=3, type=float, metavar=("LX", "LY", "LZ"),
                        help="箱体尺寸，覆盖 summary 中的 box_size")
    parser.add_argument("--tol", type=float, default=1e-9,
                        help="相对容差（乘以箱体最大边长），默认 1e-9")
    return parser.parse_args(argv)


def load_box(args: argparse.Namespace) -> tuple[float, float, float]:
    if args.box is not None:
        box = tuple(args.box)
    else:
        summary_path = Path(args.summary) if args.summary else Path(args.csv_path).with_name("summary.json")
        if not summary_path.exists():
            raise ValueError(f"未提供 --box 且找不到摘要文件 {summary_path}")
        data = json.loads(summary_path.read_text(encoding="utf-8"))
        box = tuple(float(v) for v in data["box_size"])
    if len(box) != 3 or any(v <= 0 or not math.isfinite(v) for v in box):
        raise ValueError(f"箱体尺寸非法: {box}")
    return box  # type: ignore[return-value]


def load_particles(csv_path: Path) -> list[tuple[float, float, float, float]]:
    pts: list[tuple[float, float, float, float]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header != ["id", "x", "y", "z", "r"]:
            raise ValueError(f"CSV 表头应为 id,x,y,z,r，实际为 {header}")
        seen: set[int] = set()
        for line_no, row in enumerate(reader, start=2):
            if len(row) != 5:
                raise ValueError(f"第 {line_no} 行应有 5 列，实际 {len(row)} 列")
            try:
                pid = int(row[0])
                x, y, z, r = (float(v) for v in row[1:])
            except ValueError as exc:
                raise ValueError(f"第 {line_no} 行数值解析失败: {exc}") from exc
            if not all(math.isfinite(v) for v in (x, y, z, r)):
                raise ValueError(f"第 {line_no} 行含非有限数值")
            if r <= 0:
                raise ValueError(f"第 {line_no} 行半径必须 > 0，实际 {r}")
            if pid in seen:
                raise ValueError(f"第 {line_no} 行 id 重复: {pid}")
            seen.add(pid)
            pts.append((x, y, z, r))
    if seen != set(range(len(pts))):
        raise ValueError("id 必须为从 0 开始的连续整数")
    return pts


def validate(pts: list[tuple[float, float, float, float]],
             box: tuple[float, float, float], tol: float) -> dict:
    lx, ly, lz = box
    atol = tol * max(box)
    n = len(pts)

    # 边界检查
    min_margin = math.inf
    boundary_violations = 0
    for x, y, z, r in pts:
        margin = min(x - r, lx - x - r, y - r, ly - y - r, z - r, lz - z - r)
        min_margin = min(min_margin, margin)
        if margin < -atol:
            boundary_violations += 1

    # 全对不重叠检查
    min_gap = math.inf
    overlaps = 0
    for i in range(n):
        xi, yi, zi, ri = pts[i]
        for j in range(i + 1, n):
            xj, yj, zj, rj = pts[j]
            dx = xi - xj
            dy = yi - yj
            dz = zi - zj
            gap = math.sqrt(dx * dx + dy * dy + dz * dz) - ri - rj
            if gap < min_gap:
                min_gap = gap
            if gap < -atol:
                overlaps += 1

    volume = sum((4.0 / 3.0) * math.pi * r**3 for _, _, _, r in pts)
    return {
        "count": n,
        "box_size": list(box),
        "atol": atol,
        "solid_fraction": volume / (lx * ly * lz),
        "min_gap": None if n < 2 else min_gap,
        "min_boundary_margin": None if n == 0 else min_margin,
        "overlaps": overlaps,
        "boundary_violations": boundary_violations,
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = parse_args(argv)
    csv_path = Path(args.csv_path)
    try:
        box = load_box(args)
        pts = load_particles(csv_path)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"输入错误: {exc}", file=sys.stderr)
        return 2

    report = validate(pts, box, args.tol)
    passed = report["overlaps"] == 0 and report["boundary_violations"] == 0
    print(f"颗粒数: {report['count']}")
    print(f"箱体: {report['box_size']}")
    print(f"密实度: {report['solid_fraction']:.6f}")
    print(f"最小成对间隙: {report['min_gap'] if report['min_gap'] is not None else 'n/a'}")
    print(f"最小边界裕量: {report['min_boundary_margin'] if report['min_boundary_margin'] is not None else 'n/a'}")
    print(f"重叠对数: {report['overlaps']}")
    print(f"越界颗粒数: {report['boundary_violations']}")
    print(f"RESULT: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
