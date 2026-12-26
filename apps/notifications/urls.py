from django.urls import path

from .views import NotificationListView, SendJobCardNotificationView

app_name = "notifications"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path(
        "jobcard/<uuid:job_card_pk>/send/",
        SendJobCardNotificationView.as_view(),
        name="send",
    ),
]
