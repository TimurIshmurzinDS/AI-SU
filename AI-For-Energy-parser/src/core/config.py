from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    project_root: Path = Path(".")
    storage_root: Path = Path("storage")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def bronze_dir(self) -> Path:
        return self.storage_root / "bronze"

    @property
    def extracted_dir(self) -> Path:
        return self.storage_root / "extracted"

    @property
    def profiles_dir(self) -> Path:
        return self.storage_root / "profiles"

    @property
    def mappings_dir(self) -> Path:
        return self.storage_root / "mappings"

    @property
    def silver_dir(self) -> Path:
        return self.storage_root / "silver"

    @property
    def quarantine_dir(self) -> Path:
        return self.storage_root / "quarantine"

    @property
    def temp_dir(self) -> Path:
        return self.storage_root / "temp"

    def ensure_directories(self) -> None:
        directories = [
            self.bronze_dir,
            self.extracted_dir,
            self.profiles_dir,
            self.mappings_dir,
            self.silver_dir,
            self.quarantine_dir,
            self.temp_dir,
        ]

        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)


settings = Settings()