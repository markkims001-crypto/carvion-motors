from flask import Flask, render_template, redirect, url_for, request, flash, send_from_directory, Response
from flask_login import login_required, current_user
from analytics_models import ListingView  # noqa: F401 - register analytics table
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash
import os

from config import Config
from extensions import db, login_manager

from appointment_models import ViewingAppointment  # noqa: F401 - register viewing appointments before db.create_all()\nfrom models import (
    User,
    Car,
    Inquiry,
    InquiryMessage,
    Message,
    Notification,
    PasswordResetCode,
    WebsiteReview,
)

# Register hire/lease tables before db.create_all() runs.
from dealership_models import Dealership  # noqa: F401 - register dealership table
from buyer_alert_models import SavedVehicleSearch, VehicleAlertEvent  # noqa: F401
from seller_profile_models import SellerProfile, SellerProfileClaim, SellerProfileAudit  # noqa: F401

from hire_lease_models import (  # noqa: F401, E402
    CarHireOption,
    CarLeaseOption,
    HireRequest,
    LeaseRequest,
)

# Register independent service inventories before db.create_all().
from service_vehicle_models import (  # noqa: F401, E402
    HireVehicle,
    LeaseVehicle,
    HireServiceRequest,
    LeaseServiceRequest,
    ServiceRequestMessage,
)


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    upload_folder = app.config.get("UPLOAD_FOLDER")
    if upload_folder:
        os.makedirs(upload_folder, exist_ok=True)

    db.init_app(app)
    Migrate(app, db)
    CSRFProtect(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in first."

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    @app.context_processor
    def inject_notification_data():
        data = {
            "unread_notifications": 0,
            "unread_favorites": 0,
            "unread_compares": 0,
            "unread_inquiries": 0,
            "unread_vehicle_updates": 0,
            "unread_messages": 0,
            "unread_service_requests": 0,
        }

        if not current_user.is_authenticated:
            return data

        notifications = (
            Notification.query
            .filter(
                Notification.user_id == current_user.id,
                Notification.is_read.is_(False),
            )
            .all()
        )

        data["unread_notifications"] = len(notifications)
        data["unread_favorites"] = sum(
            1 for notification in notifications
            if notification.notification_type == "favorite"
        )
        data["unread_compares"] = sum(
            1 for notification in notifications
            if notification.notification_type == "compare"
        )
        data["unread_vehicle_updates"] = sum(
            1 for notification in notifications
            if notification.notification_type in (
                "vehicle", "approval", "rejection"
            )
        )

        if (getattr(current_user, "role", "") or "").lower() == "admin":
            data["unread_inquiries"] = (
                Notification.query
                .filter(
                    Notification.user_id == current_user.id,
                    Notification.notification_type == "inquiry",
                    Notification.is_read.is_(False),
                )
                .count()
            )
        else:
            data["unread_inquiries"] = (
                InquiryMessage.query
                .filter(
                    InquiryMessage.receiver_id == current_user.id,
                    InquiryMessage.is_read.is_(False),
                )
                .count()
            )

        data["unread_messages"] = (
            Message.query
            .filter(
                Message.receiver_id == current_user.id,
                Message.is_read.is_(False),
            )
            .count()
        )
        data["unread_service_requests"] = (
            ServiceRequestMessage.query
            .filter(
                ServiceRequestMessage.receiver_id == current_user.id,
                ServiceRequestMessage.is_read.is_(False),
            )
            .count()
        )

        return data

    from routes.auth import auth
    from routes.cars import cars
    from routes.hire_lease import hire_lease
    from routes.admin import admin
    from routes.messages import messages
    from routes.chat import chat
    from routes.dealers import dealers
    from routes.managed_sellers import managed
    from routes.buyer_alerts import buyer_alerts
    from routes.reviews import reviews
    from routes.analytics import analytics

    app.register_blueprint(auth)
    app.register_blueprint(cars)
    app.register_blueprint(hire_lease)
    app.register_blueprint(admin)
    app.register_blueprint(messages)
    app.register_blueprint(chat)
    app.register_blueprint(dealers)
    app.register_blueprint(managed)
    app.register_blueprint(buyer_alerts)
    app.register_blueprint(reviews)
    app.register_blueprint(analytics)

    @app.get("/sitemap.xml")
    def sitemap_xml():
        """List only public, indexable Carvion pages and approved vehicle listings."""
        from xml.etree.ElementTree import Element, SubElement, tostring

        root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        site_root = "https://carvionmotors.co.ke"

        def add_url(path, lastmod=None, changefreq=None, priority=None):
            item = SubElement(root, "url")
            SubElement(item, "loc").text = site_root + path
            if lastmod:
                SubElement(item, "lastmod").text = lastmod.strftime("%Y-%m-%d")
            if changefreq:
                SubElement(item, "changefreq").text = changefreq
            if priority:
                SubElement(item, "priority").text = priority

        add_url("/", changefreq="daily", priority="1.0")
        for path, freq, priority in (
            ("/cars", "daily", "0.9"),
            ("/about", "monthly", "0.5"),
            ("/contact", "monthly", "0.5"),
            ("/privacy", "yearly", "0.2"),
            ("/terms", "yearly", "0.2"),
            ("/reviews", "weekly", "0.5"),
        ):
            add_url(path, changefreq=freq, priority=priority)

        public_cars = (
            Car.query
            .filter_by(status="Approved")
            .order_by(Car.created_at.desc())
            .all()
        )
        for car in public_cars:
            lastmod = getattr(car, "updated_at", None) or getattr(car, "created_at", None)
            add_url(url_for("cars.car_details", car_id=car.id), lastmod=lastmod, changefreq="weekly", priority="0.8")

        xml = tostring(root, encoding="utf-8", xml_declaration=True)
        return Response(xml, status=200, mimetype="application/xml")

    @app.get("/robots.txt")
    def robots_txt():
        """Provide crawler guidance without exposing private account pages."""
        return (
            "User-agent: *\n"
            "Disallow: /admin/\n"
            "Disallow: /seller/\n"
            "Disallow: /dashboard\n"
            "Disallow: /profile\n"
            "Disallow: /notifications\n"
            "Disallow: /chat/\n"
            "Disallow: /login\n"
            "Disallow: /register\n"
            "Disallow: /buyer\n"
            "Disallow: /seller_inquiries\n"
            "Disallow: /buyer_inquiries\n"
            "Sitemap: https://carvionmotors.co.ke/sitemap.xml\n",
            200,
            {"Content-Type": "text/plain; charset=utf-8"},
        )

    @app.get("/favicon.ico")
    def favicon_ico():
        """Serve a favicon even before the new PNG branding asset is uploaded."""
        image_dir = os.path.join(app.static_folder, "images")
        if os.path.isfile(os.path.join(image_dir, "favicon.png")):
            return send_from_directory(image_dir, "favicon.png", mimetype="image/png")
        return send_from_directory(image_dir, "favicon.svg", mimetype="image/svg+xml")

    @app.before_request
    def secure_legacy_admin_mutations():
        """Prevent legacy GET role changes and safely resolve inquiries."""
        path_parts = request.path.strip("/").split("/")

        if len(path_parts) == 4 and path_parts[:2] == ["admin", "change_role"]:
            if request.method != "POST":
                flash("User role changes must be submitted securely.", "warning")
                return redirect(url_for("admin.users"))

            if not current_user.is_authenticated or current_user.role.lower() != "admin":
                flash("Administrator access required.", "danger")
                return redirect(url_for("home"))

            try:
                user_id = int(path_parts[2])
            except (TypeError, ValueError):
                flash("Invalid user selected.", "danger")
                return redirect(url_for("admin.users"))

            role = path_parts[3].lower()
            if role not in {"buyer", "seller", "admin"}:
                flash("Invalid role selected.", "danger")
                return redirect(url_for("admin.users"))

            user = db.session.get(User, user_id)
            if user is None:
                flash("User not found.", "danger")
                return redirect(url_for("admin.users"))

            if user.id == current_user.id and role != "admin":
                flash("You cannot remove your own administrator role.", "warning")
                return redirect(url_for("admin.users"))

            user.role = role
            db.session.commit()
            flash("User role updated successfully.", "success")
            return redirect(url_for("admin.users"))

        if (
            len(path_parts) == 4
            and path_parts[:2] == ["admin", "inquiry"]
            and path_parts[3] == "resolve"
            and request.method == "POST"
        ):
            if not current_user.is_authenticated or current_user.role.lower() != "admin":
                flash("Administrator access required.", "danger")
                return redirect(url_for("home"))

            try:
                inquiry_id = int(path_parts[2])
            except (TypeError, ValueError):
                flash("Invalid inquiry selected.", "danger")
                return redirect(url_for("admin.inquiries"))

            inquiry = db.session.get(Inquiry, inquiry_id)
            if inquiry is None:
                flash("Inquiry not found.", "danger")
                return redirect(url_for("admin.inquiries"))

            inquiry.status = "Resolved"
            db.session.commit()
            flash("Inquiry marked as resolved.", "success")
            return redirect(
                url_for("admin.inquiry_details", inquiry_id=inquiry.id)
            )

        return None

    with app.app_context():
        try:
            db.create_all()

            if db.engine.dialect.name == "postgresql":
                from sqlalchemy import text

                # Additive, idempotent schema upgrade for existing PostgreSQL
                # databases. create_all() cannot add columns to existing tables.
                # Keep existing seller ownership and vehicle records unchanged.
                with db.engine.begin() as connection:
                    connection.execute(text("""
                        ALTER TABLE cars
                        ADD COLUMN IF NOT EXISTS seller_profile_id INTEGER
                    """))
                    connection.execute(text("""
                        CREATE INDEX IF NOT EXISTS ix_cars_seller_profile_id
                        ON cars (seller_profile_id)
                    """))
                    constraint_exists = connection.execute(text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_constraint
                            WHERE conname = 'fk_cars_seller_profile_id'
                              AND conrelid = 'cars'::regclass
                        )
                    """)).scalar()
                    if not constraint_exists:
                        connection.execute(text("""
                            ALTER TABLE cars
                            ADD CONSTRAINT fk_cars_seller_profile_id
                            FOREIGN KEY (seller_profile_id)
                            REFERENCES seller_profiles(id)
                        """))

                with db.engine.begin() as connection:
                    connection.execute(text("""
                        ALTER TABLE car_images
                        ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0
                    """))
                    connection.execute(text("""
                        CREATE INDEX IF NOT EXISTS ix_car_images_car_sort
                        ON car_images (car_id, sort_order, id)
                    """))

                with db.engine.begin() as connection:
                    connection.execute(text("""
                        ALTER TABLE seller_profiles
                        ADD COLUMN IF NOT EXISTS is_verified BOOLEAN NOT NULL DEFAULT FALSE
                    """))

                with db.engine.begin() as connection:
                    connection.execute(text("""
                        ALTER TABLE dealerships
                        ADD COLUMN IF NOT EXISTS logo_public_id VARCHAR(255)
                    """))

                with db.engine.begin() as connection:
                    connection.execute(text("""
                        ALTER TABLE users
                        ADD COLUMN IF NOT EXISTS allow_phone_contact
                        BOOLEAN NOT NULL DEFAULT TRUE
                    """))
                    connection.execute(text("""
                        ALTER TABLE users
                        ADD COLUMN IF NOT EXISTS allow_whatsapp_contact
                        BOOLEAN NOT NULL DEFAULT TRUE
                    """))

                print("Seller contact preferences verified.")

            database_url = app.config.get("SQLALCHEMY_DATABASE_URI", "")
            if database_url.startswith("postgresql"):
                print("DATABASE: PostgreSQL")
            elif database_url.startswith("sqlite"):
                print("DATABASE: SQLite")
            else:
                print("DATABASE: Connected")

            print("=" * 60)

            # One-time, explicitly configured migration for the existing admin email.
            # This preserves the account ID, password, role, and related marketplace data.
            migration_email = os.environ.get(
                "CARVION_ADMIN_EMAIL_MIGRATION_TARGET", ""
            ).strip().lower()
            if migration_email:
                matching_user = User.query.filter(
                    db.func.lower(db.func.trim(User.email)) == migration_email
                ).first()

                if matching_user is not None:
                    if (matching_user.role or "").lower() == "admin":
                        print("Admin email migration already applied.")
                    else:
                        print(
                            "Admin email migration stopped: target email "
                            "already belongs to a non-admin account."
                        )
                else:
                    admin_accounts = (
                        User.query
                        .filter(db.func.lower(db.func.trim(User.role)) == "admin")
                        .order_by(User.id.asc())
                        .all()
                    )
                    if len(admin_accounts) == 1:
                        admin_accounts[0].email = migration_email
                        db.session.commit()
                        print("Existing admin email updated successfully.")
                    else:
                        print(
                            "Admin email migration stopped: expected exactly "
                            "one existing admin account."
                        )

            admin_email = os.environ.get("CARVION_ADMIN_EMAIL", "").strip().lower()
            admin_password = os.environ.get("CARVION_ADMIN_PASSWORD", "")

            if admin_email and admin_password:
                admin_user = User.query.filter_by(email=admin_email).first()
                if admin_user is None:
                    admin_user = User(
                        name="Carvion Admin",
                        email=admin_email,
                        phone="0700000000",
                        password=generate_password_hash(admin_password),
                        role="admin",
                    )
                    db.session.add(admin_user)
                    db.session.commit()
                    print("Initial admin account created.")
                else:
                    print("Configured admin account already exists.")
            else:
                print(
                    "Initial admin creation skipped. Configure "
                    "CARVION_ADMIN_EMAIL and CARVION_ADMIN_PASSWORD if needed."
                )

        except Exception as error:
            db.session.rollback()
            app.logger.exception("DATABASE INITIALIZATION ERROR")
            raise RuntimeError(
                "Database initialization failed; refusing to start the application."
            ) from error

    @app.route("/")
    def home():
        cars = (
            Car.query
            .filter_by(status="Approved")
            .order_by(Car.created_at.desc())
            .limit(6)
            .all()
        )
        review_count = WebsiteReview.query.filter_by(status="Approved").count()
        review_average = (
            db.session.query(db.func.avg(WebsiteReview.rating))
            .filter(WebsiteReview.status == "Approved")
            .scalar()
        )
        recent_reviews = (
            WebsiteReview.query
            .filter_by(status="Approved")
            .order_by(WebsiteReview.created_at.desc())
            .limit(3)
            .all()
        )
        return render_template(
            "index.html",
            cars=cars,
            review_count=review_count,
            review_average=review_average,
            recent_reviews=recent_reviews,
        )

    @app.route("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html")

    @app.route("/about")
    def about():
        return render_template("about.html")

    @app.route("/contact")
    def contact():
        return render_template("contact.html")

    @app.route("/privacy")
    def privacy():
        return render_template("privacy.html")

    @app.route("/terms")
    def terms():
        return render_template("terms.html")

    @app.route("/buyer")
    @login_required
    def buyer_home():
        if (getattr(current_user, "role", "") or "").lower() != "buyer":
            return redirect(url_for("home"))

        inquiries = (
            Inquiry.query
            .filter_by(buyer_id=current_user.id)
            .order_by(Inquiry.created_at.desc())
            .all()
        )

        return render_template("buyer_home.html", inquiries=inquiries)

    return app


app = create_app()

print("CARVION APP STARTED")

if __name__ == "__main__":
    print("RUNNING FLASK SERVER")
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true",
    )
