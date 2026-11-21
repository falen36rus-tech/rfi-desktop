import pytest


@pytest.fixture(autouse=True)
def isolate_correction_memory(tmp_path,monkeypatch):
    monkeypatch.setenv("RFI_MEMORY_PATH",str(tmp_path/"test-memory.sqlite3"))
    monkeypatch.setenv('RFI_DISABLE_CLOUD','1')
