# CampusBite

CampusBite is a campus restaurant ordering application scaffold. The browser
frontend is plain HTML, CSS, and JavaScript. The backend is FastAPI, with
SQLAlchemy connecting to PostgreSQL.

## Project layout

- `frontend/` contains static browser assets and pages.
- `backend/app/` contains the FastAPI application and backend packages.
- `backend/migrations/` contains the Alembic database migrations.
- `docs/architecture.md` describes the Vercel, Render, Supabase, and Gemini
  architecture and request flows.
- `docs/database-erd.md` documents the database relationships.

## Local setup

1. Copy `.env.example` to `.env` and replace the placeholder values.
2. Create and activate a Python virtual environment.
3. Install backend dependencies with `pip install -r backend/requirements.txt`.
4. Create the PostgreSQL database named in `DATABASE_URL`.
5. Apply schema migrations from the project root with
   `alembic -c backend/alembic.ini upgrade head`.
6. Start the API from the project root with
   `uvicorn backend.app.main:app --reload`.
7. In another terminal, serve the frontend with
   `python -m http.server 5500 --directory frontend`, then open
   `http://localhost:5500`. The browser calls the backend URL configured in
   `frontend/js/config.js`; change that one value when pointing the static UI at
   a different API origin.

Run the backend tests from the project root with
`python -m unittest discover -s backend\tests -v` or
`python -m pytest backend\tests -q`.

The API liveness check is available at `/api/v1/health`; readiness (including a
database probe) is at `/api/v1/health/ready`. Set `DATABASE_URL` to the Supabase
PostgreSQL connection string with TLS enabled, and set `CORS_ORIGINS` to a JSON
list of exact frontend origins. Database credentials, signing keys, and the
Gemini API key are loaded by the backend from `.env`. Never put them in
frontend files.

## Current scope

This project includes FastAPI health endpoints, registration and login,
Argon2 password hashing, JWT access-token authentication, role and
resource-scoped authorization, restaurant/menu/order/delivery APIs, simulated
payments/refunds, reviews, Gemini order insights, owner reminder tasks, and a
vanilla HTML/CSS/JavaScript frontend. Public registration creates customers
only; privileged roles are provisioned by the platform. Restaurant and menu
listing endpoints are paginated; customers see only active restaurants and
available menu items.

Restaurant endpoints are `POST/GET /api/v1/restaurants` and
`GET/PUT/DELETE /api/v1/restaurants/{restaurant_id}`. Menu endpoints are
`POST/GET /api/v1/restaurants/{restaurant_id}/menu` and
`GET/PUT/DELETE /api/v1/menu/{menu_item_id}`. Restaurant owners can manage only
their own records; administrators can manage platform records. Restaurant
deletion returns `409` while menu items or orders still reference it.

Customers create orders with `POST /api/v1/orders` using menu-item IDs and
quantities; the backend prices the cart from current menu records and stores
item-name/price snapshots. Customers can list and read only their own orders.
Owners can list and read orders for their restaurants and assign active
delivery partners. Couriers can read assigned orders and advance them through
`new -> assigned -> out_for_delivery -> delivered`. Order and delivery APIs
are authenticated and enforce resource ownership on the backend.

Dummy payments are initiated at `POST /api/v1/orders/{order_id}/payments`;
the backend uses the saved order total and records a simulated success or
failure without collecting payment credentials or transferring money.
Customers can request refunds for delivered orders with successful payments.
Admins process pending requests through `/api/v1/admin/refunds/{refund_id}`;
refund amounts are reserved against the original charge to prevent duplicate
or excessive requests.

Customers can review their own delivered orders at
`POST /api/v1/orders/{order_id}/reviews`. Reviews are unique per order, and
public restaurant review listings are available at
`GET /api/v1/restaurants/{restaurant_id}/reviews`. Administrators can remove
reviews through `/api/v1/admin/reviews/{review_id}`. Payment/refund access is
customer-scoped, review ownership is derived from the order, and administrative
actions require the admin role.

## Phase 4: insights and operational safeguards

`GET /api/v1/insights/orders` is available only to authenticated customers and
uses only that customer's latest 100 orders. The backend sends aggregated item
names and quantities to Gemini; it omits customer identifiers, addresses,
restaurant names, order IDs, and instructions. The Gemini key remains in
backend configuration. Missing configuration, timeouts, provider failures, or
invalid model output return explicit errors rather than placeholder insights.

After an order is committed, a FastAPI background task records one pending
owner reminder in `admin_reminders`. A unique order index prevents duplicate
reminders. These records are noncritical and do not yet deliver email, SMS, or
push notifications.

Sensitive routes have per-client rate limits configured in
`backend/app/core/rate_limit.py`: login (5/minute), registration (5/hour),
order creation (20/minute), insights (10/minute), payment initiation
(10/minute), refund requests (10/hour), and review submissions (10/hour).
Counters are in-memory and per application process; multi-worker deployments
will enforce independent limits per worker unless shared storage is added.
Application logs record operational events without credentials, tokens, or
customer contact details.

The frontend provides login and customer registration, role-based dashboards,
restaurant/menu management, customer cart/order/payment/refund/review
workflows, owner order assignment, courier status updates, and administrative
refund/review tools. Access tokens are held in tab-scoped `sessionStorage` and
cleared on logout or an expired-token response. Backend authorization and order
pricing remain authoritative. Live Gemini, email/push reminders, and production
deployment require their own configured services and have not been verified by
the local frontend.

## Deployment preparation

### Supabase PostgreSQL

1. Create a Supabase project and copy its PostgreSQL connection URI from the
   database settings. Use the pooler/session URI if required by your hosting
   plan; preserve TLS (`sslmode=require`).
2. Keep the connection URI private. Set it as `DATABASE_URL` in Render, not in
   the frontend or source control.
3. Before serving the API, apply schema migrations from the project root:
   `python -m alembic -c backend/alembic.ini upgrade head`.

### Render API

1. Create a Render Web Service from this repository and use the included
   `render.yaml` blueprint, or set its build command to
   `pip install -r backend/requirements.txt` and start command to
   `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`.
2. Configure `DATABASE_URL` with the Supabase URI, a randomly generated
   `SECRET_KEY` of at least 32 characters, and `CORS_ORIGINS` as a JSON array
   containing the exact Vercel origin, e.g.
   `["https://campusbite.vercel.app"]`.
3. Set optional `GEMINI_API_KEY` only when Gemini insights are to be enabled.
   `ACCESS_TOKEN_EXPIRE_MINUTES`, `GEMINI_MODEL`,
   `GEMINI_TIMEOUT_SECONDS`, and `LOG_LEVEL` have backend defaults.
4. Run the migration command above against the production database before the
   new API version handles traffic. Verify `/api/v1/health/ready`; this probe
   requires a working database connection.

### Vercel static frontend

1. Import the repository into Vercel with the repository root as the project
   root. The included `vercel.json` builds and serves the static `dist/` output.
2. Set `CAMPUSBITE_API_BASE_URL` as a Vercel build environment variable for
   Preview and Production, using the Render HTTPS URL ending in `/api/v1`,
   such as `https://campusbite-api.onrender.com/api/v1`.
   `frontend/.env.example` documents this public build variable; configure it
   in Vercel rather than exposing backend credentials to the frontend.
3. Redeploy after setting or changing the variable. The build script copies
   the static frontend and writes only this public API base URL into the
   generated frontend configuration. It rejects missing, non-HTTPS, and
   malformed URLs.
4. Add the deployed Vercel origin to Render's `CORS_ORIGINS`. Never put the
   database URI, JWT secret, or Gemini key in Vercel frontend variables.

## Key Features

**Customer**
- Register and log in securely.
- Browse restaurants and menus.
- Place food orders and make dummy payments.
- Track orders and view order history.
- Submit reviews and request refunds.
- Access AI-powered order insights when configured.

**Restaurant Owner**
- Manage restaurant information and menus.
- View and manage incoming orders.
- Assign delivery partners.
- Process refund requests.
- Receive order reminders.

**Delivery Partner**
- View assigned orders.
- Update delivery status.

**Admin**
- Access basic administrative operations.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, Vanilla JavaScript |
| Backend | Python, FastAPI |
| API | REST APIs |
| ORM | SQLAlchemy |
| Database | PostgreSQL (Supabase) |
| Migrations | Alembic |
| Authentication | JWT, Argon2 |
| AI Integration | Google Gemini API |
| Backend Deployment Preparation | Render |
| Frontend Deployment Preparation | Vercel |

## User Roles and Permissions

CampusBite supports four roles:

| Role | Permissions |
|---|---|
| Customer | Browse restaurants, place orders, make dummy payments, review and request refunds |
| Restaurant Owner | Manage restaurants, menus, orders, delivery assignments and refunds |
| Delivery Partner | View assigned orders and update delivery status |
| Admin | Perform authorized administrative operations |

Role-based access control (RBAC) and resource ownership checks are enforced by the backend.

## Testing and Verification

The project has undergone backend testing and end-to-end workflow verification.

**Backend Test Results**
- 58 tests passed.
- 0 failures.
- 0 skipped tests.

**End-to-End Workflow Results**

| Workflow | Result |
|---|---|
| Customer registration and login | PASS |
| Restaurant browsing and menu retrieval | PASS |
| Order placement and price calculation | PASS |
| Dummy payment and order history | PASS |
| Owner order management | PASS |
| Delivery assignment and status updates | PASS |
| Customer review and refund | PASS |
| Role-based access restrictions | PASS |
| Owner reminder database queuing | PASS |

**Testing Limitations**
- Gemini live integration is not yet verified because the API key is not configured.
- Reminder queuing is verified, but external notification delivery is not tested.
- Production deployment on Render and Vercel is not yet verified.

All payment operations use a dummy payment system. No real financial transactions are performed.

## Limitations and Future Improvements

- Configure and verify live Gemini Insights integration.
- Complete notification bell and reminder delivery functionality.
- Add user profile image upload and management.
- Improve dashboard filtering and sorting controls.
- Add frontend-side logging.
- Complete Render and Vercel deployment verification.
- Expand interactive browser testing.
Deployment configuration is prepared but has not been deployed or tested
against live Supabase, Render, Vercel, or Gemini credentials. Render
free-tier sleep/cold starts and per-process in-memory rate limits remain
operational limitations; rate limits are not shared across multiple workers or
instances.
