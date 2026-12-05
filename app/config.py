from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "stratglens-api"
    debug: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_prefix="STRATGLENS_")


settings = Settings()
