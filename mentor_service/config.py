from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # 管理 API 的存取權杖（留空則不檢查，僅限本機開發）
    api_token: str = ""

    # Claude
    mentor_model: str = "claude-opus-5-5"

    # 會議接入
    meeting_provider: str = "simulator"  # recall | simulator
    recall_api_key: str = ""
    recall_region: str = "us-west-2"
    public_base_url: str = "http://localhost:8000"
    webhook_token: str = ""
    bot_name: str = "AI 導師"
    transcript_language: str = "zh"

    # 語音輸出
    voice_output: bool = False
    azure_speech_key: str = ""
    azure_speech_region: str = "eastasia"
    azure_tts_voice: str = "zh-TW-HsiaoChenNeural"

    # Nous
    nous_backend: str = "filesystem"  # filesystem | http | none
    nous_dir: str = "./data/nous"
    nous_base_url: str = ""
    nous_api_token: str = ""

    # 導師行為
    mentor_proactive: bool = True
    mentor_check_every_utterances: int = 8
    mentor_cooldown_seconds: int = 180
    mentor_wake_words: str = "導師,老師,mentor,Nous"

    @property
    def wake_words(self) -> list[str]:
        return [w.strip() for w in self.mentor_wake_words.split(",") if w.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
