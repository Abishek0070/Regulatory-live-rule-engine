import os
from functools import lru_cache
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url


def engine():
    load_dotenv()
    return _runtime_engine(os.environ["DATABASE_URL"])


@lru_cache(maxsize=1)
def _runtime_engine(connection_url):
    url = make_url(connection_url).set(drivername="postgresql+psycopg")
    return create_engine(url, hide_parameters=True, pool_size=5, max_overflow=0,
                         pool_pre_ping=True)


def local_admin_engine():
    """Provisioning only, using the existing Compose database."""
    load_dotenv()
    url = URL.create("postgresql+psycopg", username="prism_admin",
                     password=os.environ["POSTGRES_PASSWORD"], host="127.0.0.1",
                     port=55432, database="prism_cma")
    return create_engine(url, hide_parameters=True)
