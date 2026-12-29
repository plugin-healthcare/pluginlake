"""Guard settings boundaries across core and the separately deployed dashboard."""

import ast
import json
import re
from importlib import import_module
from pathlib import Path

import pytest
import yaml
from pydantic_settings import BaseSettings, EnvSettingsSource

from pluginlake.config import ComponentSettings, PluginlakeSettings
from pluginlake.plugins.base import ProjectSettings

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
LOAD_SITES = {
    ("pluginlake/__main__.py", "main"),
    ("pluginlake/api/app.py", "create_app"),
    ("pluginlake/api/app.py", "lifespan"),
    ("pluginlake/cli/main.py", "main"),
    ("pluginlake/core/ducklake/io_manager.py", "ducklake_io_manager"),
    ("pluginlake/definitions/station.py", "defs"),
    ("pluginlake/deploy/bootstrap.py", "main"),
    ("pluginlake/deploy/groups_hook.py", "main"),
    ("pluginlake/utils/devenv.py", "check_dev_services"),
}
# These images do not install core; the dashboard's factory is cached by Streamlit.
STANDALONE_CONSTRUCTORS = {
    ("pluginlake/deploy/dagster_env.py", "main"): "DagsterPostgresSettings",
    ("pluginlake-ui/datastation/config.py", "get_settings"): "DashboardSettings",
}


@pytest.fixture(scope="module")
def settings_classes():
    """Discover owned classes without instantiating settings or importing application entry points."""
    paths = [*SRC.rglob("config.py"), SRC / "pluginlake/deploy/dagster_env.py", SRC / "pluginlake/plugins/base.py"]
    classes: set[type[BaseSettings]] = set()
    for path in paths:
        module = import_module(".".join(path.relative_to(SRC).with_suffix("").parts))
        classes.update(
            cls
            for cls in vars(module).values()
            if isinstance(cls, type) and cls.__module__ == module.__name__ and issubclass(cls, BaseSettings)
        )
    return classes


@pytest.fixture(scope="module")
def env_keys(settings_classes):
    keys = {}
    for cls in settings_classes - {ComponentSettings, ProjectSettings}:
        source = EnvSettingsSource(cls)
        # Use the same alias, validate_by_name and prefix handling as the installed settings loader.
        keys[cls] = {
            env_name.upper()
            for name, field in cls.model_fields.items()
            for _, env_name, _ in source._extract_field_info(field, name)
        }
    return keys


def test_settings_declarations(settings_classes):
    for cls in settings_classes:
        assert (cls.__doc__ or "").strip(), f"{cls.__name__} needs its own docstring"
        assert issubclass(cls, ComponentSettings) or cls.__name__ in STANDALONE_CONSTRUCTORS.values(), cls


def test_settings_namespaces_do_not_overlap(env_keys):
    for cls, keys in env_keys.items():
        prefix = cls.model_config["env_prefix"]
        assert prefix, f"{cls.__name__} needs a nonempty environment prefix"
        for other, other_keys in env_keys.items():
            if other is cls:
                continue
            conflicts = keys & other_keys
            if cls is not PluginlakeSettings:  # The root deliberately ignores other PLUGINLAKE_* keys.
                conflicts |= {
                    key
                    for key in other_keys | {other.model_config["env_prefix"].upper()}
                    if key.startswith(prefix.upper())
                }
            assert not conflicts, f"{cls.__name__} overlaps {other.__name__}: {sorted(conflicts)}"


def test_env_example_keys_have_an_owner(env_keys):
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = set(re.findall(r"(?m)^[ \t]*#?[ \t]*(?:export[ \t]+)?(\w+)[ \t]*=", example))
    dev = yaml.safe_load((ROOT / "deploy/compose/docker-compose.dev.yaml").read_text(encoding="utf-8"))
    compose_inputs = set(re.findall(r"(?<!\$)\$\{(\w+)", json.dumps(dev)))
    compose_inputs.update(secret["environment"] for secret in dev["secrets"].values() if "environment" in secret)
    prefixes = tuple(cls.model_config["env_prefix"] for cls in env_keys if cls is not PluginlakeSettings)
    known = set.union(*env_keys.values())
    known.update(key for key in compose_inputs if not key.startswith(prefixes))
    assert not listed - known, f"Unknown keys in .env.example: {sorted(listed - known)}"


def _scoped_nodes(node, scope=()):
    """Only a definition's body runs in its scope; decorators and defaults run in the enclosing scope."""
    yield node, scope
    for child in ast.iter_child_nodes(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child in node.body:
            yield from _scoped_nodes(child, (*scope, node.name))
        elif isinstance(node, ast.Lambda) and child is node.body:
            yield from _scoped_nodes(child, (*scope, "<lambda>"))
        else:
            yield from _scoped_nodes(child, scope)


def _name(expr, aliases):
    if isinstance(expr, ast.Name):
        return aliases.get(expr.id, expr.id)
    if isinstance(expr, ast.Attribute):
        return f"{_name(expr.value, aliases)}.{expr.attr}"
    return ""


def _import_names(tree):
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update({a.asname or a.name: f"{node.module}.{a.name}" for a in node.names})
        elif isinstance(node, ast.Import):
            names.update({a.asname: a.name for a in node.names if a.asname})
    return names


def _call_error(name, path, scope, classes):
    method = name.split(".")[-1]
    if method in classes and STANDALONE_CONSTRUCTORS.get((path, ".".join(scope))) != method:
        return f"load {method} at a process entry point instead of constructing it"
    if method == "get_settings" and path.startswith("pluginlake-ui/") and not scope:
        return "do not load dashboard settings at module scope"
    if (
        scope
        and scope[0] in classes
        and (name.startswith("tomllib.") or method in {"load_station_config", "TomlConfigSettingsSource"})
    ):
        return "settings must not read station TOML"
    return None


def _settings_violations(path, tree, classes):
    aliases = _import_names(tree)
    for node, scope in _scoped_nodes(tree):
        site = (path, ".".join(scope))
        problem = None
        if isinstance(node, ast.ClassDef) and any(
            _name(base, aliases).split(".")[-1] in classes for base in node.bases
        ):
            if node.name not in classes:
                problem = f"declare {node.name} in its owning config.py"
        elif isinstance(node, ast.keyword) and node.arg == "default_factory":
            factory = _name(node.value, aliases).removesuffix(".load").split(".")[-1]
            if factory in classes:
                problem = f"{factory} cannot be a model field's default factory"
        elif (
            isinstance(node, ast.Attribute)
            and node.attr == "load"
            and _name(node.value, aliases).split(".")[-1] in classes
        ):
            if site not in LOAD_SITES:
                problem = f"{_name(node, aliases)} is not at a settings entry point"
        elif isinstance(node, ast.Call):
            problem = _call_error(_name(node.func, aliases), path, scope, classes)
        if problem:
            yield f"{path}:{node.lineno}: {problem}"


def test_runtime_settings_boundaries(settings_classes):
    names = {cls.__name__ for cls in settings_classes} | {"BaseSettings"}
    violations = [
        issue
        for path in sorted(SRC.rglob("*.py"))
        for issue in _settings_violations(
            path.relative_to(SRC).as_posix(), ast.parse(path.read_text(encoding="utf-8")), names
        )
    ]
    assert not violations, "\n" + "\n".join(violations)
