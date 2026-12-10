from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    bot_token: str = ''
    admin_id: int = 0
    gemini_api_key: str = ''
    gemini_model: str = 'gemini-2.5-flash'
    database_url: str = 'postgresql+asyncpg://postgres:password@localhost:5432/personalai'
    ai_enabled: bool = True
    business_enabled: bool = False
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

settings = Settings()
