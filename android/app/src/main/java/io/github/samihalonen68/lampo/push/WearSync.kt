package io.github.samihalonen68.lampo.push

import android.content.Context
import android.net.Uri
import android.util.Log
import com.google.android.gms.wearable.PutDataMapRequest
import com.google.android.gms.wearable.Wearable
import io.github.samihalonen68.lampo.data.Session
import io.github.samihalonen68.lampo.data.WearContract
import kotlinx.coroutines.tasks.await

/**
 * Relays the login to the watch (Wear OS Data Layer) so the password never has to be typed
 * on the watch. Logging out removes the session from the watch too.
 * If there is no watch or the Wearable API is missing, the error is ignored silently.
 */
object WearSync {
    private const val TAG = "LampoWear"

    suspend fun sync(context: Context, session: Session) {
        runCatching {
            val client = Wearable.getDataClient(context)
            val token = session.token
            if (token != null) {
                val req = PutDataMapRequest.create(WearContract.SESSION_PATH).apply {
                    dataMap.putString(WearContract.KEY_URL, session.serverUrl)
                    dataMap.putString(WearContract.KEY_TOKEN, token)
                    dataMap.putLong(WearContract.KEY_TS, System.currentTimeMillis())
                }.asPutDataRequest().setUrgent()
                client.putDataItem(req).await()
            } else {
                client.deleteDataItems(Uri.parse("wear://*${WearContract.SESSION_PATH}")).await()
            }
        }.onFailure { Log.i(TAG, "Kellosynkronointi ohitettu: ${it.message}") }
    }
}
