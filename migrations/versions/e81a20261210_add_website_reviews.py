"""Create moderated Carvion website reviews.

Revision ID: e81a20261210
Revises: d41e20261109
"""
from alembic import op
import sqlalchemy as sa

revision = "e81a20261210"
down_revision = "d41e20261109"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "website_reviews" not in inspector.get_table_names():
        op.create_table(
            "website_reviews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("comment", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="Pending"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("admin_notes", sa.Text(), nullable=True),
            sa.UniqueConstraint("user_id", name="uq_website_reviews_user_id"),
            sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_website_reviews_rating"),
            sa.CheckConstraint("status IN ('Pending', 'Approved', 'Rejected')", name="ck_website_reviews_status"),
        )
        op.create_index("ix_website_reviews_user_id", "website_reviews", ["user_id"])
        op.create_index("ix_website_reviews_status", "website_reviews", ["status"])


def downgrade():
    bind = op.get_bind()
    if "website_reviews" in sa.inspect(bind).get_table_names():
        op.drop_table("website_reviews")
