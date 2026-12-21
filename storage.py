import atexit
import hashlib
import hmac
import os
from functools import lru_cache

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

import limits
from trip import Trip


@lru_cache(maxsize=1)
def pool():
    connections = ConnectionPool(
        os.environ["DATABASE_URL"], open=True, min_size=0, max_size=5, timeout=4,
        kwargs={"connect_timeout": 3, "options": "-c statement_timeout=5000"},
        check=ConnectionPool.check_connection,
    )
    atexit.register(connections.close)
    return connections


def setup(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS planner_users (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        name text UNIQUE NOT NULL, salt bytea NOT NULL, digest bytea NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS planner_history (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        owner bigint REFERENCES planner_users NOT NULL,
        payload jsonb NOT NULL)""")


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1,
                          maxmem=256 * 1024 * 1024)


def create_user(name, password):
    if not name.strip() or len(password) < 12:
        raise ValueError("Enter a username and at least 12 password characters.")
    salt = os.urandom(16)
    hashed = digest(password, salt)
    with pool().connection() as conn:
        setup(conn)
        conn.execute("INSERT INTO planner_users(name,salt,digest) VALUES (%s,%s,%s)",
                     (name, salt, hashed))


def login(name, password):
    if not limits.logins.allow():
        raise ValueError("Sign-in limit reached. Try again in a minute.")
    with pool().connection() as conn:
        setup(conn)
        row = conn.execute("SELECT id,salt,digest FROM planner_users WHERE name=%s",
                           (name,)).fetchone()
    candidate = digest(password, row[1] if row else bytes(16))
    if row and hmac.compare_digest(candidate, row[2]):
        return row[0]


def save(owner, result):
    payload = {**result, "trip": result["trip"].model_dump(mode="json")}
    with pool().connection() as conn:
        conn.execute("INSERT INTO planner_history(owner,payload) VALUES (%s,%s)",
                     (owner, Jsonb(payload)))


def recent(owner):
    with pool().connection() as conn:
        rows = conn.execute(
            "SELECT payload FROM planner_history WHERE owner=%s ORDER BY id DESC LIMIT 10",
            (owner,)).fetchall()
    return [{**data, "trip": Trip(**data["trip"])} for data, in rows]


if __name__ == "__main__":
    from dotenv import load_dotenv
    from getpass import getpass

    load_dotenv()
    create_user(input("New username: ").strip(), getpass("Password: "))
    print("Account created.")
