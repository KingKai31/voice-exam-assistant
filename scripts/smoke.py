"""Boot the app with NO keys on a free port and check /health, / and /config."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get(url):
    with urllib.request.urlopen(url, timeout=3) as r:
        return r.status, r.read().decode()


def main():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if "KEY" not in k and "TOKEN" not in k}
    env.update(DB_URL=f"sqlite:///{tmp}/db/exam.db", AUDIO_DIR=f"{tmp}/audio", DIAGRAM_DIR=f"{tmp}/dia")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                          "--port", str(port)], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                st, body = get(base + "/health")
                break
            except OSError:
                time.sleep(0.2)
        else:
            sys.exit("smoke FAIL: app did not start")
        assert st == 200 and json.loads(body) == {"status": "ok"}, body
        st, page = get(base + "/paper")
        assert st == 200 and "<html" in page.lower(), "paper page not served"
        assert get(base + "/static/audio.js")[0] == 200, "recorder script not served"
        cfg = json.loads(get(base + "/config")[1])
        assert cfg["wispr_key_set"] is False and cfg["engine"] == "browser", cfg
        print(f"smoke OK on {base}: /health, / and /config (no keys)")
    except Exception as e:
        sys.exit(f"smoke FAIL: {e}")
    finally:
        p.terminate(); p.wait(5)


main()
