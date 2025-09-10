# keyboards/purchase_keyboards.py

from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardButton
from database.models import Country
from typing import List
from decimal import Decimal

def build_categories_keyboard(countries: List[Country], current_page: int, total_pages: int):
    """Build keyboard showing paginated product categories from the database"""
    builder = InlineKeyboardBuilder()
    
    for country in countries:
        builder.button(
            text=f"{country.flag_emoji} {country.name} | Stock: {country.stock_count}",
            callback_data=f"select_country_{country.id}"
        )
    
    builder.adjust(1)
    
    pagination_row = []
    if current_page > 0:
        pagination_row.append(
            InlineKeyboardButton(text="⬅️ Previous", callback_data=f"stock_page_{current_page - 1}")
        )
    
    if total_pages > 1:
        pagination_row.append(
            InlineKeyboardButton(text=f"Page {current_page + 1}/{total_pages}", callback_data="noop") # noop = no operation
        )

    if current_page < total_pages - 1:
        pagination_row.append(
            InlineKeyboardButton(text="Next ➡️", callback_data=f"stock_page_{current_page + 1}")
        )
    
    if pagination_row:
        builder.row(*pagination_row)

    builder.row(InlineKeyboardButton(text="◀️ Back to Main Menu", callback_data="main_menu_start"))
    return builder.as_markup()


def build_quantity_selector_keyboard(country: Country, current_qty: int, user_balance: float):
    """Build quantity selector with +/- buttons and a direct purchase button"""
    builder = InlineKeyboardBuilder()
    
    total_cost = Decimal(str(country.price_per_account)) * Decimal(current_qty)
    
    builder.row(
        InlineKeyboardButton(text="➖", callback_data=f"qtyminus_{country.id}_{current_qty}"),
        InlineKeyboardButton(text=f"Qty: {current_qty}", callback_data=f"qty_manual_input_{country.id}"),
        InlineKeyboardButton(text="➕", callback_data=f"qtyplus_{country.id}_{current_qty}")
    )
    
    if Decimal(user_balance) < total_cost:
        builder.row(InlineKeyboardButton(
            text=f"💰 Insufficient Balance (${user_balance:.2f})",
            callback_data="insufficient_balance"
        ))
    else:
        # This is the original, direct "Buy Now" button
        builder.row(InlineKeyboardButton(
            text=f"🛒 Buy Now (${total_cost:.2f})",
            callback_data=f"confirm_purchase_{country.id}" # Simplified callback data
        ))
    
    builder.row(
        InlineKeyboardButton(text="◀️ Back to Products", callback_data="back_to_categories"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="global_cancel")
    )
    return builder.as_markup()

def build_deposit_amount_keyboard(current_amount: float = 10.0):
    """Build deposit amount selector with +/- buttons"""
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="➖ $5", callback_data=f"deposit_minus_{current_amount}"),
        InlineKeyboardButton(text=f"${current_amount:.2f}", callback_data="deposit_manual_input"),
        InlineKeyboardButton(text="➕ $5", callback_data=f"deposit_plus_{current_amount}")
    )
    
    builder.row(InlineKeyboardButton(
        text="💳 Checkout",
        callback_data=f"deposit_checkout_{current_amount}"
    ))
    
    builder.row(InlineKeyboardButton(text="❌ Cancel", callback_data="global_cancel"))
    return builder.as_markup()

def build_back_to_categories_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="◀️ Back to Products", callback_data="back_to_categories"))
    return builder.as_markup()