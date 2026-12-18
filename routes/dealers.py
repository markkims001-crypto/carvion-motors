"""Public showrooms and seller-owned dealership profile setup."""
import os
import re
import uuid
from urllib.parse import urlsplit

import cloudinary.uploader
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from extensions import db
from dealership_models import Dealership
from models import Car
from routes.cars import configure_cloudinary
from seller_profile_models import SellerProfile

dealers = Blueprint("dealers", __name__, url_prefix="/dealers")
ALLOWED_LOGO_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_LOGO_BYTES = 5 * 1024 * 1024


def _logo_extension_allowed(filename):
    return bool(filename and "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_LOGO_EXTENSIONS)


def _delete_cloudinary_logo(public_id):
    if not public_id:
        return
    try:
        cloudinary.uploader.destroy(public_id, resource_type="image")
    except Exception:
        current_app.logger.exception("Could not remove replaced dealership logo from Cloudinary")


@dealers.route("/<slug>")
def showroom(slug):
    dealer = Dealership.query.filter_by(slug=slug).first_or_404()
    vehicles = Car.query.filter_by(seller_id=dealer.owner_id, seller_profile_id=None, status="Approved").order_by(Car.id.desc()).all()
    return render_template("dealers/showroom.html", dealer=dealer, vehicles=vehicles)


@dealers.route("/setup", methods=["GET", "POST"])
@login_required
def setup():
    if current_user.role not in ("seller", "admin"):
        flash("Switch to a seller account before creating a dealership.", "warning")
        return redirect(url_for("home"))

    dealer = Dealership.query.filter_by(owner_id=current_user.id).first()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        location = request.form.get("location", "").strip()
        phone = request.form.get("phone", "").strip()
        description = request.form.get("description", "").strip()
        logo = request.files.get("logo")
        remove_logo = request.form.get("remove_logo") == "1"

        if not name or len(name) > 120 or not location or len(location) > 160 or not phone or len(phone) > 20 or len(description) > 2000:
            flash("Enter valid dealership details.", "danger")
            return render_template("dealers/setup.html", dealer=dealer)

        upload_size = 0
        has_upload = bool(logo and logo.filename and logo.filename.strip())
        if has_upload:
            if not _logo_extension_allowed(logo.filename):
                flash("Choose a JPG, PNG or WebP logo image.", "danger")
                return render_template("dealers/setup.html", dealer=dealer)
            logo.stream.seek(0, os.SEEK_END)
            upload_size = logo.stream.tell()
            logo.stream.seek(0)
            if upload_size <= 0 or upload_size > MAX_LOGO_BYTES:
                flash("Logo must be a non-empty image no larger than 5 MB.", "danger")
                return render_template("dealers/setup.html", dealer=dealer)

        parsed_logo = urlsplit(dealer.logo_url or "") if dealer else None
        if not has_upload and not remove_logo and dealer and dealer.logo_url:
            valid_existing_logo = parsed_logo.scheme == "https" and bool(parsed_logo.hostname)
            if not valid_existing_logo:
                flash("The saved dealership logo URL is invalid. Upload a new logo to replace it.", "danger")
                return render_template("dealers/setup.html", dealer=dealer)

        old_public_id = dealer.logo_public_id if dealer else None
        uploaded_public_id = None
        new_logo_url = None

        try:
            if has_upload:
                settings = configure_cloudinary()
                public_id = f"dealership_{current_user.id}_{uuid.uuid4().hex}"
                logo.stream.seek(0)
                result = cloudinary.uploader.upload(
                    logo.stream,
                    upload_preset=settings["upload_preset"],
                    folder="carvion_motors/dealership_logos",
                    public_id=public_id,
                    resource_type="image",
                    overwrite=False,
                    use_filename=False,
                    unique_filename=False,
                    allowed_formats=["jpg", "jpeg", "png", "webp"],
                    transformation=[{"width": 600, "height": 600, "crop": "limit"}],
                    secure=True,
                )
                new_logo_url = result.get("secure_url")
                uploaded_public_id = result.get("public_id")
                if not new_logo_url or not uploaded_public_id:
                    raise RuntimeError("Cloudinary did not return the dealership logo URL and public ID.")

            if dealer is None:
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:100] or "dealer"
                slug = f"{slug}-{current_user.id}"
                dealer = Dealership(owner_id=current_user.id, slug=slug)
                db.session.add(dealer)

            dealer.name = name
            dealer.location = location
            dealer.phone = phone
            dealer.description = description
            if has_upload:
                dealer.logo_url = new_logo_url
                dealer.logo_public_id = uploaded_public_id
            elif remove_logo:
                dealer.logo_url = None
                dealer.logo_public_id = None

            db.session.commit()
            if (has_upload or remove_logo) and old_public_id and old_public_id != uploaded_public_id:
                _delete_cloudinary_logo(old_public_id)

            flash("Dealership profile saved.", "success")
            return redirect(url_for("dealers.showroom", slug=dealer.slug))

        except Exception:
            db.session.rollback()
            if uploaded_public_id:
                _delete_cloudinary_logo(uploaded_public_id)
            current_app.logger.exception("Dealership profile or logo upload failed")
            flash("We couldn't save your dealership profile or upload the logo. Please try again.", "danger")

    return render_template("dealers/setup.html", dealer=dealer)


@dealers.route("/managed/<int:profile_id>")
def managed_showroom(profile_id):
    """Public showroom for a dealership managed by Carvion."""
    profile = db.get_or_404(SellerProfile, profile_id)
    if profile.kind != "dealership":
        from flask import abort
        abort(404)
    vehicles = (Car.query.filter_by(seller_profile_id=profile.id, status="Approved")
                .order_by(Car.id.desc()).all())
    return render_template("dealers/managed_showroom.html", profile=profile, vehicles=vehicles)
