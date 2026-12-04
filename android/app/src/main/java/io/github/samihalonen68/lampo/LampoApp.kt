package io.github.samihalonen68.lampo

import android.app.Application
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.SessionStore
import io.github.samihalonen68.lampo.push.Notifications
import io.github.samihalonen68.lampo.push.WearSync
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.launch

class LampoApp : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    lateinit var repository: LampoRepository
        private set

    override fun onCreate() {
        super.onCreate()
        repository = LampoRepository(SessionStore(this), appScope)
        Notifications.createChannels(this)
        // Login and logout are relayed to the Galaxy Watch
        appScope.launch {
            repository.session.filterNotNull().distinctUntilChanged().collect { WearSync.sync(this@LampoApp, it) }
        }
    }
}
