"""Core domain models, session persistence, and SSH transport."""

from .known_hosts import HostKeyCheckResult, HostKeyStatus, KnownHostsManager
from .ppk import is_ppk_content, load_ppk_private_key
from .session import (
    AuthMethod,
    SessionConfig,
    SessionProtocol,
    SessionStorageError,
    SessionStore,
    get_default_data_dir,
)
from .ssh_client import (
    AuthenticationError,
    HostKeyDecision,
    HostKeyRejectedError,
    SSHCallbacks,
    SSHConnection,
    SSHConnectionError,
    load_private_key,
)
from .vnc_client import (
    VNCAuthenticationError,
    VNCCallbacks,
    VNCConnection,
    VNCConnectionError,
)

__all__ = [
    "AuthMethod",
    "AuthenticationError",
    "HostKeyCheckResult",
    "HostKeyDecision",
    "HostKeyRejectedError",
    "HostKeyStatus",
    "KnownHostsManager",
    "SSHCallbacks",
    "SSHConnection",
    "SSHConnectionError",
    "SessionConfig",
    "SessionProtocol",
    "SessionStorageError",
    "SessionStore",
    "VNCAuthenticationError",
    "VNCCallbacks",
    "VNCConnection",
    "VNCConnectionError",
    "get_default_data_dir",
    "is_ppk_content",
    "load_ppk_private_key",
    "load_private_key",
]
