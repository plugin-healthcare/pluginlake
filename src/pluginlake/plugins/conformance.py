"""The project conformance suite (``pluginlake verify``).

Because the network is federated and no node can be centrally forced,
standardization is enforced bottom-up: every node re-verifies the plugin
contract on what it receives (ADR-009). This module is that machine-checkable
gate. A package is a valid project only if it passes:

- its manifest validates (guaranteed by :class:`ProjectManifest`);
- the required core version range is satisfied by the running platform;
- its declared code locations, routers, and connectors import and have the
  right types;
- its settings class is a ComponentSettings subclass, uses the declared prefix and loads on this node;
- and, across all installed projects, ids, catalogs, and namespaces are unique.

The suite stays orchestration-free: Dagster is only imported opportunistically
to type-check code locations, never required.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import Version
from pydantic_settings import SettingsError

from pluginlake.config import ComponentSettings, SettingsLoadError
from pluginlake.plugins.base import Connector
from pluginlake.plugins.discovery import discover_manifests
from pluginlake.plugins.manifest import ImportSpec, ProjectManifest

CORE_PACKAGE = "pluginlake"


class ConformanceError(Exception):
    """Raised when one or more projects fail the conformance suite."""


@dataclass(frozen=True)
class Issue:
    """A single conformance problem, scoped to a project.

    Attributes:
        project: The offending project's id (or ``"<global>"`` for cross-project
            checks that are not tied to one project).
        message: A human-readable description of the problem.
    """

    project: str
    message: str

    def __str__(self) -> str:
        """Render the issue as ``[project] message``."""
        return f"[{self.project}] {self.message}"


@dataclass
class ConformanceReport:
    """The outcome of running the conformance suite.

    Attributes:
        issues: All problems found; empty means every project conforms.
    """

    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Return ``True`` if no conformance issues were found."""
        return not self.issues

    def format(self) -> str:
        """Render the report as a human-readable multi-line string."""
        if self.ok:
            return "All projects conform."
        lines = ["Conformance failed:"]
        lines.extend(f"  - {issue}" for issue in self.issues)
        return "\n".join(lines)

    def raise_for_status(self) -> None:
        """Raise :class:`ConformanceError` if any issues were found.

        Raises:
            ConformanceError: If the report is not clean.
        """
        if not self.ok:
            raise ConformanceError(self.format())


def core_version() -> str:
    """Return the installed core (``pluginlake``) version.

    Returns:
        The installed version string, or ``"0"`` if the package metadata is not
        available (for example in some editable/test contexts).
    """
    try:
        return version(CORE_PACKAGE)
    except PackageNotFoundError:
        return "0"


def _check_core_compatibility(manifest: ProjectManifest, installed: str) -> list[Issue]:
    if not manifest.requires_core:
        return []
    try:
        specifier = SpecifierSet(manifest.requires_core)
    except InvalidSpecifier:
        return [Issue(manifest.id, f"requires_core is not a valid PEP 440 specifier: {manifest.requires_core!r}")]
    if Version(installed) not in specifier:
        return [
            Issue(
                manifest.id,
                f"requires core {manifest.requires_core}, but installed core is {installed}.",
            )
        ]
    return []


def _is_subclass_of(base: type) -> Callable[[object], bool]:
    return lambda obj: isinstance(obj, type) and issubclass(obj, base)


def _check_spec(
    project: str,
    kind: str,
    spec: ImportSpec,
    is_valid: Callable[[object], bool] = lambda _: True,
    requirement: str = "",
) -> list[Issue]:
    """Load ``spec`` and check the loaded object with ``is_valid``."""
    try:
        obj = spec.load()
    except (ImportError, AttributeError) as exc:
        return [Issue(project, f"{kind} '{spec}' failed to load: {exc}")]
    if not is_valid(obj):
        return [Issue(project, f"{kind} '{spec}' {requirement} (got {obj!r:.80}).")]
    return []


def _check_imports(manifest: ProjectManifest) -> list[Issue]:
    issues: list[Issue] = []
    for spec in manifest.code_locations:
        issues.extend(_check_spec(manifest.id, "code location", spec))
    for spec in manifest.routers:
        issues.extend(
            _check_spec(manifest.id, "router", spec, lambda obj: isinstance(obj, APIRouter), "is not an APIRouter")
        )
    for spec in manifest.connectors:
        issues.extend(
            _check_spec(manifest.id, "connector", spec, _is_subclass_of(Connector), "must be a Connector subclass")
        )
    return issues


def _check_settings(manifest: ProjectManifest) -> list[Issue]:
    spec = manifest.settings
    if spec is None:
        return []
    try:
        settings_cls = spec.load()
    except (ImportError, AttributeError) as exc:
        return [Issue(manifest.id, f"settings '{spec}' failed to load: {exc}")]
    if not isinstance(settings_cls, type) or not issubclass(settings_cls, ComponentSettings):
        return [Issue(manifest.id, f"settings '{spec}' must be a ComponentSettings subclass.")]
    prefix = settings_cls.model_config.get("env_prefix", "")
    if prefix != manifest.config_prefix:
        return [
            Issue(
                manifest.id,
                f"settings '{spec}' env_prefix {prefix!r} differs from config_prefix {manifest.config_prefix!r}.",
            )
        ]
    try:
        settings_cls.load()
    except (SettingsLoadError, SettingsError, OSError) as exc:
        return [Issue(manifest.id, f"settings '{spec}' failed to load: {exc}")]
    return []


def verify_manifest(manifest: ProjectManifest, installed_core: str | None = None) -> list[Issue]:
    """Run all single-project conformance checks for one manifest.

    Args:
        manifest: The project manifest to verify.
        installed_core: Core version to check ``requires_core`` against; defaults
            to the installed core version.

    Returns:
        The issues found; empty means this manifest conforms in isolation.
    """
    installed = installed_core or core_version()
    issues: list[Issue] = []
    issues.extend(_check_core_compatibility(manifest, installed))
    issues.extend(_check_imports(manifest))
    issues.extend(_check_settings(manifest))
    return issues


def _check_uniqueness(manifests: list[ProjectManifest]) -> list[Issue]:
    issues: list[Issue] = []
    for attr, label in (("id", "project id"), ("catalog", "catalog"), ("namespace", "namespace")):
        seen: dict[str, str] = {}
        for manifest in manifests:
            value = getattr(manifest, attr)
            if value in seen:
                issues.append(Issue(manifest.id, f"{label} {value!r} is already used by project {seen[value]!r}."))
            else:
                seen[value] = manifest.id
    return issues


def verify_all(manifests: list[ProjectManifest] | None = None, installed_core: str | None = None) -> ConformanceReport:
    """Verify every project against the plugin contract.

    Args:
        manifests: Manifests to verify; defaults to all discovered manifests.
        installed_core: Core version to check compatibility against; defaults to
            the installed core version.

    Returns:
        A :class:`ConformanceReport` aggregating all issues.
    """
    resolved = manifests if manifests is not None else discover_manifests()
    installed = installed_core or core_version()
    report = ConformanceReport()
    for manifest in resolved:
        report.issues.extend(verify_manifest(manifest, installed))
    report.issues.extend(_check_uniqueness(resolved))
    return report
