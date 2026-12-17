# Get Ready With Mylo — Database Design

**Document:** `docs/architecture/database-design.md`  
**Status:** Approved logical design; implementation details and unresolved decisions are identified below  
**Scope:** Phase 0.1–0.4 — database architecture, entities, relationships, SQLAlchemy and Alembic foundation  
**Database:** PostgreSQL 18 with pgvector  
**Application schema:** `app`

---

## 1. Purpose

This document is the source of truth for the initial Get Ready With Mylo relational database design.

It defines the approved product entities, their fields, relationships, ownership boundaries and important integrity requirements.

The implementation must follow this document. The schema must not be redesigned independently, fields must not be added silently, and unresolved architectural decisions must not be made without review.

If an implementation detail is not specified here, identify it as unresolved and ask before making a consequential decision.

### 1.1 Design principles

1. PostgreSQL is the primary relational database and source of truth for application data.
2. The initial architecture uses one PostgreSQL database with a dedicated `app` schema.
3. SQLAlchemy 2.x is used for ORM models.
4. Alembic manages application schema migrations.
5. UUIDs are used as primary keys for product entities, except where a composite primary key is explicitly specified.
6. Timestamps use `TIMESTAMPTZ`.
7. Flexible garment attributes, user settings and other semi-structured data use JSONB where specified.
8. Controlled status values should initially use `VARCHAR` columns with named `CHECK` constraints rather than PostgreSQL native ENUM types.
9. User-owned data must be isolated between users.
10. Original images and other file bytes are stored in object storage, not directly in PostgreSQL.
11. PostgreSQL stores metadata and object references.
12. Embedding model and vector dimension must be decided before implementing the final vector column and its indexes.

---

## 2. Database schema organisation

The initial database contains the following schemas:

- `app`: application-owned tables and pgvector extension objects.
- `public`: PostgreSQL's default schema; not the location for product tables.

The application tables must explicitly use the `app` schema.

The existing database roles are:

| Role | Responsibility |
|---|---|
| `mylo_admin` | Initial database administration and bootstrap |
| `mylo_migrator` | Application schema migrations |
| `mylo_app` | Normal application database access |

The normal application role must not have permission to modify the database schema.

Alembic migrations must run using the migrator role, not the normal application role.

---

## 3. Entity definitions

The following 20 entities form the approved initial logical database design.

### 3.1 `users`

**Purpose:** Stores the core account identity.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `email` | VARCHAR(255) | Unique, NOT NULL |
| `password_hash` | VARCHAR(255) | NULL |
| `identity_provider_subject` | VARCHAR(255) | NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `status` | VARCHAR(30) | NOT NULL |

**Notes:**
- Authentication provider selection is not finalised.
- `password_hash` is nullable to support identity-provider authentication.
- Never store plaintext passwords.
- Account status values require a named CHECK constraint once the allowed values are finalised.

### 3.2 `user_profiles`

**Purpose:** Stores the user's profile, sizing preferences and application settings.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, UNIQUE, NOT NULL |
| `style_preferences` | JSONB | NULL |
| `sizing_preferences` | JSONB | NULL |
| `locale` | VARCHAR(20) | NOT NULL |
| `settings` | JSONB | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Notes:**
- One user has at most one profile.
- `settings` must have an application-defined default if a default is needed; the exact JSON structure is not yet finalised.

### 3.3 `preference_profiles`

**Purpose:** Stores individual user preferences, their provenance and their history.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `preference_key` | VARCHAR | NOT NULL |
| `value` | JSONB | NOT NULL |
| `confidence` | NUMERIC | NULL |
| `provenance` | VARCHAR | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |
| `effective_from` | TIMESTAMPTZ | NOT NULL |
| `effective_to` | TIMESTAMPTZ | NULL |

**History rules:**
- A current preference has `effective_to = NULL`.
- When a preference changes, close the previous record by setting its `effective_to`, then create a new record.
- Enforce at most one current preference per `(user_id, preference_key)` using a partial unique index.
- Preference history must be retained rather than overwritten.
- Provenance must distinguish user-provided information from model-generated or inferred information.
- The precise allowed provenance values are not yet finalised.

### 3.4 `categories`

**Purpose:** Stores the global garment category taxonomy.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `parent_id` | UUID | Self-referencing FK → `categories.id`, NULL |
| `name` | VARCHAR(100) | NOT NULL |
| `taxonomy_version` | VARCHAR(20) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Taxonomy rules:**
- There is one global, application-managed taxonomy.
- Users cannot create categories in the shared taxonomy.
- Categories use a self-referencing hierarchy.
- Garments must be assigned to leaf categories only.
- Category names must be unique within the same parent and taxonomy version.
- Direct and indirect hierarchy cycles must be prevented.
- Deletion of categories referenced by garments must be restricted.
- Add an index on `parent_id`.
- `taxonomy_version` identifies the classification taxonomy version, not the Alembic database migration version.
- A detailed taxonomy migration and version-transition strategy remains to be designed.

### 3.5 `wardrobe_items`

**Purpose:** Represents garments confirmed as owned by a user.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `category_id` | UUID | FK → `categories.id`, NOT NULL |
| `title` | VARCHAR(255) | NOT NULL |
| `attributes` | JSONB | NOT NULL, default `{}` |
| `availability_status` | VARCHAR(30) | NOT NULL |
| `source` | VARCHAR(30) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Ownership and garment rules:**
- A row in `wardrobe_items` represents a garment the user has confirmed they own.
- Do not add an `ownership_state` field. Ownership is implied by the existence of the record.
- Purchase records and wardrobe ownership are separate concepts.
- Availability is separate from ownership.
- Initial proposed availability values: `AVAILABLE`, `IN_LAUNDRY`, `STORED_AWAY`, `RETIRED`. Treat these as proposed until the final allowed set is approved.
- Garment attributes are stored in JSONB.
- AI-predicted attributes must be capable of retaining confidence and provenance/model metadata.
- User-corrected attributes must be distinguishable from model predictions.
- Garments must be assigned to leaf categories.
- The exact JSONB attribute structure is a separate design task; do not invent a rigid schema in this implementation.

### 3.6 `garment_assets`

**Purpose:** Stores metadata for images and other assets belonging to wardrobe garments.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `wardrobe_item_id` | UUID | FK → `wardrobe_items.id`, NOT NULL |
| `object_key` | VARCHAR(512) | UNIQUE, NOT NULL |
| `asset_type` | VARCHAR(30) | NOT NULL |
| `dimensions` | JSONB | NULL |
| `checksum` | VARCHAR(64) | NULL |
| `processing_status` | VARCHAR(30) | NOT NULL |
| `model_version` | VARCHAR(100) | NULL |
| `mime_type` | VARCHAR(100) | NOT NULL |
| `file_size_bytes` | BIGINT | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Asset rules:**
- Image bytes live in object storage.
- PostgreSQL stores metadata and the object key.
- Multiple assets may belong to one garment.
- Controlled asset types: `ORIGINAL`, `PROCESSED`, `THUMBNAIL`.
- Processing statuses: `PENDING`, `PROCESSING`, `COMPLETED`, `FAILED`.
- Original uploads may have `model_version = NULL`.
- SHA-256 checksums are recommended.
- `file_size_bytes` must be non-negative.
- Asset access must be authorised through the owning garment and its user.
- The object storage provider is not yet selected.

### 3.7 `embeddings`

**Purpose:** Stores vector representations of wardrobe garments for multimodal retrieval.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `wardrobe_item_id` | UUID | FK → `wardrobe_items.id`, NOT NULL |
| `modality` | VARCHAR(20) | NOT NULL |
| `embedding` | VECTOR(D) | NOT NULL; dimension unresolved |
| `model_name` | VARCHAR(100) | NOT NULL |
| `model_version` | VARCHAR(100) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Embedding rules:**
- Initial modalities: `IMAGE`, `TEXT`.
- Initial embeddings are garment-level.
- The model name, model version and modality must be retained.
- The intended uniqueness is `(wardrobe_item_id, modality, model_name, model_version)`.
- `D` is a placeholder, not a literal SQL type dimension.
- The actual vector dimension must be selected before implementing the final PostgreSQL vector column and its index.
- The embedding model has not been selected. CLIP and SigLIP are candidates, not approved final choices.
- Do not invent a vector dimension or choose a model during implementation.
- Do not introduce a generic `entity_id` design at this stage.

### 3.8 `contexts`

**Purpose:** Captures the circumstances in which an outfit is requested or generated.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `occasion` | VARCHAR(100) | NULL |
| `dress_code` | VARCHAR(50) | NULL |
| `location` | JSONB | NULL |
| `event_time` | TIMESTAMPTZ | NULL |
| `weather_snapshot` | JSONB | NULL |
| `weather_source` | VARCHAR(100) | NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Notes:**
- Store a weather snapshot associated with the context, not just a location from which weather can be fetched again later.
- The exact JSON structures for location and weather are not yet finalised.

### 3.9 `outfits`

**Purpose:** Stores generated and user-managed outfit combinations.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `context_id` | UUID | FK → `contexts.id`, NULL |
| `score` | NUMERIC(6,5) | NULL |
| `explanation` | TEXT | NULL |
| `status` | VARCHAR(30) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Initial proposed status values:**
- `GENERATED`
- `SAVED`
- `DISMISSED`
- `ARCHIVED`

Treat these as the initial approved conceptual lifecycle, but confirm exact transition rules before implementing application behaviour.

### 3.10 `outfit_items`

**Purpose:** Joins outfits to the garments included in each outfit.

| Column | Type | Constraints |
|---|---|---|
| `outfit_id` | UUID | Composite primary key; FK → `outfits.id` |
| `wardrobe_item_id` | UUID | Composite primary key; FK → `wardrobe_items.id` |
| `role` | VARCHAR(30) | NOT NULL |
| `display_order` | INTEGER | NOT NULL |

**Rules:**
- Composite primary key: `(outfit_id, wardrobe_item_id)`.
- A garment cannot appear twice in the same outfit.
- `display_order` determines presentation order.
- `role` represents the garment's role in the outfit; allowed values remain to be finalised.
- Enforce that the outfit and wardrobe garment belong to the same user.

### 3.11 `feedback_events`

**Purpose:** Records user feedback and interactions with generated outfits.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `outfit_id` | UUID | FK → `outfits.id`, NOT NULL |
| `event_type` | VARCHAR(30) | NOT NULL |
| `reason` | TEXT | NULL |
| `timestamp` | TIMESTAMPTZ | NOT NULL |
| `impression_id` | UUID | NULL |

**Initial event concepts:**
- `LIKED`
- `DISLIKED`
- `SAVED`
- `WORN`
- `SKIPPED`

**Rules:**
- Feedback is event-based; do not overwrite previous feedback.
- A skipped outfit must not automatically be interpreted as a negative preference.
- `impression_id` can associate feedback with the recommendation impression that produced it.
- Enforce that the feedback user owns the referenced outfit.
- Exact event semantics and whether additional event types are required remain to be finalised.

### 3.12 `capture_records`

**Purpose:** Stores information extracted from user-provided capture sources, such as screenshots or receipts, for review.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `source_type` | VARCHAR(30) | NOT NULL |
| `source_reference` | TEXT | NULL |
| `extracted_fields` | JSONB | NOT NULL |
| `confidence` | NUMERIC(5,4) | NULL |
| `review_status` | VARCHAR(30) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Review statuses:**
- `PENDING`
- `CONFIRMED`
- `REJECTED`

**Rules:**
- Captured information must not automatically create an owned wardrobe garment.
- User confirmation is required before creating a corresponding wardrobe item.
- Extraction confidence must be between 0 and 1 when provided.
- The source type values and exact extracted JSON structure remain to be finalised.

### 3.13 `purchases`

**Purpose:** Stores purchase records independently of wardrobe ownership.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `merchant` | VARCHAR(255) | NULL |
| `purchase_date` | TIMESTAMPTZ | NULL |
| `total` | NUMERIC(12,2) | NULL |
| `currency` | CHAR(3) | NOT NULL |
| `status` | VARCHAR(30) | NOT NULL |
| `receipt_asset_id` | UUID | FK → `purchase_receipt_assets.id`, NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Initial purchase statuses:**
- `PENDING_CONFIRMATION`
- `CONFIRMED`
- `RETURNED`
- `CANCELLED`

**Rules:**
- A purchase is not automatically an owned wardrobe item.
- Purchase confirmation and wardrobe ownership are separate.
- Receipt assets are stored separately from garment assets.
- Monetary values use `NUMERIC`, not floating-point types.
- The currency is represented using a three-character currency code.

### 3.14 `subscriptions`

**Purpose:** Stores a user's subscription relationship with the application.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `plan_id` | UUID | FK → `subscription_plans.id`, NOT NULL |
| `stripe_customer_id` | VARCHAR(255) | NULL |
| `stripe_subscription_id` | VARCHAR(255) | UNIQUE, NULL |
| `status` | VARCHAR(30) | NOT NULL |
| `period_end` | TIMESTAMPTZ | NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Notes:**
- Stripe is the currently represented payment provider in this design.
- Subscription lifecycle values and webhook reconciliation behaviour remain to be finalised.
- External subscription IDs must be treated as untrusted input and validated.

### 3.15 `usage_records`

**Purpose:** Tracks usage of application features over defined periods.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `feature` | VARCHAR(100) | NOT NULL |
| `usage_count` | INTEGER | NOT NULL |
| `period_start` | TIMESTAMPTZ | NOT NULL |
| `period_end` | TIMESTAMPTZ | NOT NULL |

**Rules:**
- Intended uniqueness: `(user_id, feature, period_start, period_end)`.
- `usage_count` must be non-negative.
- `period_end` must be later than `period_start`.
- Exact feature names and usage accounting rules remain to be finalised.

### 3.16 `shopping_lists`

**Purpose:** Stores user-created shopping lists.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `name` | VARCHAR(100) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

A user may have multiple shopping lists.

### 3.17 `shopping_list_items`

**Purpose:** Stores individual products or garment ideas in a shopping list.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `shopping_list_id` | UUID | FK → `shopping_lists.id`, NOT NULL |
| `title` | VARCHAR(255) | NOT NULL |
| `category_id` | UUID | FK → `categories.id`, NULL |
| `attributes` | JSONB | NOT NULL |
| `source` | VARCHAR(30) | NOT NULL |
| `status` | VARCHAR(30) | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |
| `updated_at` | TIMESTAMPTZ | NOT NULL |

**Source values:**
- `MANUAL`
- `MYLO_SUGGESTED`

**Status values:**
- `WANTED`
- `PURCHASED`
- `NOT_INTERESTED`

The shopping-list item is not itself a confirmed wardrobe item.

### 3.18 `outfit_shopping_suggestions`

**Purpose:** Links an outfit to a shopping-list item suggested to complete or improve that outfit.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `outfit_id` | UUID | FK → `outfits.id`, NOT NULL |
| `shopping_list_item_id` | UUID | FK → `shopping_list_items.id`, NOT NULL |
| `reason` | TEXT | NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Rules:**
- A suggestion connects an outfit with an item in a shopping list.
- Enforce that the outfit owner and shopping-list owner are the same user.
- Whether duplicate suggestions for the same outfit and shopping-list item should be allowed remains to be finalised.

### 3.19 `purchase_receipt_assets`

**Purpose:** Stores metadata for uploaded purchase receipt files.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `user_id` | UUID | FK → `users.id`, NOT NULL |
| `object_key` | VARCHAR(512) | UNIQUE, NOT NULL |
| `mime_type` | VARCHAR(100) | NOT NULL |
| `file_size_bytes` | BIGINT | NOT NULL |
| `checksum` | VARCHAR(64) | NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

**Rules:**
- Receipt file bytes live in object storage.
- Receipt metadata is stored in PostgreSQL.
- Receipt assets are separate from garment assets.
- `purchases.receipt_asset_id` references this table.
- Receipt access must be restricted to the owning user.
- `file_size_bytes` must be non-negative.

### 3.20 `subscription_plans`

**Purpose:** Defines the subscription plans available in the application.

| Column | Type | Constraints |
|---|---|---|
| `id` | UUID | Primary key |
| `code` | VARCHAR(50) | UNIQUE, NOT NULL |
| `name` | VARCHAR(100) | NOT NULL |
| `features` | JSONB | NOT NULL |
| `is_active` | BOOLEAN | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL |

Plan definitions are application-managed. Subscription records reference a plan rather than duplicating its definition.

---

## 4. Entity relationships

The following relationships describe the intended logical model.

| Parent entity | Child entity | Relationship |
|---|---|---|
| `users` | `user_profiles` | One-to-zero-or-one |
| `users` | `preference_profiles` | One-to-many |
| `users` | `wardrobe_items` | One-to-many |
| `categories` | `categories` | One-to-many self-reference |
| `categories` | `wardrobe_items` | One-to-many |
| `wardrobe_items` | `garment_assets` | One-to-many |
| `wardrobe_items` | `embeddings` | One-to-many |
| `users` | `contexts` | One-to-many |
| `users` | `outfits` | One-to-many |
| `contexts` | `outfits` | One-to-many; outfit context optional |
| `outfits` | `outfit_items` | One-to-many |
| `wardrobe_items` | `outfit_items` | One-to-many |
| `users` | `feedback_events` | One-to-many |
| `outfits` | `feedback_events` | One-to-many |
| `users` | `capture_records` | One-to-many |
| `users` | `purchases` | One-to-many |
| `purchase_receipt_assets` | `purchases` | One-to-many in the initial FK design; each purchase may reference an optional receipt asset |
| `users` | `subscriptions` | One-to-many |
| `subscription_plans` | `subscriptions` | One-to-many |
| `users` | `usage_records` | One-to-many |
| `users` | `shopping_lists` | One-to-many |
| `shopping_lists` | `shopping_list_items` | One-to-many |
| `categories` | `shopping_list_items` | One-to-many; category optional |
| `outfits` | `outfit_shopping_suggestions` | One-to-many |
| `shopping_list_items` | `outfit_shopping_suggestions` | One-to-many |
| `users` | `purchase_receipt_assets` | One-to-many |

`outfit_items` is the many-to-many association between outfits and wardrobe garments.

---

## 5. Cross-user data integrity and isolation

This is a critical security requirement.

A valid foreign key alone is not sufficient to guarantee that two related records belong to the same user.

For example:
- An outfit belonging to User A must not include a garment belonging to User B.
- A feedback event belonging to User A must not reference an outfit belonging to User B.
- An outfit belonging to User A must not link to a shopping-list item belonging to User B.

### Required protections

1. Add database-level composite foreign keys where practical.
2. Use unique constraints on referenced `(id, user_id)` pairs where needed to support those composite foreign keys.
3. Enforce ownership checks in application services as well.
4. Never rely only on frontend filtering for user isolation.
5. Asset access must be authorised through the owning parent record.
6. Test attempts to access and associate records belonging to another user.

The exact composite-FK implementation should be reviewed carefully before migrations are written. Do not weaken the ownership requirement merely to simplify ORM relationships.

---

## 6. Indexing requirements

At minimum, evaluate and implement appropriate indexes for:

- Every foreign-key column used for joins and ownership checks.
- `users.email` through its unique constraint.
- `categories.parent_id`.
- `wardrobe_items.user_id`.
- `wardrobe_items.category_id`.
- `garment_assets.wardrobe_item_id`.
- `embeddings.wardrobe_item_id`.
- `contexts.user_id`.
- `outfits.user_id`.
- `outfits.context_id`.
- `outfit_items.wardrobe_item_id`.
- `feedback_events.user_id`.
- `feedback_events.outfit_id`.
- `capture_records.user_id`.
- `purchases.user_id`.
- `subscriptions.user_id`.
- `subscriptions.plan_id`.
- `usage_records.user_id`.
- `shopping_lists.user_id`.
- `shopping_list_items.shopping_list_id`.
- `outfit_shopping_suggestions.outfit_id`.
- `outfit_shopping_suggestions.shopping_list_item_id`.
- `purchase_receipt_assets.user_id`.

Also implement:
- Partial unique index for one current preference per user and preference key.
- Unique usage-period constraint.
- Unique embedding identity constraint once the embedding model strategy is finalised.
- Vector similarity index only after model dimension and retrieval strategy are selected.

Do not add speculative indexes without a query or integrity rationale. Document important index decisions.

---

## 7. Data types and integrity conventions

### 7.1 UUIDs

Use PostgreSQL UUID columns for entity identifiers.

Use a consistent application-side UUID generation strategy. Do not introduce different ID strategies across models without a reason.

### 7.2 Timestamps

Use timezone-aware timestamps (`TIMESTAMPTZ`).

Application code must use timezone-aware datetime values.

### 7.3 JSONB

Use JSONB for fields intentionally designed to hold flexible structured data.

Do not use JSONB as an excuse to avoid modelling stable relational entities or important foreign-key relationships.

### 7.4 Numeric values

- Monetary amounts: `NUMERIC(12,2)`.
- Outfit score: `NUMERIC(6,5)`.
- Capture confidence: `NUMERIC(5,4)`.
- Preference confidence: `NUMERIC`, with its intended range to be finalised.

Where a confidence value is explicitly defined on a 0–1 scale, validate that range.

### 7.5 Controlled values

Use `VARCHAR` with named CHECK constraints for controlled statuses and types initially.

Do not use PostgreSQL ENUM types at this stage.

Do not silently invent additional allowed values.

### 7.6 Deletion behaviour

Deletion behaviour must be deliberate.

- Referenced categories must not be deleted while garments depend on them.
- Deleting a user must eventually remove or anonymise their personal data according to the product's data lifecycle policy.
- Deleting a garment must account for its assets, embeddings and outfit associations.
- Deleting an asset record must be coordinated with deletion of the corresponding object-storage file.
- Do not use cascading deletion indiscriminately.
- Record and document the chosen `ON DELETE` behaviour for every foreign key.

The complete retention, anonymisation and account-deletion policy remains a separate design task.

---

## 8. Object storage and asset lifecycle

The database does not store image bytes.

It stores:
- Object keys.
- MIME types.
- File sizes.
- Checksums.
- Dimensions where available.
- Processing status.
- Model version where relevant.

Object storage must be private.

The implementation must eventually support:
- File type validation based on file content, not just filename.
- File size limits.
- Image dimension validation.
- Signed access URLs where appropriate.
- EXIF metadata minimisation.
- Authorisation before access.
- Deletion of original and derived files when required.

The storage provider has not been selected. Use an abstraction boundary in future storage integration rather than binding the data model to an unapproved provider.

---

## 9. AI provenance and model lineage

AI-generated garment attributes, preferences and embeddings must be distinguishable from user-provided or user-corrected information.

The design already provides:
- `preference_profiles.provenance`
- `preference_profiles.confidence`
- `wardrobe_items.attributes`
- `garment_assets.model_version`
- `embeddings.model_name`
- `embeddings.model_version`

The exact structure for per-attribute provenance and confidence inside `wardrobe_items.attributes` remains to be designed.

Do not claim that the current fields constitute a complete model-lineage system. A more comprehensive provenance and model-lineage design is covered by a later Phase 0 workstream.

---

## 10. Asynchronous processing — separate infrastructure design

The following infrastructure tables are not included in the 20 product entities above:

- `processing_jobs`
- `outbox_events`

They require their own detailed design before implementing the asynchronous ingestion pipeline.

The already-approved architecture is:

1. PostgreSQL is the source of truth for job state.
2. Redis acts as the Celery broker.
3. A transactional outbox records events in the same PostgreSQL transaction as the relevant business change.
4. A dispatcher publishes pending events to Redis.
5. Celery workers execute processing tasks.
6. Delivery is treated as at-least-once, not exactly-once.
7. Workers must be idempotent so duplicate task execution is safe.
8. Job status must remain durable in PostgreSQL.

Initial conceptual job states:

- `PENDING`
- `QUEUED`
- `PROCESSING`
- `COMPLETED`
- `FAILED`

Do not implement these infrastructure tables as part of the 20 product-entity model task unless separately instructed.

---

## 11. Implementation boundaries and unresolved decisions

The following decisions are not yet approved. They must not be silently decided during model implementation.

| Area | Current position | Required next decision |
|---|---|---|
| Embedding model | CLIP/SigLIP candidates | Select model and version |
| Vector dimension | Unresolved | Confirm actual model output dimension |
| Vector index | Not finalised | Select index strategy after retrieval evaluation |
| Object storage | S3-compatible abstraction proposed | Select provider |
| Authentication | Password and identity-provider fields included | Select authentication provider and flow |
| Garment attributes | JSONB approved | Define versioned attribute structure |
| Location JSON | JSONB approved | Define structure and privacy rules |
| Weather JSON | Snapshot approved | Define snapshot structure |
| Preference provenance | Provenance field approved | Finalise allowed values |
| Category taxonomy | Global hierarchy approved | Define taxonomy content and migration strategy |
| Account status | Field approved | Finalise allowed values |
| Outfit status | Conceptual lifecycle identified | Confirm exact allowed values and transitions |
| Outfit item role | Field approved | Define allowed values |
| Purchase status | Initial lifecycle identified | Confirm allowed values and transitions |
| Subscription status | Field approved | Define lifecycle and provider reconciliation |
| Feedback event types | Initial event concepts identified | Finalise event semantics |
| Capture source types | Field approved | Define allowed values |
| Usage feature names | Field approved | Define feature catalogue and accounting rules |
| Deletion policy | Requirements identified | Define retention, anonymisation and deletion workflow |
| Job/outbox schema | Architecture approved | Design separate infrastructure tables |

---

## 12. SQLAlchemy and Alembic implementation requirements

When implementing this design:

1. Use SQLAlchemy 2.x declarative mappings and typed `Mapped` annotations.
2. Keep models organised by domain rather than placing all models in one oversized file.
3. Use a shared declarative base and consistent metadata configuration.
4. Ensure every product model uses schema `app`.
5. Ensure all model metadata is registered before Alembic autogeneration.
6. Use explicit constraint names.
7. Use explicit index names.
8. Use explicit foreign-key definitions and deletion behaviour.
9. Avoid unnecessary bidirectional ORM relationships.
10. Use relationships where they improve domain access without hiding database integrity.
11. Use `relationship()` and `back_populates` consistently when both sides are mapped.
12. Do not use ORM cascades as a substitute for deliberate database deletion policy.
13. Avoid creating vector columns with guessed dimensions.
14. Do not create an initial migration that changes unrelated infrastructure objects.
15. Review every Alembic autogenerate result before accepting it.
16. Never run destructive migrations against a shared development database without explicit review and approval.

### Migration requirements

- Keep migrations small and reviewable.
- Do not edit already-applied migrations to change history.
- Verify migration upgrade and downgrade behaviour.
- Verify that the dedicated `app` schema is used.
- Ensure migration execution uses the migrator role.
- Keep the normal application role unable to perform schema modifications.
- Do not create a production migration that assumes local bootstrap scripts are available unless that dependency is explicitly documented.

---

## 13. Testing requirements

The model and migration implementation must be tested.

At minimum, tests must cover:

### Model and schema tests
- All expected tables exist in `app`.
- Primary keys and foreign keys are correct.
- Required columns are non-nullable.
- Unique constraints work.
- Named CHECK constraints reject invalid values.
- Indexes exist where specified.
- Timestamp columns are timezone-aware.

### Relationship tests
- A user can have multiple wardrobe items.
- A user has at most one profile.
- A garment can have multiple assets.
- A garment can have multiple embeddings.
- An outfit can contain multiple garments.
- A garment cannot appear twice in the same outfit.
- Shopping lists can contain multiple items.
- Purchase receipts are separate from garment assets.

### Integrity and isolation tests
- A user cannot associate another user's garment with their outfit.
- A user cannot submit feedback for another user's outfit.
- An outfit cannot reference another user's context.
- An outfit cannot link to another user's shopping-list item.
- A user cannot access another user's assets through application services.

### Preference history tests
- A preference can have historical versions.
- Only one current preference exists for a user and preference key.
- Creating a new preference version closes the previous version.

### Category tests
- Category hierarchy supports parent and child records.
- Cycles are prevented.
- Referenced categories cannot be deleted.
- Garments cannot be assigned to non-leaf categories.

### Migration tests
- A clean database can be migrated to the latest revision.
- Migration state matches SQLAlchemy metadata.
- Downgrade behaviour is tested where appropriate.
- Tests must use an isolated test database, not the shared development database.

Do not claim production readiness based solely on successful model imports or a passing health endpoint.

---

## 14. Implementation scope for the initial model task

The next implementation task is to translate the approved logical design into SQLAlchemy models and Alembic migrations.

It must not expand into:
- Redis or Celery implementation.
- Processing-job and outbox table implementation.
- Object storage integration.
- Authentication-provider integration.
- Stripe integration.
- Garment AI pipelines.
- Embedding generation or vector search implementation.
- Frontend implementation.

The embedding entity may be represented in the codebase only if it can be done without guessing the unresolved vector dimension or model strategy. Otherwise, leave it explicitly documented and ask for approval before implementing its final database column.

The implementation must preserve all approved fields and rules. If a technical conflict arises, stop and report it rather than silently changing the design.

---

## 15. Change control

This document is the approved logical database design.

Any proposed change must be reported with:

1. The affected entity or relationship.
2. The current approved design.
3. The proposed change.
4. The reason the change is necessary.
5. The impact on data integrity, migrations and application code.
6. Whether approval is required before implementation.

Do not treat a generated migration or ORM model as evidence that a design decision has been approved.

**Approval status:** The 20-entity logical design is approved. Implementation details explicitly marked unresolved remain subject to discussion and approval.