from sqlmodel import create_engine
from config import settings
from loguru import logger

engine = create_engine(settings.DATABASE_URL, echo=settings.DEBUG)

# set up nosql database if development and postgresql if prod
if settings.ENV == 'development':
    logger.add(
        sink="../logs/dblog_dev.log",
        level=settings.LOG_LEVEL,
        format="{time} {level} {message}",
    )

    
if settings.ENV == 'production':
    logger.add(
        sink='../logs/dblog_prod.log',
        level=settings.LOG_LEVEL,
        format='{time} {level} {message}',
    )