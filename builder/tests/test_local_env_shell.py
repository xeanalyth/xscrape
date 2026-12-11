"""Guard the shell-side .env.dev loader used by the deployment scripts.

``tools/local_env.py`` documents that caller-provided environment variables win
over the gitignored file. The shell loader must match, otherwise the documented
``NO_PROXY=... ./install.sh --stash-container stash`` invocation gets clobbered by .env.dev.
"""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOADER = ROOT / "tools" / "local_env.sh"


def test_shell_loader_fills_unset_and_keeps_environment(tmp_path):
    env_file = tmp_path / "env"
    env_file.write_text(
        "# comment\n"
        "FROM_FILE=file\n"
        "OVERRIDDEN=file\n"
        'QUOTED="a=b c"\n'
        "export EXPORTED=yes\n",
        encoding="utf-8",
    )
    script = (
        f'. "{LOADER}"\n'
        f'load_local_env "{env_file}"\n'
        'printf "%s|%s|%s|%s\\n" '
        '"$FROM_FILE" "$OVERRIDDEN" "$QUOTED" "$EXPORTED"\n'
    )
    env = {"PATH": os.environ.get("PATH", ""), "OVERRIDDEN": "environment"}
    result = subprocess.run(
        [shutil.which("bash") or "/bin/bash", "-c", script],
        capture_output=True, text=True, env=env, check=True)

    assert result.stdout.strip() == "file|environment|a=b c|yes"
