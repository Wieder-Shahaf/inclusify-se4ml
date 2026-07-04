"""OpenTelemetry bootstrap + propagation (T-F1.2, CONTRACT-OTEL).

See bootstrap.py for setup_telemetry() and propagation.py for the manual
context-propagation helpers + frozen span/metric naming conventions.
"""
from app.core.telemetry.bootstrap import setup_telemetry

__all__ = ["setup_telemetry"]
