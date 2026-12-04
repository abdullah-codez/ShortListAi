"""Typed replica errors (.claude/rules/python-backend.md). The API maps them to error codes."""


class ReplicaUnsupported(ValueError):
    """The PDF can't be replicated: too little text to read a content or style from."""
