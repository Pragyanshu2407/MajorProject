from channels.generic.websocket import AsyncJsonWebsocketConsumer


def notification_group_for_user(user_id):
    return "notifications_user_%s" % user_id


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    """Pushes real-time notifications to a single logged-in user.

    One group per user (not a broadcast-to-everyone channel): each user only
    ever receives their own notifications, mirroring the existing
    NotificationStudent/NotificationStaff model split.
    """

    async def connect(self):
        user = self.scope.get("user")
        if user is None or user.is_anonymous:
            # AuthMiddlewareStack (see asgi.py) populates scope["user"] from
            # the same session cookie the rest of the app uses. No session,
            # no connection.
            await self.close()
            return

        self.group_name = notification_group_for_user(user.id)
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    # Dispatched by channel_layer.group_send(..., {"type": "notification.message", ...})
    # Channels maps "notification.message" -> this method name automatically.
    async def notification_message(self, event):
        await self.send_json(event["data"])
