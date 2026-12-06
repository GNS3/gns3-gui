"""Substitution of untrusted values in external console commands."""

import re

from .controller import Controller


_UNSAFE_CONSOLE_CHARACTERS = re.compile(r"[^\w .:/@+=,\[\]-]")


def format_console_command(command, node, port, host=None, display=None):
    """Sanitize display names and reject interpreter syntax in other values."""

    values = {
        "host": node.consoleHost() if host is None else host,
        "port": str(port),
        "name": _UNSAFE_CONSOLE_CHARACTERS.sub("_", node.name()),
        "project": _UNSAFE_CONSOLE_CHARACTERS.sub("_", node.project().name()),
        "project_id": node.project().id(),
        "node_id": str(node.id()),
        "url": Controller.instance().httpClient().fullUrl(),
    }
    if display is not None:
        values["display"] = str(display)

    aliases = {
        "%h": "host", "%p": "port", "%d": "name", "%P": "project",
        "%i": "project_id", "%n": "node_id", "%c": "url", "%D": "display",
    }
    placeholders = {key: values[value] for key, value in aliases.items() if value in values}
    placeholders.update({"{%s}" % key: value for key, value in values.items()})

    def replace(match):
        placeholder = match.group()
        value = placeholders[placeholder]
        # Templates can embed shell commands or AppleScript, so quoting for just
        # the outer process is insufficient. Only allow interpreter-neutral data.
        if _UNSAFE_CONSOLE_CHARACTERS.search(value):
            raise ValueError(
                "Unsafe characters in console placeholder '{}'; "
                "use only letters, numbers, spaces or . : / @ + = , [ ] _ -".format(placeholder)
            )
        return value

    pattern = "|".join(re.escape(placeholder) for placeholder in placeholders)
    return re.sub(pattern, replace, command)
