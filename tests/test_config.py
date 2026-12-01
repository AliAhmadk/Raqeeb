from app import config


def test_parse_variants():
    txt = "﻿# c\r\nexport DIFY_API_KEY = \"app-abc\"\r\nDIFY_BASE_URL=https://x/v1 # note\r\nEMPTY=\r\n"
    d = config._parse(txt)
    assert d["DIFY_API_KEY"] == "app-abc"
    assert d["DIFY_BASE_URL"] == "https://x/v1"
    assert d["EMPTY"] == ""


def test_diag_hints(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.delenv("DIFY_API_KEY", raising=False)
    assert config.env_diag()["hint"] == "no_env"
    (tmp_path / ".env.example").write_text("DIFY_API_KEY=app-zzz\n")
    assert config.env_diag()["hint"] == "in_example"
    (tmp_path / ".env.txt").write_text("x")
    assert config.env_diag()["hint"] == "wrong_name"
    (tmp_path / ".env").write_text("DIFY_API_KEY=\n")
    assert config.env_diag()["hint"] == "key_empty"
    (tmp_path / ".env").write_text("OTHER=1\n")
    assert config.env_diag()["hint"] == "key_missing"
    monkeypatch.setenv("DIFY_API_KEY", "app-1")
    assert config.env_diag()["hint"] == "ok"
