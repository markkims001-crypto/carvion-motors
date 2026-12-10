"""Structural checks for the public Carvion website review feature."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_website_review_model_enforces_one_review_and_valid_rating():
    from models import WebsiteReview
    constraints = {constraint.name for constraint in WebsiteReview.__table__.constraints}
    assert "uq_website_reviews_user_id" in constraints
    assert "ck_website_reviews_rating" in constraints
    assert "ck_website_reviews_status" in constraints


def test_public_reviews_only_query_approved_reviews():
    source = (ROOT / "routes" / "reviews.py").read_text(encoding="utf-8")
    assert '.filter_by(status="Approved")' in source
    assert 'review.status = "Pending"' in source
    assert 'methods=["POST"]' in source


def test_admin_review_moderation_is_linked_in_navigation():
    template = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    route = (ROOT / "routes" / "reviews.py").read_text(encoding="utf-8")
    assert "url_for('reviews.moderation')" in template
    assert '"/admin/reviews"' in route
