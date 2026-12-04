package io.github.samihalonen68.lampo.wear

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.FilledTonalIconButton
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.Text
import kotlinx.coroutines.delay
import kotlin.math.abs
import kotlin.math.round

private enum class StepState { Idle, Editing, Confirming }

/**
 * Set-point stepper for the watch. As on the phone: the value is sent after 1.5 s without
 * presses, and "odottaa vahvistusta…" (waiting for confirmation) is shown until the server
 * reports the new value (at most 90 s).
 */
@Composable
fun WearStepper(
    serverValue: Double?,
    step: Double,
    min: Double,
    max: Double,
    digits: Int,
    enabled: Boolean,
    onCommit: suspend (Double) -> Boolean,
) {
    var local by remember { mutableStateOf(serverValue) }
    var state by remember { mutableStateOf(StepState.Idle) }
    var edits by remember { mutableIntStateOf(0) }
    val currentServer by rememberUpdatedState(serverValue)

    LaunchedEffect(serverValue) {
        val l = local
        if (state == StepState.Idle) local = serverValue
        else if (state == StepState.Confirming && serverValue != null && l != null && abs(serverValue - l) < 0.01) {
            state = StepState.Idle
        }
    }

    LaunchedEffect(edits) {
        if (edits == 0) return@LaunchedEffect
        delay(1500)
        val v = local ?: return@LaunchedEffect
        state = StepState.Confirming
        if (!onCommit(v)) {
            state = StepState.Idle
            local = currentServer
            return@LaunchedEffect
        }
        delay(90_000)
        if (state == StepState.Confirming) {
            state = StepState.Idle
            local = currentServer
        }
    }

    fun bump(dir: Int) {
        val base = local ?: min
        local = (round((base + dir * step) / step) * step).coerceIn(min, max)
        state = StepState.Editing
        edits++
    }

    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilledTonalIconButton(onClick = { bump(-1) }, enabled = enabled && (local ?: min) > min) { Text("−") }
            Text(fmtTemp(local, digits), style = MaterialTheme.typography.titleLarge, maxLines = 1)
            FilledTonalIconButton(onClick = { bump(1) }, enabled = enabled && (local ?: max) < max) { Text("+") }
        }
        Text(
            when (state) {
                StepState.Idle -> "tavoite"
                StepState.Editing -> "säädetään…"
                StepState.Confirming -> "odottaa vahvistusta…"
            },
            style = MaterialTheme.typography.labelSmall,
            color = if (state == StepState.Idle) MaterialTheme.colorScheme.onSurfaceVariant
            else MaterialTheme.colorScheme.primary,
            modifier = Modifier.padding(top = 2.dp),
        )
    }
}
