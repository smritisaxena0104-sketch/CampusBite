import asyncio
import json
import os
import secrets
import unittest
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_db
from backend.app.core.config import get_settings
from backend.app.core.errors import (
    AppError,
    handle_app_error,
    handle_unexpected_error,
)
from backend.app.core.rate_limit import (
    InMemoryRateLimiter,
    rate_limit,
    rate_limiter,
)
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.base import Base
from backend.app.models import (
    AdminReminder,
    FulfillmentType,
    MenuItem,
    Order,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
    UserRole,
)


@contextmanager
def temporary_environment(values: dict[str, str]):
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class CampusBitePhase4Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = temporary_environment(
            {
                "DATABASE_URL": "postgresql://test:test@db.example.invalid:5432/test",
                "SECRET_KEY": secrets.token_urlsafe(48),
                "CORS_ORIGINS": '["http://localhost:5500"]',
                "GEMINI_API_KEY": "",
            }
        )
        self.environment.__enter__()
        self.addCleanup(self.environment.__exit__, None, None, None)
        get_settings.cache_clear()
        rate_limiter.reset()

        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )
        from backend.app.main import create_app

        self.app = create_app()

        def override_db():
            with self.session_factory() as session:
                yield session

        self.app.dependency_overrides[get_db] = override_db
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        rate_limiter.reset()
        get_settings.cache_clear()

    def create_user(
        self,
        role: UserRole,
        email: str | None = None,
    ) -> User:
        with self.session_factory() as session:
            user = User(
                full_name="Phase Four User",
                email=email or f"{role.value}-{uuid4()}@example.com",
                password_hash=hash_password("phase-four-password"),
                role=role,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

    def create_restaurant_and_item(
        self,
        owner: User,
        *,
        item_name: str = "Campus Samosa",
    ) -> tuple[Restaurant, MenuItem]:
        with self.session_factory() as session:
            restaurant = Restaurant(
                owner_id=owner.id,
                name="Phase Four Cafe",
                slug=f"phase-four-{uuid4().hex[:8]}",
                address="Campus",
            )
            session.add(restaurant)
            session.flush()
            item = MenuItem(
                restaurant_id=restaurant.id,
                name=item_name,
                price=Decimal("12.50"),
            )
            session.add(item)
            session.commit()
            session.refresh(restaurant)
            session.refresh(item)
            return restaurant, item

    def create_history_order(
        self,
        customer: User,
        restaurant: Restaurant,
        item_name: str,
    ) -> Order:
        with self.session_factory() as session:
            order = Order(
                customer_id=customer.id,
                restaurant_id=restaurant.id,
                status=OrderStatus.DELIVERED,
                fulfillment_type=FulfillmentType.DELIVERY,
                delivery_address="Secret residential address",
                special_instructions="Private delivery instructions",
                subtotal=Decimal("12.50"),
                delivery_fee=Decimal("0.00"),
                total=Decimal("12.50"),
                items=[
                    OrderItem(
                        item_name=item_name,
                        quantity=2,
                        unit_price=Decimal("6.25"),
                        line_total=Decimal("12.50"),
                    )
                ],
            )
            session.add(order)
            session.commit()
            session.refresh(order)
            return order

    @staticmethod
    def headers(user: User) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {create_access_token(str(user.id))}",
        }

    def mock_gemini(self, response_text: str):
        generate_content = Mock(
            return_value=SimpleNamespace(text=response_text)
        )
        client = MagicMock()
        client.models.generate_content = generate_content
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        return patch(
            "backend.app.services.insights_service.create_gemini_client",
            return_value=client,
        ), generate_content

    def test_gemini_insights_use_only_the_authenticated_customer_history(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER, "customer-private@example.com")
        other_customer = self.create_user(UserRole.CUSTOMER)
        restaurant, _ = self.create_restaurant_and_item(owner)
        self.create_history_order(customer, restaurant, "Campus Samosa")
        self.create_history_order(other_customer, restaurant, "Other Customer Special")
        response_json = {
            "summary": "Samosas are a frequent choice in your orders.",
            "highlights": ["You ordered this item more than once."],
            "suggestions": ["Try pairing it with a different side."],
        }
        client_patch, generate_content = self.mock_gemini(json.dumps(response_json))

        with temporary_environment({"GEMINI_API_KEY": "test-key-not-real"}):
            get_settings.cache_clear()
            with client_patch:
                response = self.client.get(
                    "/api/v1/insights/orders",
                    headers=self.headers(customer),
                )
        get_settings.cache_clear()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), response_json)
        prompt = generate_content.call_args.kwargs["contents"]
        self.assertIn("Campus Samosa", prompt)
        self.assertNotIn("Other Customer Special", prompt)
        self.assertNotIn("customer-private@example.com", prompt)
        self.assertNotIn(str(customer.id), prompt)
        self.assertNotIn("Secret residential address", prompt)
        self.assertNotIn("Private delivery instructions", prompt)

    def test_gemini_missing_key_timeout_api_failure_and_invalid_response(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant, _ = self.create_restaurant_and_item(owner)
        self.create_history_order(customer, restaurant, "Campus Samosa")

        missing_key = self.client.get(
            "/api/v1/insights/orders",
            headers=self.headers(customer),
        )
        self.assertEqual(missing_key.status_code, 503)

        cases = (
            (httpx.ReadTimeout("api-key-value"), 504, "AI_SERVICE_TIMEOUT"),
            (RuntimeError("api-key-value"), 502, "AI_SERVICE_FAILURE"),
        )
        with temporary_environment({"GEMINI_API_KEY": "test-key-not-real"}):
            get_settings.cache_clear()
            for failure, expected_status, expected_code in cases:
                client = MagicMock()
                client.models.generate_content = Mock(side_effect=failure)
                client.__enter__.return_value = client
                client.__exit__.return_value = False
                with patch(
                    "backend.app.services.insights_service.create_gemini_client",
                    return_value=client,
                ):
                    response = self.client.get(
                        "/api/v1/insights/orders",
                        headers=self.headers(customer),
                    )
                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(response.json()["error"]["code"], expected_code)
                self.assertNotIn("api-key-value", response.text)

            invalid_client = MagicMock()
            invalid_client.models.generate_content = Mock(
                return_value=SimpleNamespace(text="not-json")
            )
            invalid_client.__enter__.return_value = invalid_client
            invalid_client.__exit__.return_value = False
            with patch(
                "backend.app.services.insights_service.create_gemini_client",
                return_value=invalid_client,
            ):
                invalid_response = self.client.get(
                    "/api/v1/insights/orders",
                    headers=self.headers(customer),
                )
        self.assertEqual(invalid_response.status_code, 502)
        self.assertEqual(
            invalid_response.json()["error"]["code"],
            "AI_INVALID_RESPONSE",
        )
        get_settings.cache_clear()

    def test_gemini_route_is_customer_only_and_requires_order_history(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key-not-real"}):
            get_settings.cache_clear()
            denied = self.client.get(
                "/api/v1/insights/orders",
                headers=self.headers(owner),
            )
            empty_history = self.client.get(
                "/api/v1/insights/orders",
                headers=self.headers(customer),
            )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(empty_history.status_code, 409)
        get_settings.cache_clear()

    def test_owner_reminder_is_created_after_order_and_duplicate_is_prevented(self) -> None:
        from backend.app.tasks import order_tasks

        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant, item = self.create_restaurant_and_item(owner)

        with patch.object(order_tasks, "SessionLocal", self.session_factory):
            response = self.client.post(
                "/api/v1/orders",
                headers=self.headers(customer),
                json={
                    "items": [{"menu_item_id": str(item.id), "quantity": 1}],
                    "fulfillment_type": "pickup",
                },
            )
            self.assertEqual(response.status_code, 201, response.text)
            order_id = response.json()["id"]
            order_tasks.create_owner_order_reminder(UUID(order_id))

        with self.session_factory() as session:
            reminders = list(
                session.scalars(
                    select(AdminReminder).where(
                        AdminReminder.order_id == UUID(order_id)
                    )
                ).all()
            )
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0].recipient_user_id, owner.id)
        self.assertEqual(reminders[0].restaurant_id, restaurant.id)

    def test_background_reminder_failure_does_not_fail_order_creation(self) -> None:
        from backend.app.tasks import order_tasks

        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        _, item = self.create_restaurant_and_item(owner)
        with self.assertLogs("backend.app.tasks.order_tasks", level="ERROR") as captured:
            with patch.object(
                order_tasks,
                "SessionLocal",
                Mock(side_effect=RuntimeError("private-api-key")),
            ):
                response = self.client.post(
                    "/api/v1/orders",
                    headers=self.headers(customer),
                    json={
                        "items": [{"menu_item_id": str(item.id), "quantity": 1}],
                        "fulfillment_type": "pickup",
                    },
                )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertNotIn("private-api-key", "\n".join(captured.output))

    def test_login_and_registration_are_rate_limited(self) -> None:
        from backend.app.api.v1.endpoints import auth as auth_endpoint

        registered_user = self.create_user(UserRole.CUSTOMER)
        with patch.object(
            auth_endpoint,
            "register_user",
            return_value=registered_user,
        ):
            for index in range(5):
                response = self.client.post(
                    "/api/v1/auth/register",
                    json={
                        "full_name": "Rate Test",
                        "email": f"rate-{index}-{uuid4()}@example.com",
                        "password": "valid-registration-password",
                    },
                )
                self.assertEqual(response.status_code, 201, response.text)
            limited_registration = self.client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Rate Test",
                    "email": f"rate-limited-{uuid4()}@example.com",
                    "password": "valid-registration-password",
                },
            )
        self.assertEqual(limited_registration.status_code, 429)
        self.assertIn("retry-after", limited_registration.headers)

        rate_limiter.reset()
        for _ in range(5):
            failed_login = self.client.post(
                "/api/v1/auth/login",
                json={
                    "email": "private-login@example.com",
                    "password": "private-login-password",
                },
            )
            self.assertEqual(failed_login.status_code, 401)
        limited_login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "private-login@example.com",
                "password": "private-login-password",
            },
        )
        self.assertEqual(limited_login.status_code, 429)

    def test_auth_failure_logging_does_not_include_credentials(self) -> None:
        private_email = "sensitive-user@example.com"
        private_password = "sensitive-password"
        with self.assertLogs(
            "backend.app.services.auth_service",
            level="WARNING",
        ) as captured:
            response = self.client.post(
                "/api/v1/auth/login",
                json={"email": private_email, "password": private_password},
            )
        self.assertEqual(response.status_code, 401)
        logs = "\n".join(captured.output)
        self.assertNotIn(private_email, logs)
        self.assertNotIn(private_password, logs)

    def test_unexpected_error_logging_omits_exception_details(self) -> None:
        private_value = "sensitive-api-key"
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/unexpected",
                "headers": [],
                "query_string": b"",
                "server": ("testserver", 80),
                "client": ("testclient", 123),
                "scheme": "http",
            }
        )

        with self.assertLogs(
            "backend.app.core.errors",
            level="ERROR",
        ) as captured:
            response = asyncio.run(
                handle_unexpected_error(
                    request,
                    RuntimeError(private_value),
                )
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn(private_value, "\n".join(captured.output))
        self.assertIn("RuntimeError", "\n".join(captured.output))

    def test_readiness_failure_logging_omits_database_exception_details(self) -> None:
        from backend.app.api.v1.endpoints.health import readiness_check

        private_value = "sensitive-database-detail"
        database = Mock()
        database.execute.side_effect = SQLAlchemyError(private_value)

        with self.assertLogs(
            "backend.app.api.v1.endpoints.health",
            level="ERROR",
        ) as captured:
            with self.assertRaises(AppError):
                readiness_check(database)

        self.assertNotIn(private_value, "\n".join(captured.output))
        self.assertIn("SQLAlchemyError", "\n".join(captured.output))

    def test_rate_limiter_returns_429_and_resets_expired_window(self) -> None:
        current_time = [100.0]

        class FakeClockLimiter(InMemoryRateLimiter):
            def __init__(self) -> None:
                super().__init__()

            def check(self, scope, key, limit, window_seconds):
                with patch("backend.app.core.rate_limit.monotonic", return_value=current_time[0]):
                    return super().check(scope, key, limit, window_seconds)

        limiter = FakeClockLimiter()
        self.assertEqual(limiter.check("unit", "client", 1, 10), (True, 0))
        self.assertEqual(limiter.check("unit", "client", 1, 10), (False, 10))
        current_time[0] += 11
        self.assertEqual(limiter.check("unit", "client", 1, 10), (True, 0))

        test_app = FastAPI()
        test_app.add_exception_handler(AppError, handle_app_error)

        @test_app.get("/limited", dependencies=[Depends(rate_limit("insights.orders"))])
        def limited_route():
            return {"ok": True}

        with TestClient(test_app) as test_client:
            rate_limiter.reset()
            for _ in range(10):
                self.assertEqual(test_client.get("/limited").status_code, 200)
            limited = test_client.get("/limited")
        self.assertEqual(limited.status_code, 429)
        self.assertIn("retry-after", limited.headers)


if __name__ == "__main__":
    unittest.main()
