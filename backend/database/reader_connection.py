import os
from pathlib import Path
from contextlib import contextmanager, closing

import psycopg2
from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parents[2]

CONFIG = dotenv_values(
    BASE_DIR / ".env",
    interpolate=False
)


def get_config(name):

    value = os.environ.get(name) or CONFIG.get(name)

    if not value:
        raise RuntimeError(f"Missing configuration: {name}")

    return value


@contextmanager
def reader_connection():

    certificate = (
        BASE_DIR / get_config("SUPABASE_DB_SSLROOTCERT")
    ).resolve()

    if not certificate.is_file():
        raise RuntimeError("SSL certificate not found")

    with closing(
        psycopg2.connect(
            host=get_config("SUPABASE_DB_HOST"),
            port=int(get_config("SUPABASE_DB_PORT")),
            dbname=get_config("SUPABASE_DB_NAME"),
            user=get_config("SUPABASE_READER_DB_USER"),
            password=get_config("SUPABASE_READER_DB_PASSWORD"),
            sslmode="verify-full",
            sslrootcert=str(certificate),
            connect_timeout=15
        )
    ) as connection:

        connection.set_session(readonly=True)

        with connection:

            with connection.cursor() as cursor:

                cursor.execute("""
                    SELECT current_user, rolsuper, rolbypassrls
                    FROM pg_roles
                    WHERE rolname = current_user
                """)

                role = cursor.fetchone()

                if role != ("rural_healthcare_reader", False, False):
                    raise RuntimeError("Invalid database reader role")

            yield connection