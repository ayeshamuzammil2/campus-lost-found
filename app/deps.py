"""Shared service instances (created once at start-up, after the database is ready)."""
from .services.admin_service import AdminService
from .services.auth_service import AuthService
from .services.claim_service import ClaimService
from .services.embedding_service import EmbeddingService
from .services.item_service import ItemService
from .services.notification_service import NotificationService
from .services.search_service import SearchService


class Services:
    embedder: EmbeddingService
    auth: AuthService
    items: ItemService
    search: SearchService
    claims: ClaimService
    notifications: NotificationService
    admin: AdminService


services = Services()


def init_services() -> None:
    services.embedder = EmbeddingService()          # loads the CLIP model once
    services.auth = AuthService()
    services.items = ItemService(services.embedder)
    services.search = SearchService(services.embedder)
    services.claims = ClaimService()
    services.notifications = NotificationService()
    services.admin = AdminService()
