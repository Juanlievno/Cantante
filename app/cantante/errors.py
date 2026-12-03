"""Concise user-facing errors for Cantante components."""


class ConfigError(Exception):
    """Invalid configuration or configuration path."""


class AssetError(Exception):
    """Invalid or missing asset path."""


class AudioBusyError(Exception):
    """Audio component is busy."""


class UnsupportedAudioError(Exception):
    """Audio component is unsupported."""


class ComponentMissingError(Exception):
    """Required component or path is missing."""


class ComponentUnavailableError(Exception):
    """Required component is unavailable."""
