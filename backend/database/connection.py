import os
from pathlib import Path
from contextlib import closing

import psycopg2
from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parents[2]

CONFIG = dotenv_values(
    BASE_DIR / ".env",
    interpolate=False
)


def get_config(name):

    value = os.environ.get(name, CONFIG.get(name))

    if not value or not value.strip():
        raise ValueError(
            f"Missing configuration: {name}"
        )

    return value


def get_connection():

    certificate = Path(
        get_config("SUPABASE_DB_SSLROOTCERT")
    )

    if not certificate.is_absolute():
        certificate = BASE_DIR / certificate

    if not certificate.is_file():
        raise FileNotFoundError(
            f"SSL certificate not found: {certificate}"
        )

    return psycopg2.connect(
        host=get_config("SUPABASE_DB_HOST"),
        port=int(get_config("SUPABASE_DB_PORT")),
        dbname=get_config("SUPABASE_DB_NAME"),
        user=get_config("SUPABASE_DB_USER"),
        password=get_config("SUPABASE_DB_PASSWORD"),
        sslmode="verify-full",
        sslrootcert=str(certificate),
        connect_timeout=30
    )


def test_connection():

    print("=" * 60)
    print("SUPABASE DATABASE CONNECTION TEST")
    print("=" * 60)

    with closing(get_connection()) as connection:

        connection.set_session(readonly=True)

        with connection.cursor() as cursor:

            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0]

            cursor.execute("""
                SELECT tablename, rowsecurity
                FROM pg_tables
                WHERE schemaname = 'public'
                ORDER BY tablename
            """)

            tables = cursor.fetchall()

    print("Connection: SUCCESS")
    print("Database:", database)
    print("SSL verification: SUCCESS")
    print("Total tables:", len(tables))

    print("\nAVAILABLE TABLES")

    for table_name, rls in tables:
        print(f"{table_name}: RLS = {rls}")

    print(
        "\nAll tables have RLS:",
        bool(tables) and all(row[1] for row in tables)
    )

    print("Database records: UNCHANGED")


if __name__ == "__main__":
    test_connection()