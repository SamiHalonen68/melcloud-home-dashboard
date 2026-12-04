package io.github.samihalonen68.lampo.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.samihalonen68.lampo.data.Alert
import io.github.samihalonen68.lampo.data.AckBody
import io.github.samihalonen68.lampo.data.Device
import io.github.samihalonen68.lampo.data.EnabledBody
import io.github.samihalonen68.lampo.data.LampoApi
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.SessionExpiredException
import io.github.samihalonen68.lampo.data.Status
import io.github.samihalonen68.lampo.data.TempBody
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class StatusUi(val status: Status? = null, val error: String? = null)
data class AlertsUi(val alerts: List<Alert> = emptyList(), val loading: Boolean = false, val error: String? = null)

class StatusViewModel(private val repo: LampoRepository) : ViewModel() {
    private val _status = MutableStateFlow(StatusUi())
    val status = _status.asStateFlow()

    private val _alerts = MutableStateFlow(AlertsUi())
    val alerts = _alerts.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val messages = _messages.asSharedFlow()

    private val _refreshing = MutableStateFlow(false)
    val refreshing = _refreshing.asStateFlow()

    /** Asks the server to fetch the state from MELCloud and the sensors right away (bypassing the cache). */
    fun refreshNow() {
        if (_refreshing.value) return
        viewModelScope.launch {
            _refreshing.value = true
            try {
                val ok = repo.call { refresh() }.ok
                loadStatus()
                _messages.tryEmit(if (ok) "Päivitetty" else "MELCloud-haku epäonnistui, näytetään viimeisin tieto")
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _messages.tryEmit("Virhe: ${e.message}")
            } finally {
                _refreshing.value = false
            }
        }
    }

    suspend fun loadStatus() {
        try {
            val s = repo.call { status() }
            _status.value = StatusUi(status = s)
        } catch (_: SessionExpiredException) {
        } catch (e: Exception) {
            _status.update { it.copy(error = e.message) }
        }
    }

    fun loadAlerts() {
        viewModelScope.launch {
            _alerts.update { it.copy(loading = true) }
            try {
                _alerts.value = AlertsUi(alerts = repo.call { alerts(limit = 100) })
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _alerts.update { it.copy(loading = false, error = e.message) }
            }
        }
    }

    fun acknowledgeAll() {
        viewModelScope.launch {
            try {
                val n = repo.call { acknowledge(AckBody(ids = null)) }.acknowledged
                _messages.tryEmit(if (n > 0) "Kuitattu $n hälytystä" else "Ei kuitattavaa")
                loadAlerts()
                loadStatus()
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _messages.tryEmit("Virhe: ${e.message}")
            }
        }
    }

    /** Re-registers the token (just in case) and asks the server to send a test notification. */
    fun sendTestNotification(register: suspend () -> Boolean) {
        viewModelScope.launch {
            try {
                if (!register()) {
                    _messages.tryEmit("Push ei käytössä tässä laitteessa (FCM-rekisteröinti epäonnistui)")
                    return@launch
                }
                val r = repo.call { pushTest() }
                _messages.tryEmit(
                    if (r.ok) "Testi-ilmoitus lähetetty (${r.sent} laitteeseen)"
                    else "Ei lähetetty: ${r.gone} vanhentunutta, ${r.error} virhettä"
                )
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _messages.tryEmit("Virhe: ${e.message}")
            }
        }
    }

    /** Returns true if the server accepted the command. */
    private suspend fun command(okMessage: String? = null, block: suspend LampoApi.() -> Any): Boolean = try {
        repo.call(block)
        okMessage?.let { _messages.tryEmit(it) }
        // MELCloud updates with a delay; the server re-fetches the state after 15 and 45 s
        viewModelScope.launch {
            delay(17_000); loadStatus()
            delay(30_000); loadStatus()
        }
        true
    } catch (_: SessionExpiredException) {
        false
    } catch (e: Exception) {
        _messages.tryEmit("Virhe: ${e.message}")
        false
    }

    suspend fun setZone(d: Device, zone: Int, t: Double) =
        command { setZoneTarget(d.deviceId, zone, TempBody(t)) }

    suspend fun setTank(d: Device, t: Double) =
        command { setTankTarget(d.deviceId, TempBody(t)) }

    fun setForcedHotWater(d: Device, enabled: Boolean) {
        viewModelScope.launch {
            command(if (enabled) "Pakotettu käyttövesi käynnistetty" else "Pakotettu käyttövesi pois") {
                setForcedHotWater(d.deviceId, EnabledBody(enabled))
            }
        }
    }

    fun setPower(d: Device, on: Boolean) {
        viewModelScope.launch {
            command(if (on) "Lämpöpumppu käynnistetään" else "Lämpöpumppu sammutetaan") {
                setPower(d.deviceId, EnabledBody(on))
            }
        }
    }
}
