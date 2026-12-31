import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "render_preview.py"


def write_case(tmp_path: Path, rows: list[tuple[float, float, float, float]],
               box=(5.0, 4.0, 3.0), summary: bool = True) -> Path:
    csv_path = tmp_path / "particles.csv"
    lines = ["id,x,y,z,r"] + [
        f"{i},{x},{y},{z},{r}" for i, (x, y, z, r) in enumerate(rows)
    ]
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    if summary:
        doc = {
            "status": "ok",
            "box_size": list(box),
            "placed_count": len(rows),
            "requested_count": len(rows),
        }
        (tmp_path / "summary.json").write_text(json.dumps(doc), encoding="utf-8")
    return csv_path


def run_render(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    return struct.unpack(">II", data[16:24])


VALID_ROWS = [
    (1.0, 1.0, 1.0, 0.8),
    (3.5, 1.0, 1.0, 0.9),
    (2.0, 2.5, 1.5, 0.6),
]


def test_render_valid_preview_png_and_deterministic(tmp_path):
    csv_path = write_case(tmp_path, VALID_ROWS)
    first = run_render(str(csv_path))
    assert first.returncode == 0, first.stderr
    assert "PASS" in first.stdout
    png = tmp_path / "preview.png"
    assert png.is_file()
    assert png_size(png) == (1600, 1120)
    bytes_first = png.read_bytes()

    second = run_render(str(csv_path))
    assert second.returncode == 0, second.stderr
    assert png.read_bytes() == bytes_first


def test_render_overlap_still_writes_png_but_returns_1(tmp_path):
    rows = [(1.0, 1.0, 1.0, 0.8), (1.5, 1.0, 1.0, 0.8)]
    csv_path = write_case(tmp_path, rows)
    proc = run_render(str(csv_path))
    assert proc.returncode == 1
    assert "FAIL" in proc.stdout
    png = tmp_path / "preview.png"
    assert png.is_file()
    assert png_size(png) == (1600, 1120)


def test_render_missing_box_returns_2_without_output(tmp_path):
    csv_path = write_case(tmp_path, VALID_ROWS, summary=False)
    out = tmp_path / "should_not_exist.png"
    proc = run_render(str(csv_path), "--out", str(out))
    assert proc.returncode == 2
    assert "输入错误" in proc.stderr
    assert not out.exists()


def test_render_empty_csv_draws_empty_box(tmp_path):
    csv_path = write_case(tmp_path, [], box=(10.0, 10.0, 10.0))
    proc = run_render(str(csv_path))
    assert proc.returncode == 0, proc.stderr
    assert "N=0" in proc.stdout
    png = tmp_path / "preview.png"
    assert png_size(png) == (1600, 1120)


def test_render_box_override_without_summary(tmp_path):
    csv_path = write_case(tmp_path, [(1.0, 1.0, 1.0, 0.5)], summary=False)
    out = tmp_path / "custom.png"
    proc = run_render(str(csv_path), "--box", "4", "4", "4", "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    assert out.is_file()
    assert png_size(out) == (1600, 1120)
