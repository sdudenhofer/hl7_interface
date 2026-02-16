from loguru import logger
from sqlmodel import create_engine

from config import settings

# set up nosql database if development and postgresql if prod
if settings.ENV == "development":
    engine = create_engine(settings.DATABASE_URL, echo=settings.DEBUG)
    logger.add(
        sink="../logs/dblog_dev.log",
        level=settings.LOG_LEVEL,
        format="{time} {level} {message}",
    )


if settings.ENV == "production":
    engine = create_engine(settings.DATABASE_URL, echo=settings.DEBUG)
    logger.add(
        sink="../logs/dblog_prod.log",
        level=settings.LOG_LEVEL,
        format="{time} {level} {message}",
    )
