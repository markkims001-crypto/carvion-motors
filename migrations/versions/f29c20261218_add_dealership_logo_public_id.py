"""Store Cloudinary public ID for dealership logo lifecycle management.

Revision ID: f29c20261218
Revises: e81a20261210
"""
from alembic import op
import sqlalchemy as sa

revision = "f29c20261218"
down_revision = "e81a20261210"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("dealerships")}
    if "logo_public_id" not in columns:
        op.add_column("dealerships", sa.Column("logo_public_id", sa.String(length=255), nullable=True))


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("dealerships")}
    if "logo_public_id" in columns:
        op.drop_column("dealerships", "logo_public_id")
