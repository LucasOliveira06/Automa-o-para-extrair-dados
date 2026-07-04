import logging
import re
from typing import Any

from notion_client import Client

from config import Config
from models import ServentiaData


class NotionError(RuntimeError):
    pass


class NotionDatabaseClient:
    EMAIL_PATTERN = re.compile(r"^[^@\s;]+@[^@\s;]+\.[^@\s;]+$")

    def __init__(self, config: Config, logger: logging.Logger | None = None) -> None:
        if not config.notion_token:
            raise NotionError("NOTION_TOKEN não configurado.")
        if not config.notion_data_source_id and not config.notion_database_id:
            raise NotionError("Configure NOTION_DATA_SOURCE_ID ou NOTION_DATABASE_ID.")

        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.client = Client(auth=config.notion_token, notion_version=config.notion_version)
        self._target_id = config.notion_data_source_id or config.notion_database_id
        self._target_kind = "data_source" if config.notion_data_source_id else "database"
        self._schema: dict[str, dict[str, Any]] | None = None

    def upsert_serventia(self, serventia: ServentiaData) -> str:
        self._ensure_schema()
        properties = self._build_properties(serventia)
        existing_page_id = self._find_page_id_by_cns(serventia.codigo_cns)

        if existing_page_id:
            self.client.pages.update(page_id=existing_page_id, properties=properties)
            self.logger.info("Registro Notion atualizado para CNS %s", serventia.codigo_cns)
            return existing_page_id

        parent = (
            {"data_source_id": self._target_id}
            if self._target_kind == "data_source"
            else {"database_id": self._target_id}
        )
        page = self.client.pages.create(
            parent=parent,
            properties=properties,
        )
        page_id = page["id"]
        self.logger.info("Registro Notion criado para CNS %s", serventia.codigo_cns)
        return page_id

    def _ensure_schema(self) -> None:
        if self._schema is not None:
            return
        if self._target_kind == "data_source":
            data_source = self.client.data_sources.retrieve(data_source_id=self._target_id)
            self._schema = data_source.get("properties", {})
            self.logger.info("Propriedades carregadas do Notion: %s", ", ".join(self._schema.keys()))
            return

        database = self.client.databases.retrieve(database_id=self._target_id)
        self._schema = database.get("properties", {})
        if self._schema:
            self.logger.info("Propriedades carregadas do Notion: %s", ", ".join(self._schema.keys()))
            return

        data_sources = database.get("data_sources", [])
        if data_sources:
            self._target_id = data_sources[0]["id"]
            self._target_kind = "data_source"
            self.logger.info("Usando data_source do Notion vinculado ao database: %s", self._target_id)
            data_source = self.client.data_sources.retrieve(data_source_id=self._target_id)
            self._schema = data_source.get("properties", {})
            self.logger.info("Propriedades carregadas do Notion: %s", ", ".join(self._schema.keys()))
            return

        self.logger.warning("Database Notion retornou sem propriedades e sem data_sources.")

    def _find_page_id_by_cns(self, cns: str) -> str | None:
        property_type = self._property_type(self.config.notion_cns_property)
        if property_type not in {"rich_text", "title"}:
            self.logger.warning(
                "Propriedade %s no Notion não é rich_text/title; upsert por CNS será ignorado.",
                self.config.notion_cns_property,
            )
            return None

        query_payload = {
            "filter": {
                "property": self.config.notion_cns_property,
                property_type: {"equals": cns},
            },
            "page_size": 1,
        }
        if self._target_kind == "data_source":
            response = self.client.data_sources.query(
                data_source_id=self._target_id,
                **query_payload,
            )
        else:
            response = self.client.databases.query(
                database_id=self._target_id,
                **query_payload,
            )
        results = response.get("results", [])
        return results[0]["id"] if results else None

    def _build_properties(self, serventia: ServentiaData) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        field_map = {
            self.config.notion_title_property: serventia.denominacao,
            self.config.notion_cns_property: serventia.codigo_cns,
            self.config.notion_responsavel_property: serventia.nome_responsavel,
            self.config.notion_telefone_property: serventia.telefone_principal,
            self.config.notion_email_property: serventia.email,
            self.config.notion_colaboradores_property: serventia.quantidade_total_colaboradores,
        }

        for property_name, value in field_map.items():
            payload = self._property_payload(property_name, value)
            if payload is not None:
                properties[property_name] = payload

        if self.config.notion_title_property not in properties:
            raise NotionError(
                f"Propriedade de título '{self.config.notion_title_property}' não encontrada ou não suportada."
            )

        return properties

    def _property_payload(self, property_name: str, value: Any) -> dict[str, Any] | None:
        property_type = self._property_type(property_name)
        if property_type is None:
            self.logger.warning("Propriedade %s não existe no banco Notion; ignorando campo.", property_name)
            return None

        if property_type == "title":
            return {"title": [{"text": {"content": self._text(value)}}]}
        if property_type == "rich_text":
            return {"rich_text": [{"text": {"content": self._text(value)}}] if value is not None else []}
        if property_type == "phone_number":
            return {"phone_number": self._text(value) if value is not None else None}
        if property_type == "email":
            email = self._text(value) if value is not None else None
            return {"email": email if email and self.EMAIL_PATTERN.match(email) else None}
        if property_type == "number":
            return {"number": int(value) if value is not None and str(value).strip() != "" else None}

        self.logger.warning(
            "Tipo %s da propriedade %s não é suportado nesta automação; ignorando campo.",
            property_type,
            property_name,
        )
        return None

    def _property_type(self, property_name: str) -> str | None:
        self._ensure_schema()
        if not self._schema or property_name not in self._schema:
            return None
        return self._schema[property_name].get("type")

    @staticmethod
    def _text(value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()
