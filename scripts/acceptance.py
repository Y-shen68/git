#!/usr/bin/env python3
"""第 1 周验收自动化：复跑 DoD 清单 A1–A5 并打印汇总。

用法：.venv/Scripts/python.exe scripts/acceptance.py
输出：runs/acceptance/ 下的 demo、20 个 seed、1000 颗粒基准及汇总。
"""
from __future__ import annotations

import json
import shutil
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable
OUT = ROOT / "runs" / "acceptance"


def run_granpack(params_path: Path, out_dir: Path) -> tuple[int, dict | None, str]:
    proc = subprocess.run(
        [PYTHON, "-m", "granpack", "--params", str(params_path), "--out", str(out_dir)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    summary_path = out_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else None
    return proc.returncode, summary, proc.stderr.strip()


def run_validator(out_dir: Path) -> tuple[int, str]:
    proc = subprocess.run(
        [PYTHON, str(ROOT / "scripts" / "validate_csv.py"), str(out_dir / "particles.csv")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.returncode, proc.stdout.strip()


def run_preview(out_dir: Path) -> tuple[int, float, str]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [PYTHON, str(ROOT / "scripts" / "render_preview.py"), str(out_dir / "particles.csv")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    elapsed = time.perf_counter() - t0
    return proc.returncode, elapsed, (proc.stdout + proc.stderr).strip()


def png_dimensions(path: Path) -> tuple[int, int] | None:
    """只读 PNG 签名与 IHDR，返回 (宽, 高)；不是合法 PNG 返回 None。"""
    if not path.is_file():
        return None
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    checks: list[tuple[str, bool, str]] = []

    # --- A1/A2/A3 demo：300 颗粒均匀半径，独立校验 ---
    demo_out = OUT / "demo"
    rc, summary, err = run_granpack(ROOT / "examples" / "demo_params.json", demo_out)
    vrc, vout = run_validator(demo_out)
    ok = rc == 0 and vrc == 0 and summary is not None and summary["placed_count"] == 300
    checks.append(("A1-A3 demo 300 颗粒端到端 + 独立校验", ok,
                   f"cli_rc={rc} validator_rc={vrc} | " + " ".join(
                       line for line in vout.splitlines()
                       if line.startswith(("密实度", "最小成对", "重叠", "越界", "RESULT")))))
    demo_csv_bytes = (demo_out / "particles.csv").read_bytes() if (demo_out / "particles.csv").exists() else b""

    # --- A4 同一参数复跑，CSV 逐字节一致 ---
    demo_out2 = OUT / "demo_repeat"
    rc2, _, _ = run_granpack(ROOT / "examples" / "demo_params.json", demo_out2)
    same = rc2 == 0 and (demo_out2 / "particles.csv").read_bytes() == demo_csv_bytes
    checks.append(("A4 同 seed 复跑 CSV 逐字节一致", same, "demo vs demo_repeat"))

    # --- A5a 20 个连续 seed 全部生成成功且独立校验 PASS ---
    base_doc = json.loads((ROOT / "examples" / "demo_params.json").read_text(encoding="utf-8"))
    seed_rows = []
    seed_pass = 0
    for seed in range(20):
        doc = dict(base_doc, seed=seed)
        p = OUT / f"seed_{seed:02d}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        out_dir = OUT / f"seed_{seed:02d}"
        rc, summary, _ = run_granpack(p, out_dir)
        vrc, _ = run_validator(out_dir)
        if rc == 0 and vrc == 0 and summary is not None and summary["placed_count"] == 300:
            seed_pass += 1
            seed_rows.append(summary)
    densities = [s["solid_fraction"] for s in seed_rows]
    gaps = [s["min_gap"] for s in seed_rows]
    detail = (f"passed={seed_pass}/20, 密实度 min/median/max = "
              f"{min(densities):.4f}/{statistics.median(densities):.4f}/{max(densities):.4f}, "
              f"min_gap min = {min(gaps):.3e}") if seed_rows else "no successful seeds"
    checks.append(("A5a 20 个连续 seed 全部 PASS", seed_pass == 20, detail))

    # --- A5b 1000 颗粒计时 + 独立校验 ---
    bench_out = OUT / "bench_1000"
    times = []
    final_summary = None
    bench_ok = True
    for i in range(3):
        out_dir = bench_out if i == 0 else OUT / f"bench_1000_repeat{i}"
        t0 = time.perf_counter()
        rc, summary, _ = run_granpack(ROOT / "examples" / "bench_1000.json", out_dir)
        wall = time.perf_counter() - t0
        vrc, _ = run_validator(out_dir)
        if rc != 0 or vrc != 0 or summary is None or summary["placed_count"] != 1000:
            bench_ok = False
        if summary is not None:
            times.append((summary["runtime_sec"], wall))
            final_summary = summary
    best_engine = min(t for t, _ in times) if times else float("inf")
    best_wall = min(w for _, w in times) if times else float("inf")
    ok = bench_ok and best_engine <= 5.0
    detail = (f"engine min={best_engine:.3f}s, wall(incl. 启动+校验) min={best_wall:.3f}s, "
              f"3 次: " + ", ".join(f"{t:.3f}s" for t, _ in times) +
              (f", 密实度={final_summary['solid_fraction']:.4f}" if final_summary else ""))
    checks.append(("A5b 1000 颗粒 <= 5s 且独立校验 PASS", ok, detail))

    # --- A6 可视化预览：demo 与 1000 颗粒都生成合法四格 PNG ---
    preview_parts: list[str] = []
    preview_ok = True
    for label, out_dir in (("demo", demo_out), ("bench_1000", bench_out)):
        rc, elapsed, _ = run_preview(out_dir)
        png = out_dir / "preview.png"
        dims = png_dimensions(png)
        good = rc == 0 and dims == (1600, 1120)
        preview_ok = preview_ok and good
        if dims:
            size_b = png.stat().st_size
            preview_parts.append(f"{label}: rc={rc}, {dims[0]}x{dims[1]}, {size_b}B, {elapsed:.2f}s")
        else:
            preview_parts.append(f"{label}: rc={rc}, invalid PNG")
    checks.append((
        "A6 可视化预览生成（demo 300 与 1000 颗粒）",
        preview_ok,
        " | ".join(preview_parts),
    ))

    print("=" * 72)
    all_ok = True
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        print(f"       {detail}")
        all_ok = all_ok and ok
    print("=" * 72)
    print("OVERALL:", "PASS" if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
