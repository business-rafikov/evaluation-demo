"""Errors of reading and writing files.

Examples are a missing run or a second writing process.
"""


class StorageError(Exception):
    """A file or folder is missing, damaged or not allowed."""


class RunNotFoundError(StorageError):
    """There is no such run, or it has no such file yet."""


class LockedError(StorageError):
    """Another process is already writing to the runs folder."""


class ResumeError(StorageError):
    """The run can't be resumed, because its inputs have changed."""
