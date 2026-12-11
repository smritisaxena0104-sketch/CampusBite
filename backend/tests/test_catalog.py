import os
import secrets
import unittest
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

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
    OrderItem,
    OrderStatus,
    User,
    UserRole,
)

get_settings.cache_clear()


class CatalogApiTests(unittest.TestCase):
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

    def create_user(self, role: UserRole, email: str) -> User:
        with self.session_factory() as session:
            user = User(
                full_name="Catalog Test User",
                email=email,
                password_hash=hash_password("catalog-test-password"),
                role=role,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

    @staticmethod
    def headers(user: User) -> dict[str, str]:
        token = create_access_token(str(user.id))
        return {"Authorization": f"Bearer {token}"}

    def create_restaurant(
        self,
        owner: User,
        *,
        name: str = "Campus Cafe",
        slug: str = "campus-cafe",
    ) -> dict:
        response = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(owner),
            json={"name": name, "slug": slug, "address": "North Campus"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def create_menu_item(
        self,
        owner: User,
        restaurant_id: str,
        *,
        item_name: str = "Veg Bowl",
        availability: bool = True,
    ) -> dict:
        response = self.client.post(
            f"/api/v1/restaurants/{restaurant_id}/menu",
            headers=self.headers(owner),
            json={
                "item_name": item_name,
                "price": "75.00",
                "availability": availability,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_restaurant_creation_listing_and_detail(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "catalog-owner@example.com")
        created = self.create_restaurant(owner, slug="Campus-Cafe")
        second = self.create_restaurant(
            owner,
            name="Engineering Bites",
            slug="engineering-bites",
        )
        listed = self.client.get("/api/v1/restaurants?page=1&page_size=1")
        second_page = self.client.get("/api/v1/restaurants?page=2&page_size=1")
        detail = self.client.get(f"/api/v1/restaurants/{created['id']}")

        self.assertEqual(created["slug"], "campus-cafe")
        self.assertEqual(created["owner_id"], str(owner.id))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["total"], 2)
        self.assertEqual(listed.json()["items"][0]["id"], created["id"])
        self.assertEqual(second_page.json()["items"][0]["id"], second["id"])
        self.assertEqual(detail.status_code, 200)

    def test_restaurant_update_and_delete(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "update-owner@example.com")
        created = self.create_restaurant(owner)
        response = self.client.put(
            f"/api/v1/restaurants/{created['id']}",
            headers=self.headers(owner),
            json={
                "name": "Campus Cafe Updated",
                "slug": "campus-cafe-updated",
                "description": "Fresh food",
                "address": "South Campus",
                "phone": None,
                "is_active": False,
            },
        )
        public_detail = self.client.get(f"/api/v1/restaurants/{created['id']}")
        deleted = self.client.delete(
            f"/api/v1/restaurants/{created['id']}",
            headers=self.headers(owner),
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["name"], "Campus Cafe Updated")
        self.assertFalse(response.json()["is_active"])
        self.assertEqual(public_detail.status_code, 404)
        self.assertEqual(deleted.status_code, 204)

    def test_restaurant_deletion_is_blocked_by_menu_items_or_orders(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "blocked-delete@example.com")
        customer = self.create_user(UserRole.CUSTOMER, "restaurant-order@example.com")
        with_menu = self.create_restaurant(owner, name="Menu Place", slug="menu-place")
        self.create_menu_item(owner, with_menu["id"])
        menu_delete = self.client.delete(
            f"/api/v1/restaurants/{with_menu['id']}",
            headers=self.headers(owner),
        )

        with_order = self.create_restaurant(owner, name="Order Place", slug="order-place")
        with self.session_factory() as session:
            session.add(
                Order(
                    customer_id=customer.id,
                    restaurant_id=UUID(with_order["id"]),
                    status=OrderStatus.PENDING,
                    fulfillment_type=FulfillmentType.PICKUP,
                    subtotal=Decimal("10.00"),
                    delivery_fee=Decimal("0.00"),
                    total=Decimal("10.00"),
                )
            )
            session.commit()
        order_delete = self.client.delete(
            f"/api/v1/restaurants/{with_order['id']}",
            headers=self.headers(owner),
        )

        self.assertEqual(menu_delete.status_code, 409)
        self.assertEqual(order_delete.status_code, 409)

    def test_restaurant_owner_and_admin_permissions(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "permission-owner@example.com")
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER, "other-owner@example.com")
        customer = self.create_user(UserRole.CUSTOMER, "permission-customer@example.com")
        courier = self.create_user(UserRole.COURIER, "permission-courier@example.com")
        admin = self.create_user(UserRole.ADMIN, "permission-admin@example.com")
        restaurant = self.create_restaurant(owner)
        other_restaurant = self.create_restaurant(
            other_owner,
            name="Other Cafe",
            slug="other-cafe",
        )

        cross_update = self.client.put(
            f"/api/v1/restaurants/{restaurant['id']}",
            headers=self.headers(other_owner),
            json={
                "name": "Hijacked",
                "slug": "hijacked",
                "description": None,
                "address": "Elsewhere",
                "phone": None,
                "is_active": True,
            },
        )
        cross_delete = self.client.delete(
            f"/api/v1/restaurants/{restaurant['id']}",
            headers=self.headers(other_owner),
        )
        customer_create = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(customer),
            json={"name": "Customer Cafe", "slug": "customer-cafe", "address": "Campus"},
        )
        courier_create = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(courier),
            json={"name": "Courier Cafe", "slug": "courier-cafe", "address": "Campus"},
        )
        forged_owner_create = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(owner),
            json={
                "name": "Forged Cafe",
                "slug": "forged-cafe",
                "address": "Campus",
                "owner_id": str(other_owner.id),
            },
        )
        admin_update = self.client.put(
            f"/api/v1/restaurants/{restaurant['id']}",
            headers=self.headers(admin),
            json={
                "name": "Admin Updated",
                "slug": "admin-updated",
                "description": None,
                "address": "Admin Campus",
                "phone": None,
                "is_active": True,
            },
        )
        admin_delete = self.client.delete(
            f"/api/v1/restaurants/{other_restaurant['id']}",
            headers=self.headers(admin),
        )

        self.assertEqual(cross_update.status_code, 404)
        self.assertEqual(cross_delete.status_code, 404)
        self.assertEqual(customer_create.status_code, 403)
        self.assertEqual(courier_create.status_code, 403)
        self.assertEqual(forged_owner_create.status_code, 403)
        self.assertEqual(admin_update.status_code, 200)
        self.assertEqual(admin_delete.status_code, 204)

    def test_admin_can_create_restaurant_for_a_valid_owner(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "admin-created-owner@example.com")
        admin = self.create_user(UserRole.ADMIN, "create-admin@example.com")
        missing_owner = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(admin),
            json={"name": "Admin Cafe", "slug": "admin-cafe", "address": "Campus"},
        )
        created = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(admin),
            json={
                "name": "Admin Cafe",
                "slug": "admin-cafe",
                "address": "Campus",
                "owner_id": str(owner.id),
            },
        )
        invalid_owner = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(admin),
            json={
                "name": "Invalid Cafe",
                "slug": "invalid-cafe",
                "address": "Campus",
                "owner_id": str(admin.id),
            },
        )

        self.assertEqual(missing_owner.status_code, 422)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["owner_id"], str(owner.id))
        self.assertEqual(invalid_owner.status_code, 422)

    def test_menu_creation_listing_visibility_update_and_delete(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "menu-owner@example.com")
        customer = self.create_user(UserRole.CUSTOMER, "menu-customer@example.com")
        restaurant = self.create_restaurant(owner)
        available = self.create_menu_item(owner, restaurant["id"])
        unavailable = self.create_menu_item(
            owner,
            restaurant["id"],
            item_name="Sold Out Bowl",
            availability=False,
        )
        customer_list = self.client.get(
            f"/api/v1/restaurants/{restaurant['id']}/menu",
            headers=self.headers(customer),
        )
        owner_list = self.client.get(
            f"/api/v1/restaurants/{restaurant['id']}/menu",
            headers=self.headers(owner),
        )
        customer_item = self.client.get(
            f"/api/v1/menu/{available['id']}",
            headers=self.headers(customer),
        )
        hidden_item = self.client.get(
            f"/api/v1/menu/{unavailable['id']}",
            headers=self.headers(customer),
        )
        owner_hidden_item = self.client.get(
            f"/api/v1/menu/{unavailable['id']}",
            headers=self.headers(owner),
        )
        updated = self.client.put(
            f"/api/v1/menu/{available['id']}",
            headers=self.headers(owner),
            json={
                "item_name": "Updated Bowl",
                "description": "Seasonal vegetables",
                "price": "80.00",
                "availability": False,
            },
        )
        customer_after_update = self.client.get(
            f"/api/v1/menu/{available['id']}",
            headers=self.headers(customer),
        )
        order_customer = self.create_user(UserRole.CUSTOMER, "menu-history-customer@example.com")
        with self.session_factory() as session:
            order = Order(
                customer_id=order_customer.id,
                restaurant_id=UUID(restaurant["id"]),
                status=OrderStatus.PENDING,
                fulfillment_type=FulfillmentType.PICKUP,
                subtotal=Decimal("75.00"),
                delivery_fee=Decimal("0.00"),
                total=Decimal("75.00"),
            )
            session.add(order)
            session.flush()
            historical_item = OrderItem(
                order_id=order.id,
                menu_item_id=UUID(unavailable["id"]),
                item_name="Sold Out Bowl",
                quantity=1,
                unit_price=Decimal("75.00"),
                line_total=Decimal("75.00"),
            )
            session.add(historical_item)
            session.commit()
            historical_item_id = historical_item.id
        deleted = self.client.delete(
            f"/api/v1/menu/{unavailable['id']}",
            headers=self.headers(owner),
        )
        with self.session_factory() as session:
            preserved_order_item = session.get(OrderItem, historical_item_id)

        self.assertEqual(customer_list.status_code, 200)
        self.assertEqual(customer_list.json()["total"], 1)
        self.assertEqual(customer_list.json()["items"][0]["item_name"], "Veg Bowl")
        self.assertEqual(owner_list.json()["total"], 2)
        self.assertEqual(customer_item.status_code, 200)
        self.assertEqual(customer_item.json()["availability"], True)
        self.assertEqual(hidden_item.status_code, 404)
        self.assertEqual(owner_hidden_item.status_code, 200)
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["item_name"], "Updated Bowl")
        self.assertEqual(updated.json()["price"], "80.00")
        self.assertEqual(customer_after_update.status_code, 404)
        self.assertEqual(deleted.status_code, 204)
        self.assertIsNotNone(preserved_order_item)
        self.assertIsNone(preserved_order_item.menu_item_id)
        self.assertEqual(preserved_order_item.item_name, "Sold Out Bowl")

    def test_menu_owner_scope_admin_access_and_courier_restrictions(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "menu-scope-owner@example.com")
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER, "menu-scope-other@example.com")
        admin = self.create_user(UserRole.ADMIN, "menu-admin@example.com")
        courier = self.create_user(UserRole.COURIER, "menu-courier@example.com")
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(owner, restaurant["id"])

        cross_update = self.client.put(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(other_owner),
            json={
                "item_name": "Unauthorized",
                "description": None,
                "price": "1.00",
                "availability": True,
            },
        )
        cross_delete = self.client.delete(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(other_owner),
        )
        cross_read = self.client.get(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(other_owner),
        )
        courier_update = self.client.put(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(courier),
            json={
                "item_name": "Courier Edit",
                "description": None,
                "price": "1.00",
                "availability": True,
            },
        )
        admin_update = self.client.put(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(admin),
            json={
                "item_name": "Admin Edit",
                "description": None,
                "price": "1.00",
                "availability": True,
            },
        )
        admin_read = self.client.get(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(admin),
        )

        self.assertEqual(cross_update.status_code, 404)
        self.assertEqual(cross_delete.status_code, 404)
        self.assertEqual(cross_read.status_code, 404)
        self.assertEqual(courier_update.status_code, 403)
        self.assertEqual(admin_update.status_code, 200)
        self.assertEqual(admin_update.json()["item_name"], "Admin Edit")
        self.assertEqual(admin_read.status_code, 200)

    def test_invalid_inputs_missing_resources_and_pagination(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "invalid-owner@example.com")
        restaurant = self.create_restaurant(owner)
        invalid_slug = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(owner),
            json={"name": "Invalid Slug", "slug": "not a slug", "address": "Campus"},
        )
        duplicate_slug = self.client.post(
            "/api/v1/restaurants",
            headers=self.headers(owner),
            json={"name": "Duplicate", "slug": "campus-cafe", "address": "Campus"},
        )
        invalid_price = self.client.post(
            f"/api/v1/restaurants/{restaurant['id']}/menu",
            headers=self.headers(owner),
            json={"item_name": "Invalid Price", "price": "-0.01"},
        )
        invalid_precision = self.client.post(
            f"/api/v1/restaurants/{restaurant['id']}/menu",
            headers=self.headers(owner),
            json={"item_name": "Invalid Precision", "price": "1.999"},
        )
        missing_restaurant = self.client.get(f"/api/v1/restaurants/{uuid4()}")
        missing_item = self.client.get(
            f"/api/v1/menu/{uuid4()}",
            headers=self.headers(owner),
        )
        missing_menu = self.client.get(
            f"/api/v1/restaurants/{uuid4()}/menu",
            headers=self.headers(owner),
        )
        missing_restaurant_update = self.client.put(
            f"/api/v1/restaurants/{uuid4()}",
            headers=self.headers(owner),
            json={
                "name": "Missing",
                "slug": "missing",
                "description": None,
                "address": "Campus",
                "phone": None,
                "is_active": True,
            },
        )
        missing_restaurant_delete = self.client.delete(
            f"/api/v1/restaurants/{uuid4()}",
            headers=self.headers(owner),
        )
        missing_menu_create = self.client.post(
            f"/api/v1/restaurants/{uuid4()}/menu",
            headers=self.headers(owner),
            json={"item_name": "Missing Restaurant Item", "price": "1.00"},
        )
        missing_item_update = self.client.put(
            f"/api/v1/menu/{uuid4()}",
            headers=self.headers(owner),
            json={
                "item_name": "Missing",
                "description": None,
                "price": "1.00",
                "availability": True,
            },
        )
        missing_item_delete = self.client.delete(
            f"/api/v1/menu/{uuid4()}",
            headers=self.headers(owner),
        )
        invalid_path = self.client.get("/api/v1/restaurants/not-a-uuid")
        invalid_page = self.client.get("/api/v1/restaurants?page_size=101")

        self.assertEqual(invalid_slug.status_code, 422)
        self.assertEqual(duplicate_slug.status_code, 409)
        self.assertEqual(invalid_price.status_code, 422)
        self.assertEqual(invalid_precision.status_code, 422)
        self.assertEqual(missing_restaurant.status_code, 404)
        self.assertEqual(missing_item.status_code, 404)
        self.assertEqual(missing_menu.status_code, 404)
        self.assertEqual(missing_restaurant_update.status_code, 404)
        self.assertEqual(missing_restaurant_delete.status_code, 404)
        self.assertEqual(missing_menu_create.status_code, 404)
        self.assertEqual(missing_item_update.status_code, 404)
        self.assertEqual(missing_item_delete.status_code, 404)
        self.assertEqual(invalid_path.status_code, 422)
        self.assertEqual(invalid_page.status_code, 422)

    def test_menu_routes_require_authentication_and_customer_cannot_modify(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "auth-menu-owner@example.com")
        customer = self.create_user(UserRole.CUSTOMER, "auth-menu-customer@example.com")
        restaurant = self.create_restaurant(owner)
        item = self.create_menu_item(owner, restaurant["id"])
        unauthenticated = self.client.get(
            f"/api/v1/restaurants/{restaurant['id']}/menu"
        )
        customer_update = self.client.put(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(customer),
            json={
                "item_name": "Customer Edit",
                "description": None,
                "price": "10.00",
                "availability": True,
            },
        )
        customer_delete = self.client.delete(
            f"/api/v1/menu/{item['id']}",
            headers=self.headers(customer),
        )
        customer_create = self.client.post(
            f"/api/v1/restaurants/{restaurant['id']}/menu",
            headers=self.headers(customer),
            json={"item_name": "Customer Menu", "price": "10.00"},
        )

        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(customer_update.status_code, 403)
        self.assertEqual(customer_delete.status_code, 403)
        self.assertEqual(customer_create.status_code, 403)


if __name__ == "__main__":
    unittest.main()
