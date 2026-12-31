import numpy as np

from granpack.deposit import deposit
from granpack.io import write_particles_csv
from granpack.params import parse_params

DEMO_DOC = {
    "schema_version": "0.1",
    "box": {"size": [10.0, 10.0, 10.0]},
    "particles": {
        "count": 300,
        "radius": {"type": "uniform", "min": 0.4, "max": 0.6},
    },
    "seed": 42,
    "method": "ballistic_deposition",
}


def test_same_seed_identical_arrays_and_csv_bytes(tmp_path):
    params = parse_params(DEMO_DOC)
    r1 = deposit(params)
    r2 = deposit(params)
    assert np.array_equal(r1.xyz, r2.xyz)
    assert np.array_equal(r1.radii, r2.radii)

    p1, p2 = tmp_path / "a.csv", tmp_path / "b.csv"
    write_particles_csv(p1, r1.xyz, r1.placed_radii)
    write_particles_csv(p2, r2.xyz, r2.placed_radii)
    assert p1.read_bytes() == p2.read_bytes()


def test_different_seed_differs():
    r1 = deposit(parse_params(DEMO_DOC))
    doc = dict(DEMO_DOC, seed=43)
    r2 = deposit(parse_params(doc))
    assert not np.array_equal(r1.xyz, r2.xyz)


def test_csv_has_expected_header_and_row_count(tmp_path):
    r = deposit(parse_params(DEMO_DOC))
    p = tmp_path / "particles.csv"
    write_particles_csv(p, r.xyz, r.placed_radii)
    lines = p.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "id,x,y,z,r"
    assert len(lines) == 1 + 300
    first = lines[1].split(",")
    assert first[0] == "0"
    assert len(first) == 5
