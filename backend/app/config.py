"""Environment configuration for Soulighting AI Workflow Center backend."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    jwt_secret: str
    erp_sync_token: str
    worker_token: str
    admin_user: str
    admin_password: str
    upload_dir: str
    pdf_dir: str
    google_client_id: str = ""
    gz_bridge_url: str = ""
    gz_bridge_key_id: str = "tokyo-v1"
    gz_bridge_secret: str = ""
    gz_bridge_default_actor: str = ""
    gz_bridge_timeout_sec: float = 20.0


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "postgresql://soulighting:soulighting@postgres:5432/soulighting"),
        redis_url=os.environ.get("REDIS_URL", "redis://redis:6379/0"),
        jwt_secret=os.environ.get("JWT_SECRET", "dev-insecure-jwt-secret"),
        erp_sync_token=os.environ.get("ERP_SYNC_TOKEN", "dev-sync-token"),
        worker_token=os.environ.get("WORKER_TOKEN", "dev-worker-token"),
        admin_user=os.environ.get("ADMIN_USER", "admin"),
        admin_password=os.environ.get("ADMIN_PASSWORD", "changeme"),
        upload_dir=os.environ.get("UPLOAD_DIR", "/data/uploads"),
        pdf_dir=os.environ.get("PDF_DIR", "/data/pdfs"),
        google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""),
        gz_bridge_url=os.environ.get("GZ_BRIDGE_URL", "").rstrip("/"),
        gz_bridge_key_id=os.environ.get("GZ_BRIDGE_KEY_ID", "tokyo-v1"),
        gz_bridge_secret=os.environ.get("GZ_BRIDGE_SECRET", ""),
        gz_bridge_default_actor=os.environ.get("GZ_BRIDGE_DEFAULT_ACTOR", ""),
        gz_bridge_timeout_sec=float(os.environ.get("GZ_BRIDGE_TIMEOUT_SEC", "20") or 20),
    )


settings = get_settings()
