"""Project manifest registration for the minimal smoke project."""

from pluginlake.plugins.manifest import CodeLocationSpec, ProjectManifest

MANIFEST = ProjectManifest(
    id="smoke-project",
    catalog="smoke_project",
    namespace="smoke_project",
    config_prefix="SMOKE_PROJECT",
    requires_core=">=0.1.0,<1.0.0",
    code_locations=[CodeLocationSpec(module="smoke_project.definitions")],
)
