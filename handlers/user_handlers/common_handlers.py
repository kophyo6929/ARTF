from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from keyboards.user_keyboards import build_main_menu_keyboard
from database.models import User
from utils.localization import translator

router = Router()
logger = logging.getLogger(__name__)

@router.message(Command("cancel"))
@router.callback_query(F.data == "global_cancel")
async def cmd_cancel(event: Message | CallbackQuery, state: FSMContext, user: User):
    current_state = await state.get_state()
    lang = user.language_code
    
    if current_state is None:
        message_to_send = translator.get_string("cancel_nothing", lang)
    else:
        logger.info(f"User {user.user_id} cancelled state {current_state}")
        message_to_send = translator.get_string("cancel_success", lang)
    
    await state.clear()
    
    message_to_use = event.message if isinstance(event, CallbackQuery) else event
    
    if isinstance(event, CallbackQuery):
        await event.answer("Operation cancelled.", show_alert=False)
        try:
            # Edit the message to show cancellation instead of deleting,
            # which is less jarring for the user.
            await event.message.edit_text("Operation cancelled.", reply_markup=None)
        except Exception:
            # If editing fails (e.g., message too old), just ignore.
            pass

    # Send a fresh main menu prompt
    await message_to_use.answer(
        message_to_send,
        reply_markup=build_main_menu_keyboard(lang)
    )