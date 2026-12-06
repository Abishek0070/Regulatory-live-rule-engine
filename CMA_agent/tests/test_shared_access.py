from sqlalchemy import text
from app.db import local_admin_engine


def test_tenant_row_policies_and_no_source_writes():
    with local_admin_engine().connect() as conn:
        # Transactional test login and membership vanish on rollback.
        conn.exec_driver_sql("CREATE ROLE prism_test_bank_one NOLOGIN")
        conn.exec_driver_sql("GRANT prism_shared_reader TO prism_test_bank_one")
        conn.exec_driver_sql("INSERT INTO banking.reader_scope VALUES('prism_test_bank_one','BANK-001')")
        conn.exec_driver_sql("SET LOCAL SESSION AUTHORIZATION prism_test_bank_one")
        assert conn.scalar(text("SELECT count(*) FROM banking.rules"))==40
        assert conn.scalar(text("SELECT count(*) FROM banking.rules WHERE tenant_id='BANK-002'"))==0
        assert not conn.scalar(text("SELECT has_table_privilege(current_user,'banking.rules','UPDATE')"))
        conn.rollback()
