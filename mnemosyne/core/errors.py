"""Exception hierarchy for Mnemosyne.

Everything raised deliberately by this package derives from :class:`MnemosyneError`,
so embedders can catch the whole surface with one clause.
"""


class MnemosyneError(Exception):
    """Base class for all Mnemosyne errors."""


class VaultNotConfigured(MnemosyneError):
    """No vault path has been configured yet."""

    def __init__(self, message: str = "No vault configured. Run: mnemosyne init <vault_path>"):
        super().__init__(message)


class VaultNotFound(MnemosyneError):
    """The configured vault path does not exist or is not a directory."""


class UnsafePath(MnemosyneError):
    """A note name resolved outside the vault root."""


class NoteNotFound(MnemosyneError):
    """A requested note does not exist in the vault."""


class IndexError_(MnemosyneError):
    """The on-disk index is unusable."""


class QueryError(MnemosyneError):
    """A search query could not be parsed or executed."""
