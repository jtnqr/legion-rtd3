#!/usr/bin/env python3
"""Run from any directory: python3 tests/check.py (no GPU access)."""
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
env = os.environ.copy()
env.update(VK_DRIVER_FILES="amd-only.json", VK_LOADER_DRIVERS_SELECT="*radeon*")
result = subprocess.run(
    ["bash", str(root / "bin/prime-run"), "python3", "-c",
     "import os,sys; assert os.environ['VK_DRIVER_FILES'] == "
     "'/usr/share/vulkan/icd.d/nvidia_icd.x86_64.json'; "
     "assert os.environ['VK_LOADER_DRIVERS_SELECT'] == '*nvidia*'; "
     "assert os.environ['__NV_PRIME_RENDER_OFFLOAD'] == '1'; "
     "assert sys.argv[1:] == ['argument with spaces']; sys.exit(23)",
     "argument with spaces"], env=env, check=False)
assert result.returncode == 23, result.returncode
for script in (root / "bin").iterdir():
    if script.is_file() and script.read_bytes().startswith(b"#!/usr/bin/env bash"):
        subprocess.run(["bash", "-n", str(script)], check=True)
subprocess.run(["sh", "-n", str(root / "etc/systemd/user-environment-generators/10-gpu-mode.sh")], check=True)
rules = (root / "etc/udev/rules.d/61-mutter-primary-gpu.rules").read_text()
assert 'ENV{mutter-device-preferred-primary}' not in rules
assert rules.count('TAG+="mutter-device-preferred-primary"') == 2
assert 'AMDGPU_ABM_LEVEL_ON_SAV=0' in (root / "etc/tlp.d/98-amdgpu-abm.conf").read_text()
assert "'rgb-range': new GLib.Variant('u', 2)" in (root / "patches/refresh-rate-governor.patch").read_text()
assert (root / "docs/troubleshooting.md").is_file()
print("PASS: PRIME filters, argument forwarding, exit status, shell syntax, config regressions")
