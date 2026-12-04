package io.github.samihalonen68.lampo.wear

import com.google.android.gms.wearable.DataEvent
import com.google.android.gms.wearable.DataEventBuffer
import com.google.android.gms.wearable.DataMapItem
import com.google.android.gms.wearable.WearableListenerService
import io.github.samihalonen68.lampo.data.WearContract
import kotlinx.coroutines.runBlocking

/** The phone logged in or out: update the watch's session. */
class SessionListenerService : WearableListenerService() {
    override fun onDataChanged(events: DataEventBuffer) {
        val app = application as WearApp
        events.forEach { ev ->
            if (ev.dataItem.uri.path != WearContract.SESSION_PATH) return@forEach
            // The service runs on a background thread; saving is quick, so wait for it to finish
            runBlocking {
                when (ev.type) {
                    DataEvent.TYPE_CHANGED -> {
                        val map = DataMapItem.fromDataItem(ev.dataItem).dataMap
                        val url = map.getString(WearContract.KEY_URL)
                        val token = map.getString(WearContract.KEY_TOKEN)
                        if (url != null && token != null) app.repository.adoptSession(url, token)
                    }
                    DataEvent.TYPE_DELETED -> app.repository.logout()
                }
            }
        }
    }
}
