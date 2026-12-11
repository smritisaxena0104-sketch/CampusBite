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
    MenuItem,
    OrderStatus,
    Restaurant,
    User,
    UserRole,
)

get_settings.cache_clear()


class OrderApiTests(unittest.TestCase):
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
        *,
        is_active: bool = True,
    ) -> User:
        with self.session_factory() as session:
            user = User(
                full_name="Order Test User",
                email=email or f"{role.value}-{uuid4()}@example.com",
                password_hash=hash_password("order-test-password"),
                role=role,
                is_active=is_active,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

    def create_restaurant(
        self,
        owner: User,
        name: str = "Order Test Cafe",
        *,
        is_active: bool = True,
    ) -> Restaurant:
        with self.session_factory() as session:
            restaurant = Restaurant(
                owner_id=owner.id,
                name=name,
                slug=f"{name.lower().replace(' ', '-')}-{uuid4().hex[:8]}",
                address="Campus",
                is_active=is_active,
            )
            session.add(restaurant)
            session.commit()
            session.refresh(restaurant)
            return restaurant

    def create_menu_item(
        self,
        restaurant: Restaurant,
        name: str = "Test Meal",
        price: Decimal = Decimal("10.00"),
        *,
        is_available: bool = True,
    ) -> MenuItem:
        with self.session_factory() as session:
            menu_item = MenuItem(
                restaurant_id=restaurant.id,
                name=name,
                description=f"{name} description",
                price=price,
                is_available=is_available,
            )
            session.add(menu_item)
            session.commit()
            session.refresh(menu_item)
            return menu_item

    @staticmethod
    def headers(user: User) -> dict[str, str]:
        token = create_access_token(str(user.id))
        return {"Authorization": f"Bearer {token}"}

    @staticmethod
    def cart(
        *items: tuple[MenuItem, int],
        fulfillment_type: str = "delivery",
        delivery_address: str | None = "Hostel 12, Room 4",
    ) -> dict:
        return {
            "items": [
                {"menu_item_id": str(item.id), "quantity": quantity}
                for item, quantity in items
            ],
            "fulfillment_type": fulfillment_type,
            "delivery_address": delivery_address,
        }

    def place_order(
        self,
        customer: User,
        *items: tuple[MenuItem, int],
        fulfillment_type: str = "delivery",
        delivery_address: str | None = "Hostel 12, Room 4",
    ) -> dict:
        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(customer),
            json=self.cart(
                *items,
                fulfillment_type=fulfillment_type,
                delivery_address=delivery_address,
            ),
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def assign_order(
        self,
        owner: User,
        restaurant: Restaurant,
        order_id: str,
        courier: User,
    ):
        return self.client.put(
            f"/api/v1/restaurants/{restaurant.id}/orders/{order_id}/delivery-partners/{courier.id}",
            headers=self.headers(owner),
        )

    def update_status(self, courier: User, order_id: str, status_value: str):
        return self.client.patch(
            f"/api/v1/delivery/orders/{order_id}/status",
            headers=self.headers(courier),
            json={"status": status_value},
        )

    def test_order_uses_database_prices_and_preserves_item_snapshots(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        item_a = self.create_menu_item(restaurant, "Noodle Bowl", Decimal("12.35"))
        item_b = self.create_menu_item(restaurant, "Lemon Tea", Decimal("3.40"))

        response = self.client.post(
            "/api/v1/orders",
            headers=self.headers(customer),
            json={
                **self.cart((item_a, 2), (item_b, 1)),
                "unit_price": "0.01",
                "total": "0.01",
            },
        )
        self.assertEqual(response.status_code, 422)

        order = self.place_order(customer, (item_a, 2), (item_b, 1))
        self.assertEqual(order["status"], OrderStatus.NEW.value)
        self.assertEqual(order["subtotal"], "28.10")
        self.assertEqual(order["total"], "28.10")
        self.assertEqual(
            [(item["item_name"], item["unit_price"], item["line_total"]) for item in order["items"]],
            [("Noodle Bowl", "12.35", "24.70"), ("Lemon Tea", "3.40", "3.40")],
        )

        with self.session_factory() as session:
            stored_item = session.get(MenuItem, item_a.id)
            stored_item.name = "Renamed Noodles"
            stored_item.price = Decimal("99.00")
            session.commit()

        persisted = self.client.get(
            f"/api/v1/orders/{order['id']}",
            headers=self.headers(customer),
        )
        self.assertEqual(persisted.status_code, 200)
        snapshot = next(item for item in persisted.json()["items"] if item["id"] == order["items"][0]["id"])
        self.assertEqual(snapshot["item_name"], "Noodle Bowl")
        self.assertEqual(snapshot["unit_price"], "12.35")

    def test_empty_invalid_unavailable_and_mixed_restaurant_carts_are_rejected(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        other_restaurant = self.create_restaurant(other_owner, "Other Cafe")
        available = self.create_menu_item(restaurant, "Available")
        unavailable = self.create_menu_item(
            restaurant,
            "Unavailable",
            is_available=False,
        )
        other_item = self.create_menu_item(other_restaurant, "Other Item")
        headers = self.headers(customer)

        empty = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json={"items": []},
        )
        zero_quantity = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json=self.cart((available, 0)),
        )
        excessive_quantity = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json=self.cart((available, 101)),
        )
        duplicate_item = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json=self.cart((available, 1), (available, 2)),
        )
        unavailable_response = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json=self.cart((unavailable, 1)),
        )
        missing_item = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "items": [{"menu_item_id": str(uuid4()), "quantity": 1}],
                "delivery_address": "Hostel",
            },
        )
        mixed_restaurant = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json=self.cart((available, 1), (other_item, 1)),
        )

        self.assertEqual(empty.status_code, 422)
        self.assertEqual(zero_quantity.status_code, 422)
        self.assertEqual(excessive_quantity.status_code, 422)
        self.assertEqual(duplicate_item.status_code, 422)
        self.assertEqual(unavailable_response.status_code, 409)
        self.assertEqual(missing_item.status_code, 404)
        self.assertEqual(mixed_restaurant.status_code, 422)

    def test_customer_lists_and_reads_only_their_own_orders(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        first_customer = self.create_user(UserRole.CUSTOMER)
        second_customer = self.create_user(UserRole.CUSTOMER)
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(restaurant)
        first_order = self.place_order(first_customer, (item, 1))
        second_order = self.place_order(second_customer, (item, 2))

        first_list = self.client.get(
            "/api/v1/orders?page=1&page_size=1",
            headers=self.headers(first_customer),
        )
        second_list = self.client.get(
            "/api/v1/orders",
            headers=self.headers(second_customer),
        )
        own_detail = self.client.get(
            f"/api/v1/orders/{first_order['id']}",
            headers=self.headers(first_customer),
        )
        foreign_detail = self.client.get(
            f"/api/v1/orders/{second_order['id']}",
            headers=self.headers(first_customer),
        )
        admin = self.create_user(UserRole.ADMIN)
        admin_list = self.client.get(
            "/api/v1/orders",
            headers=self.headers(admin),
        )
        admin_detail = self.client.get(
            f"/api/v1/orders/{second_order['id']}",
            headers=self.headers(admin),
        )

        self.assertEqual(first_list.status_code, 200)
        self.assertEqual(first_list.json()["total"], 1)
        self.assertEqual(first_list.json()["items"][0]["id"], first_order["id"])
        self.assertEqual(second_list.json()["items"][0]["id"], second_order["id"])
        self.assertEqual(own_detail.status_code, 200)
        self.assertEqual(foreign_detail.status_code, 404)
        self.assertEqual(admin_list.json()["total"], 2)
        self.assertEqual(admin_detail.status_code, 200)

    def test_restaurant_owners_only_list_and_read_their_restaurant_orders(self) -> None:
        first_owner = self.create_user(UserRole.RESTAURANT_OWNER)
        second_owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        first_restaurant = self.create_restaurant(first_owner, "First Orders")
        second_restaurant = self.create_restaurant(second_owner, "Second Orders")
        first_item = self.create_menu_item(first_restaurant)
        second_item = self.create_menu_item(second_restaurant)
        first_order = self.place_order(customer, (first_item, 1))
        second_order = self.place_order(customer, (second_item, 1))

        first_list = self.client.get(
            f"/api/v1/restaurants/{first_restaurant.id}/orders",
            headers=self.headers(first_owner),
        )
        own_detail = self.client.get(
            f"/api/v1/restaurants/{first_restaurant.id}/orders/{first_order['id']}",
            headers=self.headers(first_owner),
        )
        foreign_detail = self.client.get(
            f"/api/v1/restaurants/{second_restaurant.id}/orders/{second_order['id']}",
            headers=self.headers(first_owner),
        )

        self.assertEqual(first_list.status_code, 200)
        self.assertEqual(first_list.json()["total"], 1)
        self.assertEqual(first_list.json()["items"][0]["id"], first_order["id"])
        self.assertEqual(own_detail.status_code, 200)
        self.assertEqual(foreign_detail.status_code, 404)

    def test_owner_assignment_requires_an_active_courier_and_new_delivery_order(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        courier = self.create_user(UserRole.COURIER)
        inactive_courier = self.create_user(UserRole.COURIER, is_active=False)
        restaurant = self.create_restaurant(owner)
        other_restaurant = self.create_restaurant(other_owner, "Foreign Restaurant")
        item = self.create_menu_item(restaurant)
        delivery_order = self.place_order(customer, (item, 1))
        invalid_target_order = self.place_order(customer, (item, 1))
        pickup_order = self.place_order(
            customer,
            (item, 1),
            fulfillment_type="pickup",
            delivery_address=None,
        )

        assigned = self.assign_order(owner, restaurant, delivery_order["id"], courier)
        inactive_assignment = self.assign_order(
            owner,
            restaurant,
            invalid_target_order["id"],
            inactive_courier,
        )
        invalid_partner = self.assign_order(
            owner,
            restaurant,
            invalid_target_order["id"],
            customer,
        )
        pickup_assignment = self.assign_order(
            owner,
            restaurant,
            pickup_order["id"],
            courier,
        )
        cross_restaurant = self.client.put(
            f"/api/v1/restaurants/{other_restaurant.id}/orders/{delivery_order['id']}/delivery-partners/{courier.id}",
            headers=self.headers(other_owner),
        )
        repeat_assignment = self.assign_order(
            owner,
            restaurant,
            delivery_order["id"],
            courier,
        )

        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.assertEqual(assigned.json()["status"], OrderStatus.ASSIGNED.value)
        self.assertEqual(assigned.json()["courier_id"], str(courier.id))
        self.assertEqual(inactive_assignment.status_code, 404)
        self.assertEqual(invalid_partner.status_code, 404)
        self.assertEqual(pickup_assignment.status_code, 409)
        self.assertEqual(cross_restaurant.status_code, 404)
        self.assertEqual(repeat_assignment.status_code, 409)

    def test_owner_dashboard_lists_owned_restaurants_and_assignable_couriers(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        active_courier = self.create_user(UserRole.COURIER)
        inactive_courier = self.create_user(UserRole.COURIER, is_active=False)
        owned_restaurant = self.create_restaurant(owner, "Owner Active")
        inactive_restaurant = self.create_restaurant(
            owner,
            "Owner Inactive",
            is_active=False,
        )
        self.create_restaurant(other_owner, "Other Owner")

        owned = self.client.get(
            "/api/v1/owner/restaurants",
            headers=self.headers(owner),
        )
        forbidden_restaurants = self.client.get(
            "/api/v1/owner/restaurants",
            headers=self.headers(customer),
        )
        partners = self.client.get(
            "/api/v1/delivery/partners",
            headers=self.headers(owner),
        )
        forbidden_partners = self.client.get(
            "/api/v1/delivery/partners",
            headers=self.headers(customer),
        )
        admin = self.create_user(UserRole.ADMIN)
        all_restaurants = self.client.get(
            "/api/v1/owner/restaurants",
            headers=self.headers(admin),
        )
        admin_partners = self.client.get(
            "/api/v1/delivery/partners",
            headers=self.headers(admin),
        )

        self.assertEqual(owned.status_code, 200)
        self.assertEqual(owned.json()["total"], 2)
        self.assertEqual(
            {restaurant["id"] for restaurant in owned.json()["items"]},
            {str(owned_restaurant.id), str(inactive_restaurant.id)},
        )
        self.assertEqual(forbidden_restaurants.status_code, 403)
        self.assertEqual(partners.status_code, 200)
        self.assertEqual(partners.json()["total"], 1)
        self.assertEqual(partners.json()["items"][0]["id"], str(active_courier.id))
        self.assertNotEqual(partners.json()["items"][0]["id"], str(inactive_courier.id))
        self.assertEqual(forbidden_partners.status_code, 403)
        self.assertEqual(all_restaurants.json()["total"], 3)
        self.assertEqual(admin_partners.json()["total"], 1)

    def test_delivery_partners_only_list_read_and_update_assigned_orders(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        first_courier = self.create_user(UserRole.COURIER)
        second_courier = self.create_user(UserRole.COURIER)
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(restaurant)
        first_order = self.place_order(customer, (item, 1))
        second_order = self.place_order(customer, (item, 2))
        self.assign_order(owner, restaurant, first_order["id"], first_courier)
        self.assign_order(owner, restaurant, second_order["id"], second_courier)

        first_list = self.client.get(
            "/api/v1/delivery/orders",
            headers=self.headers(first_courier),
        )
        own_detail = self.client.get(
            f"/api/v1/delivery/orders/{first_order['id']}",
            headers=self.headers(first_courier),
        )
        unassigned_detail = self.client.get(
            f"/api/v1/delivery/orders/{second_order['id']}",
            headers=self.headers(first_courier),
        )
        unassigned_update = self.update_status(
            first_courier,
            second_order["id"],
            OrderStatus.OUT_FOR_DELIVERY.value,
        )

        self.assertEqual(first_list.status_code, 200)
        self.assertEqual(first_list.json()["total"], 1)
        self.assertEqual(first_list.json()["items"][0]["id"], first_order["id"])
        self.assertEqual(own_detail.status_code, 200)
        self.assertEqual(unassigned_detail.status_code, 404)
        self.assertEqual(unassigned_update.status_code, 404)

    def test_delivery_lifecycle_allows_only_the_next_status(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        courier = self.create_user(UserRole.COURIER)
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(restaurant)
        order = self.place_order(customer, (item, 1))
        assigned = self.assign_order(owner, restaurant, order["id"], courier)
        started = self.update_status(
            courier,
            order["id"],
            OrderStatus.OUT_FOR_DELIVERY.value,
        )
        delivered = self.update_status(
            courier,
            order["id"],
            OrderStatus.DELIVERED.value,
        )

        self.assertEqual(assigned.json()["status"], OrderStatus.ASSIGNED.value)
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()["status"], OrderStatus.OUT_FOR_DELIVERY.value)
        self.assertEqual(delivered.status_code, 200, delivered.text)
        self.assertEqual(delivered.json()["status"], OrderStatus.DELIVERED.value)

    def test_delivery_lifecycle_rejects_skips_reversals_and_invalid_statuses(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        courier = self.create_user(UserRole.COURIER)
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(restaurant)
        order = self.place_order(customer, (item, 1))
        self.assign_order(owner, restaurant, order["id"], courier)

        skipped = self.update_status(courier, order["id"], OrderStatus.DELIVERED.value)
        reversed_to_new = self.update_status(courier, order["id"], OrderStatus.NEW.value)
        unknown = self.update_status(courier, order["id"], "unknown")
        started = self.update_status(
            courier,
            order["id"],
            OrderStatus.OUT_FOR_DELIVERY.value,
        )
        reversed_to_assigned = self.update_status(
            courier,
            order["id"],
            OrderStatus.ASSIGNED.value,
        )
        reversed_to_new_after_start = self.update_status(
            courier,
            order["id"],
            OrderStatus.NEW.value,
        )
        delivered = self.update_status(
            courier,
            order["id"],
            OrderStatus.DELIVERED.value,
        )
        reversed_after_delivery = self.update_status(
            courier,
            order["id"],
            OrderStatus.OUT_FOR_DELIVERY.value,
        )

        self.assertEqual(skipped.status_code, 409)
        self.assertEqual(reversed_to_new.status_code, 409)
        self.assertEqual(unknown.status_code, 422)
        self.assertEqual(started.status_code, 200)
        self.assertEqual(reversed_to_assigned.status_code, 409)
        self.assertEqual(reversed_to_new_after_start.status_code, 409)
        self.assertEqual(delivered.status_code, 200)
        self.assertEqual(reversed_after_delivery.status_code, 409)

    def test_unauthenticated_and_wrong_role_order_access_is_rejected(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER)
        customer = self.create_user(UserRole.CUSTOMER)
        courier = self.create_user(UserRole.COURIER)
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(restaurant)
        order = self.place_order(customer, (item, 1))
        self.assign_order(owner, restaurant, order["id"], courier)

        unauthenticated_create = self.client.post(
            "/api/v1/orders",
            json=self.cart((item, 1)),
        )
        unauthenticated_list = self.client.get("/api/v1/orders")
        owner_create = self.client.post(
            "/api/v1/orders",
            headers=self.headers(owner),
            json=self.cart((item, 1)),
        )
        courier_create = self.client.post(
            "/api/v1/orders",
            headers=self.headers(courier),
            json=self.cart((item, 1)),
        )
        customer_delivery_list = self.client.get(
            "/api/v1/delivery/orders",
            headers=self.headers(customer),
        )
        customer_delivery_update = self.update_status(
            customer,
            order["id"],
            OrderStatus.OUT_FOR_DELIVERY.value,
        )

        self.assertEqual(unauthenticated_create.status_code, 401)
        self.assertEqual(unauthenticated_list.status_code, 401)
        self.assertEqual(owner_create.status_code, 403)
        self.assertEqual(courier_create.status_code, 403)
        self.assertEqual(customer_delivery_list.status_code, 403)
        self.assertEqual(customer_delivery_update.status_code, 403)


if __name__ == "__main__":
    unittest.main()
