"""Field-based mounted secrets for core and the separately packaged dashboard."""

from copy import copy
from pathlib import Path

from pydantic_settings import PydanticBaseSettingsSource, SecretsSettingsSource, SettingsConfigDict


class MountedSecretConfig(SettingsConfigDict, total=False):
    """Settings config with an independent filename prefix for field-based secrets."""

    mounted_file_prefix: str | None


def secret_prefix(config: SettingsConfigDict) -> str:
    """Return the filename prefix used for lookups and validation diagnostics."""
    prefix = config.get("mounted_file_prefix")
    if prefix is None:
        return config.get("env_prefix", "")
    if not isinstance(prefix, str):
        msg = "mounted_file_prefix must be a string"
        raise TypeError(msg)
    return prefix


def mounted_secrets(source: PydanticBaseSettingsSource) -> SecretsSettingsSource:
    """Use the secret filename prefix without opening files unrelated to declared fields."""
    if not isinstance(source, SecretsSettingsSource):
        msg = "Expected Pydantic's file secret source"
        raise TypeError(msg)

    files = copy(source)
    files.env_prefix = secret_prefix(files.config)
    directories = files.secrets_dir
    if directories is not None:
        paths = (directories,) if isinstance(directories, (str, Path)) else directories
        files.secrets_dir = [path for path in paths if Path(path).expanduser().exists()]
    return files
