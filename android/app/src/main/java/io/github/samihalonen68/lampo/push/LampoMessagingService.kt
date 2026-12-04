package io.github.samihalonen68.lampo.push

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import io.github.samihalonen68.lampo.LampoApp
import kotlinx.coroutines.launch

class LampoMessagingService : FirebaseMessagingService() {

    /** FCM rotates the token now and then (e.g. after reinstalling the app); report it to the backend. */
    override fun onNewToken(token: String) {
        val app = application as LampoApp
        app.appScope.launch { PushRegistrar.register(app, app.repository, token) }
    }

    /**
     * Called when the app is in the foreground (FCM doesn't show the notification then)
     * or when the message is data-only. In the background the system shows it directly.
     */
    override fun onMessageReceived(message: RemoteMessage) {
        val n = message.notification
        val data = message.data
        val title = n?.title ?: data["title"] ?: "Lampo"
        val body = n?.body ?: data["body"] ?: return
        val channel = n?.channelId ?: Notifications.channelFor(data["severity"], data["kind"])
        val tag = n?.tag ?: "rule-${data["rule_id"]}-${data["device_id"]}"
        Notifications.show(this, channel, tag, title, body)
    }
}
