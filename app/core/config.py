import os

from dotenv import load_dotenv
from pydantic import BaseModel


load_dotenv()


class Settings(BaseModel):
    app_title: str = "Apex AI Signal Engine"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]
    cors_allow_credentials: bool = False


def _load_settings() -> Settings:
    cors_origins = os.getenv("APEX_CORS_ORIGINS", "*")
    allow_credentials = os.getenv("APEX_CORS_ALLOW_CREDENTIALS", "false").lower() == "true"

    return Settings(
        cors_origins=[origin.strip() for origin in cors_origins.split(",") if origin.strip()],
        cors_allow_credentials=allow_credentials,
    )


settings = _load_settings()
