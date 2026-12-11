# CampusBite high-level architecture

## Deployment and component diagram

```mermaid
flowchart LR
    subgraph Browser["User device"]
        UI["Browser<br/>HTML, CSS, vanilla JavaScript"]
        AUTH["Short-lived access token<br/>kept in memory"]
    end

    subgraph Vercel["Vercel"]
        STATIC["Static frontend hosting<br/>index, login, register, assets"]
    end

    subgraph Render["Render"]
        CORS["HTTPS API ingress<br/>FastAPI CORS allowlist"]
        API["Versioned REST API<br/>FastAPI routes and schemas"]
        IDENTITY["Authentication dependency<br/>JWT validation + active user lookup"]
        RBAC["Authorization dependency<br/>role + resource ownership checks"]
        SERVICE["Application services<br/>business rules and transactions"]
        ORM["SQLAlchemy models and sessions"]
        TASKS["Short, non-critical<br/>in-process background tasks"]
        GEMINI["Gemini integration<br/>backend-only client"]
        ERRORS["Validation and exception handlers<br/>sanitized API error responses"]
        LOGS["Application logs<br/>no secrets or credentials"]
    end

    subgraph Supabase["Supabase"]
        PG["PostgreSQL<br/>CampusBite relational data"]
    end

    GEMINI_API["Google Gemini API"]

    UI -->|"GET pages and assets"| STATIC
    STATIC -->|"HTML / CSS / JavaScript"| UI
    UI -->|"HTTPS REST request<br/>Authorization: Bearer"| CORS
    CORS --> API
    API --> IDENTITY
    IDENTITY --> RBAC
    RBAC --> SERVICE
    SERVICE --> ORM
    ORM -->|"SQL over TLS<br/>DATABASE_URL from Render secret"| PG
    PG --> ORM
    ORM --> SERVICE
    SERVICE -->|"optional, bounded AI request"| GEMINI
    GEMINI -->|"API key from Render secret"| GEMINI_API
    GEMINI_API --> GEMINI
    SERVICE -->|"enqueue short task after commit"| TASKS
    TASKS -->|"fresh scoped DB session"| ORM
    API -.-> ERRORS
    IDENTITY -.-> ERRORS
    RBAC -.-> ERRORS
    SERVICE -.-> ERRORS
    ERRORS -->|"HTTP error response"| UI
    API -.-> LOGS
    SERVICE -.-> LOGS
    TASKS -.-> LOGS
```

The browser downloads static files from Vercel. API traffic goes from the
browser directly to FastAPI on Render; database traffic never goes through the
browser or Vercel. Render connects to Supabase PostgreSQL using a private
environment variable and TLS. The Gemini integration is optional and is called
only by backend services.

## Authentication and authorization

1. The browser submits registration or login credentials to a FastAPI
   authentication endpoint over HTTPS.
2. Registration validates input and stores only an Argon2 password hash.
   Login looks up the user, verifies the submitted password against the stored
   hash, and rejects inactive accounts.
3. On success, the API issues a short-lived signed access token. The proposed
   browser flow keeps it in memory and sends it as a bearer token; it must not
   be placed in frontend source, URLs, or `localStorage`.
4. An authentication dependency validates the token signature and expiry,
   resolves the user from the token subject, and checks that the account is
   still active. The database user record—not a stale role claim—is the
   authority for the current role.
5. Authorization dependencies check both role and resource ownership before a
   service performs a protected operation. For example, a restaurant owner may
   update only a restaurant they manage; a customer may read only their own
   orders; a courier may update only assigned deliveries; administrator-only
   operations require the administrator role.

The backend implements `POST /api/v1/auth/register`, `POST
/api/v1/auth/login`, and protected `GET /api/v1/auth/me`. Public registration
creates customer accounts only; restaurant-owner, courier, and administrator
accounts require trusted provisioning and cannot be self-selected at signup.
The backend provides reusable `require_roles(...)` checks and resource-scoped
dependencies for owned restaurants/menu items, customer orders, restaurant
orders, assigned delivery orders, and active delivery-partner assignment.
Resource mismatches return 404 to avoid exposing whether another user's
resource exists; role mismatches return 403. Restaurant and menu APIs consume
the ownership dependencies rather than trusting frontend role or ownership
claims. Customer, restaurant-owner, and courier order endpoints use the
corresponding ownership dependencies; courier status changes are row-locked
and limited to `assigned -> out_for_delivery -> delivered`. Order creation
derives its restaurant, prices, and item snapshots from available database
menu records. Review and refund endpoints remain future work.
Token refresh and revocation are not implemented. The in-memory access-token
approach requires a new login after a full page reload or token expiry. Decide
on a refresh-session policy before production; no refresh-token table or
session store is included in the current schema.

## API request and database flow

1. The browser calls a versioned REST endpoint on Render using HTTPS. The
   frontend may validate input for usability, but those checks are not trusted.
2. FastAPI's CORS allowlist accepts only configured frontend origins. CORS is
   not authentication; every protected endpoint still authenticates and
   authorizes the request.
3. FastAPI validates the request against its Pydantic schema, resolves the
   authenticated user, and applies role and resource-ownership checks.
4. The route calls a service. The service owns business rules, such as checking
   menu availability, deriving prices from database menu records, calculating
   totals with decimal arithmetic, and controlling valid order-state changes.
5. The service uses a request-scoped SQLAlchemy session to read or update
   models. Related writes (for example an order and its order items) happen in
   a database transaction.
6. SQLAlchemy sends parameterized SQL to Supabase PostgreSQL using the backend
   `DATABASE_URL`. Alembic migrations are run as a deployment operation; the
   API does not create or alter production tables at request time.
7. The API returns a response schema. The frontend displays the result and
   handles errors without exposing internal stack traces.

Database credentials, signing keys, and the Gemini API key belong in Render
environment secrets, never in the Vercel bundle. Supabase credentials must
also not be embedded in browser JavaScript.

## Gemini integration

Services may call the Gemini adapter for approved features such as menu
questions or recommendations. The adapter sends requests from Render using a
backend-only API key. Gemini output is untrusted: it must not authorize access,
set prices, create payment records, or transition orders. Send only the minimum
necessary context, exclude credentials and unnecessary personal data, set
timeouts and usage limits, and return a clear service error or non-AI fallback
when the provider is unavailable.

The repository currently has a backend Gemini client factory, but no
Gemini-backed feature or prompt workflow is implemented.

## Background tasks

Short, non-critical follow-up work can be scheduled with FastAPI
`BackgroundTasks` after the request's database transaction commits. Pass
identifiers rather than a live request/session object; a task opens and closes
its own database session and logs failures. Suitable early examples include a
best-effort reminder or notification.

In-process tasks are not durable: a Render restart or deployment can interrupt
them, and they do not provide a persistent retry queue. Do not use them for
payment settlement or other work that must never be lost. Add a durable worker
and queue only if those guarantees become a requirement. The current
`order_tasks.py` is a placeholder, not a working task runner.

## Errors and observability

- Request/schema validation errors should return a consistent client error
  response; invalid or expired credentials return an authentication error;
  authorization failures return a forbidden/not-found response according to
  the resource disclosure policy.
- Services raise known application errors that FastAPI maps to stable error
  codes and safe messages. Unexpected exceptions return a generic server error
  while the full diagnostic is retained only in protected server logs.
- Database and Gemini failures are logged with request context, but logs must
  omit passwords, bearer tokens, API keys, and database connection strings.
- Include a request/correlation ID in logs and responses, and monitor API
  health, database connectivity, task failures, and provider error rates.

The scaffold currently configures logging and an application-error handler;
request IDs, standardized handling for every failure class, and monitoring
integration remain to be implemented.

## Deployment responsibilities

| Component | Responsibility |
|---|---|
| Vercel | Serve static HTML, CSS, and vanilla JavaScript; configure the production API base URL at build/deployment time without secrets. |
| Render | Run FastAPI, enforce authentication and authorization, execute business rules, manage SQLAlchemy sessions, and hold backend secrets. |
| Supabase PostgreSQL | Persist application records; accept connections only from the backend using configured credentials and TLS. |
| Google Gemini | Optional external AI provider called server-side for explicitly approved AI features. |

Use separate development and production environment variables and databases.
Configure exact allowed browser origins in FastAPI CORS settings. Deploy
database migrations in a controlled release step before routing requests that
depend on the new schema.
