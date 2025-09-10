# database/engine.py

from typing import Callable, Awaitable, Dict, Any
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from config_data.config import config
import logging

logger = logging.getLogger(__name__)

async_engine = create_async_engine(config.db_url)
async_session_factory = async_sessionmaker(async_engine, expire_on_commit=False)

# --- THIS REPLACES THE OLD DbSessionMiddleware ---
class DatabaseMiddleware(BaseMiddleware):
    def __init__(self, session_pool: async_sessionmaker):
        super().__init__()
        self.session_pool = session_pool

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        async with self.session_pool() as session:
            # We wrap the entire handler call in a transaction.
            # This ensures that any failure, even in nested functions,
            # will trigger a rollback.
            async with session.begin():
                data["session"] = session
                try:
                    return await handler(event, data)
                except Exception as e:
                    # On any exception, the session.begin() context manager will
                    # automatically roll back the transaction.
                    logger.exception(f"Exception in handler, rolling back transaction: {e}")
                    # Re-raise the exception to allow other error handlers to process it.
                    raise