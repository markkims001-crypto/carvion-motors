from datetime import date

from extensions import db


class ListingView(db.Model):
    """One deduplicated listing view per anonymous browser, vehicle and day."""

    __tablename__ = "listing_views"
    __table_args__ = (
        db.UniqueConstraint(
            "car_id", "visitor_key", "view_date",
            name="uq_listing_view_car_visitor_day",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    car_id = db.Column(
        db.Integer, db.ForeignKey("cars.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    visitor_key = db.Column(db.String(64), nullable=False)
    view_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
