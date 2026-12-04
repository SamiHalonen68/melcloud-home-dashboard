package io.github.samihalonen68.lampo.push

import android.content.Context
import android.os.Build
import android.util.Log
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.PushRegisterBody
import io.github.samihalonen68.lampo.data.PushTokenBody
import kotlinx.coroutines.tasks.await

/** Registers the FCM token with the backend. Works only if the build includes google-services.json. */
object PushRegistrar {
    private const val TAG = "LampoPush"

    fun isAvailable(context: Context): Boolean = FirebaseApp.getApps(context).isNotEmpty()

    /** Returns true if the backend accepted the token. */
    suspend fun register(context: Context, repo: LampoRepository, token: String? = null): Boolean {
        if (!isAvailable(context) || !repo.isLoggedIn) return false
        return runCatching {
            val t = token ?: FirebaseMessaging.getInstance().token.await()
            repo.call { pushRegister(PushRegisterBody(t, name = "${Build.MANUFACTURER} ${Build.MODEL}")) }
            true
        }.onFailure { Log.w(TAG, "FCM registration failed", it) }.getOrDefault(false)
    }

    /** On logout: remove the token from the backend so this device gets no more notifications. */
    suspend fun unregister(context: Context, repo: LampoRepository) {
        if (!isAvailable(context) || !repo.isLoggedIn) return
        runCatching {
            val t = FirebaseMessaging.getInstance().token.await()
            repo.call { pushUnregister(PushTokenBody(t)) }
        }.onFailure { Log.w(TAG, "FCM unregistration failed", it) }
    }
}
