"""Product entity models.

Importing this package registers every model's table on the shared
`Base.metadata` (`mylo_api.db.base.Base`), which Alembic autogenerate reads.
Import order does not affect correctness (SQLAlchemy resolves `ForeignKey`
string references lazily, after all modules have loaded), but is kept
roughly dependency-ordered for readability.
"""

from mylo_api.models.ai_usage import AiUsageEvent
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.capture import CaptureRecord
from mylo_api.models.category import Category
from mylo_api.models.context import Context
from mylo_api.models.embedding import Embedding
from mylo_api.models.feedback import FeedbackEvent
from mylo_api.models.job import ProcessingJob
from mylo_api.models.media import MediaUpload
from mylo_api.models.outfit import Outfit, OutfitItem
from mylo_api.models.preference import PreferenceProfile
from mylo_api.models.profile import UserProfile
from mylo_api.models.purchase import Purchase, PurchaseReceiptAsset
from mylo_api.models.session import UserSession
from mylo_api.models.shopping import OutfitShoppingSuggestion, ShoppingList, ShoppingListItem
from mylo_api.models.styling import StylingBrief, StylingEvent, StylingMessage, StylingSession
from mylo_api.models.subscription import Subscription, SubscriptionPlan, UsageRecord
from mylo_api.models.user import User
from mylo_api.models.wardrobe import WardrobeItem

__all__ = [
    "AiUsageEvent",
    "CaptureRecord",
    "Category",
    "Context",
    "Embedding",
    "FeedbackEvent",
    "GarmentAsset",
    "MediaUpload",
    "Outfit",
    "OutfitItem",
    "OutfitShoppingSuggestion",
    "StylingBrief",
    "StylingEvent",
    "StylingMessage",
    "StylingSession",
    "PreferenceProfile",
    "ProcessingJob",
    "Purchase",
    "PurchaseReceiptAsset",
    "ShoppingList",
    "ShoppingListItem",
    "Subscription",
    "SubscriptionPlan",
    "UsageRecord",
    "User",
    "UserSession",
    "UserProfile",
    "WardrobeItem",
]
