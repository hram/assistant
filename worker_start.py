from __future__ import annotations

import subprocess
import sys


if __name__ == "__main__":
    try:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "app.worker.celery_app",
                "worker",
                "--beat",
                "--loglevel=info",
                "--concurrency=1",
            ],
            check=False,
        )
    except KeyboardInterrupt:
        pass
