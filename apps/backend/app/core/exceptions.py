"""Domain exceptions for Chassis."""


class ChassisError(Exception):
    """Base exception for Chassis application errors."""

    def __init__(self, message: str, code: str = "chassis_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class ConfigurationError(ChassisError):
    """Raised when configuration cannot be loaded or fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="configuration_error")


class InstanceAlreadyRunningError(ChassisError):
    """Raised when another Chassis instance is already active."""

    def __init__(self, pid: int) -> None:
        super().__init__(
            f"Chassis is already running (PID {pid}). Run 'chassis stop' first.",
            code="instance_already_running",
        )
        self.pid = pid


class PortConflictError(ChassisError):
    """Raised when the configured host/port cannot be bound."""

    def __init__(self, host: str, port: int, setting_name: str = "app.port") -> None:
        super().__init__(
            f"Port {port} on {host} is already in use. "
            f"Stop the conflicting process or change {setting_name}.",
            code="port_conflict",
        )
        self.host = host
        self.port = port
        self.setting_name = setting_name
