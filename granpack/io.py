"""输出写出：particles.csv 与 summary.json（及 params.json 快照）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

CSV_HEADER = "id,x,y,z,r"


def write_particles_csv(path: str | Path, centers: np.ndarray, radii: np.ndarray) -> None:
    """写出颗粒表，列固定为 id,x,y,z,r（id 从 0 开始，与生成顺序一致）。"""
    path = Path(path)
    centers = np.asarray(centers, dtype=np.float64).reshape(-1, 3)
    radii = np.asarray(radii, dtype=np.float64)
    if len(centers) != len(radii):
        raise ValueError("centers 与 radii 长度不一致")
    lines = [CSV_HEADER]
    for i, ((x, y, z), r) in enumerate(zip(centers, radii)):
        lines.append(f"{i},{x:.15g},{y:.15g},{z:.15g},{float(r):.15g}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_json(path: str | Path, data: Any) -> None:
    Path(path).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
