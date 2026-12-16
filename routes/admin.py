# routes/admin.py

from functools import wraps
import io
import mimetypes
import re
import zipfile
from urllib.parse import urlparse

import requests

from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    request,
    flash,
    current_app,
    send_file,
    abort,
)

from sqlalchemy import or_


from flask_login import (
    login_required,
    current_user
)

from extensions import db, utcnow

from models import (
    User,
    Car,
    Inquiry,
    InquiryMessage,
    Report,
    Notification,
)
from hire_lease_models import HireRequest, LeaseRequest
from dealership_models import Dealership


# ==========================================
# ADMIN BLUEPRINT
# ==========================================

admin = Blueprint(
    "admin",
    __name__,
    url_prefix="/admin"
)


# ==========================================
# ADMIN REQUIRED DECORATOR
# ==========================================

def admin_required(func):

    @wraps(func)
    @login_required
    def wrapper(*args, **kwargs):

        if current_user.role.lower() != "admin":

            flash(
                "Administrator access required.",
                "danger"
            )

            return redirect(
                url_for("home")
            )

        return func(*args, **kwargs)

    return wrapper


# ==========================================
# ADMIN DASHBOARD
# ==========================================

@admin.route("/dashboard")
@admin_required
def dashboard():

    stats = {

        "total_users":
            User.query.count(),

        "buyers":
            User.query.filter_by(
                role="buyer"
            ).count(),

        "sellers":
            User.query.filter_by(
                role="seller"
            ).count(),

        "admins":
            User.query.filter_by(
                role="admin"
            ).count(),

        "total_cars":
            Car.query.count(),

        "pending_cars":
            Car.query.filter_by(
                status="Pending"
            ).count(),

        "approved_cars":
            Car.query.filter_by(
                status="Approved"
            ).count(),

        "rejected_cars":
            Car.query.filter_by(
                status="Rejected"
            ).count(),

        "total_inquiries":
            Inquiry.query.count(),

        "open_inquiries":
    Inquiry.query.filter_by(
        status="Open"
    ).count(),

        "replied_inquiries":
            Inquiry.query.filter_by(
                status="Replied"
            ).count()

    }

    recent_cars = Car.query.order_by(
        Car.created_at.desc()
    ).limit(5).all()

    recent_users = User.query.order_by(
        User.id.desc()
    ).limit(5).all()

    recent_inquiries = Inquiry.query.order_by(
        Inquiry.created_at.desc()
    ).limit(5).all()

    return render_template(
        "admin_dashboard.html",
        stats=stats,
        recent_cars=recent_cars,
        recent_users=recent_users,
        recent_inquiries=recent_inquiries
    )


# ==========================================
# USERS
# ==========================================

@admin.route("/users")
@admin_required
def users():

    users = User.query.order_by(
        User.id.desc()
    ).all()

    return render_template(
        "admin_users.html",
        users=users
    )


# ==========================================
# USER DETAILS
# ==========================================

@admin.route("/user/<int:user_id>")
@admin_required
def user_details(user_id):

    user = db.get_or_404(User, 
        user_id
    )

    cars = Car.query.filter_by(
        seller_id=user.id
    ).all()

    return render_template(
        "admin_user_details.html",
        user=user,
        cars=cars
    )


# ==========================================
# CHANGE USER ROLE
# ==========================================

@admin.route(
    "/change_role/<int:user_id>/<role>",
    methods=["POST"]
)
@admin_required
def change_role(user_id, role):

    user = db.get_or_404(User, 
        user_id
    )

    valid_roles = [
        "buyer",
        "seller",
        "admin"
    ]

    if role not in valid_roles:

        flash(
            "Invalid role selected.",
            "danger"
        )

        return redirect(
            url_for("admin.users")
        )

    user.role = role

    db.session.commit()

    flash(
        "User role updated successfully.",
        "success"
    )

    return redirect(
        url_for("admin.users")
    )


# ==========================================
# DELETE USER
# ==========================================

@admin.route(
    "/delete_user/<int:user_id>",
    methods=["POST"]
)
@admin_required
def delete_user(user_id):

    user = db.get_or_404(User, 
        user_id
    )

    if user.id == current_user.id:

        flash(
            "You cannot delete your own account.",
            "warning"
        )

        return redirect(
            url_for("admin.users")
        )

    if user.role.lower() == "admin":

        flash(
            "Another administrator cannot be deleted.",
            "danger"
        )

        return redirect(
            url_for("admin.users")
        )

    # Do not cascade-delete a seller's active vehicle listings or their
    # related marketplace records as a side effect of removing an account.
    if Car.query.filter_by(seller_id=user.id).first():
        flash(
            "This account owns vehicle listings. Reassign or remove those listings before deleting the account.",
            "warning"
        )
        return redirect(url_for("admin.users"))

    try:
        # A dealership has a non-null owner_id without ON DELETE CASCADE.
        # Explicitly delete the profile before its owner, but only after
        # confirming the owner has no vehicle listings above.
        Dealership.query.filter_by(owner_id=user.id).delete(synchronize_session=False)

        # Remove records whose non-null foreign keys point to this account.
        # Deleting inquiry messages first avoids FK failures for messages
        # whose inquiry relationship is absent or no longer available.
        InquiryMessage.query.filter(
            or_(
                InquiryMessage.sender_id == user.id,
                InquiryMessage.receiver_id == user.id,
            )
        ).delete(synchronize_session=False)

        Inquiry.query.filter(
            or_(
                Inquiry.buyer_id == user.id,
                Inquiry.seller_id == user.id,
            )
        ).delete(synchronize_session=False)

        # These records reference the account as reporter/renter/seller.
        Report.query.filter_by(reporter_id=user.id).delete(
            synchronize_session=False
        )
        HireRequest.query.filter(
            or_(
                HireRequest.renter_id == user.id,
                HireRequest.seller_id == user.id,
            )
        ).delete(synchronize_session=False)
        LeaseRequest.query.filter(
            or_(
                LeaseRequest.renter_id == user.id,
                LeaseRequest.seller_id == user.id,
            )
        ).delete(synchronize_session=False)

        db.session.delete(user)
        db.session.commit()

    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Failed to delete user account id=%s", user_id
        )
        flash(
            "Unable to delete this account because related records could not be safely removed. No changes were saved.",
            "danger"
        )
        return redirect(url_for("admin.users"))

    flash(
        "User deleted successfully.",
        "success"
    )

    return redirect(
        url_for("admin.users")
    )
# ==========================================
# CAR MANAGEMENT
# ==========================================


# ==========================================
# ALL CARS
# ==========================================

@admin.route("/cars")
@admin_required
def cars():

    status = request.args.get(
        "status"
    )

    query = Car.query


    if status:

        query = query.filter_by(
            status=status
        )


    cars = query.order_by(
        Car.created_at.desc()
    ).all()


    return render_template(
        "admin_cars.html",
        cars=cars
    )



# ==========================================
# CAR DETAILS
# ==========================================

@admin.route(
    "/car/<int:car_id>"
)
@admin_required
def car_details(car_id):

    car = db.get_or_404(Car, 
        car_id
    )


    return render_template(
        "admin_car_details.html",
        car=car
    )



# ============================================================
# ADMIN SOCIAL MEDIA PHOTO DOWNLOADS
# ============================================================

def _safe_vehicle_filename(car):
    label = f"{car.brand}_{car.model}_{car.year or ''}"
    return re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_") or f"vehicle_{car.id}"


def _get_cloudinary_image_bytes(image):
    """Fetch a stored Cloudinary image safely for an admin download."""
    parsed = urlparse(image.filename or "")
    if parsed.scheme != "https" or parsed.hostname != "res.cloudinary.com":
        raise ValueError("This image is not hosted on the approved image service.")

    response = requests.get(
        image.filename,
        stream=True,
        timeout=(5, 30),
        allow_redirects=False,
    )
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
    if not content_type.startswith("image/"):
        response.close()
        raise ValueError("The stored file is not an image.")

    max_image_bytes = 20 * 1024 * 1024
    declared_size = response.headers.get("Content-Length")
    if declared_size and int(declared_size) > max_image_bytes:
        response.close()
        raise ValueError("The image is larger than the allowed download size.")

    data = bytearray()
    try:
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            data.extend(chunk)
            if len(data) > max_image_bytes:
                raise ValueError("The image is larger than the allowed download size.")
    finally:
        response.close()

    extension = mimetypes.guess_extension(content_type) or ".jpg"
    if extension == ".jpe":
        extension = ".jpg"
    return bytes(data), extension


@admin.route("/car/<int:car_id>/download-photo/<int:image_id>")
@admin_required
def download_car_photo(car_id, image_id):
    car = db.get_or_404(Car, car_id)
    image = next((item for item in car.images if item.id == image_id), None)
    if image is None:
        abort(404)

    try:
        image_data, extension = _get_cloudinary_image_bytes(image)
    except Exception:
        current_app.logger.exception(
            "Admin photo download failed for car=%s image=%s", car_id, image_id
        )
        abort(502)

    filename = f"{_safe_vehicle_filename(car)}_{image.sort_order + 1:02d}{extension}"
    return send_file(
        io.BytesIO(image_data),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=filename,
    )


@admin.route("/car/<int:car_id>/download-photos")
@admin_required
def download_car_photos(car_id):
    car = db.get_or_404(Car, car_id)
    images = list(car.images)

    mode = request.args.get("mode", "selected")
    selected_ids = request.args.getlist("image_ids")

    if mode == "selected":
        try:
            selected = {int(value) for value in selected_ids}
        except (TypeError, ValueError):
            flash("Select valid vehicle photos to download.", "warning")
            return redirect(url_for("admin.car_details", car_id=car.id))
        images = [image for image in images if image.id in selected]
    elif mode != "all":
        abort(400)

    if not images:
        flash("There are no selected photos to download.", "warning")
        return redirect(url_for("admin.car_details", car_id=car.id))

    archive = io.BytesIO()
    base_name = _safe_vehicle_filename(car)
    total_bytes = 0
    try:
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for index, image in enumerate(images, start=1):
                image_data, extension = _get_cloudinary_image_bytes(image)
                total_bytes += len(image_data)
                if total_bytes > 100 * 1024 * 1024:
                    raise ValueError("The selected photos exceed the 100 MB download limit.")
                bundle.writestr(f"{base_name}_{index:02d}{extension}", image_data)

            details = [
                f"Vehicle: {car.brand} {car.model}",
                f"Year: {car.year or 'Not provided'}",
                f"Price: KSh {car.price:,.0f}" if car.price is not None else "Price: Not provided",
                f"Location: {car.location or 'Not provided'}",
                f"Registration: {car.registration_number or 'Not provided'}",
                f"Mileage: {car.mileage:,} km" if car.mileage is not None else "Mileage: Not provided",
                f"Fuel: {car.fuel or 'Not provided'}",
                f"Transmission: {car.transmission or 'Not provided'}",
                f"Engine: {car.engine or 'Not provided'}",
                f"Colour: {car.color or 'Not provided'}",
            ]
            if car.description:
                details.extend(["", "Description:", car.description])
            bundle.writestr(
                f"{base_name}_vehicle_details.txt",
                "\\n".join(details),
            )
    except Exception:
        current_app.logger.exception(
            "Admin photo archive download failed for car=%s", car_id
        )
        abort(502)

    archive.seek(0)
    return send_file(
        archive,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{base_name}_photos.zip",
    )


# ==========================================
# APPROVE CAR
# ==========================================

@admin.route(
    "/approve_car/<int:car_id>",
    methods=["POST"]
)
@admin_required
def approve_car(car_id):

    car = db.get_or_404(Car, 
        car_id
    )


    was_approved = car.status == "Approved"
    car.status = "Approved"

    if not was_approved:
        db.session.add(Notification(
            user_id=car.seller_id,
            car_id=car.id,
            title="Vehicle Listing Approved",
            message=(
                f"Your {car.brand} {car.model} listing has been approved."
            ),
            notification_type="approval",
            is_read=False,
        ))

    db.session.commit()


    flash(
        "Car listing approved successfully.",
        "success"
    )


    return redirect(
        url_for(
            "admin.cars"
        )
    )



# ==========================================
# REJECT CAR
# ==========================================

@admin.route(
    "/reject_car/<int:car_id>",
    methods=["POST"]
)
@admin_required
def reject_car(car_id):

    car = db.get_or_404(Car, 
        car_id
    )


    was_rejected = car.status == "Rejected"
    car.status = "Rejected"

    if not was_rejected:
        db.session.add(Notification(
            user_id=car.seller_id,
            car_id=car.id,
            title="Vehicle Listing Rejected",
            message=(
                f"Your {car.brand} {car.model} listing was rejected. "
                "Please review the listing or contact support if you need help."
            ),
            notification_type="rejection",
            is_read=False,
        ))

    db.session.commit()


    flash(
        "Car listing rejected.",
        "warning"
    )


    return redirect(
        url_for(
            "admin.cars"
        )
    )



# ==========================================
# DELETE CAR
# ==========================================

@admin.route(
    "/delete_car/<int:car_id>",
    methods=["POST"]
)
@admin_required
def delete_car(car_id):

    car = db.get_or_404(Car, 
        car_id
    )


    # Remove remote image assets when possible, then delete their DB rows.
    try:
        from routes.cars import configure_cloudinary
        import cloudinary.uploader

        configure_cloudinary()
        for image in list(car.images):
            public_id = getattr(image, "public_id", None)
            if public_id:
                try:
                    result = cloudinary.uploader.destroy(
                        public_id,
                        resource_type="image",
                    )
                    if result.get("result") not in {"ok", "not found"}:
                        current_app.logger.warning(
                            "Cloudinary did not confirm deletion for image %s: %s",
                            image.id,
                            result.get("result"),
                        )
                except Exception:
                    current_app.logger.exception(
                        "Cloudinary deletion failed for image %s",
                        image.id,
                    )
    except Exception:
        current_app.logger.exception(
            "Cloudinary is unavailable during admin car deletion."
        )

    db.session.delete(car)


    db.session.commit()


    flash(
        "Car listing deleted.",
        "success"
    )


    return redirect(
        url_for(
            "admin.cars"
        )
    )



# ==========================================
# BULK CAR FILTERS
# ==========================================

@admin.route(
    "/cars/pending"
)
@admin_required
def pending_cars():

    cars = Car.query.filter_by(
        status="Pending"
    ).order_by(
        Car.created_at.desc()
    ).all()


    return render_template(
        "admin_cars.html",
        cars=cars
    )



@admin.route(
    "/cars/approved"
)
@admin_required
def approved_cars():

    cars = Car.query.filter_by(
        status="Approved"
    ).order_by(
        Car.created_at.desc()
    ).all()


    return render_template(
        "admin_cars.html",
        cars=cars
    )



@admin.route(
    "/cars/rejected"
)
@admin_required
def rejected_cars():

    cars = Car.query.filter_by(
        status="Rejected"
    ).order_by(
        Car.created_at.desc()
    ).all()


    return render_template(
        "admin_cars.html",
        cars=cars
    )
# ==========================================
# INQUIRY MANAGEMENT
# ==========================================


# ==========================================
# ALL INQUIRIES
# ==========================================

@admin.route("/inquiries")
@admin_required
def inquiries():

    status = request.args.get(
        "status"
    )


    query = Inquiry.query


    if status:

        query = query.filter_by(
            status=status
        )


    inquiries = query.order_by(
        Inquiry.created_at.desc()
    ).all()


    return render_template(
        "admin_inquiries.html",
        inquiries=inquiries
    )



# ==========================================
# INQUIRY DETAILS
# ==========================================

@admin.route(
    "/inquiry/<int:inquiry_id>"
)
@admin_required
def inquiry_details(inquiry_id):

    inquiry = db.get_or_404(Inquiry, 
        inquiry_id
    )


    messages = InquiryMessage.query.filter_by(
        inquiry_id=inquiry.id
    ).order_by(
        InquiryMessage.created_at.asc()
    ).all()


    return render_template(
        "admin_inquiry_details.html",
        inquiry=inquiry,
        messages=messages
    )
# ==========================================
# REPLY TO INQUIRY
# ==========================================

@admin.route(
    "/inquiry/<int:inquiry_id>/reply",
    methods=["POST"]
)
@admin_required
def reply_inquiry(inquiry_id):

    inquiry = db.get_or_404(Inquiry, 
        inquiry_id
    )


    message_text = request.form.get(
        "message"
    )


    if not message_text:

        flash(
            "Message cannot be empty.",
            "warning"
        )

        return redirect(
            url_for(
                "admin.inquiry_details",
                inquiry_id=inquiry.id
            )
        )


    # Admin reply message

    admin_message = InquiryMessage(

        inquiry_id=inquiry.id,

        sender_id=current_user.id,

        receiver_id=inquiry.buyer_id,

        sender_role=current_user.role,

        message=message_text,

        is_read=False

    )


    db.session.add(
        admin_message
    )


    inquiry.status = "Replied"


    db.session.commit()


    flash(
        "Reply sent to buyer.",
        "success"
    )


    return redirect(
        url_for(
            "admin.inquiry_details",
            inquiry_id=inquiry.id
        )
    )
# ==========================================
# MARK INQUIRY AS RESOLVED
# ==========================================

@admin.route(
    "/inquiry/<int:inquiry_id>/resolve",
    methods=["POST"]
)
@admin_required
def resolve_inquiry(inquiry_id):

    inquiry = db.get_or_404(Inquiry, 
        inquiry_id
    )


    inquiry.status = "Resolved"

    inquiry.is_closed = True


    db.session.commit()


    flash(
        "Inquiry marked as resolved.",
        "success"
    )


    return redirect(
        url_for(
            "admin.inquiry_details",
            inquiry_id=inquiry.id
        )
    )
# ==========================================
# DELETE INQUIRY
# ==========================================

@admin.route(
    "/delete_inquiry/<int:inquiry_id>",
    methods=["POST"]
)
@admin_required
def delete_inquiry(inquiry_id):

    inquiry = db.get_or_404(Inquiry, 
        inquiry_id
    )


    db.session.delete(
        inquiry
    )


    db.session.commit()



    flash(
        "Inquiry deleted successfully.",
        "success"
    )


    return redirect(
        url_for(
            "admin.inquiries"
        )
    )



# ==========================================
# INQUIRY FILTERS
# ==========================================

@admin.route(
    "/inquiries/new"
)
@admin_required
def new_inquiries():

    inquiries = Inquiry.query.filter_by(
        status="Open"
    ).order_by(
        Inquiry.created_at.desc()
    ).all()


    return render_template(
        "admin_inquiries.html",
        inquiries=inquiries
    )



@admin.route(
    "/inquiries/replied"
)
@admin_required
def replied_inquiries():

    inquiries = Inquiry.query.filter_by(
        status="Replied"
    ).order_by(
        Inquiry.created_at.desc()
    ).all()


    return render_template(
        "admin_inquiries.html",
        inquiries=inquiries
    )
# ==========================================
# ADMIN SEARCH
# ==========================================


# ==========================================
# SEARCH USERS
# ==========================================

@admin.route("/search/users")
@admin_required
def search_users():

    keyword = request.args.get(
        "q"
    )


    if keyword:

        users = User.query.filter(
            db.or_(
                User.name.ilike(
                    f"%{keyword}%"
                ),
                User.email.ilike(
                    f"%{keyword}%"
                ),
                User.phone.ilike(
                    f"%{keyword}%"
                )
            )
        ).all()

    else:

        users = User.query.all()



    return render_template(
        "admin_users.html",
        users=users
    )



# ==========================================
# SEARCH CARS
# ==========================================

@admin.route("/search/cars")
@admin_required
def search_cars():

    keyword = request.args.get(
        "q"
    )


    if keyword:

        cars = Car.query.filter(
            db.or_(
                Car.brand.ilike(
                    f"%{keyword}%"
                ),
                Car.model.ilike(
                    f"%{keyword}%"
                ),
                Car.location.ilike(
                    f"%{keyword}%"
                )
            )
        ).all()

    else:

        cars = Car.query.all()



    return render_template(
        "admin_cars.html",
        cars=cars
    )



# ==========================================
# ADMIN STATISTICS
# ==========================================

@admin.route("/statistics")
@admin_required
def statistics():


    statistics = {

        "users":
            User.query.count(),


        "cars":
            Car.query.count(),


        "approved":
            Car.query.filter_by(
                status="Approved"
            ).count(),


        "pending":
            Car.query.filter_by(
                status="Pending"
            ).count(),


        "inquiries":
            Inquiry.query.count()

    }


    return render_template(
        "admin_statistics.html",
        statistics=statistics
    )



# ==========================================
# ADMIN ERROR HANDLERS
# ==========================================

@admin.errorhandler(404)
def admin_not_found(error):

    flash(
        "Admin page not found.",
        "warning"
    )


    return redirect(
        url_for(
            "admin.dashboard"
        )
    )



@admin.errorhandler(500)
def admin_server_error(error):

    db.session.rollback()


    flash(
        "Something went wrong. Please try again.",
        "danger"
    )


    return redirect(
        url_for(
            "admin.dashboard"
        )
    )

# ============================================================
# LISTING REPORT MANAGEMENT
# ============================================================

@admin.route("/reports")
@admin_required
def reports():

    status = request.args.get("status", "Pending")

    valid_statuses = {
        "Pending",
        "Reviewed",
        "Dismissed",
        "All"
    }

    if status not in valid_statuses:
        status = "Pending"

    query = Report.query

    if status != "All":
        query = query.filter_by(status=status)

    reports_list = query.order_by(
        Report.created_at.desc()
    ).all()

    report_counts = {
        "pending": Report.query.filter_by(
            status="Pending"
        ).count(),

        "reviewed": Report.query.filter_by(
            status="Reviewed"
        ).count(),

        "dismissed": Report.query.filter_by(
            status="Dismissed"
        ).count(),

        "total": Report.query.count()
    }

    return render_template(
        "admin_reports.html",
        reports=reports_list,
        report_counts=report_counts,
        selected_status=status
    )


# ============================================================
# LISTING REPORT DETAILS
# ============================================================

@admin.route("/report/<int:report_id>")
@admin_required
def report_details(report_id):

    report = db.get_or_404(Report, report_id)

    return render_template(
        "admin_report_details.html",
        report=report
    )


# ============================================================
# REVIEW OR DISMISS A LISTING REPORT
# ============================================================

@admin.route(
    "/report/<int:report_id>/update",
    methods=["POST"]
)
@admin_required
def update_report(report_id):

    report = db.get_or_404(Report, report_id)

    status = request.form.get("status", "").strip()
    admin_notes = request.form.get(
        "admin_notes", ""
    ).strip()

    if status not in {"Reviewed", "Dismissed", "Pending"}:
        flash(
            "Invalid report status.",
            "danger"
        )
        return redirect(
            url_for(
                "admin.report_details",
                report_id=report.id
            )
        )

    if len(admin_notes) > 5000:
        flash(
            "Admin notes must not exceed 5,000 characters.",
            "danger"
        )
        return redirect(
            url_for(
                "admin.report_details",
                report_id=report.id
            )
        )

    try:
        previous_status = report.status
        report.status = status
        report.admin_notes = admin_notes or None

        if (
            status in {"Reviewed", "Dismissed"}
            and status != previous_status
        ):
            db.session.add(Notification(
                user_id=report.reporter_id,
                car_id=report.car_id,
                title="Your Listing Report Was Updated",
                message=(
                    f"Your report about {report.car.brand} "
                    f"{report.car.model} was marked {status.lower()}."
                ),
                notification_type="report_update",
                is_read=False,
            ))

        if status == "Pending":
            report.reviewed_at = None
        else:
            report.reviewed_at = utcnow()

        db.session.commit()

        flash(
            "Listing report updated successfully.",
            "success"
        )

    except Exception:
        db.session.rollback()

        flash(
            "Unable to update the report. Please try again.",
            "danger"
        )

    return redirect(
        url_for(
            "admin.report_details",
            report_id=report.id
        )
    )
