"""Network helpers shared by every outbound HTTP client (feeds, LLM providers, TomTom)."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)
_applied = False


def use_system_trust_store() -> bool:
    """
    Make Python verify TLS against the operating system's certificate store.

    Corporate networks that inspect HTTPS (Zscaler, Netskope, ...) re-sign traffic with a root the OS
    trusts but Python's bundled CA list does not, so every live feed fails with CERTIFICATE_VERIFY_FAILED
    while browsers and curl work. `truststore` (the same mechanism pip uses) fixes that without
    disabling verification. Opt out with ASCI_SYSTEM_TRUSTSTORE=0. Safe to call repeatedly.
    """
    global _applied
    if _applied:
        return True
    if os.environ.get("ASCI_SYSTEM_TRUSTSTORE", "1").strip().lower() in ("0", "false", "no"):
        return False
    try:
        import truststore
    except ImportError:
        logger.info("truststore not installed; using Python's bundled CA certificates.")
        return False
    truststore.inject_into_ssl()
    _applied = True
    return True
