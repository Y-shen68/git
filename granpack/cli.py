"""命令行入口：python -m granpack --params p.json --out runs/x"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .deposit import deposit
from .geometry import summarize_packing
from .io import write_json, write_particles_csv
from .params import ParamError, load_params

EXIT_OK = 0
EXIT_BAD_PARAMS = 2
EXIT_INCOMPLETE = 3
EXIT_INTERNAL = 4


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="granpack",
        description="重力弹道沉积：在长方体箱体内生成互不重叠的球形颗粒",
    )
    parser.add_argument("--params", required=True, help="参数 JSON 文件路径")
    parser.add_argument("--out", required=True, help="输出目录（不存在会自动创建）")
    return parser


def _force_utf8_stdio() -> None:
    """保证被重定向/管道捕获时中文输出仍为 UTF-8（Windows 默认 locale 编码）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    args = build_parser().parse_args(argv)

    try:
        params = load_params(args.params)
        raw = json.loads(Path(args.params).read_text(encoding="utf-8"))
    except ParamError as exc:
        print(f"参数错误: {exc}", file=sys.stderr)
        return EXIT_BAD_PARAMS

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    result = deposit(params)
    runtime = time.perf_counter() - t0

    centers = result.xyz
    radii = result.placed_radii
    stats = summarize_packing(centers, radii, params.box_size)

    # 引擎自检：若出现重叠或越界说明实现有 bug，不写出误导性结果
    tol = 1e-9 * max(params.box_size)
    if (stats["overlaps"] or 0) > 0 or (
        stats["min_boundary_margin"] is not None
        and stats["min_boundary_margin"] < -tol
    ):
        print(
            f"内部错误: 自检未通过 overlaps={stats['overlaps']} "
            f"min_boundary_margin={stats['min_boundary_margin']}",
            file=sys.stderr,
        )
        return EXIT_INTERNAL

    status = "ok" if result.complete else "incomplete"
    summary = {
        "schema_version": params.schema_version,
        "status": status,
        "method": params.method,
        "seed": params.seed,
        "requested_count": result.requested,
        "placed_count": result.placed,
        "failed_index": result.failed_index,
        "box_size": list(params.box_size),
        "solid_fraction": stats["solid_fraction"],
        "min_gap": stats["min_gap"],
        "overlaps": stats["overlaps"],
        "min_boundary_margin": stats["min_boundary_margin"],
        "bbox": stats["bbox"],
        "runtime_sec": round(runtime, 6),
        "params_file": "params.json",
    }

    write_json(out_dir / "params.json", raw)
    write_particles_csv(out_dir / "particles.csv", centers, radii)
    write_json(out_dir / "summary.json", summary)

    if not result.complete:
        print(
            f"放置失败: 第 {result.failed_index} 个颗粒无法放入 "
            f"（已放置 {result.placed}/{result.requested} 个，箱体容量不足）",
            file=sys.stderr,
        )
        print(f"已写出部分结果到 {out_dir}", file=sys.stderr)
        return EXIT_INCOMPLETE

    print(
        f"完成: 放置 {result.placed}/{result.requested} 个颗粒 | "
        f"密实度 {stats['solid_fraction']:.4f} | "
        f"最小间隙 {stats['min_gap'] if stats['min_gap'] is not None else 'n/a'} | "
        f"重叠 {stats['overlaps']} | 耗时 {runtime:.3f}s"
    )
    print(f"输出目录: {out_dir}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
