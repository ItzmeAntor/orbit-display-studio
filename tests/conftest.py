import os
import tempfile

import pytest

os.environ.setdefault("ORBIT_DISPLAY_HOME", tempfile.mkdtemp(prefix="orbit-tests-"))
os.environ["ORBIT_NO_ELEVATE"] = "1"  # tests never trigger UAC


@pytest.fixture()
def studio(tmp_path):
    from orbit_display.services.studio import Studio
    s = Studio(demo=True, home=tmp_path)
    yield s
    s.shutdown()


@pytest.fixture()
def api(studio):
    st = studio.start_api("127.0.0.1", 0)
    yield studio, st["base_url"], st["port"]
