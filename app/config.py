"""Application settings loaded from .env via Pydantic — single source of truth for config."""

import os
from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Loads and validates all environment variables required by CreditSense."""

    setu_client_id: str
    setu_client_secret: str
    setu_product_instance_id: str

    # Sandbox base URL — switch to production URL when going live.
    setu_base_url: str = "https://fiu-sandbox.setu.co"

    # Auth method VERIFIED via Setu Postman collection (2026-03-22):
    # ─ Token exchange: POST https://orgservice-prod.setu.co/v1/users/login
    #   Body: {"clientID": "<id>", "secret": "<secret>", "grant_type": "client_credentials"}
    #   Returns: access_token (Bearer)
    # ─ All AA API calls require headers:
    #   Authorization: Bearer <access_token>
    #   x-product-instance-id: <product_instance_id>
    # ─ Endpoints use /v2/ prefix: /v2/consents, /v2/sessions, etc.
    setu_token_url: str = "https://orgservice-prod.setu.co/v1/users/login"

    # Path to the pre-trained XGBoost model file (saved by train_model.py).
    model_path: str = "model.ubj"

    # Two-model blend architecture paths and weights.
    model_cibil_path: str = "model_cibil.ubj"
    model_synthetic_path: str = "model_synthetic.ubj"
    blend_weight_cibil: float = 0.6
    blend_weight_synthetic: float = 0.4

    # HMAC-SHA256 secret for verifying Setu webhook signatures.
    setu_webhook_secret: str

    # FastAPI server bind settings.
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # Environment and Debug mode (disabled by default in production)
    environment: str = "production"
    debug: bool = False

    class Config:
        """Reads .env file from project root."""

        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Returns a cached Settings instance to avoid re-reading .env on every call."""
    settings = Settings()
    if not settings.setu_webhook_secret:
        import logging
        logging.getLogger(__name__).warning("setu_webhook_secret is empty. Webhook signatures will not be verifiable.")
    return settings
