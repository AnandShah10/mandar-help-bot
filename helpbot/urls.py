from django.urls import path
from . import views

urlpatterns = [
    # path('chat/<str:uid>/', views.chatgpt_bot, name='chat'),
    # path('test-chat/',views.test_bot,name="test-chat"),
    # path("chat-history/<uuid:uid>/", views.ChatHistoryAPIView.as_view(), name="chat_history_api"),
    # path('chat-feedback/',views.submit_feedback,name="chat_feedback"),
    path('mandar-help/',views.mandar_bot,name="mandar-help")

]
