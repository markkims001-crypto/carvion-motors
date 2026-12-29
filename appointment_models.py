"""Buyer/seller viewing appointment records for vehicle enquiries."""

from extensions import db, utcnow


class ViewingAppointment(db.Model):
    __tablename__ = "viewing_appointments"

    id = db.Column(db.Integer, primary_key=True)
    inquiry_id = db.Column(
        db.Integer, db.ForeignKey("inquiries.id"), nullable=False, index=True
    )
    requested_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    starts_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(32), nullable=False, default="Pending")
    counterproposed_at = db.Column(db.DateTime, nullable=True)
    counterproposed_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    inquiry = db.relationship("Inquiry", backref=db.backref(
        "viewing_appointments", cascade="all, delete-orphan"
    ))
