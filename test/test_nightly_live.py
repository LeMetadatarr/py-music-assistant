"""The nightly-live workflow passes the secrets that the live tests need."""
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "nightly-live.yml"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#21")
def test_the_nightly_live_job_passes_the_token():
    assert "MASS_TOKEN: ${{ secrets.MASS_TOKEN }}" in WORKFLOW.read_text()


def test_the_nightly_live_job_passes_the_server_url():
    assert "MASS_SERVER_URL: ${{ secrets.MASS_SERVER_URL }}" in WORKFLOW.read_text()
