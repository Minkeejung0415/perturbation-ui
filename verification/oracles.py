"""Independent oracles: read system state directly, never UI text."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
from pathlib import Path

_PROC_RE = re.compile(r"ros2_control_node|gz sim|ros2 launch|spawner")
_SPAWNER_WAIT_RE = re.compile(r"Waiting for the spawner lock|Failed to acquire lock", re.I)
_LOCK_REL = Path("locks") / "ros2-control-controller-spawner.lock"


def make_workdir(out_dir, flow: str, attempt: int) -> Path:
    base = Path(os.environ.get("HOME", str(Path.home()))) / ".cache" / "expmaster" / "verify"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{flow}-attempt-{attempt}-{secrets.token_hex(4)}"
    assert not str(path).startswith("/mnt/"), "workdir must be on the Linux filesystem"
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "workdir.txt").write_text(str(path) + "\n", encoding="utf-8")
    return path


def _mode(path: Path) -> str:
    return format(stat.S_IMODE(path.stat().st_mode), "04o")


def copy_evidence(workdir, out_dir) -> Path:
    work, ev = Path(workdir), Path(out_dir) / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    for name in ("known_hosts", "bringup.json", "riser_connection.json"):
        for src in work.rglob(name):
            if src.is_file():
                shutil.copy2(src, ev / name)
                break
    modes = []
    for ak in work.rglob("authorized_keys"):
        lines = ak.read_text().splitlines()
        modes.append(f"{ak.parent.name}/ {_mode(ak.parent)}")
        modes.append(f"authorized_keys {_mode(ak)} lines={len(lines)}")
        # key type + comment only, never the key material
        (ev / "authorized_keys.txt").write_text(
            "\n".join(f"{p[0]} {p[-1]}" for p in (ln.split() for ln in lines) if p) + "\n",
            encoding="utf-8")
        break
    for csv_dir in (*work.rglob("csv"), *work.rglob("expmaster-csv")):
        if csv_dir.is_dir():
            modes.append(f"{csv_dir.name}/ {_mode(csv_dir)}")
            for f in sorted(csv_dir.iterdir()):
                modes.append(f"{f.name} {_mode(f)} {f.stat().st_size}")
    for settings in work.glob("*.yaml"):
        modes.append(f"{settings.name} {_mode(settings)}")
    (ev / "modes.txt").write_text("\n".join(modes) + "\n", encoding="utf-8")
    return ev


def fingerprint_of(pub_path) -> str | None:
    if shutil.which("ssh-keygen") is None:
        return None
    out = subprocess.run(["ssh-keygen", "-lf", str(pub_path)], capture_output=True, text=True, check=True)
    return out.stdout.split()[1]


def known_hosts_lines(path) -> tuple[int, str]:
    data = Path(path).read_bytes()
    return len(data.splitlines()), hashlib.sha256(data).hexdigest()


def authorized_keys_state(home) -> tuple[list[str], str, str]:
    ssh = Path(home) / ".ssh"
    ak = ssh / "authorized_keys"
    return ak.read_text().splitlines(), _mode(ssh), _mode(ak)


def bringup_json(home) -> dict:
    return json.loads((Path(home) / ".local" / "state" / "expmaster-ui" / "bringup.json").read_text())


def ros_processes() -> list[tuple[int, str]]:
    found = []
    for pid_dir in Path("/proc").iterdir():
        if not pid_dir.name.isdigit() or int(pid_dir.name) == os.getpid():
            continue
        try:
            args = (pid_dir / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        except OSError:
            continue
        if _PROC_RE.search(args):
            found.append((int(pid_dir.name), args))
    return found


def process_env(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes()
    env = {}
    for item in raw.split(b"\0"):
        if b"=" in item:
            k, _, v = item.partition(b"=")
            env[k.decode(errors="replace")] = v.decode(errors="replace")
    return env


def spawner_lock_state(ros_home) -> str:
    import fcntl  # Linux only
    lock = Path(ros_home) / _LOCK_REL
    if not lock.exists():
        return "absent"
    with open(lock, "a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "held"
        fcntl.flock(fh, fcntl.LOCK_UN)
    return "free"


def log_has_spawner_wait(text: str) -> bool:
    return bool(_SPAWNER_WAIT_RE.search(text))


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_oracles(out_dir, results: dict) -> bool:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "oracles.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return all(v is True for v in results.values())


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "copy-evidence":
        copy_evidence(sys.argv[2], sys.argv[3])
    else:
        sys.exit("usage: python -m verification.oracles copy-evidence <workdir> <out>")
