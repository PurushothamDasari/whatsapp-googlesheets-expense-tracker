import json
import os
import re
from datetime import datetime
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from google.oauth2.service_account import Credentials
import gspread
import requests

# Load variables from .env file if running locally
load_dotenv()

app = FastAPI()

@app.get("/health")
async def health_check():
    return {"status": "alive"}

# Credentials loaded from environment variables
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "my_secret_wh_token_123")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")

# Google Sheets Setup
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
service_account_env = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")

if service_account_env:
    # 🌐 Running on Render
    creds_dict = json.loads(service_account_env)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
else:
    # 💻 Running Locally
    creds = Credentials.from_service_account_file("service_account.json", scopes=SCOPES)

# Authorize gspread client
gc = gspread.authorize(creds)


def get_sheet():
    """Helper to safely fetch the sheet."""
    if not SPREADSHEET_ID:
        raise ValueError("SPREADSHEET_ID environment variable is missing!")
    return gc.open_by_key(SPREADSHEET_ID).sheet1


def send_whatsapp_message(to_number: str, message_text: str):
    url = f"https://graph.facebook.com/v19.0/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "text",
        "text": {"preview_url": False, "body": message_text},
    }
    res = requests.post(url, json=payload, headers=headers)
    print(f"Meta Send API Response: {res.status_code} - {res.text}")
    return res.json()


def parse_expense_message(text: str):
    parts = text.strip().split()
    if not parts:
        return None

    amount = None
    mode = "UPI"
    is_credit = False
    text_words = []

    credit_keywords = ["RECEIVED", "GOT", "REFUND", "CREDIT", "ADDED", "INCOME"]
    ignore_words = ["FOR", "VIA", "RS", "RUPEES", "PAID", "SPENT", "ON", "TO", "IN", "FROM"]

    for word in parts:
        clean_word = word.replace("$", "").replace("₹", "")
        if re.match(r"^\d+(\.\d+)?$", clean_word):
            amount = float(clean_word)
        elif word.upper() in ["UPI", "CASH", "CARD", "NETBANKING"]:
            mode = word.upper()
        elif word.upper() in credit_keywords:
            is_credit = True
        elif word.upper() in ignore_words:
            continue
        else:
            text_words.append(word)

    if amount is None:
        return None

    if len(text_words) > 1:
        payee = text_words[0].capitalize()
        info = " ".join(text_words[1:])
    elif len(text_words) == 1:
        payee = "Self"
        info = text_words[0]
    else:
        payee = "Self"
        info = "Transaction"

    return {
        "payee": payee,
        "info": info,
        "amount": amount,
        "mode": mode,
        "is_credit": is_credit,
    }


@app.get("/webhook")
async def verify_webhook(request: Request):
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        return Response(content=challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Verification failed")


@app.post("/webhook")
async def handle_whatsapp_incoming(request: Request):
    data = await request.json()
    print("--- NEW WEBHOOK EVENT RECEIVED ---")

    try:
        entries = data.get("entry", [])
        for entry in entries:
            changes = entry.get("changes", [])
            for change in changes:
                val = change.get("value", {})

                if "messages" in val:
                    for msg in val["messages"]:
                        from_number = msg.get("from")
                        msg_type = msg.get("type")

                        if msg_type == "text":
                            msg_body = msg.get("text", {}).get("body", "")
                            print(f"--> Incoming message from {from_number}: '{msg_body}'")

                            parsed = parse_expense_message(msg_body)
                            now = datetime.now()

                            if parsed:
                                debt_val = "" if parsed["is_credit"] else parsed["amount"]
                                credit_val = parsed["amount"] if parsed["is_credit"] else ""
                                type_label = "Credit (+)" if parsed["is_credit"] else "Expense (-)"

                                row = [
                                    parsed["payee"],
                                    parsed["info"],
                                    now.strftime("%Y-%m-%d"),
                                    now.strftime("%H:%M:%S"),
                                    debt_val,
                                    credit_val,
                                    parsed["mode"],
                                ]

                                try:
                                    sheet = get_sheet()
                                    sheet.append_row(row)
                                    reply = f"Logged {type_label} for {parsed['payee']}: ₹{parsed['amount']} ({parsed['info']}) via {parsed['mode']}"
                                except Exception as sheet_err:
                                    print(f"Google Sheet Error: {sheet_err}")
                                    reply = "Expense parsed, but failed to log to Google Sheets. Check server logs."
                            else:
                                reply = "Could not parse expense. Format examples:\n• Coffee 50\n• Yamini paid 100 for badminton"

                            send_whatsapp_message(from_number, reply)
                        else:
                            print(f"Skipping non-text message type: {msg_type}")
                elif "statuses" in val:
                    print("--> Received message status receipt (sent/delivered/read). Skipping.")

    except Exception as e:
        print(f"ERROR processing webhook: {e}")

    return {"status": "ok"}