import os
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_test_environment_values = {
    "DATABASE_URL": "postgresql://test:test@db.example.invalid:5432/test",
    "SECRET_KEY": secrets.token_urlsafe(48),
    "CORS_ORIGINS": '["http://localhost:5500"]',
}
_previous_test_environment = {
    key: os.environ.get(key) for key in _test_environment_values
}
os.environ.update(_test_environment_values)

from backend.app.api.dependencies import (
    get_assigned_order,
    get_customer_order,
    get_db,
    get_delivery_partner,
    get_owned_menu_item,
    get_owned_restaurant,
    get_restaurant_order,
    require_roles,
)
from backend.app.core.config import get_settings
from backend.app.core.security import ALGORITHM, create_access_token, hash_password
from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import (
    FulfillmentType,
    MenuItem,
    Order,
    OrderStatus,
    Restaurant,
    User,
    UserRole,
)

get_settings.cache_clear()

_role_test_router = APIRouter()


@_role_test_router.get("/admin")
def admin_only(user: User = Depends(require_roles(UserRole.ADMIN))) -> dict[str, str]:
    return {"role": user.role.value}


@_role_test_router.get("/delivery")
def delivery_partner_only(
    user: User = Depends(require_roles(UserRole.COURIER)),
) -> dict[str, str]:
    return {"role": user.role.value}


@_role_test_router.get("/restaurant-owner")
def restaurant_owner_only(
    user: User = Depends(require_roles(UserRole.RESTAURANT_OWNER)),
) -> dict[str, str]:
    return {"role": user.role.value}


@_role_test_router.get("/resources/restaurants/{restaurant_id}")
def get_test_restaurant(
    restaurant: Restaurant = Depends(get_owned_restaurant),
) -> dict[str, str]:
    return {"id": str(restaurant.id)}


@_role_test_router.get("/resources/menu-items/{menu_item_id}")
def get_test_menu_item(
    menu_item: MenuItem = Depends(get_owned_menu_item),
) -> dict[str, str]:
    return {"id": str(menu_item.id)}


@_role_test_router.get("/resources/orders/customer/{order_id}")
def get_test_customer_order(
    order: Order = Depends(get_customer_order),
) -> dict[str, str]:
    return {"id": str(order.id)}


@_role_test_router.get("/resources/restaurants/{restaurant_id}/orders/{order_id}")
def get_test_restaurant_order(
    order: Order = Depends(get_restaurant_order),
) -> dict[str, str]:
    return {"id": str(order.id)}


@_role_test_router.get("/resources/orders/assigned/{order_id}")
def get_test_assigned_order(
    order: Order = Depends(get_assigned_order),
) -> dict[str, str]:
    return {"id": str(order.id), "status": order.status.value}


@_role_test_router.patch("/resources/orders/assigned/{order_id}")
def update_test_assigned_order(
    order: Order = Depends(get_assigned_order),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    order.status = OrderStatus.COMPLETED
    db.commit()
    return {"id": str(order.id), "status": order.status.value}


@_role_test_router.put(
    "/resources/restaurants/{restaurant_id}/orders/{order_id}/delivery-partners/{delivery_partner_id}"
)
def assign_test_delivery_partner(
    order: Order = Depends(get_restaurant_order),
    delivery_partner: User = Depends(get_delivery_partner),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    order.courier_id = delivery_partner.id
    db.commit()
    return {"order_id": str(order.id), "delivery_partner_id": str(delivery_partner.id)}


class AuthenticationApiTests(unittest.TestCase):
    def setUp(self) -> None:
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
        self.app.include_router(_role_test_router, prefix="/api/v1/test")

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

    def register_customer(self, email: str = "student@example.com") -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Campus Student",
                "email": email,
                "password": "a-very-long-test-password",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_existing_liveness_health_endpoint_still_works(self) -> None:
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_authentication_routes_are_registered(self) -> None:
        paths = self.app.openapi()["paths"]
        self.assertIn("/api/v1/auth/register", paths)
        self.assertIn("/api/v1/auth/login", paths)
        self.assertIn("/api/v1/auth/me", paths)

    def create_user(self, role: UserRole, email: str) -> User:
        with self.session_factory() as session:
            user = User(
                full_name="Test Role",
                email=email,
                password_hash=hash_password("another-long-test-password"),
                role=role,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user

    def create_restaurant(self, owner: User, name: str = "Test Restaurant") -> Restaurant:
        with self.session_factory() as session:
            restaurant = Restaurant(
                owner_id=owner.id,
                name=name,
                slug=f"{name.lower().replace(' ', '-')}-{secrets.token_hex(4)}",
                address="Campus",
            )
            session.add(restaurant)
            session.commit()
            session.refresh(restaurant)
            return restaurant

    def create_menu_item(self, restaurant: Restaurant) -> MenuItem:
        with self.session_factory() as session:
            menu_item = MenuItem(
                restaurant_id=restaurant.id,
                name="Test Meal",
                price=Decimal("10.00"),
            )
            session.add(menu_item)
            session.commit()
            session.refresh(menu_item)
            return menu_item

    def create_order(
        self,
        customer: User,
        restaurant: Restaurant,
        courier: User | None = None,
    ) -> Order:
        with self.session_factory() as session:
            order = Order(
                customer_id=customer.id,
                restaurant_id=restaurant.id,
                courier_id=courier.id if courier is not None else None,
                status=OrderStatus.READY,
                fulfillment_type=FulfillmentType.DELIVERY,
                subtotal=Decimal("10.00"),
                delivery_fee=Decimal("0.00"),
                total=Decimal("10.00"),
            )
            session.add(order)
            session.commit()
            session.refresh(order)
            return order

    def test_registration_hashes_password_and_assigns_customer_role(self) -> None:
        result = self.register_customer()
        self.assertEqual(result["user"]["role"], "customer")
        self.assertNotIn("password", result)
        self.assertNotIn("password_hash", result["user"])
        self.assertTrue(result["access_token"])

        with self.session_factory() as session:
            user = session.scalar(select(User).where(User.email == "student@example.com"))
            self.assertIsNotNone(user)
            self.assertNotEqual(user.password_hash, "a-very-long-test-password")
            self.assertTrue(user.password_hash.startswith("$argon2"))

    def test_successful_login_returns_access_token(self) -> None:
        self.register_customer()
        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "STUDENT@example.com",
                "password": "a-very-long-test-password",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["token_type"], "bearer")
        self.assertTrue(response.json()["access_token"])

    def test_invalid_password_returns_401_without_account_disclosure(self) -> None:
        self.register_customer()
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["error"]["message"],
            "Email or password is incorrect.",
        )

    def test_jwt_verification_identifies_current_user(self) -> None:
        result = self.register_customer()
        response = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {result['access_token']}"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["id"], result["user"]["id"])

    def test_expired_token_is_rejected(self) -> None:
        user = self.create_user(UserRole.CUSTOMER, "expired@example.com")
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                "sub": str(user.id),
                "typ": "access",
                "iat": now - timedelta(minutes=2),
                "exp": now - timedelta(minutes=1),
            },
            get_settings().secret_key.get_secret_value(),
            algorithm=ALGORITHM,
        )
        response = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 401)

    def test_protected_route_rejects_missing_credentials(self) -> None:
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_disabled_account_token_is_rejected(self) -> None:
        user = self.create_user(UserRole.CUSTOMER, "disabled@example.com")
        with self.session_factory() as session:
            stored_user = session.get(User, user.id)
            stored_user.is_active = False
            session.commit()

        token = create_access_token(str(user.id))
        response = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 401)

    def test_roles_reject_customer_and_allow_admin_and_delivery_partner(self) -> None:
        customer = self.register_customer()
        response = self.client.get(
            "/api/v1/test/admin",
            headers={"Authorization": f"Bearer {customer['access_token']}"},
        )
        self.assertEqual(response.status_code, 403)

        admin = self.create_user(UserRole.ADMIN, "admin@example.com")
        admin_token = create_access_token(str(admin.id))
        response = self.client.get(
            "/api/v1/test/admin",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], UserRole.ADMIN.value)

        courier = self.create_user(UserRole.COURIER, "courier@example.com")
        courier_token = create_access_token(str(courier.id))
        response = self.client.get(
            "/api/v1/test/delivery",
            headers={"Authorization": f"Bearer {courier_token}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], UserRole.COURIER.value)

    def test_registration_cannot_assign_privileged_role(self) -> None:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Would-be admin",
                "email": "attacker@example.com",
                "password": "a-very-long-test-password",
                "role": "admin",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_registration_rejects_duplicate_and_invalid_accounts(self) -> None:
        self.register_customer()
        duplicate = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Duplicate Student",
                "email": "STUDENT@example.com",
                "password": "a-different-long-password",
            },
        )
        self.assertEqual(duplicate.status_code, 409)

        invalid_email = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Invalid Email",
                "email": "not-an-email",
                "password": "a-very-long-test-password",
            },
        )
        self.assertEqual(invalid_email.status_code, 422)

        short_password = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Short Password",
                "email": "short@example.com",
                "password": "short",
            },
        )
        self.assertEqual(short_password.status_code, 422)

    def test_restaurant_owner_role_is_enforced(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "owner@example.com")
        owner_token = create_access_token(str(owner.id))
        response = self.client.get(
            "/api/v1/test/restaurant-owner",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], UserRole.RESTAURANT_OWNER.value)

    def test_customer_can_only_access_their_own_order(self) -> None:
        customer = self.create_user(UserRole.CUSTOMER, "orders-owner@example.com")
        other_customer = self.create_user(UserRole.CUSTOMER, "other-customer@example.com")
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "orders-restaurant@example.com")
        restaurant = self.create_restaurant(owner)
        order = self.create_order(customer, restaurant)
        own_token = create_access_token(str(customer.id))
        other_token = create_access_token(str(other_customer.id))

        own_response = self.client.get(
            f"/api/v1/test/resources/orders/customer/{order.id}",
            headers={"Authorization": f"Bearer {own_token}"},
        )
        other_response = self.client.get(
            f"/api/v1/test/resources/orders/customer/{order.id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(other_response.status_code, 404)

    def test_restaurant_owner_is_scoped_to_their_restaurant_and_menu(self) -> None:
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "first-owner@example.com")
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER, "second-owner@example.com")
        restaurant = self.create_restaurant(owner, "First Restaurant")
        other_restaurant = self.create_restaurant(other_owner, "Second Restaurant")
        menu_item = self.create_menu_item(restaurant)
        owner_token = create_access_token(str(owner.id))
        other_owner_token = create_access_token(str(other_owner.id))

        own_restaurant = self.client.get(
            f"/api/v1/test/resources/restaurants/{restaurant.id}",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        other_restaurant_response = self.client.get(
            f"/api/v1/test/resources/restaurants/{restaurant.id}",
            headers={"Authorization": f"Bearer {other_owner_token}"},
        )
        own_menu = self.client.get(
            f"/api/v1/test/resources/menu-items/{menu_item.id}",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        other_menu = self.client.get(
            f"/api/v1/test/resources/menu-items/{menu_item.id}",
            headers={"Authorization": f"Bearer {other_owner_token}"},
        )
        admin = self.create_user(UserRole.ADMIN, "restaurant-access-admin@example.com")
        admin_headers = {"Authorization": f"Bearer {create_access_token(str(admin.id))}"}
        admin_restaurant = self.client.get(
            f"/api/v1/test/resources/restaurants/{restaurant.id}",
            headers=admin_headers,
        )
        admin_menu = self.client.get(
            f"/api/v1/test/resources/menu-items/{menu_item.id}",
            headers=admin_headers,
        )
        self.assertEqual(own_restaurant.status_code, 200)
        self.assertEqual(other_restaurant_response.status_code, 404)
        self.assertEqual(own_menu.status_code, 200)
        self.assertEqual(other_menu.status_code, 404)
        self.assertEqual(admin_restaurant.status_code, 200)
        self.assertEqual(admin_menu.status_code, 200)

        customer = self.create_user(UserRole.CUSTOMER, "menu-customer@example.com")
        forbidden = self.client.get(
            f"/api/v1/test/resources/restaurants/{other_restaurant.id}",
            headers={"Authorization": f"Bearer {create_access_token(str(customer.id))}"},
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_restaurant_owner_can_only_access_orders_for_owned_restaurant(self) -> None:
        customer = self.create_user(UserRole.CUSTOMER, "restaurant-order-user@example.com")
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "restaurant-order-owner@example.com")
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER, "restaurant-order-other@example.com")
        restaurant = self.create_restaurant(owner, "Order Restaurant")
        other_restaurant = self.create_restaurant(other_owner, "Other Order Restaurant")
        order = self.create_order(customer, restaurant)

        own_response = self.client.get(
            f"/api/v1/test/resources/restaurants/{restaurant.id}/orders/{order.id}",
            headers={"Authorization": f"Bearer {create_access_token(str(owner.id))}"},
        )
        cross_restaurant_response = self.client.get(
            f"/api/v1/test/resources/restaurants/{other_restaurant.id}/orders/{order.id}",
            headers={"Authorization": f"Bearer {create_access_token(str(other_owner.id))}"},
        )
        admin = self.create_user(UserRole.ADMIN, "resource-admin@example.com")
        admin_response = self.client.get(
            f"/api/v1/test/resources/restaurants/{restaurant.id}/orders/{order.id}",
            headers={"Authorization": f"Bearer {create_access_token(str(admin.id))}"},
        )

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(cross_restaurant_response.status_code, 404)
        self.assertEqual(admin_response.status_code, 200)

    def test_delivery_partner_can_only_view_and_update_assigned_orders(self) -> None:
        customer = self.create_user(UserRole.CUSTOMER, "delivery-customer@example.com")
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "delivery-owner@example.com")
        assigned_courier = self.create_user(UserRole.COURIER, "assigned-courier@example.com")
        other_courier = self.create_user(UserRole.COURIER, "other-courier@example.com")
        restaurant = self.create_restaurant(owner, "Delivery Restaurant")
        order = self.create_order(customer, restaurant, courier=assigned_courier)
        assigned_token = create_access_token(str(assigned_courier.id))
        other_token = create_access_token(str(other_courier.id))

        assigned_read = self.client.get(
            f"/api/v1/test/resources/orders/assigned/{order.id}",
            headers={"Authorization": f"Bearer {assigned_token}"},
        )
        unassigned_read = self.client.get(
            f"/api/v1/test/resources/orders/assigned/{order.id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        unassigned_update = self.client.patch(
            f"/api/v1/test/resources/orders/assigned/{order.id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        owner_update = self.client.patch(
            f"/api/v1/test/resources/orders/assigned/{order.id}",
            headers={"Authorization": f"Bearer {create_access_token(str(owner.id))}"},
        )

        self.assertEqual(assigned_read.status_code, 200)
        self.assertEqual(unassigned_read.status_code, 404)
        self.assertEqual(unassigned_update.status_code, 404)
        self.assertEqual(owner_update.status_code, 403)
        with self.session_factory() as session:
            stored_order = session.get(Order, order.id)
            self.assertEqual(stored_order.status, OrderStatus.READY)

        assigned_update = self.client.patch(
            f"/api/v1/test/resources/orders/assigned/{order.id}",
            headers={"Authorization": f"Bearer {assigned_token}"},
        )
        self.assertEqual(assigned_update.status_code, 200)
        self.assertEqual(assigned_update.json()["status"], OrderStatus.COMPLETED.value)

    def test_only_restaurant_owner_can_assign_active_delivery_partners(self) -> None:
        customer = self.create_user(UserRole.CUSTOMER, "assign-customer@example.com")
        owner = self.create_user(UserRole.RESTAURANT_OWNER, "assign-owner@example.com")
        other_owner = self.create_user(UserRole.RESTAURANT_OWNER, "assign-other-owner@example.com")
        courier = self.create_user(UserRole.COURIER, "assign-courier@example.com")
        inactive_courier = self.create_user(UserRole.COURIER, "inactive-courier@example.com")
        with self.session_factory() as session:
            session.get(User, inactive_courier.id).is_active = False
            session.commit()
        restaurant = self.create_restaurant(owner, "Assignment Restaurant")
        other_restaurant = self.create_restaurant(other_owner, "Other Assignment Restaurant")
        order = self.create_order(customer, restaurant)

        def assign(acting_user: User, restaurant_id: object, partner_id: object):
            return self.client.put(
                f"/api/v1/test/resources/restaurants/{restaurant_id}/orders/{order.id}/delivery-partners/{partner_id}",
                headers={"Authorization": f"Bearer {create_access_token(str(acting_user.id))}"},
            )

        allowed = assign(owner, restaurant.id, courier.id)
        inactive = assign(owner, restaurant.id, inactive_courier.id)
        non_courier = assign(owner, restaurant.id, customer.id)
        cross_restaurant = assign(other_owner, other_restaurant.id, courier.id)
        customer_attempt = assign(customer, restaurant.id, courier.id)
        admin = self.create_user(UserRole.ADMIN, "assignment-admin@example.com")
        admin_attempt = assign(admin, restaurant.id, courier.id)

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(inactive.status_code, 404)
        self.assertEqual(non_courier.status_code, 404)
        self.assertEqual(cross_restaurant.status_code, 404)
        self.assertEqual(customer_attempt.status_code, 403)
        self.assertEqual(admin_attempt.status_code, 200)
        with self.session_factory() as session:
            stored_order = session.get(Order, order.id)
            self.assertEqual(stored_order.courier_id, courier.id)

    def test_resource_access_without_authentication_returns_401(self) -> None:
        response = self.client.get("/api/v1/test/resources/orders/customer/00000000-0000-0000-0000-000000000001")
        self.assertEqual(response.status_code, 401)


def tearDownModule() -> None:
    for key, value in _previous_test_environment.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    get_settings.cache_clear()


if __name__ == "__main__":
    unittest.main()
