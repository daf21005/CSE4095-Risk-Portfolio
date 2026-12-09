"""
db.py - one shared way for every script to connect to the team_risk database.

Settings come from environment variables (or a .env file, if python-dotenv is installed):

    DB_INSTANCE   Cloud SQL connection name, e.g. project:region:instance
                  (set this in Google Cloud Shell; the Cloud SQL connector is used)
    DB_HOST       only for a local or tunneled database (e.g. 127.0.0.1); used if DB_INSTANCE is empty
    DB_PORT       default 3306
    DB_USER       database user
    DB_PASS       database password (never commit this)
    DB_NAME       default team_risk
"""
import os

import sqlalchemy

try:                                   # optional: read a .env file if one exists
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def get_engine() -> sqlalchemy.engine.Engine:
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASS", "")
    db_name = os.getenv("DB_NAME", "team_risk")
    instance = os.getenv("DB_INSTANCE")
    host = os.getenv("DB_HOST")

    if not user:
        raise SystemExit("Set DB_USER (and DB_PASS, plus DB_INSTANCE or DB_HOST). See loaders/db.py.")

    if instance:                       # Google Cloud: connect through the Cloud SQL connector
        from google.cloud.sql.connector import Connector

        connector = Connector()

        def getconn():
            return connector.connect(instance, "pymysql", user=user, password=password, db=db_name)

        return sqlalchemy.create_engine("mysql+pymysql://", creator=getconn)

    if host:                           # local database or Auth Proxy tunnel
        port = os.getenv("DB_PORT", "3306")
        url = sqlalchemy.engine.URL.create(
            "mysql+pymysql", username=user, password=password, host=host, port=int(port), database=db_name
        )
        return sqlalchemy.create_engine(url)

    raise SystemExit("Set DB_INSTANCE (Cloud SQL) or DB_HOST (local). See loaders/db.py.")
