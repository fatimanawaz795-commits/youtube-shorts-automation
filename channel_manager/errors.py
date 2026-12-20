"""Error types with messages that tell the owner what to do next."""

from __future__ import annotations


class ChannelManagerError(Exception):
    """Base class. The message is safe to print (never contains credentials)."""


class ConfigError(ChannelManagerError):
    """Missing or invalid configuration."""


class AuthError(ChannelManagerError):
    """Credentials are missing, expired, revoked or lack a required scope."""


class QuotaError(ChannelManagerError):
    """The daily YouTube API quota is used up."""


class ApiError(ChannelManagerError):
    """Any other YouTube API failure."""
