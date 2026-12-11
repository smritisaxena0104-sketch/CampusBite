# CampusBite database design

```mermaid
erDiagram
    USERS {
        uuid id PK
        string full_name
        string email UK
        string password_hash
        user_role role
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    RESTAURANTS {
        uuid id PK
        uuid owner_id FK
        string name
        string slug UK
        string address
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    MENU_ITEMS {
        uuid id PK
        uuid restaurant_id FK
        string name
        string category
        numeric price
        boolean is_available
    }

    ORDERS {
        uuid id PK
        uuid customer_id FK
        uuid restaurant_id FK
        uuid courier_id FK
        order_status status
        fulfillment_type fulfillment_type
        numeric subtotal
        numeric delivery_fee
        numeric total
        timestamptz placed_at
    }

    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        uuid menu_item_id FK
        string item_name
        integer quantity
        numeric unit_price
        numeric line_total
    }

    REVIEWS {
        uuid id PK
        uuid order_id FK,UK
        smallint rating
        string comment
        timestamptz created_at
        timestamptz updated_at
    }

    PAYMENT_LEDGER {
        uuid id PK
        uuid order_id FK
        uuid actor_user_id FK
        payment_entry_type entry_type
        payment_entry_status status
        numeric amount
        string currency
        string provider_reference UK
        string reason
        timestamptz created_at
        timestamptz updated_at
    }

    ADMIN_REMINDERS {
        uuid id PK
        uuid created_by_user_id FK
        uuid recipient_user_id FK
        uuid restaurant_id FK
        uuid order_id FK
        string title
        reminder_status status
        timestamptz due_at
        timestamptz created_at
    }

    USERS ||--o{ RESTAURANTS : owns
    USERS ||--o{ ORDERS : places
    USERS o|--o{ ORDERS : delivers
    RESTAURANTS ||--o{ MENU_ITEMS : offers
    RESTAURANTS ||--o{ ORDERS : receives
    ORDERS ||--|{ ORDER_ITEMS : contains
    MENU_ITEMS o|--o{ ORDER_ITEMS : snapshot_source
    ORDERS ||--o| REVIEWS : receives
    ORDERS ||--o{ PAYMENT_LEDGER : records
    USERS o|--o{ PAYMENT_LEDGER : acts_on
    USERS ||--o{ ADMIN_REMINDERS : creates
    USERS o|--o{ ADMIN_REMINDERS : receives
    RESTAURANTS o|--o{ ADMIN_REMINDERS : concerns
    ORDERS o|--o{ ADMIN_REMINDERS : concerns
```

## Design notes

- One order is for one restaurant. Menu-item name and price are snapshotted on
  each order item so later menu edits do not rewrite order history.
- Order and payment amounts use fixed-precision numeric columns. The API must
  calculate totals from current menu prices inside the order transaction; the
  database checks stored arithmetic but cannot verify that prices came from
  the authorized menu.
- A review is unique per order. The order's customer is the reviewer, avoiding
  redundant reviewer identity data. The service must require that the requesting
  customer owns the order and that it is delivered or completed.
- Payment ledger entries are records, not a mutable account balance. Payment
  entries are used for simulated charges and refund requests only; no payment
  credentials or money transfers are handled. The database permits one charge
  and one pending refund per order, while service logic enforces successful
  payment eligibility and the remaining refundable amount.
- User roles are customer, restaurant owner, courier, and administrator.
  Checking that a restaurant owner manages the referenced restaurant remains
  an authorization responsibility of the API.
- Passwords are represented only by `password_hash`; plaintext passwords must
  never be persisted.
