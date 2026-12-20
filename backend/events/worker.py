import signal
from time import monotonic, sleep


class GracefulStop:
    """Turns Ctrl+C or SIGTERM into a request to stop after the current event.

    A second Ctrl+C stops at once. The event in progress is then picked up again later.
    """

    def __init__(self, stdout):
        self.requested = False
        self._stdout = stdout

    def __enter__(self):
        self._previous_handlers = {
            signum: signal.signal(signum, self._request) for signum in (signal.SIGINT, signal.SIGTERM)
        }
        return self

    def __exit__(self, exc_type, exc, traceback):
        for signum, handler in self._previous_handlers.items():
            signal.signal(signum, handler)
        return exc_type is KeyboardInterrupt

    def wait(self, seconds):
        """Sleep in short steps, so a stop request does not have to wait for the full delay."""
        deadline = monotonic() + seconds
        while not self.requested and monotonic() < deadline:
            sleep(0.2)

    def _request(self, signum, frame):
        self.requested = True
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self._stdout.write("Stopping after the current event.")
