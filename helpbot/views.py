# views.py — FULLY WORKING ON WSGI (Azure default)

from openai import AzureOpenAI
import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.shortcuts import render
import os
import re
import pandas as pd
client = AzureOpenAI(api_key=settings.OPENAI_API_KEY,azure_endpoint=settings.ENDPOINT_URL,api_version="2024-05-01-preview")

def load_kb_file(relative_path):
    """
    Load a KB file from the static folder and return its text.
    """
    full_path = os.path.join(settings.BASE_DIR, "static", relative_path)

    with open(full_path, "r", encoding="utf-8") as f:
        return f.read()

SYSTEM_PROMPT = load_kb_file("KB.txt")
REGISTERED_FILE = os.path.join(settings.BASE_DIR, "static", "Registred Memebers.xlsx")
NON_REGISTERED_FILE = os.path.join(settings.BASE_DIR, "static", "Non-registred Members.xlsx")

registered_df = pd.read_excel(REGISTERED_FILE)
non_registered_df = pd.read_excel(NON_REGISTERED_FILE)

REGISTERED_HOTI = set(registered_df["Hoti Number"].astype(str))
NON_REGISTERED_HOTI = set(non_registered_df["Hoti Number"].astype(str))

# Azure Function Schemas for Agent
FUNCTIONS = [{
        "name": "save_details",
        "description": "Save details into Conversation model.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "issue": {"type": "string"},
            },
            "required": [
                "name","issue"
            ]
        }
    }]
    
def markdown_to_html(text: str) -> str:
    if not text:
        return ""
    
    # Bold + Italic
    text = re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', text)
    text = re.sub(r'___(.+?)___', r'<b><i>\1</i></b>', text)
    
    # Bold
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'__(.+?)__', r'<b>\1</b>', text)
    
    # Italic
    text = re.sub(r'\*(.+?)\*', r'<i>\1</i>', text)
    text = re.sub(r'_(.+?)_', r'<i>\1</i>', text)
    
    # Replace newlines with <br>
    text = text.replace("\n", "<br>")
    
    # Strip dangerous tags
    text = re.sub(r'<script.*?>.*?</script>', '', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'<style.*?>.*?</style>', '', text, flags=re.IGNORECASE | re.DOTALL)
    
    return text

@csrf_exempt
def mandar_bot(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            user_message = data.get("message", "").strip()
            # history = [{"role": "system", "content": SYSTEM_PROMPT}]
            session_key = "test_chat_history"
            state_key = "mandar_bot_state"

            # ---------------- INIT STATE ----------------
            if state_key not in request.session:
                request.session[state_key] = {
                    "awaiting_hoti": True,
                    "hoti_checked": False
                }

            state = request.session[state_key]

            # Initialize history if first time
            if session_key not in request.session:
                history = [{"role": "system", "content": SYSTEM_PROMPT}]
            else:
                history = request.session[session_key]
            if state["awaiting_hoti"]:
                hoti = user_message.strip()

                if not hoti.isdigit():
                    return JsonResponse({
                        "reply": markdown_to_html(
                            "Please enter your Hoti number.\n"
                            "Hoti number should contain digits only."
                        )
                    })

                # ---------- REGISTERED ----------
                if hoti in REGISTERED_HOTI:
                    reply = (
                        "Your Hoti number is registered with Mandar Samiti.\n"
                        "Download the Mandar Connect App:\n"
                        "   a. Android: \n "
                        "     – Go to Play Store\n"
                        "     - Search Mandar Connect\n"
                        "   b. iOS: \n"
                        "     - Go to Apple App Store\n"
                        "     - Search Mandar Connect\n\n"
                        "Please view the video for app usage instructions:\n"
                        "   <a href='https://youtube.com' style='color:blue;cursor:pointer;'>https://youtube.com</a>\n\n"
                        "Was this information helpful? (Yes / No)"
                    )

                # ---------- NOT REGISTERED ----------
                else:
                    reply = (
                        "Your Hoti number is not registered in the Mandar Samiti system.\n\n"
                        "Please complete your registration using the link below:\n"
                        "   <a href='https://mandarconnect.in' style='color:blue;cursor:pointer;'>https://mandarconnect.in</a>\n\n"
                        "Your registration will be approved within 48 working hours (weekdays only).\n\n"
                        "Please view the video for app usage instructions:\n"
                        "   <a href='https://youtube.com' style='color:blue;cursor:pointer;'>https://youtube.com</a>\n\n"
                        "Was this information helpful? (Yes / No)"
                    )

                state["awaiting_hoti"] = False
                state["hoti_checked"] = True
                request.session.modified = True
                history.append({"role": "assistant", "content": reply})
                return JsonResponse({"reply": markdown_to_html(reply)})

            history.append({"role": "user", "content": user_message})

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=history,
                temperature=0.7,
                # max_tokens=350
            )

            msg = response.choices[0].message  # ChatCompletionMessage object

            # if msg.function_call:   # <-- access attribute, not .get()
            #     fn_name = msg.function_call.name
            #     fn_args = json.loads(msg.function_call.arguments or "{}")

            #     if fn_name == "save_patient_details":
            #         print(fn_args)
            #         # bot_reply = save_patient_details_partial(uid, fn_args)
            #         bot_reply = "Your request is saved."
            #         return JsonResponse({"reply": markdown_to_html(bot_reply)})

            # Otherwise normal text
            bot_reply = msg.content.strip() if msg.content else ""
            bot_reply = markdown_to_html(bot_reply)
            history.append({"role": "assistant", "content": bot_reply})
            return JsonResponse({"reply": bot_reply})

        except Exception as e:
            print(e)
            return JsonResponse({"reply": "Sorry! I am not able to answer that."})
    # if "test_chat_history" in request.session:
    #     del request.session["test_chat_history"]
    request.session.flush()
    return render(request,"mandar_bot.html")
