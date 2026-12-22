from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', env_file_encoding='utf-8-sig', extra='ignore')
    environment: str = 'development'
    database_url: str
    jwt_secret: str = Field(min_length=32)
    jwt_issuer: str = 'nexahoreca'
    jwt_audience: str = 'nexahoreca-clients'
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=90)
    session_idle_minutes: int = Field(default=30, ge=5, le=1440)
    reclaim_app_session_days: int = Field(default=180, ge=1, le=365)   # RECLAIM people stay signed in on their phone, like other consumer apps
    reclaim_codes_per_hour: int = Field(default=5, ge=1, le=1000)      # one-time codes sent to one mobile number per hour
    reclaim_code_gap_seconds: int = Field(default=30, ge=0, le=600)     # between two codes to the same number
    sms_provider: str = ''        # empty: one-time codes are simulated (logged, and shown on screen outside production)
    security_rate_limit: int = Field(default=120, ge=10, le=10000)
    password_min_length: int = Field(default=15, ge=9, le=64)   # PASSWORD_MIN_LENGTH in .env
    cors_origins: list[str] = ['http://localhost:4000', 'http://127.0.0.1:4000']
    bootstrap_admin_email: str = 'owner@nexahoreca.com'
    bootstrap_admin_password: str = ''
    bootstrap_company_name: str = 'NexaHORECA'
    data_encryption_key: str = ''
    backup_encryption_key: str = ''
    backup_scheduler_enabled: bool = True
    business_events_scheduler_enabled: bool = True
    upload_dir: Path = ROOT / 'var' / 'uploads'
    repeat_scheduler_enabled: bool = True
    repeat_scheduler_interval_seconds: int = Field(default=300, ge=30, le=3600)
    mail_enabled: bool = False
    mail_host: str = 'smtp.resend.com'
    mail_port: int = Field(default=465,ge=1,le=65535)
    mail_username: str = 'resend'
    mail_password: str = ''
    mail_from_email: str = ''
    mail_from_name: str = 'NexaHORECA Customer Service'
    mail_use_starttls: bool = False
    mail_use_ssl: bool = True
    mail_timeout_seconds: int = Field(default=20,ge=1,le=60)
    supplier_mailer_daily_cap: int = Field(default=40,ge=1,le=2000)   # invitations + follow-ups per day; raise slowly while the domain builds a reputation
    supplier_mailer_followup_days: int = Field(default=7,ge=2,le=60)
    frontend_base_url: str = 'http://127.0.0.1:4000'
    # Automatic GSTIN checks (Cashfree Secure ID). The server's IP must be whitelisted in Cashfree.
    cashfree_client_id: str = ''
    cashfree_client_secret: str = ''
    cashfree_environment: str = 'sandbox'   # sandbox | production
    cashfree_public_key_path: str = ''     # only when a Public Key is enabled in Cashfree (2FA)
    cashfree_public_key_password: str = ''
    # RECLAIM notifications. WhatsApp uses Meta's WhatsApp Cloud API with templates approved in WhatsApp Manager.
    reclaim_notify_scheduler_enabled: bool = True
    # Place search for suggested villages and temples: OpenStreetMap's Nominatim (fair use: one search a second, searched on request, not as you type).
    # Point it at a self-hosted Nominatim for heavier use; empty turns the map search off and providers type the place in.
    reclaim_geocoder_url: str = 'https://nominatim.openstreetmap.org/search'
    whatsapp_access_token: str = ''
    whatsapp_phone_number_id: str = ''
    whatsapp_api_version: str = 'v27.0'
    whatsapp_template_language: str = 'en'
    password_reset_minutes: int = Field(default=30, ge=10, le=1440)
    service_scheduler_enabled: bool = True
    approval_scheduler_enabled: bool = True
    work_scheduler_enabled: bool = True
    auction_scheduler_enabled: bool = True
    auto_sourcing_scheduler_enabled: bool = True
    work_scheduler_interval_seconds: int = Field(default=60, ge=30, le=3600)
    maps_tile_url: str = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
    maps_geocoder_url: str = 'https://nominatim.openstreetmap.org/search'
    maps_user_agent: str = 'NexaHORECA/1.0 (interactive business address selection)'
    maps_search_enabled: bool = True
    anthropic_api_key: str = ''
    competitor_watch_model: str = 'claude-haiku-5-5'
    competitor_watch_scheduler_enabled: bool = True
    ai_provider: str = 'auto'  # auto | openai | anthropic | gemini
    gemini_api_key: str = ''
    gemini_model: str = 'gemini-3.5-flash-lite'
    openai_api_key: str = ''
    openai_model: str = 'gpt-5.4-mini'
    openai_embedding_model: str = 'text-embedding-3-small'
    openai_image_model: str = 'gpt-image-2.5-flare'
    supplier_finder_model: str = ''   # blank = OPENAI_MODEL; must support OpenAI web search
    supplier_finder_max_searches: int = Field(default=8, ge=1, le=30)   # web searches per supplier search (cost cap)
    supplier_finder_scheduler_enabled: bool = True
    competitor_browser_channel: str = 'msedge'   # installed browser for the browser-based reader; blank = Playwright's own Chromium
    maps_discovery_url: str = 'https://overpass-api.de/api/interpreter'
    maps_discovery_enabled: bool = True

    @model_validator(mode='after')
    def validate_database(self):
        if self.mail_enabled and (not self.mail_password or not self.mail_from_email or not self.mail_host):
            raise ValueError('Enabled mail requires a host, sender and local credential.')
        if self.mail_enabled and self.mail_use_ssl == self.mail_use_starttls:
            raise ValueError('Choose exactly one secure mail transport: SSL or STARTTLS.')
        if not self.database_url.startswith('postgresql+psycopg://'):
            raise ValueError('DATABASE_URL must use PostgreSQL with psycopg')
        if self.environment == 'production' and any(origin.startswith('http://') for origin in self.cors_origins):
            raise ValueError('Production CORS origins must use HTTPS')
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

