"""Register integration-only routes on the normal local Worker."""

from test_probes import register_probes
from worker import Default

register_probes()

__all__ = ["Default"]
