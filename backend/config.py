from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_cloud_project: str
    google_cloud_location: str = "global"
    config_bucket_name: str
    freee_client_id: str = ""
    freee_client_secret: str = ""
    yahoo_api_key: str = ""
    firebase_project_id: str = ""
    cors_origins: list[str] = ["http://localhost:5173"]
    demo_mode: bool = False

    model_config = SettingsConfigDict(env_file=".env.local", extra="ignore")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_cors(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v


settings = Settings()
