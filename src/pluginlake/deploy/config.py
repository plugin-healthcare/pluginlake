"""Runtime settings for deployment services and file models for ``pluginlake.toml`` and ``secrets.toml``.

The station config is the operator-owned deployment surface. It declares node
settings and the project packages to deploy on this data station. Each project
is either a local ``path`` (dev: mounted into the standardized images and
editable-installed) or a ``source`` (a ``uv pip install`` spec such as a PyPI
requirement or ``git+URL@rev``). Core installs the listed projects at container
start; discovery then wires their code locations and routers via the
``pluginlake.projects`` entry point (ADR-009), so no files are copied by hand.

Example ``pluginlake.toml``::

    [station]
    endpoint_url = "https://ds1.example.org"
    lineage = true  # optional: Marquez as OpenLineage receiver
    lineage_namespace = "ds1"  # OpenLineage namespace for this node

    [monitoring]
    enabled = true
    station_id = "ds1"

    [[projects]]
    name = "ehds-demo"
    path = "../pluginlake-ehds-demo"  # dev: local checkout

    [[projects]]
    name = "other"
    source = "pluginlake-other @ git+https://github.com/org/other@v1.0.0"  # prod
"""

import tomllib
from datetime import timedelta
from enum import StrEnum
from pathlib import Path
from string import Formatter

from pydantic import BaseModel, Field, model_validator

from pluginlake.config import ComponentSettings, component_config
from pluginlake.deploy.applications import APPLICATIONS

# Where local project checkouts are mounted inside the standardized images.
CONTAINER_PROJECTS_DIR = "/opt/projects"
BOOTSTRAP_DIR = Path("/bootstrap")
HOOK_KEY_FILENAME = "groups-hook.key"
PROJECT_ID_FILENAME = "project-id"


class BootstrapSettings(ComponentSettings):
    """Zitadel provisioning, first-admin and session settings for pluginlake-init."""

    model_config = component_config("bootstrap")

    domain: str = "pluginlake.localhost"
    zitadel_url: str = "http://zitadel-api:8080"
    admin_username: str = "admin"
    project_name: str = "pluginlake"
    app_name: str = "oauth2-proxy"
    groups_hook_url: str = "http://zitadel-groups-hook:8000/groups"
    wait_seconds: int = 180
    session_max_age: timedelta = timedelta(hours=12)

    @property
    def auth_host(self) -> str:
        """Public hostname of the identity provider."""
        return f"auth.{self.domain}"

    @property
    def protected_hosts(self) -> list[str]:
        """Public hostnames registered as OIDC redirect targets."""
        return [self.domain, *(f"{app.name}.{self.domain}" for app in APPLICATIONS)]

    @property
    def protected_roles(self) -> list[str]:
        """Zitadel roles required by the registered applications."""
        return [app.role for app in APPLICATIONS]


class GroupsHookSettings(ComponentSettings):
    """Internal webhook listener and signature freshness window for zitadel-groups-hook."""

    model_config = component_config("groups_hook")

    host: str = "0.0.0.0"  # noqa: S104 (internal edge network)
    port: int = 8000
    tolerance_seconds: int = 300


class ProjectSpec(BaseModel, extra="forbid"):
    """One ``[[projects]]`` entry in the station TOML.

    Exactly one of ``path`` (local checkout, dev) or ``source`` (a pip/uv
    install spec, e.g. PyPI or ``git+URL@rev``) must be set.
    """

    name: str = Field(description="Human-readable project name; also the mounted checkout directory name.")
    path: Path | None = Field(default=None, description="Local checkout path (dev), relative to the config file.")
    source: str | None = Field(default=None, description="A `uv pip install` spec (PyPI requirement or git+URL@rev).")

    @model_validator(mode="after")
    def _exactly_one_origin(self) -> "ProjectSpec":
        if (self.path is None) == (self.source is None):
            msg = f"project '{self.name}': set exactly one of 'path' or 'source'."
            raise ValueError(msg)
        return self

    @property
    def is_local(self) -> bool:
        """Whether this project is a local checkout (``path``) rather than a pinned source."""
        return self.path is not None

    def install_spec(self) -> str:
        """Return the ``uv pip install`` argument for this project (as seen in-container)."""
        if self.path is not None:
            return f"-e {CONTAINER_PROJECTS_DIR}/{self.path.name}"
        return self.source  # ty: ignore[invalid-explicit-return]


class StationSettings(BaseModel, extra="forbid"):
    """The ``[station]`` TOML section: API endpoint and development stack options."""

    endpoint_url: str = Field(default="http://localhost:8000", description="Public endpoint URL of the station API.")
    dashboards: bool = Field(default=True, description="Whether to start the datastation dashboard UI.")
    lineage: bool = Field(
        default=False,
        description="Whether to start Marquez (API, web UI and its database) as the OpenLineage receiver.",
    )
    lineage_namespace: str = Field(
        default="pluginlake",
        min_length=1,
        description="OpenLineage namespace for this node's Dagster jobs; set a unique value per node.",
    )


class MonitoringSettings(BaseModel, extra="forbid"):
    """The ``[monitoring]`` TOML section: Prometheus and exporter options."""

    enabled: bool = Field(default=False, description="Start Prometheus and the exporters (compose profile).")
    cadvisor: bool = Field(
        default=True,
        description="Run a cAdvisor container (Docker Compose only). Disable when the host already runs one.",
    )
    station_id: str = Field(
        default="pluginlake",
        pattern=r"^[A-Za-z0-9._-]+$",
        description="Value of the `station` label added to every metric.",
    )
    retention: str = Field(
        default="15d",
        pattern=r"^[0-9]+[smhdwy]$",
        description="How long Prometheus keeps its data locally, such as 15d.",
    )
    publish: str | None = Field(
        default=None,
        pattern=r"^[0-9]{1,3}(\.[0-9]{1,3}){3}:[0-9]{1,5}$",
        description=(
            "Host address and port (`10.0.0.5:9090`) on which Prometheus is published, "
            "for a scraper or agent on the private network. Unset publishes on 127.0.0.1:9090 only."
        ),
    )


class NodeSettings(BaseModel, extra="forbid"):
    """The ``[node]`` TOML section: production values needed before any container starts.

    ``pluginlake setup`` writes them to ``compose.env``. A domain below ``.localhost`` is a local node.
    """

    domain: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$",
        description="Base domain: services live on api., console., dagster., lineage., prometheus. and auth. below it.",
    )
    admin_username: str = Field(
        default="admin",
        pattern=r"^[A-Za-z0-9._-]+$",
        description="Username of the first Zitadel admin. The password is generated and must be changed at first login.",
    )


class StationConfig(BaseModel, extra="forbid"):
    """Parsed ``pluginlake.toml`` station configuration."""

    station: StationSettings = Field(default_factory=StationSettings)
    node: NodeSettings = Field(default_factory=NodeSettings)
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    projects: list[ProjectSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_names(self) -> "StationConfig":
        names = [p.name for p in self.projects]
        duplicates = {n for n in names if names.count(n) > 1}
        if duplicates:
            msg = f"duplicate project names in station config: {sorted(duplicates)}."
            raise ValueError(msg)
        return self

    @property
    def local_projects(self) -> list[ProjectSpec]:
        """The projects deployed from a local checkout (``path``)."""
        return [p for p in self.projects if p.is_local]

    def projects_env(self) -> str:
        """Return the space-joined install specs for ``$PLUGINLAKE_PROJECTS``."""
        return " ".join(p.install_spec() for p in self.projects)


def load_station_config(path: Path) -> StationConfig:
    """Load and validate a ``pluginlake.toml`` station config.

    Args:
        path: Path to the ``pluginlake.toml`` file.

    Returns:
        The parsed and validated station configuration.

    Raises:
        FileNotFoundError: If the config file does not exist.
    """
    if not path.exists():
        msg = f"Station config not found: {path}"
        raise FileNotFoundError(msg)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return StationConfig.model_validate(data)


class SecretKind(StrEnum):
    """How the content of a secret file is generated."""

    HEX = "hex"
    BASE64 = "base64"
    PASSWORD = "password"  # noqa: S105
    EMPTY = "empty"
    TEMPLATE = "template"


class SecretSpec(BaseModel):
    """One secret file generated by ``pluginlake setup``."""

    name: str = Field(description="File name in the secrets folder, which is also the compose secret name.")
    kind: SecretKind
    template: str | None = Field(
        default=None,
        description="Content of a ``template`` secret; ``{name}`` is replaced by the quoted value of an earlier secret.",
    )
    services: list[str] = Field(description="Compose services that mount the secret.")

    @property
    def references(self) -> list[str]:
        """Names of the secrets this template refers to."""
        return [field for _, field, _, _ in Formatter().parse(self.template or "") if field]

    @model_validator(mode="after")
    def _template_only_for_templates(self) -> "SecretSpec":
        if (self.kind is SecretKind.TEMPLATE) != (self.template is not None):
            msg = f"secret '{self.name}': set 'template' if and only if kind is 'template'."
            raise ValueError(msg)
        return self


class InitConfig(BaseModel):
    """Parsed ``secrets.toml``: the folders and secrets ``pluginlake setup`` creates below ``PLUGINLAKE_HOME``.

    Every folder the compose file bind mounts must be listed, otherwise Docker creates it owned by root.
    """

    folders: list[str] = Field(description="Data folders of the services.")
    private_folders: list[str] = Field(description="Folders holding tokens, mode 0700.")
    secrets_folder: str = Field(description="Private folder that receives the secret files.")
    secrets: list[SecretSpec]

    @model_validator(mode="after")
    def _unique_names_and_known_references(self) -> "InitConfig":
        seen: set[str] = set()
        for spec in self.secrets:
            unknown = set(spec.references) - seen
            if unknown:
                msg = f"secret '{spec.name}' refers to {sorted(unknown)}, which must be declared before it."
                raise ValueError(msg)
            if spec.name in seen:
                msg = f"duplicate secret name: {spec.name}."
                raise ValueError(msg)
            seen.add(spec.name)
        return self


DEFAULT_SECRETS_FILE = Path(__file__).with_name("secrets.toml")


def load_init_config(path: Path = DEFAULT_SECRETS_FILE) -> InitConfig:
    """Load and validate a ``secrets.toml``.

    Args:
        path: Path to the file; defaults to the one shipped with pluginlake.

    Returns:
        The parsed configuration.
    """
    return InitConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
