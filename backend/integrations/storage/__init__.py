from functools import lru_cache

from core.config import get_settings
from integrations.storage.base import SignedUpload, StorageBackend


@lru_cache
def get_storage() -> StorageBackend:
    s = get_settings()
    if s.environment == "test" or (s.environment == "development" and not s.supabase_url):
        from integrations.storage.memory import MemoryStorage
        base: StorageBackend = MemoryStorage()
    else:
        from integrations.storage.supabase import SupabaseStorage
        base = SupabaseStorage(s)
    from integrations.storage.routed import RoutedStorage
    return RoutedStorage(base)


__all__ = ["SignedUpload", "StorageBackend", "get_storage"]
