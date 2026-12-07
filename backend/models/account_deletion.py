from uuid import uuid4

from database.database import db


class AccountDeletion(db.Model):
    __tablename__ = "account_deletions"

    id = db.Column(db.String(32), primary_key=True, default=lambda: uuid4().hex)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = db.Column(db.String(16), nullable=False, default="pending")
    requested_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())
