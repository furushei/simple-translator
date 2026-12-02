"""Exceptions shared by the provider modules and the app.

This module must not import any provider SDK, so the app can import it at
startup without loading the SDKs.
"""


class InvalidAPIKeyError(Exception):
    """Raised when the provider rejects the configured API key.

    Each provider's ``stream`` translates its SDK-specific authentication error
    into this exception, so callers don't need to reference the SDKs.
    """
