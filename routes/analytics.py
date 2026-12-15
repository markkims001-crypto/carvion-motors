from datetime import date, timedelta
from sqlalchemy import func
from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from extensions import db
from models import Car, Inquiry
from analytics_models import ListingView

analytics = Blueprint("analytics", __name__, url_prefix="/analytics")


@analytics.route("/")
@login_required
def dashboard():
    role = (current_user.role or "").lower()
    if role not in {"admin", "seller"}:
        abort(403)

    is_admin = role == "admin"
    car_query = Car.query if is_admin else Car.query.filter_by(seller_id=current_user.id)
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

    rows = []
    for car in cars:
        rows.append({
            "car": car,
            "views": views_by_car.get(car.id, 0),
            "inquiries": inquiries_by_car.get(car.id, 0),
        })
    rows.sort(key=lambda row: (row["views"], row["inquiries"]), reverse=True)

    total_views = sum(row["views"] for row in rows)
    total_inquiries = sum(row["inquiries"] for row in rows)
    active_count = sum(1 for car in cars if car.status == "Approved")
    sold_count = sum(1 for car in cars if car.status == "Sold")

    seller_ids = {car.seller_id for car in cars}
    seller_response = []
    if is_admin and seller_ids:
        for seller_id in seller_ids:
            seller = db.session.get(__import__("models").User, seller_id)
            if not seller:
                continue
            total = Inquiry.query.filter_by(seller_id=seller_id).count()
            replied = Inquiry.query.filter(
                Inquiry.seller_id == seller_id,
                Inquiry.status.in_(["Replied", "Resolved"]),
            ).count()
            seller_response.append({
                "name": seller.name,
                "total": total,
                "replied": replied,
                "rate": round((replied / total) * 100) if total else 0,
            })
        seller_response.sort(key=lambda item: (item["rate"], item["total"]), reverse=True)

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
    is_admin = (current_user.role or "").lower() == "admin"
    if not is_admin and car.seller_id != current_user.id:
        abort(403)
    if car.status not in {"Approved", "Sold"}:
        flash("Only approved listings can be marked as sold.", "warning")
    else:
        car.status = "Sold"
        db.session.commit()
        flash("Vehicle marked as sold. It is no longer shown as an active listing.", "success")
    return redirect(url_for("analytics.dashboard"))
