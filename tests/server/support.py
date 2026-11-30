import subprocess
import sys
from pathlib import Path

from tests.waiting import until


def a_server_holding(lock: Path, pid: Path) -> subprocess.Popen[bytes]:
    lock.parent.mkdir(parents=True, exist_ok=True)
    holder = subprocess.Popen([sys.executable, "-c", (
        "import fcntl, os, sys, time\n"
        "lock = open(sys.argv[1], 'a')\n"
        "fcntl.flock(lock, fcntl.LOCK_EX)\n"
        "open(sys.argv[2] + '.writing', 'w').write(f'{os.getpid()}\\n')\n"
        "os.replace(sys.argv[2] + '.writing', sys.argv[2])\n"
        "time.sleep(60)\n"), str(lock), str(pid)])
    assert until(pid.exists)
    return holder
