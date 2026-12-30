"""Sphinx workarounds for rstcheck."""

from __future__ import annotations

import functools
import pathlib
import re
import typing as t

import docutils.parsers.rst.directives
import docutils.parsers.rst.directives.misc

from . import types

_INCLUDE_REGEX = re.compile(
    r"^([ \t]*)\.\.[ \t]+include::[ \t]+([^\n]+)(?:\n(?:[ \t]*$|\1[ \t]+(?:.*)))*",
    flags=re.MULTILINE,
)

_LITERAL_CONTEXT_REGEX = re.compile(
    r"""
    \.\.$                                                      # comment without text
    | \.\.[ \t]+(?:code|code-block|sourcecode|parsed-literal)::  # literal directive
    | (?!\.\.[ \t]+\S+::$).*::$                                # paragraph with literal block
    """,
    flags=re.VERBOSE,
)


def register_standard_include_directive() -> None:
    """Register docutils' ``include`` directive for the standard definition files.

    Sphinx's own directive needs a build environment and delegates these files to docutils anyway.
    """
    docutils.parsers.rst.directives.register_directive(
        "include", docutils.parsers.rst.directives.misc.Include
    )


def _is_literal(source: str, match: re.Match[str]) -> bool:
    """Check if the matched directive is only text of a literal block, code block or comment.

    :param source: Source the match comes from
    :param match: Match of an include directive
    :return: If the directive is not interpreted
    """
    indent = len(match.group(1).expandtabs())
    for line in reversed(source[: match.start()].splitlines()):
        if indent == 0:
            break
        text = line.strip()
        line_indent = len(line.expandtabs()) - len(line.expandtabs().lstrip())
        if not text or line_indent >= indent:
            continue
        if _LITERAL_CONTEXT_REGEX.match(text):
            return True
        indent = line_indent
    return False


def _is_handled(source: str, match: re.Match[str]) -> bool:
    """Check if the matched include directive is handled by this module.

    :param source: Source the match comes from
    :param match: Match of an include directive
    :return: :py:obj:`False` for docutils' standard definition files, e.g. ``<isonum.txt>``, and
        for directives which are not interpreted
    """
    path = match.group(2).strip()
    is_standard_file = path.startswith("<") and path.endswith(">")
    return not is_standard_file and not _is_literal(source, match)


def strip_include_directives(source: str) -> str:
    """Strip include directives from source to prevent Sphinx AttributeError.

    Replaces the directive and its options with newlines to preserve line numbers. Includes of
    standard definition files and includes in literal blocks are kept.

    :param source: Source to remove include directives from
    :return: Cleaned source
    """

    def replacer(match: re.Match[str]) -> str:
        if not _is_handled(source, match):
            return match.group(0)
        return "\n" * match.group(0).count("\n")

    return _INCLUDE_REGEX.sub(replacer, source)


def yield_include_errors(
    source: str,
    source_origin: types.SourceFileOrString,
    ignore_messages: t.Pattern[str] | None = None,
    sphinx_source_dir: pathlib.Path | None = None,
) -> types.YieldedLintError:
    """Check existence of included files from include directives.

    :param source: Source containing include directives
    :param source_origin: Origin of the source
    :param ignore_messages: Regex for ignoring error messages; defaults to :py:obj:`None`
    :return: :py:obj:`None`
    :yield: Found issues
    """
    if isinstance(source_origin, pathlib.Path) and source_origin.name != "-":
        base_dir = source_origin.parent.absolute()
    else:
        base_dir = pathlib.Path.cwd().absolute()

    for match in filter(functools.partial(_is_handled, source), _INCLUDE_REGEX.finditer(source)):
        line_number = source[: match.start()].count("\n") + 1
        include_file_path_raw = match.group(2).strip()
        include_file_path = pathlib.Path(include_file_path_raw)

        base_err_message = '(SEVERE/4) File referenced in "include" directive not found:'

        if not include_file_path_raw.startswith("/"):
            include_file_path = base_dir / include_file_path
        elif sphinx_source_dir is not None:
            include_file_path = sphinx_source_dir.absolute() / include_file_path_raw.lstrip("/")
        else:
            found_source_dir = base_dir
            while len(found_source_dir.parents) > 0:
                if found_source_dir.stem == "source":
                    break
                found_source_dir = found_source_dir.parent
            else:
                message = base_err_message + (
                    " Could not find sphinx 'source' directory. Please provide via config."
                )
                if ignore_messages and ignore_messages.search(message):
                    continue
                yield types.LintError(
                    source_origin=source_origin, line_number=line_number, message=message
                )
                continue
            include_file_path = found_source_dir / include_file_path_raw.lstrip("/")

        if not include_file_path.is_file():
            line_number = source[: match.start()].count("\n") + 1
            message = f"{base_err_message} '{include_file_path}'."

            if ignore_messages and ignore_messages.search(message):
                continue

            yield types.LintError(
                source_origin=source_origin, line_number=line_number, message=message
            )
