from __future__ import annotations
from typing import Protocol


class StatusProvider(Protocol):
    @property
    def module_name(self) -> str: ...
    @property
    def battery(self) -> int | None: ...
    @property
    def charging(self) -> bool: ...
    @property
    def time_str(self) -> str: ...
    @property
    def status_icons(self) -> list[str]: ...


class MockStatusProvider:
    def __init__(
        self,
        module_name: str = "MOCK",
        battery: int | None = 100,
        time_str: str = "00:00",
        status_icons: list[str] | None = None,
        charging: bool = False,
    ) -> None:
        self._module_name = module_name
        self._battery = battery
        self._time_str = time_str
        self._status_icons: list[str] = status_icons if status_icons is not None else []
        self._charging = charging

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def battery(self) -> int | None:
        return self._battery

    @property
    def charging(self) -> bool:
        return self._charging

    @property
    def time_str(self) -> str:
        return self._time_str

    @property
    def status_icons(self) -> list[str]:
        return self._status_icons
