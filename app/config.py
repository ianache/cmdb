"""Settings come from the environment. Nothing secret or security-related has a default."""
import os


class ConfigError(RuntimeError):
    pass


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set. See docs/seguridad.md.")
    return value


def optional(name: str) -> str | None:
    return os.environ.get(name, "").strip() or None
