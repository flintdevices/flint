from abc import ABC, abstractmethod


class Input(ABC):
    @abstractmethod
    def get_key(self) -> str | None:
        """Return next pending key or None. Non-blocking."""
        ...
