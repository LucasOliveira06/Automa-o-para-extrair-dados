from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "t", "yes", "y", "sim", "s"}


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return int(value)


@dataclass(frozen=True)
class Config:
    portal_url: str
    api_base_url: str
    cns_csv_path: Path
    scraper_mode: str
    headless: bool
    slow_mo_ms: int
    timeout_ms: int
    max_retries: int
    request_delay_ms: int
    logs_dir: Path
    notion_token: str
    notion_version: str
    notion_data_source_id: str
    notion_database_id: str
    notion_title_property: str
    notion_cns_property: str
    notion_responsavel_property: str
    notion_telefone_property: str
    notion_email_property: str
    notion_colaboradores_property: str


def load_config(env_path: Path | None = None) -> Config:
    load_dotenv(env_path or BASE_DIR / ".env")

    scraper_mode = os.getenv("SCRAPER_MODE", "api").strip().lower()
    if scraper_mode not in {"api", "ui"}:
        raise ValueError("SCRAPER_MODE deve ser 'api' ou 'ui'.")

    return Config(
        portal_url=os.getenv("PORTAL_URL", "https://justicaaberta.cnj.jus.br/"),
        api_base_url=os.getenv("API_BASE_URL", "https://justicaabertaapi.cnj.jus.br/v1/api"),
        cns_csv_path=Path(os.getenv("CNS_CSV_PATH", BASE_DIR / "data" / "cns.csv")),
        scraper_mode=scraper_mode,
        headless=_bool_env("HEADLESS", True),
        slow_mo_ms=_int_env("SLOW_MO_MS", 0),
        timeout_ms=_int_env("TIMEOUT_MS", 60000),
        max_retries=_int_env("MAX_RETRIES", 3),
        request_delay_ms=_int_env("REQUEST_DELAY_MS", 250),
        logs_dir=Path(os.getenv("LOGS_DIR", BASE_DIR / "logs")),
        notion_token=os.getenv("NOTION_TOKEN", ""),
        notion_version=os.getenv("NOTION_VERSION", "2026-03-11"),
        notion_data_source_id=os.getenv("NOTION_DATA_SOURCE_ID", ""),
        notion_database_id=os.getenv("NOTION_DATABASE_ID", ""),
        notion_title_property=os.getenv("NOTION_TITLE_PROPERTY", "Denominação"),
        notion_cns_property=os.getenv("NOTION_CNS_PROPERTY", "Código CNS"),
        notion_responsavel_property=os.getenv("NOTION_RESPONSAVEL_PROPERTY", "Nome do responsável"),
        notion_telefone_property=os.getenv("NOTION_TELEFONE_PROPERTY", "Telefone principal"),
        notion_email_property=os.getenv("NOTION_EMAIL_PROPERTY", "E-mail"),
        notion_colaboradores_property=os.getenv(
            "NOTION_COLABORADORES_PROPERTY",
            "Quantidade total de colaboradores",
        ),
    )
