import gspread
from datetime import datetime

# 1. Load Google Sheets Service Account
gc = gspread.service_account(filename="service_account.json")

# 2. Your Google Sheet ID
SPREADSHEET_ID = "14cYh62H_gr6pw-VFSu50A3HTsQA_SgReb6BJMXVkc5M"

try:
    # 3. Open the spreadsheet and get the first worksheet
    sh = gc.open_by_key(SPREADSHEET_ID)
    worksheet = sh.sheet1
    print(f" Connected successfully to sheet: '{sh.title}'")

    # 4. Prepare a test row matching your columns:
    # [Payee, Payment info, Date, Time, Debt, Credit, Mode of payment]
    now = datetime.now()
    test_row = [
        "Test Payee",
        "Test Expense from Python",
        now.strftime("%Y-%m-%d"),
        now.strftime("%H:%M:%S"),
        100.0,
        "",
        "UPI"
    ]

    # 5. Append row to Google Sheet
    worksheet.append_row(test_row)
    print(" Successfully appended test row to your Google Sheet!")

except Exception as e:
    print(f" Error connecting or appending to sheet: {e}")