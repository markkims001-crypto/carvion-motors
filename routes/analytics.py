from sqlalchemy import func, or_
from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from extensions import db
from models import Car, Inquiry, User
from analytics_models import ListingView
from seller_profile_models import SellerProfile

analytics = Blueprint("analytics", __name__, url_prefix="/analytics")


@analytics.route("/")
@login_required
def dashboard():
    role = (current_user.role or "").lower()
    if role not in {"admin", "seller"}:
        abort(403)

    is_admin = role == "admin"
    if is_admin:
        car_query = Car.query
    else:
        # A claimed seller must also see vehicles posted on their behalf
        # before they claimed the profile (those rows retain the admin user ID).
        profile_ids = [
            profile_id
            for (profile_id,) in db.session.query(SellerProfile.id).filter_by(
                claimed_by_user_id=current_user.id
            ).all()
        ]
        ownership = [Car.seller_id == current_user.id]
        if profile_ids:
            ownership.append(Car.seller_profile_id.in_(profile_ids))
        car_query = Car.query.filter(or_(*ownership))

    cars = car_query.order_by(Car.created_at.desc()).all()
    car_ids = [car.id for car in cars]

    views_by_car = dict(
        db.session.query(ListingView.car_id, func.count(ListingView.id))
        .filter(ListingView.car_id.in_(car_ids))
        .group_by(ListingView.car_id).all()
    ) if car_ids else {}

    inquiries_by_car = dict(
        db.session.query(Inquiry.car_id, func.count(Inquiry.id))
        .filter(Inquiry.car_id.in_(car_ids))
        .group_by(Inquiry.car_id).all()
    ) if car_ids else {}

    rows = [{
        "car": car,
        "views": views_by_car.get(car.id, 0),
        "inquiries": inquiries_by_car.get(car.id, 0),
    } for car in cars]
    rows.sort(key=lambda row: (row["views"], row["inquiries"]), reverse=True)

    total_views = sum(row["views"] for row in rows)
    total_inquiries = sum(row["inquiries"] for row in rows)
    active_count = sum(1 for car in cars if car.status == "Approved")
    sold_count = sum(1 for car in cars if car.status == "Sold")

    seller_response = []
    if is_admin and car_ids:
        # For assisted listings, attribute response activity to the managed
        # seller profile, not to the admin account that initially owns the row.
        inquiry_rows = (
            db.session.query(Inquiry, Car.seller_profile_id)
            .join(Car, Car.id == Inquiry.car_id)
            .filter(Inquiry.car_id.in_(car_ids))
            .all()
        )
        grouped = {}
        for inquiry, profile_id in inquiry_rows:
            key = ("profile", profile_id) if profile_id else ("user", inquiry.seller_id)
            item = grouped.setdefault(key, {"total": 0, "replied": 0})
            item["total"] += 1
            if inquiry.status in {"Replied", "Resolved"}:
                item["replied"] += 1

        for (kind, entity_id), counts in grouped.items():
            if kind == "profile":
                seller = db.session.get(SellerProfile, entity_id)
                name = seller.display_name if seller else "Managed seller"
            else:
                seller = db.session.get(User, entity_id)
                name = seller.name if seller else "Unknown seller"
            seller_response.append({
                "name": name,
                "total": counts["total"],
                "replied": counts["replied"],
                "rate": round((counts["replied"] / counts["total"]) * 100)
                if counts["total"] else 0,
            })
        seller_response.sort(
            key=lambda item: (item["rate"], item["total"]), reverse=True
        )

    return render_template(
        "marketplace_analytics.html",
        rows=rows,
        total_views=total_views,
        total_inquiries=total_inquiries,
        active_count=active_count,
        sold_count=sold_count,
        seller_response=seller_response,
        is_admin=is_admin,
    )


@analytics.route("/car/<int:car_id>/sold", methods=["POST"])
@login_required
def mark_sold(car_id):
    car = db.get_or_404(Car, car_id)
    role = (current_user.role or "").lower()
    is_admin = role == "admin"
    owns_car = car.seller_id == current_user.id
    owns_claimed_profile = (
        role == "seller"
        and car.seller_profile is not None
        and car.seller_profile.claimed_by_user_id == current_user.id
    )

    if not is_admin and not (role == "seller" and (owns_car or owns_claimed_profile)):
        abort(403)

    if car.status != "Approved":
        flash("Only active approved listings can be marked as sold.", "warning")
    else:
        car.status = "Sold"
        db.session.commit()
        flash(
            "Vehicle marked as sold. It remains viewable with a SOLD label "
            "but is removed from active search results.",
            "success",
        )
    return redirect(url_for("analytics.dashboard"))


@analytics.route("/car/<int:car_id>/restore", methods=["POST"])
@login_required
def restore_listing(car_id):
    car = db.get_or_404(Car, car_id)
    role = (current_user.role or "").lower()
    is_admin = role == "admin"
    owns_car = car.seller_id == current_user.id
    owns_claimed_profile = (
        role == "seller"
        and car.seller_profile is not None
        and car.seller_profile.claimed_by_user_id == current_user.id
    )

    if not is_admin and not (role == "seller" and (owns_car or owns_claimed_profile)):
        abort(403)

    if car.status != "Sold":
        flash("Only sold vehicles can be restored to active listings.", "warning")
    else:
        car.status = "Approved"
        db.session.commit()
        flash("Vehicle restored to active listings.", "success")
    return redirect(url_for("analytics.dashboard"))
