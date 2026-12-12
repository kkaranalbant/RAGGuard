from alembic import op

from app.db import Base

revision = "001"
down_revision = None


def upgrade():
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(conn)


def downgrade():
    Base.metadata.drop_all(op.get_bind())
