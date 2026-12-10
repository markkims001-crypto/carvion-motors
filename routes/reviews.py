from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from extensions import db, utcnow
from models import WebsiteReview

reviews = Blueprint("reviews", __name__)


def _admin_required(func):
    @wraps(func)
    @login_required
    def wrapped(*args, **kwargs):
        if (getattr(current_user, "role", "") or "").lower() != "admin":
            flash("Administrator access required.", "danger")
            return redirect(url_for("home"))
        return func(*args, **kwargs)
    return wrapped


@reviews.route("/reviews", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        if not current_user.is_authenticated:
            flash("Please log in to leave a review.", "warning")
            return redirect(url_for("auth.login", next=url_for("reviews.index")))

        if (getattr(current_user, "role", "") or "").lower() == "admin":
            flash("Administrator accounts cannot submit public reviews.", "warning")
            return redirect(url_for("reviews.index"))

        try:
            rating = int(request.form.get("rating", ""))
        except (TypeError, ValueError):
            rating = 0
        comment = (request.form.get("comment") or "").strip()

        if rating not in range(1, 6):
            flash("Choose a rating from 1 to 5 stars.", "danger")
        elif len(comment) < 10 or len(comment) > 1200:
            flash("Your review must contain between 10 and 1,200 characters.", "danger")
        else:
            review = WebsiteReview.query.filter_by(user_id=current_user.id).first()
            if review is None:
                review = WebsiteReview(user_id=current_user.id)
                db.session.add(review)

            review.rating = rating
            review.comment = comment
            review.status = "Pending"
            review.reviewed_at = None
            review.admin_notes = None
            try:
                db.session.commit()
                flash("Thank you. Your review has been submitted for moderation.", "success")
                return redirect(url_for("reviews.index"))
            except IntegrityError:
                db.session.rollback()
                flash("Your review could not be saved. Please try again.", "danger")

    approved_reviews = (
        WebsiteReview.query
        .filter_by(status="Approved")
        .order_by(WebsiteReview.created_at.desc())
        .limit(50)
        .all()
    )
    summary = db.session.query(
        db.func.count(WebsiteReview.id),
        db.func.avg(WebsiteReview.rating),
    ).filter(WebsiteReview.status == "Approved").one()
    own_review = None
    if current_user.is_authenticated:
        own_review = WebsiteReview.query.filter_by(user_id=current_user.id).first()

    return render_template(
        "reviews.html",
        approved_reviews=approved_reviews,
        review_count=summary[0] or 0,
        review_average=summary[1],
        own_review=own_review,
    )


@reviews.route("/admin/reviews")
@_admin_required
def moderation():
    status = request.args.get("status", "Pending")
    if status not in ("Pending", "Approved", "Rejected", "All"):
        status = "Pending"
    query = WebsiteReview.query
    if status != "All":
        query = query.filter_by(status=status)
    review_rows = query.order_by(WebsiteReview.created_at.desc()).limit(200).all()
    counts = {
        "Pending": WebsiteReview.query.filter_by(status="Pending").count(),
        "Approved": WebsiteReview.query.filter_by(status="Approved").count(),
        "Rejected": WebsiteReview.query.filter_by(status="Rejected").count(),
    }
    return render_template(
        "admin_reviews.html",
        reviews=review_rows,
        selected_status=status,
        counts=counts,
    )


@reviews.route("/admin/reviews/<int:review_id>/moderate", methods=["POST"])
@_admin_required
def moderate(review_id):
    review = db.get_or_404(WebsiteReview, review_id)
    action = (request.form.get("action") or "").strip().lower()
    if action not in ("approve", "reject"):
        flash("Choose a valid moderation action.", "danger")
        return redirect(url_for("reviews.moderation"))

    review.status = "Approved" if action == "approve" else "Rejected"
    review.reviewed_at = utcnow()
    review.admin_notes = (request.form.get("admin_notes") or "").strip()[:1000] or None
    db.session.commit()
    flash("Review " + review.status.lower() + ".", "success")
    return redirect(url_for("reviews.moderation", status=request.args.get("status", "Pending")))
