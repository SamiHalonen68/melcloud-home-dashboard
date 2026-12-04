package io.github.samihalonen68.lampo.wear

import android.app.Application
import android.util.Log
import com.google.android.gms.wearable.DataMapItem
import com.google.android.gms.wearable.Wearable
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.SessionStore
import io.github.samihalonen68.lampo.data.WearContract
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.tasks.await

class WearApp : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    lateinit var repository: LampoRepository
        private set

    override fun onCreate() {
        super.onCreate()
        repository = LampoRepository(SessionStore(this), appScope)
    }

    /**
     * Fetches the session published by the phone from the Data Layer (e.g. when the watch app
     * was installed after logging in on the phone). Returns true if a session was found.
     */
    suspend fun pullSessionFromPhone(): Boolean = runCatching {
        val items = Wearable.getDataClient(this).dataItems.await()
        try {
            val item = items.firstOrNull { it.uri.path == WearContract.SESSION_PATH } ?: return@runCatching false
            val map = DataMapItem.fromDataItem(item).dataMap
            val url = map.getString(WearContract.KEY_URL) ?: return@runCatching false
            val token = map.getString(WearContract.KEY_TOKEN) ?: return@runCatching false
            repository.adoptSession(url, token)
            true
        } finally {
            items.release()
        }
    }.onFailure { Log.w("LampoWear", "Fetching the session from the phone failed", it) }.getOrDefault(false)
}
