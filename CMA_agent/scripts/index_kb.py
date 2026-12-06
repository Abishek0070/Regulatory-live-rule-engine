from app.db import local_admin_engine
from app.kb import index

if __name__=="__main__":
    with local_admin_engine().begin() as conn:
        print("Indexed chunks:",index(conn))
