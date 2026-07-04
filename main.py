import asyncio
import logging

from cns_reader import read_cns_csv
from config import load_config
from logging_config import configure_logging
from notion import NotionDatabaseClient
from scraper import CNSNotFoundError, JusticaAbertaScraper


async def run() -> None:
    config = load_config()
    logger = configure_logging(config.logs_dir)

    cns_codes = read_cns_csv(config.cns_csv_path)
    logger.info("Iniciando automação para %s CNS em modo %s", len(cns_codes), config.scraper_mode)

    notion = NotionDatabaseClient(config, logger=logging.getLogger("justica_aberta.notion"))

    successes = 0
    failures = 0

    async with JusticaAbertaScraper(config, logger=logging.getLogger("justica_aberta.scraper")) as scraper:
        for index, cns in enumerate(cns_codes, start=1):
            logger.info("Consultando CNS %s/%s: %s", index, len(cns_codes), cns)
            try:
                serventia = await scraper.scrape(cns)
                notion.upsert_serventia(serventia)
                successes += 1
            except CNSNotFoundError as error:
                failures += 1
                logger.warning("CNS não encontrado: %s | %s", cns, error)
            except Exception:
                failures += 1
                logger.exception("Falha ao processar CNS %s", cns)

            if config.request_delay_ms > 0:
                await asyncio.sleep(config.request_delay_ms / 1000)

    logger.info("Automação concluída. Sucessos=%s Falhas=%s", successes, failures)


if __name__ == "__main__":
    asyncio.run(run())
