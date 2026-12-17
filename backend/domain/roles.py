from enum import IntEnum


class Role(IntEnum):
    """Orden de privilegios; coincide con el enum user_role de la base."""
    viewer = 1
    operator = 2
    supervisor = 3
    admin = 4
