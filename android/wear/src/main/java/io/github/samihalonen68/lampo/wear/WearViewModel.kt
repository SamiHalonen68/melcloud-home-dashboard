package io.github.samihalonen68.lampo.wear

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.samihalonen68.lampo.data.Alert
import io.github.samihalonen68.lampo.data.AckBody
import io.github.samihalonen68.lampo.data.Device
import io.github.samihalonen68.lampo.data.EnergyDay
import io.github.samihalonen68.lampo.data.LampoApi
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.SessionExpiredException
import io.github.samihalonen68.lampo.data.SpotDay
import io.github.samihalonen68.lampo.data.today
import io.github.samihalonen68.lampo.data.Status
import io.github.samihalonen68.lampo.data.TempBody
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class WearViewModel(private val repo: LampoRepository) : ViewModel() {
    private val _status = MutableStateFlow<Status?>(null)
    val status = _status.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error = _error.asStateFlow()

    private val _alerts = MutableStateFlow<List<Alert>>(emptyList())
    val alerts = _alerts.asStateFlow()

    private val _refreshing = MutableStateFlow(false)
    val refreshing = _refreshing.asStateFlow()

    /** Short message (the watch has no snackbar); disappears after a few seconds. */
    private val _message = MutableStateFlow<String?>(null)
    val message = _message.asStateFlow()
    private var messageJob: Job? = null

    private fun flash(text: String) {
        _message.value = text
        messageJob?.cancel()
        messageJob = viewModelScope.launch { delay(4000); _message.value = null }
    }

    /** Latest day's electricity consumption (Oma Helen); null if disabled or no data yet. */
    private val _energy = MutableStateFlow<EnergyDay?>(null)
    val energy = _energy.asStateFlow()

    suspend fun loadEnergy() {
        try {
            val d = repo.call { energyDaily(days = 2) }
            _energy.value = if (d.enabled) d.days.lastOrNull() else null
        } catch (_: Exception) {
            // not critical: keep showing the previous value
        }
    }

    /** Today's spot prices; null if disabled or not available. */
    private val _spot = MutableStateFlow<SpotDay?>(null)
    val spot = _spot.asStateFlow()

    suspend fun loadSpot() {
        try {
            val s = repo.call { spotPrices(days = 1) }
            _spot.value = if (s.enabled) s.today() else null
        } catch (_: Exception) {
            // not critical: keep showing the previous value
        }
    }

    suspend fun loadStatus() {
        try {
            _status.value = repo.call { status() }
            _error.value = null
        } catch (_: SessionExpiredException) {
        } catch (e: Exception) {
            _error.value = e.message
        }
    }

    fun refreshNow() {
        if (_refreshing.value) return
        viewModelScope.launch {
            _refreshing.value = true
            try {
                val ok = repo.call { refresh() }.ok
                loadStatus()
                loadEnergy()
                loadSpot()
                flash(if (ok) "Päivitetty" else "MELCloud-haku epäonnistui")
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                flash("Virhe: ${e.message}")
            } finally {
                _refreshing.value = false
            }
        }
    }

    fun loadAlerts() {
        viewModelScope.launch {
            try {
                _alerts.value = repo.call { alerts(limit = 30) }
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                flash("Virhe: ${e.message}")
            }
        }
    }

    fun acknowledgeAll() {
        viewModelScope.launch {
            try {
                repo.call { acknowledge(AckBody(ids = null)) }
                flash("Kuitattu")
                loadAlerts()
                loadStatus()
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                flash("Virhe: ${e.message}")
            }
        }
    }

    private suspend fun command(block: suspend LampoApi.() -> Any): Boolean = try {
        repo.call(block)
        // MELCloud updates with a delay; the server re-fetches the state after 15 and 45 s
        viewModelScope.launch { delay(17_000); loadStatus(); delay(30_000); loadStatus() }
        true
    } catch (_: SessionExpiredException) {
        false
    } catch (e: Exception) {
        flash("Virhe: ${e.message}")
        false
    }

    suspend fun setZone(d: Device, zone: Int, t: Double) = command { setZoneTarget(d.deviceId, zone, TempBody(t)) }
    suspend fun setTank(d: Device, t: Double) = command { setTankTarget(d.deviceId, TempBody(t)) }
}
