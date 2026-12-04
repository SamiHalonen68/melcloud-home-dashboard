package io.github.samihalonen68.lampo.push

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import io.github.samihalonen68.lampo.MainActivity
import io.github.samihalonen68.lampo.R

/** Notification channels match the channel_id values of the backend's FCM messages (app/notify.py). */
object Notifications {
    const val CRITICAL = "alerts_critical"
    const val WARNING = "alerts_warning"
    const val INFO = "alerts_info"
    const val RESOLVED = "alerts_resolved"

    const val EXTRA_OPEN = "open"
    const val OPEN_ALERTS = "alerts"

    fun createChannels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        listOf(
            NotificationChannel(CRITICAL, "Kriittiset hälytykset", NotificationManager.IMPORTANCE_HIGH)
                .apply { description = "Laitevirhe, yhteys MELCloudiin katki" },
            NotificationChannel(WARNING, "Varoitukset", NotificationManager.IMPORTANCE_HIGH)
                .apply { description = "Liian kylmä tai lämmin, käyttövesi loppumassa" },
            NotificationChannel(INFO, "Tiedotteet", NotificationManager.IMPORTANCE_DEFAULT)
                .apply { description = "Esim. tavoitelämpöä muutettu muualta" },
            NotificationChannel(RESOLVED, "Päättyneet hälytykset", NotificationManager.IMPORTANCE_LOW)
                .apply { description = "Hälytyksen tilanne palautunut normaaliksi" },
        ).forEach(nm::createNotificationChannel)
    }

    fun channelFor(severity: String?, kind: String?): String = when {
        kind == "resolved" -> RESOLVED
        severity == "critical" -> CRITICAL
        severity == "warning" -> WARNING
        else -> INFO
    }

    fun canPost(context: Context): Boolean =
        Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED

    /** Shows the notification itself (FCM doesn't show it while the app is in the foreground). */
    @SuppressLint("MissingPermission")
    fun show(context: Context, channel: String, tag: String, title: String, body: String) {
        if (!canPost(context)) return
        val intent = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(EXTRA_OPEN, OPEN_ALERTS)
        val pending = PendingIntent.getActivity(
            context, tag.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val notification = NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.drawable.ic_notification)
            .setColor(ContextCompat.getColor(context, R.color.flame))
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        // Same tag -> the resolved notification replaces the triggered one
        NotificationManagerCompat.from(context).notify(tag, 0, notification)
    }
}
