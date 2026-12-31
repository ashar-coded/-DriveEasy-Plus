import os
import psycopg
from psycopg.rows import dict_row

DB_PASSWORD = os.getenv("DB_PASSWORD")


def connect():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname=os.getenv("DB_NAME", "car_rental_system"),
        user="postgres",
        password=DB_PASSWORD,
        row_factory=dict_row,
        autocommit=True,
    )