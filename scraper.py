import asyncio
import logging
from typing import Any, Awaitable, Callable

from playwright.async_api import APIRequestContext, Browser, BrowserContext, Page, async_playwright
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from cns_reader import format_cns, normalize_cns
from config import Config
from models import ServentiaData


class ScraperError(RuntimeError):
    pass


class CNSNotFoundError(ScraperError):
    pass


class JusticaAbertaScraper:
    CNS_INPUT_SELECTOR = 'div.cns:has(label:text("CNS do Cartório")) input.cns'
    SEARCH_BUTTON_SELECTOR = 'button.btn-form:has-text("Pesquisar")'
    RESULTS_TABLE_SELECTOR = "table.serp-table.table-fixed"
    RESULT_LENS_SELECTOR = "i.icon-lupa"
    DETAIL_READY_TEXT = "Dados Complementares"

    def __init__(self, config: Config, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._request: APIRequestContext | None = None

    async def __aenter__(self) -> "JusticaAbertaScraper":
        self._playwright = await async_playwright().start()
        self._request = await self._playwright.request.new_context(
            base_url=f"{self.config.api_base_url.rstrip('/')}/",
            extra_http_headers={
                "accept": "application/json, text/plain, */*",
                "content-type": "application/json",
                "origin": self.config.portal_url.rstrip("/"),
                "referer": self.config.portal_url,
                "user-agent": "Mozilla/5.0",
            },
            timeout=self.config.timeout_ms,
        )

        if self.config.scraper_mode == "ui":
            self._browser = await self._playwright.chromium.launch(
                headless=self.config.headless,
                slow_mo=self.config.slow_mo_ms,
            )
            self._context = await self._browser.new_context(
                locale="pt-BR",
                viewport={"width": 1440, "height": 1200},
            )
            self._context.set_default_timeout(self.config.timeout_ms)
            self._page = await self._context.new_page()
            await self._page.goto(self.config.portal_url, wait_until="domcontentloaded")
            await self._page.wait_for_load_state("networkidle")
            await self._accept_cookies_if_visible()

        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        if self._request:
            await self._request.dispose()
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def scrape(self, cns: str) -> ServentiaData:
        normalized_cns = normalize_cns(cns)
        return await self._with_retries(
            lambda: self._scrape_ui(normalized_cns)
            if self.config.scraper_mode == "ui"
            else self._scrape_api(normalized_cns),
            normalized_cns,
        )

    async def _with_retries(
        self,
        operation: Callable[[], Awaitable[ServentiaData]],
        cns: str,
    ) -> ServentiaData:
        last_error: Exception | None = None

        for attempt in range(1, self.config.max_retries + 1):
            try:
                if attempt > 1:
                    self.logger.info("Tentativa %s/%s para CNS %s", attempt, self.config.max_retries, cns)
                return await operation()
            except CNSNotFoundError:
                raise
            except Exception as error:
                last_error = error
                self.logger.exception("Erro ao consultar CNS %s na tentativa %s", cns, attempt)
                await asyncio.sleep(min(attempt, 5))

        raise ScraperError(f"Falha ao consultar CNS {cns}") from last_error

    async def _scrape_api(self, cns: str) -> ServentiaData:
        search_data = await self._search_by_cns(cns)
        detail, location, responsibles, complementary = await asyncio.gather(
            self._api_get_json(f"/serventias/{cns}"),
            self._api_get_json(f"/serventias/{cns}/localizacao"),
            self._api_get_json(f"/serventias/{cns}/responsaveis"),
            self._api_get_json(f"/serventias/{cns}/dados-complementares"),
        )

        return self._build_serventia_data(
            cns=cns,
            search_data=search_data,
            detail=detail,
            location=location,
            responsibles=responsibles,
            complementary=complementary,
        )

    async def _scrape_ui(self, cns: str) -> ServentiaData:
        if not self._page:
            raise ScraperError("Página Playwright não foi inicializada.")

        page = self._page
        formatted_cns = format_cns(cns)

        await page.goto(self.config.portal_url, wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")
        await self._accept_cookies_if_visible()

        cns_input = page.locator(self.CNS_INPUT_SELECTOR).first
        await cns_input.fill(formatted_cns)

        search_response = page.wait_for_response(
            lambda response: (
                "justicaabertaapi.cnj.jus.br/v1/api/serventias" in response.url
                and response.request.method == "POST"
            ),
            timeout=self.config.timeout_ms,
        )
        await page.locator(self.SEARCH_BUTTON_SELECTOR).click()
        await search_response

        table = page.locator(self.RESULTS_TABLE_SELECTOR).first
        row = table.locator(f'tbody tr:has-text("{formatted_cns}")').first
        try:
            await row.wait_for(state="visible", timeout=self.config.timeout_ms)
        except PlaywrightTimeoutError as error:
            raise CNSNotFoundError(f"CNS {cns} não encontrado na tabela de resultados.") from error

        detail_navigation = page.wait_for_url(
            "**/produtividade-serventia-extrajudicial/**",
            timeout=self.config.timeout_ms,
        )
        await row.locator(self.RESULT_LENS_SELECTOR).click()
        await detail_navigation

        try:
            await page.get_by_text(self.DETAIL_READY_TEXT, exact=False).wait_for(
                state="visible",
                timeout=self.config.timeout_ms,
            )
        except PlaywrightTimeoutError:
            self.logger.warning(
                "Tela de detalhe do CNS %s não finalizou no tempo limite; "
                "seguindo com os endpoints validados da própria tela.",
                cns,
            )

        return await self._scrape_api(cns)

    async def _search_by_cns(self, cns: str) -> dict[str, Any]:
        payload = {"cidade_id": "", "uf": None, "cns": cns}
        response = await self._api_post_json(
            "/serventias?assignments=&page=1&perPage=20&search=",
            payload,
        )
        rows = response.get("data") or []
        exact_row = next((row for row in rows if normalize_cns(row.get("cns", "")) == cns), None)
        if not exact_row:
            raise CNSNotFoundError(f"CNS {cns} não encontrado no Justiça Aberta.")
        return exact_row

    async def _api_get_json(self, endpoint: str) -> Any:
        if not self._request:
            raise ScraperError("Contexto de requisições Playwright não foi inicializado.")

        normalized_endpoint = endpoint.lstrip("/")
        response = await self._request.get(normalized_endpoint)
        if not response.ok:
            raise ScraperError(f"GET {normalized_endpoint} falhou com status {response.status}.")
        return await response.json()

    async def _api_post_json(self, endpoint: str, payload: dict[str, Any]) -> Any:
        if not self._request:
            raise ScraperError("Contexto de requisições Playwright não foi inicializado.")

        normalized_endpoint = endpoint.lstrip("/")
        response = await self._request.post(normalized_endpoint, data=payload)
        if not response.ok:
            raise ScraperError(f"POST {normalized_endpoint} falhou com status {response.status}.")
        return await response.json()

    async def _accept_cookies_if_visible(self) -> None:
        if not self._page:
            return
        accept_button = self._page.get_by_role("button", name="Aceitar")
        try:
            if await accept_button.is_visible(timeout=1500):
                await accept_button.click()
        except (PlaywrightError, PlaywrightTimeoutError):
            return

    def _build_serventia_data(
        self,
        cns: str,
        search_data: dict[str, Any],
        detail: dict[str, Any] | str | None,
        location: dict[str, Any] | str | None,
        responsibles: list[dict[str, Any]] | None,
        complementary: dict[str, Any] | str | None,
    ) -> ServentiaData:
        detail_dict = detail if isinstance(detail, dict) else {}
        location_dict = location if isinstance(location, dict) else {}
        complementary_dict = complementary if isinstance(complementary, dict) else {}

        return ServentiaData(
            denominacao=self._first_text(
                detail_dict.get("denominacao_fantasia"),
                detail_dict.get("denominacao_padrao"),
                search_data.get("denominacao_fantasia"),
                search_data.get("denominacao_padrao"),
            ),
            codigo_cns=cns,
            nome_responsavel=self._responsible_name(responsibles, search_data),
            telefone_principal=self._first_text(location_dict.get("telefone"), search_data.get("telefone")),
            email=self._first_text(location_dict.get("email"), search_data.get("email")),
            quantidade_total_colaboradores=self._total_collaborators(complementary_dict),
        )

    @staticmethod
    def _first_text(*values: Any) -> str | None:
        for value in values:
            if value is None:
                continue
            text = str(value).strip()
            if text:
                return text
        return None

    @staticmethod
    def _responsible_name(
        responsibles: list[dict[str, Any]] | None,
        search_data: dict[str, Any],
    ) -> str | None:
        active = [item for item in responsibles or [] if item.get("ativo")]
        active.sort(key=lambda item: item.get("data_ingresso") or "", reverse=True)
        if active:
            return JusticaAbertaScraper._first_text(active[0].get("nome"))

        responsible = search_data.get("responsavel")
        if isinstance(responsible, dict):
            return JusticaAbertaScraper._first_text(responsible.get("nome"))
        return JusticaAbertaScraper._first_text(responsible)

    @staticmethod
    def _total_collaborators(complementary: dict[str, Any]) -> int | None:
        explicit_total = complementary.get("quantidade_total_colaboradores")
        if explicit_total is not None:
            return int(explicit_total)

        fields = [
            "quantidade_colaboradores_clt",
            "quantidade_colaboradores_estatutarios",
            "quantidade_colaboradores_terceirizados",
            "quantidade_colaboradores_estagiarios",
        ]
        values = [int(complementary.get(field) or 0) for field in fields]
        return sum(values) if any(values) else None
