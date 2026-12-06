from alembic import context
from app.db import local_admin_engine

with local_admin_engine().begin() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
