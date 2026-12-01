from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str
    secret_key: str
    access_token_expire_minutes: int = 480
    company_name: str = "Viziwall"
    company_email: str = ""
    company_phone: str = ""
    company_address: str = ""
    company_logo_path: str = ""
    # Cloudflare Access (Google Workspace) in front of admin.viziwall.com: its signed JWT logs the user in,
    # so there is no second email/password step. Not secrets: the team domain and the app's AUD tag are public.
    cf_access_team_domain: str = "proud-cherry-a577.cloudflareaccess.com"
    cf_access_aud: str = "05abc670fe88ec98044a710c39e29bb0cefe89bb0837a443db37ad36e782fef7"
    sso_email_domain: str = "viziwall.com"
    # Every request except /health must carry a valid Cloudflare Access token (blocks the public
    # *.up.railway.app address, which skips Cloudflare). Local development sets REQUIRE_CF_ACCESS=false.
    require_cf_access: bool = True


settings = Settings()
