"""Sphinx helper functions."""

from __future__ import annotations

import contextlib
import importlib
import logging
import pathlib
import tempfile
import typing as t

import docutils.parsers.rst.directives
import docutils.parsers.rst.roles

from . import _docutils, _extras

if _extras.SPHINX_INSTALLED:
    import sphinx.application
    import sphinx.domains.c
    import sphinx.domains.cpp
    import sphinx.domains.javascript
    import sphinx.domains.python
    import sphinx.domains.std
    import sphinx.util.docutils


logger = logging.getLogger(__name__)


def create_dummy_sphinx_app() -> sphinx.application.Sphinx:
    """Create a dummy sphinx instance with temp dirs."""
    logger.debug("Create dummy sphinx application.")
    with tempfile.TemporaryDirectory() as temp_dir:
        outdir = pathlib.Path(temp_dir) / "_build"
        return sphinx.application.Sphinx(
            srcdir=temp_dir,
            confdir=None,
            outdir=str(outdir),
            doctreedir=str(outdir),
            buildername="dummy",
            # NOTE: https://github.com/sphinx-doc/sphinx/issues/10483
            status=None,
        )


@contextlib.contextmanager
def load_sphinx_if_available() -> t.Generator[sphinx.application.Sphinx | None, None, None]:
    """Contextmanager to register Sphinx directives and roles if sphinx is available."""
    if _extras.SPHINX_INSTALLED:
        create_dummy_sphinx_app()
        # NOTE: Hack to prevent sphinx warnings for overwriting registered nodes; see #113
        sphinx.application.builtin_extensions = [
            e
            for e in sphinx.application.builtin_extensions
            if e != "sphinx.addnodes"  # type: ignore[assignment]
        ]

    yield None


def _get_docutils_directive(name: str) -> object:
    """Return docutils' own implementation of a directive.

    :param name: Name of the directive
    :return: Directive class or :py:obj:`None` if docutils has no such directive
    """
    registry = docutils.parsers.rst.directives._directive_registry  # type: ignore[attr-defined]  # noqa: SLF001
    if name not in registry:
        return None
    module_name, class_name = registry[name]
    module = importlib.import_module(f"docutils.parsers.rst.directives.{module_name}")
    return getattr(module, class_name, None)


def get_sphinx_directives_and_roles() -> tuple[list[str], list[str]]:
    """Return Sphinx directives and roles loaded from sphinx.

    :return: Tuple of directives and roles
    """
    _extras.install_guard("sphinx")

    sphinx_directives = list(sphinx.domains.std.StandardDomain.directives)
    sphinx_roles = list(sphinx.domains.std.StandardDomain.roles)

    for domain in [
        sphinx.domains.c.CDomain,
        sphinx.domains.cpp.CPPDomain,
        sphinx.domains.javascript.JavaScriptDomain,
        sphinx.domains.python.PythonDomain,
    ]:
        domain_directives = list(domain.directives)
        domain_roles = list(domain.roles)

        sphinx_directives += domain_directives + [
            f"{domain.name}:{item}" for item in domain_directives
        ]

        sphinx_roles += domain_roles + [f"{domain.name}:{item}" for item in domain_roles]

    # NOTE: docutils adds its own directives and roles to the same registries on first use. Those are
    # already loaded for nested rst code blocks and must not be ignored there.
    sphinx_directives += [
        name
        for name, directive in sphinx.util.docutils.directives._directives.items()  # type: ignore[attr-defined]  # noqa: SLF001
        if directive is not _get_docutils_directive(name)
    ]
    sphinx_roles += [
        name
        for name, role in sphinx.util.docutils.roles._roles.items()  # type: ignore[attr-defined]  # noqa: SLF001
        if role is not docutils.parsers.rst.roles._role_registry.get(name)  # type: ignore[attr-defined]  # noqa: SLF001
    ]

    return (sphinx_directives, sphinx_roles)


_DIRECTIVE_WHITELIST = ["code", "code-block", "sourcecode", "include"]
_ROLE_WHITELIST: list[str] = []


def filter_whitelisted_directives_and_roles(
    directives: list[str], roles: list[str]
) -> tuple[list[str], list[str]]:
    """Filter whitelisted directives and roles out of input.

    :param directives: Directives to filter
    :param roles: Roles to filter
    :return: Tuple of filtered directives and roles
    """
    directives = list(filter(lambda d: d not in _DIRECTIVE_WHITELIST, directives))
    roles = list(filter(lambda r: r not in _ROLE_WHITELIST, roles))

    return (directives, roles)


def load_sphinx_ignores() -> None:  # pragma: no cover
    """Register Sphinx directives and roles to ignore."""
    _extras.install_guard("sphinx")
    logger.debug("Load sphinx directives and roles.")

    (directives, roles) = get_sphinx_directives_and_roles()
    (directives, roles) = filter_whitelisted_directives_and_roles(directives, roles)

    _docutils.ignore_directives_and_roles(directives, roles)
