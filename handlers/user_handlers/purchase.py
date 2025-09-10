# handlers/user_handlers/purchase.py

import datetime
import io
import zipfile
from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, BufferedInputFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal

from database.models import Country, User, Account
from utils.states import BrowsingStates
from utils.localization import translator
from utils.currency_converter import currency_converter

router = Router()
router.callback_query.filter(F.message.chat.type == "private")


@router.callback_query(F.data.startswith("confirm_purchase_"), BrowsingStates.configuring_purchase)
async def confirm_purchase_handler(cb: CallbackQuery, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    try:
        user_for_update = await session.get(User, user.user_id, with_for_update=True)
        if not user_for_update:
            await cb.answer("An error occurred, please try again.", show_alert=True)
            return

        data = await state.get_data()
        country_id = data.get("country_id")
        quantity = data.get("quantity", 1)

        if not country_id:
            await cb.message.edit_text("❌ Session expired. Please start over.")
            await state.clear()
            return

        country = await session.get(Country, country_id, with_for_update=True)
        if not country or not country.is_active:
            await cb.answer("❌ This product is no longer available.", show_alert=True)
            return

        if country.stock_count < quantity:
            await cb.answer(f"⚠️ Not enough stock! Only {country.stock_count} left.", show_alert=True)
            return

        total_cost = Decimal(str(country.price_per_account)) * Decimal(quantity)
        if user_for_update.balance < total_cost:
            await cb.answer("❌ Insufficient balance!", show_alert=True)
            return
            
        await cb.message.edit_text("⏳ Processing your purchase... Please wait.")
        
        accounts_to_sell = (await session.scalars(
            select(Account)
            .where(Account.country_id == country_id, Account.is_sold == False)
            .limit(quantity)
            .with_for_update()
        )).all()

        if len(accounts_to_sell) < quantity:
            await cb.answer("An error occurred with stock count. Please try again.", show_alert=True)
            return

        user_for_update.balance -= total_cost
        for acc in accounts_to_sell:
            acc.is_sold = True
            acc.buyer_id = user.user_id
            acc.sold_date = datetime.datetime.utcnow()
        country.stock_count -= quantity
        session.add(country)
        await session.flush()

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for acc in accounts_to_sell:
                zip_file.writestr(f"{acc.phone_number}.session", acc.session_file)
        zip_buffer.seek(0)
        
        input_file = BufferedInputFile(
            zip_buffer.read(),
            filename=f"{country.name}_x{quantity}.zip"
        )
        total_price_str = await currency_converter.format_currency(total_cost, user.currency)
        
        await bot.send_document(
            chat_id=cb.from_user.id, document=input_file,
            caption=(
                f"✅ <b>Purchase Complete!</b>\n\n"
                f"📦 <b>Product:</b> {country.flag_emoji} {country.name}\n"
                f"📊 <b>Quantity:</b> {quantity}\n"
                f"💰 <b>Total:</b> {total_price_str}\n\n"
                f"Thank you for your purchase!"
            )
        )

        await cb.message.edit_text(
            f"✅ <b>Purchase Successful!</b>\n\n"
            f"Your {quantity} account(s) have been delivered.\n"
            f"Check the file sent above! 👆"
        )

    except Exception as e:
        logger.error(f"Error in purchase handler: {e}")
        await cb.message.edit_text("❌ An error occurred during purchase. Please contact support. Your balance has not been charged.")
    finally:
        await state.clear()
        await cb.answer()