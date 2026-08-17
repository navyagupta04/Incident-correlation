from __future__ import annotations

import signal
import sys
import threading
import time

from app.core.logging import configure_logging
from app.ingest.consumer import run_consumer as run_normaliser
from app.jobs.correlation_consumer import run_consumer as run_correlator


def main() -> None:
    configure_logging("INFO")

    normaliser_thread = threading.Thread(target=run_normaliser, daemon=True)
    correlator_thread = threading.Thread(target=run_correlator, daemon=True)
    normaliser_thread.start()
    correlator_thread.start()

    print("Both consumers running. Press Ctrl+C to stop.")

    try:
        while True:
            normaliser_thread.join(timeout=1.0)
            correlator_thread.join(timeout=1.0)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("Shutting down consumers cleanly.")
        sys.exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)
    main()
