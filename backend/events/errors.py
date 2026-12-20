class DependencyUnavailable(Exception):
    """A service that a worker needs is down. The event itself is fine and must be tried again."""
