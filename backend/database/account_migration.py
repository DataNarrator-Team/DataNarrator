from sqlalchemy import inspect, text

from database.database import db


def migrate_accounts(original_admin_id=None):
    """Upgrade existing accounts in place before serving requests."""
    with db.engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("LOCK TABLE users IN ACCESS EXCLUSIVE MODE"))
        columns = {column["name"] for column in inspect(connection).get_columns("users")}
        if "is_active" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE"))
        if "session_key" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN session_key VARCHAR(32) NOT NULL DEFAULT ''"))
        if not connection.execute(text("SELECT id FROM users WHERE role = 'super_admin'")).first():
            admins = connection.execute(text("SELECT id FROM users WHERE role = 'admin'")).scalars().all()
            if admins:
                if original_admin_id is not None:
                    chosen_id = int(original_admin_id)
                    if chosen_id not in admins:
                        raise RuntimeError("DATANARRATOR_SUPER_ADMIN_ID must identify an existing admin.")
                elif len(admins) == 1:
                    chosen_id = admins[0]
                else:
                    raise RuntimeError("Set DATANARRATOR_SUPER_ADMIN_ID to the original administrator's user ID.")
                connection.execute(text("UPDATE users SET role = 'super_admin' WHERE id = :id"), {"id": chosen_id})
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS users_one_super_admin "
                                "ON users (role) WHERE role = 'super_admin'"))
