from alembic import context

from app.db import Base, connect

engine = connect().kw["bind"]
with engine.begin() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    context.run_migrations()
