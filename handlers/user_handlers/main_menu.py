# handlers/user_handlers/main_menu.py

import logging
import math
from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from decimal import Decimal
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter

from config_data.config import config
from database.models import *
from keyboards.user_keyboards import *
from keyboards.purchase_keyboards import *
from keyboards.admin_keyboards import build_deposit_management_keyboard
from utils.payment_texts import *
from utils.states import DepositStates, BrowsingStates, WithdrawalStates
from utils.crypto_bot_api import CryptoBotAPI
from utils.localization import translator
from utils.currency_converter import currency_converter

logger = logging.getLogger(__name__)

router = Router()
router.callback_query.filter(F.message.chat.type == "private")

PRODUCTS_PER_PAGE = 8

# --- FIX: Pre-compile a set of all possible main menu button texts across all languages ---
# This allows our filter to dynamically recognize main menu commands regardless of the user's language.
all_main_menu_buttons = set()
button_keys = ["btn_check_stock", "btn_add_funds", "btn_my_account", "btn_help_faq", "btn_contact_support", "btn_settings"]
for key in button_keys:
    translations = translator.get_all_translations(key)
    for translation in translations.values():
        all_main_menu_buttons.add(translation)


# --- Helper Functions ---
async def update_quantity_display(bot: Bot, chat_id: int, message_id: int, state: FSMContext, session: AsyncSession, user: User, new_qty: int):
    data = await state.get_data()
    country_id = data.get("country_id")
    
    country = await session.get(Country, country_id)
    if not country:
        await bot.send_message(chat_id, "❌ Product not found.")
        return

    max_stock = country.stock_count
    if max_stock <= 0:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text="❌ This product just went out of stock.",
            reply_markup=build_back_to_categories_keyboard()
        )
        return
        
    new_qty = max(1, min(new_qty, max_stock))
    await state.update_data(quantity=new_qty)

    total_cost_usd = Decimal(str(country.price_per_account)) * new_qty
    price_str = await currency_converter.format_currency(Decimal(str(country.price_per_account)), user.currency)
    total_price_str = await currency_converter.format_currency(total_cost_usd, user.currency)

    text = (f"🛒 <b>Confirm Purchase</b>\n\n"
            f"<b>Item:</b> {country.flag_emoji} {country.name}\n"
            f"<b>Price per item:</b> {price_str}\n"
            f"<b>In Stock:</b> {country.stock_count}\n"
            f"➖➖➖\n"
            f"<b>Quantity:</b> {new_qty}\n"
            f"<b>Total Cost:</b> {total_price_str}\n\n"
            f"Use the buttons below to adjust the quantity or confirm your purchase.")
    
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=build_quantity_selector_keyboard(
                country=country,
                current_qty=new_qty,
                user_balance=float(user.balance)
            )
        )
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            logger.error(f"Error editing quantity display: {e}")


# --- Main Menu Handler Functions ---
# (These are now just functions, not handlers themselves)
async def add_funds_handler(message: Message, user: User, state: FSMContext, **kwargs):
    logger.info(f"User {user.user_id} (@{user.username}) -> Add Funds")
    await state.set_state(DepositStates.select_deposit_amount)
    amount = 10.0
    await state.update_data(deposit_amount=amount)
    text = (f"💰 <b>Top Up Balance</b>\n\n"
            f"Use the buttons to select the amount you wish to deposit, or tap the center button to enter a specific amount.\n\n"
            f"<b>Selected Amount:</b> ${amount:.2f}")
    await message.answer(text, reply_markup=build_deposit_amount_keyboard(amount))

async def show_stock_page(event: Message | CallbackQuery, session: AsyncSession, user: User, state: FSMContext, page: int = 0):
    await state.set_state(BrowsingStates.viewing_categories)
    
    total_countries_query = select(func.count(Country.id)).where(Country.is_active == True, Country.stock_count > 0)
    total_countries = await session.scalar(total_countries_query)

    if total_countries == 0:
        text = "📦 <b>No products available</b>\n\nOur store is currently restocking. Please check back later!"
        if isinstance(event, Message):
            await event.answer(text)
        else:
            await event.message.edit_text(text)
        return

    offset = page * PRODUCTS_PER_PAGE
    countries_query = (
        select(Country)
        .where(Country.is_active == True, Country.stock_count > 0)
        .order_by(Country.name)
        .offset(offset)
        .limit(PRODUCTS_PER_PAGE)
    )
    result = await session.execute(countries_query)
    countries_with_stock = result.scalars().all()

    lang = user.language_code
    text = translator.get_string("purchase_select_country", lang)
    total_pages = math.ceil(total_countries / PRODUCTS_PER_PAGE)
    
    keyboard = build_categories_keyboard(countries_with_stock, page, total_pages)

    if isinstance(event, Message):
        await event.answer(text, reply_markup=keyboard)
    else:
        await event.message.edit_text(text, reply_markup=keyboard)

async def check_stock_handler(message: Message, session: AsyncSession, user: User, state: FSMContext, **kwargs):
    logger.info(f"User {user.user_id} (@{user.username}) -> Check Stock")
    await show_stock_page(message, session, user, state, page=0)

async def my_account_handler(message: Message, session: AsyncSession, user: User, **kwargs):
    logger.info(f"User {user.user_id} (@{user.username}) -> My Account")
    sold_accounts_count = await session.scalar(select(func.count(Account.id)).where(Account.buyer_id == user.user_id))
    formatted_balance = await currency_converter.format_currency(Decimal(str(user.balance)), user.currency)
    text = translator.get_string(
        "profile_title", user.language_code, user_id=user.user_id,
        balance=formatted_balance, purchase_count=sold_accounts_count,
        reg_date=user.registration_date.strftime('%Y-%m-%d')
    )
    await message.answer(text, reply_markup=build_profile_keyboard())

async def support_handler(message: Message, user: User, **kwargs):
    text = translator.get_string("support_message", user.language_code, support_contact=config.support_contact)
    await message.answer(text)

async def help_handler(message: Message, user: User, **kwargs):
    lang = user.language_code
    text = translator.get_string(
        "help_message", lang, add_funds_btn=translator.get_string('btn_add_funds', lang),
        buy_accounts_btn=translator.get_string('btn_check_stock', lang)
    )
    await message.answer(text)

async def settings_handler(message: Message, user: User, **kwargs):
    text = translator.get_string("settings_title", user.language_code)
    await message.answer(text, reply_markup=build_settings_keyboard(user.language_code))


# --- FIX: NEW "Global Interrupt" HANDLER ---
# This handler catches any main menu text command while the user is in ANY state.
# It cancels the current operation and starts the new one.
@router.message(F.text.in_(all_main_menu_buttons), StateFilter("*"))
async def main_menu_interrupt_router(message: Message, session: AsyncSession, user: User, state: FSMContext, bot: Bot):
    current_state = await state.get_state()
    if current_state is not None:
        logger.info(f"User {user.user_id} interrupted state {current_state} with command '{message.text}'")
        await state.clear()
        await message.answer(translator.get_string("cancel_success", user.language_code))

    # This mapping is now used by both interrupt and default handlers
    button_to_handler_map = {
        translator.get_string("btn_check_stock", user.language_code): check_stock_handler,
        translator.get_string("btn_add_funds", user.language_code): add_funds_handler,
        translator.get_string("btn_my_account", user.language_code): my_account_handler,
        translator.get_string("btn_help_faq", user.language_code): help_handler,
        translator.get_string("btn_contact_support", user.language_code): support_handler,
        translator.get_string("btn_settings", user.language_code): settings_handler,
    }
    
    handler_func = button_to_handler_map.get(message.text)
    if handler_func:
        await handler_func(message=message, session=session, user=user, state=state, bot=bot)


# --- FIX: MODIFIED Original Main Menu Handler ---
# This handler now ONLY runs if the user is in the default state (StateFilter(None)).
# Its only job is to route to the correct function if no state is active.
@router.message(F.text, StateFilter(None))
async def main_menu_text_router(message: Message, session: AsyncSession, user: User, state: FSMContext, bot: Bot):
    button_to_handler_map = {
        translator.get_string("btn_check_stock", user.language_code): check_stock_handler,
        translator.get_string("btn_add_funds", user.language_code): add_funds_handler,
        translator.get_string("btn_my_account", user.language_code): my_account_handler,
        translator.get_string("btn_help_faq", user.language_code): help_handler,
        translator.get_string("btn_contact_support", user.language_code): support_handler,
        translator.get_string("btn_settings", user.language_code): settings_handler,
    }
    
    handler_func = button_to_handler_map.get(message.text)
    if handler_func:
        await handler_func(message=message, session=session, user=user, state=state, bot=bot)


# --- Pagination and Purchase Flow ---
@router.callback_query(F.data.startswith("stock_page_"), BrowsingStates.viewing_categories)
async def stock_page_callback(cb: CallbackQuery, session: AsyncSession, user: User, state: FSMContext):
    page = int(cb.data.split("_")[-1])
    await show_stock_page(cb, session, user, state, page=page)
    await cb.answer()

@router.callback_query(F.data.startswith("select_country_"), BrowsingStates.viewing_categories)
async def select_country_callback(cb: CallbackQuery, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    country_id = int(cb.data.split('_')[-1])
    country = await session.get(Country, country_id)
    if not country or country.stock_count <= 0:
        await cb.answer("❌ This product is out of stock.", show_alert=True)
        return
    await state.set_state(BrowsingStates.configuring_purchase)
    await state.update_data(country_id=country_id)
    await update_quantity_display(bot, cb.message.chat.id, cb.message.message_id, state, session, user, 1)
    await cb.answer()

@router.callback_query(F.data.startswith("qtyplus_") | F.data.startswith("qtyminus_"), BrowsingStates.configuring_purchase)
async def quantity_change_handler(cb: CallbackQuery, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    action, _, current_qty_str = cb.data.split('_')
    current_qty = int(current_qty_str)
    new_qty = current_qty + 1 if action == "qtyplus" else current_qty - 1
    await update_quantity_display(bot, cb.message.chat.id, cb.message.message_id, state, session, user, new_qty)
    await cb.answer()

@router.callback_query(F.data.startswith("qty_manual_input_"), BrowsingStates.configuring_purchase)
async def quantity_manual_input_handler(cb: CallbackQuery, state: FSMContext, bot: Bot):
    await state.update_data(menu_message_id=cb.message.message_id)
    prompt = await cb.message.answer("🔢 Please enter the desired quantity.\n\n_I will update the menu above._")
    await state.update_data(prompt_message_id=prompt.message_id)
    await state.set_state(BrowsingStates.waiting_for_manual_quantity)
    await cb.answer()

@router.message(BrowsingStates.waiting_for_manual_quantity, F.text)
async def process_manual_quantity(message: Message, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    data = await state.get_data()
    menu_message_id = data.get("menu_message_id")
    prompt_message_id = data.get("prompt_message_id")
    
    try: await message.delete() 
    except TelegramBadRequest: pass
    try:
        if prompt_message_id: await bot.delete_message(message.chat.id, prompt_message_id)
    except TelegramBadRequest: pass
    
    try:
        quantity = int(message.text)
        if quantity <= 0: raise ValueError
    except ValueError:
        await bot.send_message(message.chat.id, "❌ Invalid input. Please enter a positive whole number.")
        await state.set_state(BrowsingStates.waiting_for_manual_quantity)
        return

    await state.set_state(BrowsingStates.configuring_purchase)
    if menu_message_id:
        await update_quantity_display(bot, message.chat.id, menu_message_id, state, session, user, quantity)

# --- Deposit Flow ---
@router.callback_query(F.data.startswith("deposit_plus_") | F.data.startswith("deposit_minus_"), DepositStates.select_deposit_amount)
async def deposit_amount_change_handler(cb: CallbackQuery, state: FSMContext):
    action, current_amount_str = cb.data.split('_', 1)[1].split('_', 1)
    current_amount = float(current_amount_str)
    new_amount = current_amount + 5 if action == "plus" else max(current_amount - 5, 5)
    await state.update_data(deposit_amount=new_amount)
    text = (f"💰 <b>Top Up Balance</b>\n\n"
            f"Use the buttons to select the amount you wish to deposit, or tap the center button to enter a specific amount.\n\n"
            f"<b>Selected Amount:</b> ${new_amount:.2f}")
    await cb.message.edit_text(text=text, reply_markup=build_deposit_amount_keyboard(new_amount))
    await cb.answer()

@router.callback_query(F.data == "deposit_manual_input", DepositStates.select_deposit_amount)
async def deposit_manual_input_handler(cb: CallbackQuery, state: FSMContext):
    await state.update_data(menu_message_id=cb.message.message_id)
    prompt = await cb.message.answer("💰 Please enter the exact amount you wish to deposit (e.g., 12.50).\n\n_I will update the menu above._")
    await state.update_data(prompt_message_id=prompt.message_id)
    await state.set_state(DepositStates.waiting_for_manual_amount)
    await cb.answer()

@router.message(DepositStates.waiting_for_manual_amount, F.text)
async def process_manual_deposit_amount(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    menu_message_id = data.get("menu_message_id")
    prompt_message_id = data.get("prompt_message_id")

    try: await message.delete()
    except TelegramBadRequest: pass
    try:
        if prompt_message_id: await bot.delete_message(message.chat.id, prompt_message_id)
    except TelegramBadRequest: pass

    try:
        amount = float(message.text.replace(',', '.').strip())
        if amount < 1.0:
            await bot.send_message(message.chat.id, "❌ Minimum deposit is $1.00.")
            await state.set_state(DepositStates.waiting_for_manual_amount)
            return
    except ValueError:
        await bot.send_message(message.chat.id, "❌ Invalid format. Please enter a number (e.g., 12.50).")
        await state.set_state(DepositStates.waiting_for_manual_amount)
        return

    await state.update_data(deposit_amount=amount)
    await state.set_state(DepositStates.select_deposit_amount)
    
    text = (f"💰 <b>Top Up Balance</b>\n\n"
            f"Use the buttons to select the amount you wish to deposit, or tap the center button to enter a specific amount.\n\n"
            f"<b>Selected Amount:</b> ${amount:.2f}")
    
    if menu_message_id:
        await bot.edit_message_text(
            text=text,
            chat_id=message.chat.id,
            message_id=menu_message_id,
            reply_markup=build_deposit_amount_keyboard(amount)
        )

# ... (The rest of the file is unchanged and correct) ...
@router.callback_query(F.data.startswith("deposit_checkout_"), DepositStates.select_deposit_amount)
async def deposit_checkout_handler(cb: CallbackQuery, state: FSMContext):
    amount = float(cb.data.split('_')[-1])
    await state.update_data(deposit_amount=amount)
    text = (f"💰 <b>Choose Payment Method</b>\n\n"
            f"You are about to deposit <b>${amount:.2f}</b>.\n\n"
            f"Please select a payment method below to proceed.")
    await cb.message.edit_text(text=text, reply_markup=build_payment_methods_keyboard())
    await state.set_state(DepositStates.select_payment_method)
    await cb.answer()
    
@router.callback_query(F.data == "insufficient_balance")
async def insufficient_balance_handler(cb: CallbackQuery, user: User):
    balance = float(user.balance)
    await cb.answer(f"💰 Insufficient balance. Your balance: ${balance:.2f}", show_alert=True)

@router.callback_query(F.data == "back_to_categories", BrowsingStates.configuring_purchase)
async def back_to_categories_handler(cb: CallbackQuery, state: FSMContext, session: AsyncSession, user: User):
    await show_stock_page(cb, session, user, state, page=0)
    await cb.answer()

@router.callback_query(F.data == "profile_menu")
async def profile_menu_callback(cb: CallbackQuery, session: AsyncSession, user: User):
    await cb.message.delete()
    await my_account_handler(message=cb.message, session=session, user=user)
    await cb.answer()

@router.callback_query(F.data == "open_settings")
async def open_settings_callback(cb: CallbackQuery, user: User):
    text = translator.get_string("settings_title", user.language_code)
    await cb.message.edit_text(text=text, reply_markup=build_settings_keyboard(user.language_code))
    await cb.answer()

@router.callback_query(F.data == "settings_language")
async def settings_language_callback(cb: CallbackQuery, user: User):
    text = translator.get_string("select_language", user.language_code)
    await cb.message.edit_text(text=text, reply_markup=build_language_selection_keyboard())
    await cb.answer()

@router.callback_query(F.data.startswith("set_lang_"))
async def set_language_callback(cb: CallbackQuery, session: AsyncSession, user: User):
    lang_code = cb.data.split('_')[-1]
    user.language_code = lang_code
    await cb.answer(translator.get_string("lang_set", lang_code), show_alert=True)
    text = translator.get_string("settings_title", user.language_code)
    await cb.message.edit_text(text=text, reply_markup=build_settings_keyboard(user.language_code))

@router.callback_query(F.data == "settings_currency")
async def settings_currency_callback(cb: CallbackQuery, user: User):
    text = translator.get_string("select_currency", user.language_code)
    await cb.message.edit_text(text=text, reply_markup=build_currency_selection_keyboard())
    await cb.answer()

@router.callback_query(F.data.startswith("set_currency_"))
async def set_currency_callback(cb: CallbackQuery, session: AsyncSession, user: User):
    currency_code = cb.data.split('_')[-1]
    user.currency = currency_code
    await cb.answer(translator.get_string("currency_set", user.language_code, currency=currency_code), show_alert=True)
    text = translator.get_string("settings_title", user.language_code)
    await cb.message.edit_text(text=text, reply_markup=build_settings_keyboard(user.language_code))

@router.callback_query(F.data == "main_menu_start")
async def back_to_main_menu_handler(cb: CallbackQuery, user: User, state: FSMContext):
    await state.clear()
    try: await cb.message.delete()
    except: pass
    await cb.message.answer(translator.get_string("back_to_main", user.language_code), reply_markup=build_main_menu_keyboard(user.language_code))
    await cb.answer()

@router.callback_query(F.data == "add_funds_from_profile")
async def add_funds_from_profile_handler(cb: CallbackQuery, user: User, state: FSMContext, **kwargs):
    await cb.message.delete()
    await add_funds_handler(message=cb.message, user=user, state=state)
    await cb.answer()

@router.callback_query(F.data == "withdraw_funds")
async def withdraw_funds_handler(cb: CallbackQuery, state: FSMContext, user: User):
    await state.set_state(WithdrawalStates.waiting_for_amount)
    lang = user.language_code
    balance_text = translator.get_string("current_balance", lang, balance=f"${float(user.balance):.2f}")
    withdraw_prompt = translator.get_string("enter_withdraw_amount", lang)
    text = f"{balance_text}\n\n{withdraw_prompt}"
    await cb.message.edit_text(text=text)
    await cb.answer()

@router.callback_query(F.data == "my_purchased_accounts")
async def my_purchased_accounts_handler(cb: CallbackQuery, user: User):
    text = translator.get_string("my_accounts_info", user.language_code)
    await cb.answer(text, show_alert=True)

crypto_bot = CryptoBotAPI(token=config.crypto_bot_token.get_secret_value())

@router.callback_query(F.data.startswith("deposit_method_"), DepositStates.select_payment_method)
async def select_payment_method_handler(cb: CallbackQuery, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    method_key = cb.data.split("_", 2)[2]
    data = await state.get_data()
    amount = data.get('deposit_amount', 10.0)
    logger.info(f"User {user.user_id} selected deposit method: {method_key} for ${amount:.2f}")
    
    if method_key == "crypto_bot":
        await cb.message.edit_text("⏳ Creating your CryptoBot invoice, please wait...")
        invoice = await crypto_bot.create_invoice(amount=amount, asset="USDT")
        if not invoice or "invoice_id" not in invoice:
            logger.error(f"Failed to create CryptoBot invoice for user {user.user_id}")
            await cb.message.edit_text("❗️ Sorry, I couldn't create a payment invoice.")
            await state.clear()
            return
        invoice_id, pay_url = invoice['invoice_id'], invoice['pay_url']
        new_deposit = Deposit(user_id=cb.from_user.id, amount=amount, payment_method="Crypto Bot", status="waiting", invoice_id=invoice_id)
        session.add(new_deposit)
        await session.flush()
        text = (f"✅ Your invoice for <b>${amount:.2f} USDT</b> is ready.\n\n"
                f"1️⃣ Click '▶️ Pay Now'.\n"
                f"2️⃣ After paying, click '✅ I Have Paid'.")
        await cb.message.edit_text(text, reply_markup=build_crypto_bot_invoice_keyboard(pay_url, new_deposit.id))
        await state.clear()
    else:
        await state.update_data(payment_method=method_key)
        instructions = get_deposit_instructions(method_key, user.language_code)
        amount_text = translator.get_string("deposit_amount_confirmed", user.language_code, amount=f"${amount:.2f}")
        await cb.message.edit_text(f"{instructions}\n\n{amount_text}", reply_markup=build_deposit_confirmation_keyboard(method_key))
        await state.set_state(DepositStates.waiting_for_done_confirmation)

@router.callback_query(F.data.startswith("check_payment_"))
async def check_crypto_payment_handler(cb: CallbackQuery, session: AsyncSession, bot: Bot):
    deposit_id = int(cb.data.split('_')[-1])
    deposit = await session.get(Deposit, deposit_id)
    if not deposit or deposit.status != 'waiting':
        await cb.answer("❗️ Already processed.", show_alert=True)
        return
    await cb.answer("Checking payment status...")
    invoices = await crypto_bot.get_invoices(invoice_ids=str(deposit.invoice_id))
    if not invoices or not isinstance(invoices, list) or not invoices:
        await cb.message.edit_text("Could not verify status. Please try again in a minute.")
        return
    invoice_status = invoices[0].get('status')
    if invoice_status == 'paid':
        user = await session.get(User, deposit.user_id)
        user.balance = Decimal(str(user.balance)) + Decimal(str(deposit.amount))
        deposit.status = 'approved'
        await cb.message.edit_text(f"✅ <b>Payment Confirmed!</b>\n\n${float(deposit.amount):.2f} has been added to your balance.")
        user_mention = f"@{user.username}" if user.username else f"<code>{user.first_name}</code> (ID: <code>{user.user_id}</code>)"
        caption = (f"✅ <b>Crypto Bot Deposit Approved</b>\n\n"
                   f"👤 <b>User:</b> {user_mention}\n"
                   f"💵 <b>Amount:</b> ${float(deposit.amount):.2f}\n"
                   f"🆔 Invoice ID: <code>{deposit.invoice_id}</code>")
        try: await bot.send_message(config.admin_channel_id, caption)
        except Exception as e: logger.error(f"Error sending to admin channel: {e}")
    elif invoice_status == 'expired':
        deposit.status = 'rejected'
        await cb.message.edit_text("❌ This payment invoice has expired and was cancelled.")
    else:
        await cb.answer("⏳ Payment not confirmed yet. Please try again.", show_alert=True)

@router.callback_query(F.data.startswith("deposit_done_"), DepositStates.waiting_for_done_confirmation)
async def deposit_done_handler(cb: CallbackQuery, state: FSMContext):
    await state.set_state(DepositStates.waiting_for_screenshot)
    await cb.message.edit_text("✅ <b>Confirmed</b>\n\n📸 Please upload a screenshot of your payment as proof.\n\n⚠️ Only photo/image files are accepted.")
    await cb.answer()

@router.message(DepositStates.waiting_for_screenshot, F.photo)
async def process_screenshot_handler(msg: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User):
    data = await state.get_data()
    dep = Deposit(
        user_id=msg.from_user.id, amount=data.get("deposit_amount", 0.0),
        payment_method=PAYMENT_DETAILS.get(data.get("payment_method"), {}).get("name", "N/A"),
        status='pending', screenshot_file_id=msg.photo[-1].file_id
    )
    session.add(dep)
    await session.flush()
    
    logger.info(f"User {user.user_id} submitted manual deposit #{dep.id} for ${dep.amount:.2f}")
    user_mention = f"@{user.username}" if user.username else f"<code>{user.first_name}</code> (ID: <code>{user.user_id}</code>)"
    caption = (f"<b>⚠️ New Deposit Request #{dep.id}</b>\n\n"
               f"👤 <b>User:</b> {user_mention}\n"
               f"💵 <b>Amount:</b> ${float(dep.amount):.2f}\n"
               f"💳 <b>Method:</b> {dep.payment_method}")
    try:
        admin_msg = await bot.send_photo(
            config.admin_channel_id, msg.photo[-1].file_id, caption=caption,
            reply_markup=build_deposit_management_keyboard(dep.id)
        )
        dep.admin_channel_message_id = admin_msg.message_id
    except Exception as e: logger.error(f"Error sending to admin channel: {e}")
    
    await msg.answer("✅ <b>Request Submitted!</b>\n\nYour deposit is pending review.", reply_markup=build_main_menu_keyboard(user.language_code))
    await state.clear()

@router.message(DepositStates.waiting_for_screenshot)
async def process_invalid_screenshot_handler(msg: Message, user: User):
    await msg.answer(translator.get_string("screenshot_required_error", user.language_code))

@router.message(WithdrawalStates.waiting_for_amount, F.text)
async def process_withdrawal_amount(msg: Message, state: FSMContext, user: User, session: AsyncSession):
    try:
        amount = float(msg.text.replace(',', '.').strip())
        await session.refresh(user)
        if amount < 1.0:
            await msg.answer(translator.get_string("min_withdraw_error", user.language_code))
            return
        if Decimal(str(amount)) > user.balance:
            await msg.answer(translator.get_string(
                "insufficient_balance_withdraw", user.language_code,
                balance=f"${float(user.balance):.2f}", requested=f"${amount:.2f}"
            ))
            return
    except ValueError:
        await msg.answer(translator.get_string("invalid_amount_error", user.language_code))
        return

    await state.update_data(withdraw_amount=amount)
    await state.set_state(WithdrawalStates.waiting_for_address)
    await msg.answer(translator.get_string("enter_binance_id", user.language_code, amount=f"${amount:.2f}"))

@router.message(WithdrawalStates.waiting_for_address, F.text)
async def process_withdrawal_address(msg: Message, state: FSMContext, session: AsyncSession, user: User, bot: Bot):
    data = await state.get_data()
    amount = data.get('withdraw_amount')
    binance_id = msg.text.strip()
    withdrawal = Withdrawal(user_id=msg.from_user.id, amount=amount, address=binance_id, status='pending')
    session.add(withdrawal)
    await session.flush()

    logger.info(f"User {user.user_id} submitted withdrawal #{withdrawal.id} for ${amount:.2f}")
    user_mention = f"@{user.username}" if user.username else f"<code>{user.first_name}</code> (ID: <code>{user.user_id}</code>)"
    admin_caption = (f"💸 <b>New Withdrawal Request #{withdrawal.id}</b>\n\n"
                     f"👤 <b>User:</b> {user_mention}\n"
                     f"💰 <b>Amount:</b> ${float(withdrawal.amount):.2f}\n"
                     f"🏦 <b>Binance ID:</b> <code>{withdrawal.address}</code>\n"
                     f"💳 <b>User Balance:</b> ${float(user.balance):.2f}")
    try:
        from keyboards.admin_keyboards import build_withdrawal_management_keyboard
        await bot.send_message(
            config.admin_channel_id, admin_caption, 
            reply_markup=build_withdrawal_management_keyboard(withdrawal.id)
        )
    except Exception as e: logger.error(f"Error sending withdrawal to admin channel: {e}")
    await msg.answer(translator.get_string("withdrawal_submitted", user.language_code), reply_markup=build_main_menu_keyboard(user.language_code))
    await state.clear()