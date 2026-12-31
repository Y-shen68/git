import json
import os
import subprocess
import sys
from pathlib import Path

from granpack.cli import EXIT_BAD_PARAMS, EXIT_INCOMPLETE, EXIT_OK, main

ROOT = Path(__file__).resolve().parent.parent

VALID_DOC = {
    "schema_version": "0.1",
    "box": {"size": [10.0, 10.0, 10.0]},
    "particles": {
        "count": 200,
        "radius": {"type": "uniform", "min": 0.4, "max": 0.6},
    },
    "seed": 42,
    "method": "ballistic_deposition",
}


def write_params(tmp_path: Path, doc) -> Path:
    p = tmp_path / "params_in.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def test_cli_end_to_end_outputs_three_files(tmp_path, capsys):
    params_path = write_params(tmp_path, VALID_DOC)
    out_dir = tmp_path / "run"
    rc = main(["--params", str(params_path), "--out", str(out_dir)])
    assert rc == EXIT_OK
    for name in ("params.json", "particles.csv", "summary.json"):
        assert (out_dir / name).is_file(), name
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "ok"
    assert summary["placed_count"] == 200
    assert summary["requested_count"] == 200
    assert summary["overlaps"] == 0
    assert summary["min_gap"] > 0
    assert summary["min_boundary_margin"] >= 0
    assert summary["seed"] == 42
    assert summary["params_file"] == "params.json"
    assert 0 < summary["solid_fraction"] < 1
    csv_lines = (out_dir / "particles.csv").read_text(encoding="utf-8").splitlines()
    assert csv_lines[0] == "id,x,y,z,r"
    assert len(csv_lines) == 201
    # 参数快照与输入一致
    snapshot = json.loads((out_dir / "params.json").read_text(encoding="utf-8"))
    assert snapshot == VALID_DOC
    captured = capsys.readouterr()
    assert "完成" in captured.out


def test_cli_reproducible_csv(tmp_path):
    params_path = write_params(tmp_path, VALID_DOC)
    out1, out2 = tmp_path / "run1", tmp_path / "run2"
    assert main(["--params", str(params_path), "--out", str(out1)]) == EXIT_OK
    assert main(["--params", str(params_path), "--out", str(out2)]) == EXIT_OK
    assert (out1 / "particles.csv").read_bytes() == (out2 / "particles.csv").read_bytes()


def test_cli_invalid_json_returns_bad_params(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    rc = main(["--params", str(p), "--out", str(tmp_path / "out")])
    assert rc == EXIT_BAD_PARAMS
    assert "参数错误" in capsys.readouterr().err


def test_cli_invalid_semantics_returns_bad_params(tmp_path, capsys):
    doc = json.loads(json.dumps(VALID_DOC))
    doc["particles"]["radius"] = {"type": "constant", "value": 99.0}
    p = write_params(tmp_path, doc)
    rc = main(["--params", str(p), "--out", str(tmp_path / "out")])
    assert rc == EXIT_BAD_PARAMS
    assert "参数错误" in capsys.readouterr().err


def test_cli_missing_params_file(tmp_path, capsys):
    rc = main(["--params", str(tmp_path / "nope.json"), "--out", str(tmp_path / "out")])
    assert rc == EXIT_BAD_PARAMS


def test_cli_incomplete_placement_writes_partial_with_exit_code_3(tmp_path, capsys):
    doc = {
        "schema_version": "0.1",
        "box": {"size": [2.0, 2.0, 2.0]},
        "particles": {"count": 2, "radius": {"type": "constant", "value": 1.0}},
        "seed": 0,
    }
    p = write_params(tmp_path, doc)
    out_dir = tmp_path / "out"
    rc = main(["--params", str(p), "--out", str(out_dir)])
    assert rc == EXIT_INCOMPLETE
    err = capsys.readouterr().err
    assert "放置失败" in err and "1/2" in err
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "incomplete"
    assert summary["placed_count"] == 1
    assert summary["failed_index"] == 1
    lines = (out_dir / "particles.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2


def test_python_m_granpack_subprocess(tmp_path):
    params_path = write_params(tmp_path, VALID_DOC)
    out_dir = tmp_path / "sub"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "granpack", "--params", str(params_path), "--out", str(out_dir)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    assert (out_dir / "particles.csv").is_file()
    assert "完成" in proc.stdout
