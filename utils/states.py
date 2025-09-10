# utils/states.py
from aiogram.fsm.state import State, StatesGroup

class DepositStates(StatesGroup):
    select_deposit_amount = State()
    waiting_for_manual_amount = State() # For when user types an amount
    select_payment_method = State()
    waiting_for_done_confirmation = State()
    waiting_for_screenshot = State()

class BrowsingStates(StatesGroup):
    viewing_categories = State()
    configuring_purchase = State()
    waiting_for_manual_quantity = State() # For when user types a quantity

class AdminStates(StatesGroup):
    # Country Management
    add_country_name = State()
    add_country_code = State()
    add_country_flag = State()
    add_country_price = State()
    
    # User Management
    find_user = State()
    adjust_balance_amount = State()

    # Messaging
    get_broadcast_message = State()
    confirm_broadcast = State()
    get_targeted_user_ids = State()

    # Stock Zip Upload
    stock_zip_get_country_name = State()
    stock_zip_get_price = State()
    stock_zip_get_flag = State()
    stock_zip_get_code = State()
    stock_zip_get_zip_file = State()

    # NEW: For viewing deposits
    viewing_deposits = State()

class WithdrawalStates(StatesGroup):
    waiting_for_amount = State()
    waiting_for_address = State()