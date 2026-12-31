"""Regression tests for Carvion marketplace analytics."""

import os

os.environ.setdefault("SECRET_KEY", "analytics-test-secret-not-for-production")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app import create_app
from extensions import db
from models import Car, Inquiry, User
from analytics_models import ListingView
from seller_profile_models import SellerProfile


def make_app():
    app = create_app()
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    return app


def login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def make_user(name, email, role):
    return User(
        name=name,
        email=email,
        phone="254700000001",
        password="test-password",
        role=role,
    )


def make_car(registration, seller_id, brand="Toyota", status="Approved",
             seller_profile_id=None):
    return Car(
        registration_number=registration,
        seller_id=seller_id,
        seller_profile_id=seller_profile_id,
        brand=brand,
        model="Vitz",
        year=2021,
        price=1200000,
        mileage=30000,
        fuel="Petrol",
        transmission="Automatic",
        location="Nairobi",
        status=status,
    )


def test_listing_views_are_daily_deduplicated_and_exclude_owners_and_admins():
    app = make_app()
    with app.app_context():
        seller = make_user("Analytics Seller", "analytics-seller@example.test", "seller")
        buyer = make_user("Analytics Buyer", "analytics-buyer@example.test", "buyer")
        admin = make_user("Analytics Admin", "analytics-admin@example.test", "admin")
        db.session.add_all([seller, buyer, admin])
        db.session.flush()
        car = make_car("ANALYTICS-VIEW-1", seller.id)
        db.session.add(car)
        db.session.commit()
        seller_id, buyer_id, admin_id, car_id = seller.id, buyer.id, admin.id, car.id

    with app.test_client() as client:
        assert client.get(f"/car/{car_id}").status_code == 200
        assert client.get(f"/car/{car_id}").status_code == 200

    with app.test_client() as client:
        login(client, seller_id)
        assert client.get(f"/car/{car_id}").status_code == 200

    with app.test_client() as client:
        login(client, admin_id)
        assert client.get(f"/car/{car_id}").status_code == 200

    with app.test_client() as client:
        login(client, buyer_id)
        assert client.get(f"/car/{car_id}").status_code == 200

    with app.app_context():
        assert ListingView.query.filter_by(car_id=car_id).count() == 2


def test_seller_analytics_dashboard_is_admin_only():
    app = make_app()
    with app.app_context():
        admin = make_user("Analytics Admin 2", "analytics-admin2@example.test", "admin")
        seller = make_user("Claimed Seller", "claimed-seller@example.test", "seller")
        other = make_user("Other Seller", "other-seller@example.test", "seller")
        buyer = make_user("Analytics Buyer 2", "analytics-buyer2@example.test", "buyer")
        db.session.add_all([admin, seller, other, buyer])
        db.session.flush()
        profile = SellerProfile(
            kind="individual",
            display_name="Claimed Motors",
            location="Nairobi",
            created_by_admin_id=admin.id,
            claimed_by_user_id=seller.id,
        )
        db.session.add(profile)
        db.session.flush()
        own_car = make_car("ANALYTICS-OWN-1", seller.id)
        managed_car = make_car(
            "ANALYTICS-MANAGED-1", admin.id,
            seller_profile_id=profile.id,
        )
        other_car = make_car("ANALYTICS-OTHER-1", other.id)
        db.session.add_all([own_car, managed_car, other_car])
        db.session.flush()
        db.session.add(Inquiry(
            car_id=managed_car.id,
            buyer_id=buyer.id,
            seller_id=admin.id,
            status="Replied",
        ))
        db.session.commit()
        seller_id, buyer_id = seller.id, buyer.id

    with app.test_client() as client:
        login(client, seller_id)
        response = client.get("/analytics/")
        # Seller analytics access was intentionally removed; this dashboard
        # is reserved for administrators to protect marketplace-wide data.
        assert response.status_code == 403

    with app.test_client() as client:
        login(client, buyer_id)
        assert client.get("/analytics/").status_code == 403


def test_admin_response_analytics_attributes_assisted_listing_to_profile():
    app = make_app()
    with app.app_context():
        admin = make_user("Analytics Admin 3", "analytics-admin3@example.test", "admin")
        buyer = make_user("Analytics Buyer 3", "analytics-buyer3@example.test", "buyer")
        db.session.add_all([admin, buyer])
        db.session.flush()
        profile = SellerProfile(
            kind="dealership",
            display_name="Managed Dealership Analytics",
            location="Nairobi",
            created_by_admin_id=admin.id,
            advertising_consent_recorded=True,
        )
        db.session.add(profile)
        db.session.flush()
        car = make_car(
            "ANALYTICS-RESPONSE-1", admin.id,
            seller_profile_id=profile.id,
        )
        db.session.add(car)
        db.session.flush()
        db.session.add(Inquiry(
            car_id=car.id,
            buyer_id=buyer.id,
            seller_id=admin.id,
            status="Resolved",
        ))
        db.session.commit()
        admin_id = admin.id

    with app.test_client() as client:
        login(client, admin_id)
        response = client.get("/analytics/")
        assert response.status_code == 200
        assert b"Managed Dealership Analytics" in response.data
        assert b"100%" in response.data


def test_seller_can_mark_owned_vehicle_sold_and_public_can_still_view_it():
    app = make_app()
    with app.app_context():
        seller = make_user("Sold Listing Seller", "sold-listing-seller@example.test", "seller")
        db.session.add(seller)
        db.session.flush()
        car = make_car("ANALYTICS-SOLD-1", seller.id, brand="SoldOnlyBrand")
        db.session.add(car)
        db.session.commit()
        seller_id, car_id = seller.id, car.id

    with app.test_client() as client:
        login(client, seller_id)
        response = client.post(f"/analytics/car/{car_id}/sold")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/seller/dashboard")

    with app.app_context():
        assert db.session.get(Car, car_id).status == "Sold"

    with app.test_client() as client:
        detail = client.get(f"/car/{car_id}")
        assert detail.status_code == 200
        assert b"SOLD" in detail.data
        listings = client.get("/cars")
        assert b"SoldOnlyBrand" not in listings.data


def test_buyer_cannot_mark_another_sellers_vehicle_sold():
    app = make_app()
    with app.app_context():
        seller = make_user("Protected Seller", "protected-seller@example.test", "seller")
        buyer = make_user("Protected Buyer", "protected-buyer@example.test", "buyer")
        db.session.add_all([seller, buyer])
        db.session.flush()
        car = make_car("ANALYTICS-PROTECTED-1", seller.id)
        db.session.add(car)
        db.session.commit()
        buyer_id, car_id = buyer.id, car.id

    with app.test_client() as client:
        login(client, buyer_id)
        response = client.post(f"/analytics/car/{car_id}/sold")
        assert response.status_code == 403

    with app.app_context():
        assert db.session.get(Car, car_id).status == "Approved"



def test_seller_can_restore_sold_vehicle_to_active_listings():
    app = make_app()
    with app.app_context():
        seller = make_user("Restore Listing Seller", "restore-listing-seller@example.test", "seller")
        db.session.add(seller)
        db.session.flush()
        car = make_car("ANALYTICS-RESTORE-1", seller.id, brand="RestoredBrand", status="Sold")
        db.session.add(car)
        db.session.commit()
        seller_id, car_id = seller.id, car.id

    with app.test_client() as client:
        login(client, seller_id)
        response = client.post(f"/analytics/car/{car_id}/restore")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/seller/dashboard")

    with app.app_context():
        assert db.session.get(Car, car_id).status == "Approved"

    with app.test_client() as client:
        listings = client.get("/cars")
        assert b"restoredbrand" in listings.data


def test_buyer_cannot_restore_another_sellers_sold_vehicle():
    app = make_app()
    with app.app_context():
        seller = make_user("Restore Protected Seller", "restore-protected-seller@example.test", "seller")
        buyer = make_user("Restore Protected Buyer", "restore-protected-buyer@example.test", "buyer")
        db.session.add_all([seller, buyer])
        db.session.flush()
        car = make_car("ANALYTICS-RESTORE-PROTECTED-1", seller.id, status="Sold")
        db.session.add(car)
        db.session.commit()
        buyer_id, car_id = buyer.id, car.id

    with app.test_client() as client:
        login(client, buyer_id)
        response = client.post(f"/analytics/car/{car_id}/restore")
        assert response.status_code == 403

    with app.app_context():
        assert db.session.get(Car, car_id).status == "Sold"
