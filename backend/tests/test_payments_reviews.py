import os
import secrets
import unittest
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

_test_environment = patch.dict(
    os.environ,
    {
        "DATABASE_URL": "postgresql://test:test@db.example.invalid:5432/test",
        "SECRET_KEY": secrets.token_urlsafe(48),
        "CORS_ORIGINS": '["http://localhost:5500"]',
    },
)
_test_environment.start()

from backend.app.api.dependencies import get_db
from backend.app.core.config import get_settings
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import (
    FulfillmentType,
    Order,
    OrderStatus,
    PaymentEntryStatus,
    PaymentEntryType,
    PaymentLedger,
    Restaurant,
    Review,
    User,
    UserRole,
)

get_settings.cache_clear()


class PaymentAndReviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgresql://test:test@db.example.invalid:5432/test",
                "SECRET_KEY": secrets.token_urlsafe(48),
                "CORS_ORIGINS": '["http://localhost:5500"]',
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        get_settings.cache_clear()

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

    def create_user(
        self,
        role: UserRole,
        email: str | None = None,
    ) -> User:
        with self.session_factory() as session:
            user = User(
                full_name="Commerce Test User",
                email=email or f"{role.value}-{uuid4()}@example.com",
                password_hash=hash_password("commerce-test-password"),
                role=role,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

    def create_restaurant(self, owner: User) -> Restaurant:
        with self.session_factory() as session:
            restaurant = Restaurant(
                owner_id=owner.id,
                name="Commerce Cafe",
                slug=f"commerce-cafe-{uuid4().hex[:8]}",
                address="Campus",
            )
            session.add(restaurant)
            session.commit()
            session.refresh(restaurant)
            return restaurant

    def create_order(
        self,
        customer: User,
        restaurant: Restaurant,
        *,
        amount: Decimal = Decimal("100.00"),
        order_status: OrderStatus = OrderStatus.DELIVERED,
    ) -> Order:
        with self.session_factory() as session:
            order = Order(
                customer_id=customer.id,
                restaurant_id=restaurant.id,
                status=order_status,
                fulfillment_type=FulfillmentType.DELIVERY,
                delivery_address="Hostel 3",
                subtotal=amount,
                delivery_fee=Decimal("0.00"),
                total=amount,
            )
            session.add(order)
            session.commit()
            session.refresh(order)
            return order

    @staticmethod
    def headers(user: User) -> dict[str, str]:
        token = create_access_token(str(user.id))
        return {"Authorization": f"Bearer {token}"}

    def initiate_payment(
        self,
        customer: User,
        order: Order,
        outcome: str = "succeeded",
    ):
        return self.client.post(
            f"/api/v1/orders/{order.id}/payments",
            headers=self.headers(customer),
            json={"outcome": outcome},
        )

    def request_refund(
        self,
        customer: User,
        order: Order,
        amount: str = "100.00",
        reason: str = "Order arrived damaged",
    ):
        return self.client.post(
            f"/api/v1/orders/{order.id}/refunds",
            headers=self.headers(customer),
            json={"amount": amount, "reason": reason},
        )

    def test_dummy_successful_and_failed_payments_use_order_total(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        successful_order = self.create_order(
            customer,
            restaurant,
            amount=Decimal("47.35"),
            order_status=OrderStatus.NEW,
        )
        failed_order = self.create_order(
            customer,
            restaurant,
            amount=Decimal("18.20"),
            order_status=OrderStatus.NEW,
        )

        success = self.initiate_payment(customer, successful_order)
        failure = self.initiate_payment(customer, failed_order, "failed")
        status_response = self.client.get(
            f"/api/v1/orders/{successful_order.id}/payment",
            headers=self.headers(customer),
        )

        self.assertEqual(success.status_code, 201, success.text)
        self.assertEqual(success.json()["amount"], "47.35")
        self.assertEqual(success.json()["status"], PaymentEntryStatus.SUCCEEDED.value)
        self.assertTrue(success.json()["provider_reference"].startswith("dummy-"))
        self.assertEqual(failure.status_code, 201)
        self.assertEqual(failure.json()["amount"], "18.20")
        self.assertEqual(failure.json()["status"], PaymentEntryStatus.FAILED.value)
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(status_response.json()["status"], PaymentEntryStatus.SUCCEEDED.value)

    def test_duplicate_payment_and_customer_payment_isolation(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        first_customer = self.create_user(UserRole.CUSTOMER)
        second_customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        first_order = self.create_order(first_customer, restaurant)
        second_order = self.create_order(second_customer, restaurant)
        first_payment = self.initiate_payment(first_customer, first_order)
        second_payment = self.initiate_payment(second_customer, second_order)
        duplicate = self.initiate_payment(first_customer, first_order)
        foreign_by_order = self.client.get(
            f"/api/v1/orders/{second_order.id}/payment",
            headers=self.headers(first_customer),
        )
        foreign_by_payment_id = self.client.get(
            f"/api/v1/payments/{second_payment.json()['id']}",
            headers=self.headers(first_customer),
        )
        own_by_payment_id = self.client.get(
            f"/api/v1/payments/{first_payment.json()['id']}",
            headers=self.headers(first_customer),
        )

        self.assertEqual(first_payment.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(foreign_by_order.status_code, 404)
        self.assertEqual(foreign_by_payment_id.status_code, 404)
        self.assertEqual(own_by_payment_id.status_code, 200)

    def test_refund_requires_delivered_order_successful_payment_and_remaining_amount(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        unpaid_order = self.create_order(customer, restaurant)
        unpaid = self.request_refund(customer, unpaid_order, "10.00")

        failed_order = self.create_order(customer, restaurant)
        self.initiate_payment(customer, failed_order, "failed")
        failed_payment_refund = self.request_refund(customer, failed_order, "10.00")

        pending_order = self.create_order(customer, restaurant)
        self.initiate_payment(customer, pending_order)
        valid = self.request_refund(customer, pending_order, "70.00")
        duplicate_pending = self.request_refund(customer, pending_order, "10.00")
        excessive = self.request_refund(customer, pending_order, "31.00")
        invalid_amount = self.request_refund(customer, pending_order, "0.00")

        self.assertEqual(unpaid.status_code, 409)
        self.assertEqual(failed_payment_refund.status_code, 409)
        self.assertEqual(valid.status_code, 201, valid.text)
        self.assertEqual(valid.json()["amount"], "70.00")
        self.assertEqual(valid.json()["reason"], "Order arrived damaged")
        self.assertEqual(valid.json()["status"], PaymentEntryStatus.PENDING.value)
        self.assertEqual(duplicate_pending.status_code, 409)
        self.assertEqual(excessive.status_code, 409)
        self.assertEqual(invalid_amount.status_code, 422)

    def test_admin_can_process_refunds_and_only_once(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        admin = self.create_user(UserRole.ADMIN)
        restaurant = self.create_restaurant(owner)
        order = self.create_order(customer, restaurant)
        self.initiate_payment(customer, order)
        refund = self.request_refund(customer, order, "25.00")
        refund_id = refund.json()["id"]

        customer_attempt = self.client.patch(
            f"/api/v1/admin/refunds/{refund_id}",
            headers=self.headers(customer),
            json={"status": "succeeded"},
        )
        invalid_decision = self.client.patch(
            f"/api/v1/admin/refunds/{refund_id}",
            headers=self.headers(admin),
            json={"status": "pending"},
        )
        approved = self.client.patch(
            f"/api/v1/admin/refunds/{refund_id}",
            headers=self.headers(admin),
            json={"status": "succeeded"},
        )
        duplicate_processing = self.client.patch(
            f"/api/v1/admin/refunds/{refund_id}",
            headers=self.headers(admin),
            json={"status": "failed"},
        )

        self.assertEqual(customer_attempt.status_code, 403)
        self.assertEqual(invalid_decision.status_code, 422)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], PaymentEntryStatus.SUCCEEDED.value)
        self.assertEqual(duplicate_processing.status_code, 409)

    def test_completed_refunds_cannot_exceed_successful_payment(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        admin = self.create_user(UserRole.ADMIN)
        restaurant = self.create_restaurant(owner)
        order = self.create_order(customer, restaurant)
        self.initiate_payment(customer, order)
        first = self.request_refund(customer, order, "60.00")
        decision = self.client.patch(
            f"/api/v1/admin/refunds/{first.json()['id']}",
            headers=self.headers(admin),
            json={"status": "succeeded"},
        )
        over_limit = self.request_refund(customer, order, "41.00")
        remaining_amount = self.request_refund(customer, order, "40.00")

        self.assertEqual(decision.status_code, 200)
        self.assertEqual(over_limit.status_code, 409)
        self.assertEqual(remaining_amount.status_code, 201)

    def test_refund_requests_are_isolated_to_the_order_customer(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        first_customer = self.create_user(UserRole.CUSTOMER)
        second_customer = self.create_user(UserRole.CUSTOMER)
        admin = self.create_user(UserRole.ADMIN)
        restaurant = self.create_restaurant(owner)
        first_order = self.create_order(first_customer, restaurant)
        second_order = self.create_order(second_customer, restaurant)
        self.initiate_payment(first_customer, first_order)
        self.initiate_payment(second_customer, second_order)
        first_refund = self.request_refund(first_customer, first_order, "20.00")
        second_refund = self.request_refund(second_customer, second_order, "30.00")

        own_list = self.client.get(
            "/api/v1/refunds",
            headers=self.headers(first_customer),
        )
        foreign_detail = self.client.get(
            f"/api/v1/refunds/{second_refund.json()['id']}",
            headers=self.headers(first_customer),
        )
        admin_list = self.client.get(
            "/api/v1/refunds",
            headers=self.headers(admin),
        )

        self.assertEqual(first_refund.status_code, 201)
        self.assertEqual(own_list.json()["total"], 1)
        self.assertEqual(own_list.json()["items"][0]["id"], first_refund.json()["id"])
        self.assertEqual(foreign_detail.status_code, 404)
        self.assertEqual(admin_list.json()["total"], 2)

    def test_reviews_require_completed_owned_orders_and_valid_ratings(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        other_customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        completed_order = self.create_order(customer, restaurant)
        other_order = self.create_order(other_customer, restaurant)
        ineligible_order = self.create_order(
            customer,
            restaurant,
            order_status=OrderStatus.NEW,
        )
        review_url = f"/api/v1/orders/{completed_order.id}/reviews"
        review = self.client.post(
            review_url,
            headers=self.headers(customer),
            json={"rating": 5, "comment": "Excellent"},
        )
        duplicate = self.client.post(
            review_url,
            headers=self.headers(customer),
            json={"rating": 4},
        )
        too_low = self.client.post(
            f"/api/v1/orders/{other_order.id}/reviews",
            headers=self.headers(other_customer),
            json={"rating": 0},
        )
        too_high = self.client.post(
            f"/api/v1/orders/{other_order.id}/reviews",
            headers=self.headers(other_customer),
            json={"rating": 6},
        )
        ineligible = self.client.post(
            f"/api/v1/orders/{ineligible_order.id}/reviews",
            headers=self.headers(customer),
            json={"rating": 5},
        )
        foreign_order = self.client.post(
            f"/api/v1/orders/{other_order.id}/reviews",
            headers=self.headers(customer),
            json={"rating": 5},
        )

        self.assertEqual(review.status_code, 201, review.text)
        self.assertEqual(review.json()["rating"], 5)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(too_low.status_code, 422)
        self.assertEqual(too_high.status_code, 422)
        self.assertEqual(ineligible.status_code, 409)
        self.assertEqual(foreign_order.status_code, 404)

    def test_reviews_are_customer_scoped_and_publicly_listed_by_restaurant(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        first_customer = self.create_user(UserRole.CUSTOMER)
        second_customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        first_order = self.create_order(first_customer, restaurant)
        second_order = self.create_order(second_customer, restaurant)
        first_review = self.client.post(
            f"/api/v1/orders/{first_order.id}/reviews",
            headers=self.headers(first_customer),
            json={"rating": 4, "comment": "Good"},
        )
        second_review = self.client.post(
            f"/api/v1/orders/{second_order.id}/reviews",
            headers=self.headers(second_customer),
            json={"rating": 5, "comment": "Great"},
        )

        own_reviews = self.client.get(
            "/api/v1/reviews",
            headers=self.headers(first_customer),
        )
        foreign_review = self.client.get(
            f"/api/v1/reviews/{second_review.json()['id']}",
            headers=self.headers(first_customer),
        )
        public_reviews = self.client.get(
            f"/api/v1/restaurants/{restaurant.id}/reviews"
        )

        self.assertEqual(first_review.status_code, 201)
        self.assertEqual(second_review.status_code, 201)
        self.assertEqual(own_reviews.json()["total"], 1)
        self.assertEqual(own_reviews.json()["items"][0]["id"], first_review.json()["id"])
        self.assertEqual(foreign_review.status_code, 404)
        self.assertEqual(public_reviews.json()["total"], 2)

    def test_review_moderation_is_admin_only(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        admin = self.create_user(UserRole.ADMIN)
        restaurant = self.create_restaurant(owner)
        order = self.create_order(customer, restaurant)
        review = self.client.post(
            f"/api/v1/orders/{order.id}/reviews",
            headers=self.headers(customer),
            json={"rating": 1, "comment": "Needs review"},
        )
        review_id = review.json()["id"]
        customer_delete = self.client.delete(
            f"/api/v1/admin/reviews/{review_id}",
            headers=self.headers(customer),
        )
        admin_delete = self.client.delete(
            f"/api/v1/admin/reviews/{review_id}",
            headers=self.headers(admin),
        )
        missing_after_delete = self.client.get(
            f"/api/v1/reviews/{review_id}",
            headers=self.headers(admin),
        )

        self.assertEqual(review.status_code, 201)
        self.assertEqual(customer_delete.status_code, 403)
        self.assertEqual(admin_delete.status_code, 204)
        self.assertEqual(missing_after_delete.status_code, 404)

    def test_unauthenticated_payment_refund_and_private_review_routes(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        order = self.create_order(customer, restaurant)
        payment = self.client.post(
            f"/api/v1/orders/{order.id}/payments",
            json={"outcome": "succeeded"},
        )
        refund_list = self.client.get("/api/v1/refunds")
        review_list = self.client.get("/api/v1/reviews")

        self.assertEqual(payment.status_code, 401)
        self.assertEqual(refund_list.status_code, 401)
        self.assertEqual(review_list.status_code, 401)


if __name__ == "__main__":
    unittest.main()
