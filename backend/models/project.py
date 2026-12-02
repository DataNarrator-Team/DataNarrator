from database.database import db
from sqlalchemy.dialects.postgresql import JSONB


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False)
    analysis_session_id = db.Column(db.BigInteger, db.ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    dataset_name = db.Column(db.String(255), nullable=False)
    dataset_path = db.Column(db.String(500), nullable=False, index=True)
    snapshot = db.Column(db.JSON().with_variant(JSONB, "postgresql"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now(), onupdate=db.func.now())
