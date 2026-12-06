"""Historical revision retained so existing databases keep their Alembic head.

The former RIA handoff feature is retired. Existing tables/data are deliberately
not dropped; no application code reads or writes them.
"""
revision = "010_ria_handoff"
down_revision = "009_development_source_metadata"

def upgrade():
    pass

def downgrade():
    raise RuntimeError("Historical data must not be dropped automatically")
