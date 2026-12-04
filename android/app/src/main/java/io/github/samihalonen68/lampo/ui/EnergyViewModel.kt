package io.github.samihalonen68.lampo.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import io.github.samihalonen68.lampo.data.EnergyDaily
import io.github.samihalonen68.lampo.data.LampoRepository
import io.github.samihalonen68.lampo.data.SessionExpiredException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class EnergyUi(
    val data: EnergyDaily? = null,
    val days: Int = 30,
    val loading: Boolean = false,
    val refreshing: Boolean = false,
    val error: String? = null,
)

/** Electricity consumption (Oma Helen) from the server: GET /api/energy/daily, POST /api/energy/refresh. */
class EnergyViewModel(private val repo: LampoRepository) : ViewModel() {
    private val _ui = MutableStateFlow(EnergyUi())
    val ui = _ui.asStateFlow()

    fun load(days: Int = _ui.value.days) {
        viewModelScope.launch {
            _ui.update { it.copy(days = days, loading = true) }
            try {
                val d = repo.call { energyDaily(days) }
                _ui.update { it.copy(data = d, loading = false, error = null) }
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _ui.update { it.copy(loading = false, error = e.message) }
            }
        }
    }

    /** Asks the server to fetch consumption from Oma Helen right away (the login takes a moment). */
    fun refresh() {
        if (_ui.value.refreshing) return
        viewModelScope.launch {
            _ui.update { it.copy(refreshing = true) }
            try {
                repo.call { energyRefresh() }      // a failure shows up in the data's last_error field
            } catch (_: SessionExpiredException) {
            } catch (e: Exception) {
                _ui.update { it.copy(error = e.message) }
            } finally {
                _ui.update { it.copy(refreshing = false) }
            }
            load()
        }
    }
}
