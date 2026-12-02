from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    checkpoint_db_url: str
    redis_url: str = "redis://localhost:6379/0"
    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    token_encryption_key: str

    # Clerk: issuer is your Frontend API URL (Dashboard -> API keys), e.g.
    # https://clerk.yourdomain.com or https://<slug>.clerk.accounts.dev
    clerk_issuer: str = ""
    # Origins allowed in the token's `azp` claim; defaults to frontend_url.
    clerk_authorized_parties: list[str] = []
    # Clerk Dashboard -> Webhooks -> endpoint -> Signing Secret (whsec_...)
    clerk_webhook_signing_secret: str = ""

    anthropic_api_key: str | None = None  # SDK also reads ANTHROPIC_API_KEY itself
    llm_model: str = "claude-opus-5-5"

    elevenlabs_api_key: str | None = None
    elevenlabs_default_voice_id: str | None = None
    pexels_api_key: str | None = None

    s3_bucket: str = "social-studio-media"
    s3_region: str = "us-east-1"
    s3_endpoint_url: str | None = None

    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v23.0"

    google_client_id: str = ""
    google_client_secret: str = ""


    @property
    def clerk_jwks_url(self) -> str:
        return f"{self.clerk_issuer.rstrip('/')}/.well-known/jwks.json"

    @property
    def allowed_azp(self) -> set[str]:
        return set(self.clerk_authorized_parties or [self.frontend_url])


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
