# views.py — FULLY WORKING ON WSGI (Azure default)

from openai import AzureOpenAI
import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django.conf import settings
from django.shortcuts import get_object_or_404, render
import os
import re
from .models import BotConversation,BotMessage
client = AzureOpenAI(api_key=settings.OPENAI_API_KEY,azure_endpoint=settings.ENDPOINT_URL,api_version="2024-05-01-preview")

def load_kb_file(relative_path):
    """
    Load a KB file from the static folder and return its text.
    """
    full_path = os.path.join(settings.BASE_DIR, "static", relative_path)

    with open(full_path, "r", encoding="utf-8") as f:
        return f.read()

SYSTEM_PROMPT = load_kb_file("KB.txt")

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

def save_embedding(msg: BotMessage):
    embedding = client.embeddings.create(
        model="text-embedding-ada-002",
        input=msg.content
    )["data"][0]["embedding"]
    msg.embedding = embedding
    msg.save()

def auto_feedback(user_message: str, bot_msg: str):
    """
    Automatically generate like/dislike feedback and save to BotMessage.
    """
    prompt = f"""
    You are a feedback evaluator. Score the following bot response to a user message (good or bad).

    User message: {user_message}
    Bot reply: {bot_msg}

    Return only the score as like or dislike.
    """
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0
    )
    score_text = response.choices[0].message.content.strip()
    if score_text in ["like", "dislike"]:
        bot_msg.feedback = score_text
        bot_msg.save()
        return score_text
    return None
    
def get_high_quality_context(user_message: str, top_k=4):
    try:
        good_messages = BotMessage.objects.filter(
            feedback="like",
            content__isnull=False
        ).exclude(content__exact="").order_by('-timestamp')[:top_k * 2]

        context_parts = []
        for msg in good_messages:
            if msg.reply_of and msg.content:
                context_parts.append(f"User: {msg.reply_of}\Bot: {msg.content}")
        return "\n\n".join(context_parts[:top_k])
    except:
        return ""
    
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

def save_message(uid, content, reply_of):
    try:
        # conversation, _ = BotConversation.objects.get_or_create(id=uid)
        conversation = get_object_or_404(BotConversation, id=uid)
        msg = BotMessage(
            conversation=conversation,
            content=content,
            reply_of=reply_of,
            timestamp=timezone.now(),
        )
        msg.save()
        try:
            save_embedding(msg)  # but ignore embedding failure
        except Exception as e:
            print("Embedding error:", e)
        return msg
    except Exception as e:
        print(f"Error saving message: {e}")
        return None

@csrf_exempt
def chatgpt_bot(request,uid):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            user_message = data.get("message", "").strip()
            session_id = data.get("session_id")  # new

            # Create new session if none exists
            session_key = f"chat_history_{uid}"

            # Initialize history if first time
            if session_key not in request.session:
                # customer = Customer.objects.filter(phone=phone).first()
                past_messages = BotMessage.objects.filter(conversation=uid).order_by("timestamp")
                history = [{"role": "system", "content": SYSTEM_PROMPT}]
                
                for msg in past_messages:
                    role = "user" if msg.reply_of is None else "assistant"
                    history.append({"role": role, "content": msg.content})
                
                request.session[session_key] = history

            history = request.session[session_key]
            # history.append({"role": "user", "content": user_message})
            context = get_high_quality_context(user_message, top_k=4)
            if context:
                enhanced_prompt = f"""
            Based on past conversations that patients found very helpful:

            {context}

            Now, respond to this new patient naturally and helpfully:
            {user_message}
            """
                history.append({"role": "user", "content": enhanced_prompt})
            else:
                history.append({"role": "user", "content": user_message})
            # Call ChatGPT
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=history,
                functions=FUNCTIONS,
                function_call="auto",
                temperature=0.7,
                # max_tokens=350
            )
            # bot_reply = response.choices[0].message.content.strip()
            msg = response.choices[0].message  # ChatCompletionMessage object
            bot_reply = msg.content.strip() if msg.content else ""

            bot_reply = markdown_to_html(bot_reply)
            history.append({"role": "assistant", "content": bot_reply})
            if len(history) > 21:
                history = [history[0]] + history[-20:]
            request.session[session_key] = history
            request.session.modified = True
            # save_message(uid,content=bot_reply,reply_of=user_message)
            bot_msg = save_message(uid, content=bot_reply, reply_of=user_message)
            # if bot_msg: #Uncomment to use it
            #     auto_feedback(user_message, bot_msg)  # <-- auto evaluate feedback

            # if msg.function_call:   # <-- access attribute, not .get()
            #     fn_name = msg.function_call.name
            #     fn_args = json.loads(msg.function_call.arguments)

            #     if fn_name == "save_patient_details":
            #         txt = save_patient_details_partial(uid, fn_args)
            #         return JsonResponse({"reply": bot_reply or txt,"message_id": bot_msg.id})

            return JsonResponse({
                "reply": bot_reply,
                "session_id": session_id,"message_id": bot_msg.id
            })

        except Exception as e:
            print(e)
            return JsonResponse({"reply": "Sorry I am not able to answer that."})
        
    chat_history = BotMessage.objects.filter(conversation=uid).order_by("timestamp")
    session_key = f"chat_history_{uid}"
    # if session_key in request.session:
    #     # Load full history from session (already in correct format)
    #     full_history = request.session[session_key]
        
    #     # Extract only user & assistant messages (skip system prompt)
    #     formatted_history = [
    #         msg for msg in full_history 
    #         if msg["role"] in ["user", "assistant"]
    #     ]
    # else:
    #     # First time visitor → start fresh
    #     formatted_history = []
    formatted_history = []
    for msg in chat_history:
        # If this is a user message (reply_of is None or empty)
        if not msg.reply_of:
            formatted_history.append({
                "role": "user",
                "content": msg.content,
                "msg_id": msg.id,
                "feedback": msg.feedback
            })
        else:
            # This is a bot reply → show user question first (from reply_of), then bot answer
            formatted_history.append({
                "role": "user",
                "content": msg.reply_of,  # ← the original question
                "msg_id": msg.id,
            })
            formatted_history.append({
                "role": "assistant",
                "content": msg.content,   # ← the bot reply
                "msg_id": msg.id,
                "feedback": msg.feedback
            })
    # formatted_history = [{"role": "user" if msg.reply_of is None else "assistant", "content": msg.content} for msg in chat_history]
    return render(request,"chatbot.html", {"uid": uid,"chat_history":json.dumps(formatted_history)})



@csrf_exempt
def test_bot(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            user_message = data.get("message", "").strip()
            # history = [{"role": "system", "content": SYSTEM_PROMPT}]
            session_key = "test_chat_history"

            # Initialize history if first time
            if session_key not in request.session:
                history = [{"role": "system", "content": SYSTEM_PROMPT}]
            else:
                history = request.session[session_key]
            history.append({"role": "user", "content": user_message})
            context = get_high_quality_context(user_message, top_k=4)
            if context:
                enhanced_prompt = f"""
                Based on past conversations that patients found helpful:

                {context}

                Now respond to this new patient naturally:
                {user_message}
                """
                history[-1] = {"role": "user", "content": enhanced_prompt}
            # Call ChatGPT
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=history,
                functions=FUNCTIONS,
                function_call="auto",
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

            return JsonResponse({"reply": bot_reply})

        except Exception as e:
            print(e)
            return JsonResponse({"reply": "Sorry! I am not able to answer that."})
    if "test_chat_history" in request.session:
        del request.session["test_chat_history"]
    return render(request,"test_bot.html")

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

class ChatHistoryAPIView(APIView):
    def get(self, request, uid):
        try:
            chat_history = BotMessage.objects.filter(
                conversation_id=uid
            ).order_by("timestamp")

            formatted_history = []

            for msg in chat_history:
                # User’s original message
                if not msg.reply_of:
                    formatted_history.append({
                        "role": "user",
                        "content": msg.content,
                        "timestamp": msg.timestamp
                    })
                else:
                    # Add user question (reply_of text)
                    formatted_history.append({
                        "role": "user",
                        "content": msg.reply_of,
                        "timestamp": msg.timestamp
                    })
                    # Add bot reply
                    formatted_history.append({
                        "role": "assistant",
                        "content": msg.content,
                        "timestamp": msg.timestamp
                    })

            return Response({
                "uid": uid,
                "history": formatted_history
            }, status=status.HTTP_200_OK)

        except Exception as e:
            print("History APIView Error:", e)
            return Response({
                "error": "Failed to fetch chat history"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@csrf_exempt
def submit_feedback(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            msg_id = data.get("message_id")
            feedback = data.get("feedback")  # "like" or "dislike"
            if not msg_id or feedback not in ["like", "dislike"]:
                return JsonResponse({"error": "Invalid data"}, status=400)
            msg = BotMessage.objects.get(id=msg_id)
            if msg.feedback in ["like", "dislike"]:
                return JsonResponse({"status": "already_voted"})
            if feedback in ["like", "dislike"]:
                msg.feedback = feedback
                msg.save()
                return JsonResponse({"status": "success","feedback":feedback})
            else:
                return JsonResponse({"status": "error", "message": "Invalid feedback value"})

        except Exception as e:
            print(e)
            return JsonResponse({"status": "error", "message": str(e)})
