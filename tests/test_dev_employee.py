

from grp_app.auth import dev_employee


def test_pinned_seed_is_read_in_place_and_tampering_fails(tmp_path, monkeypatch):
    assert len(dev_employee.approved_seed_directory()) == 126
    path = tmp_path / "seed.sql"
    path.write_text("tampered", encoding="utf-8")
    monkeypatch.setattr(dev_employee, "SEED_PATH", path)
    assert dev_employee.approved_seed_directory() == {}




