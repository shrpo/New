"""SHRP Core - No-Torch Import Tests."""

import subprocess
import sys


def test_shrp_importable_without_torch():
    """Test that importing shrp modules works when torch is not available."""
    code = (
        "import sys; sys.modules['torch'] = None; "
        "import shrp, shrp.text, shrp.text.manager, shrp.text.coroutines"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        cwd=".",
    )
    assert result.returncode == 0, f"stdout: {result.stdout}\nstderr: {result.stderr}"
