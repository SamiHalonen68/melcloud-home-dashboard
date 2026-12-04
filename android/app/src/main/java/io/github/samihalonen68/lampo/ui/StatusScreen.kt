package io.github.samihalonen68.lampo.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import io.github.samihalonen68.lampo.data.Device
import io.github.samihalonen68.lampo.data.Limits
import io.github.samihalonen68.lampo.data.STATUS_LABELS
import io.github.samihalonen68.lampo.data.Sensor

@Composable
fun StatusScreen(ui: StatusUi, vm: StatusViewModel, contentPadding: PaddingValues) {
    val status = ui.status
    if (status == null) {
        Column(Modifier.fillMaxSize().padding(contentPadding), verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally) {
            if (ui.error != null) Text(ui.error, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(24.dp))
            else CircularProgressIndicator()
        }
        return
    }
    LazyColumn(
        contentPadding = PaddingValues(
            start = 16.dp, end = 16.dp,
            top = contentPadding.calculateTopPadding() + 8.dp,
            bottom = contentPadding.calculateBottomPadding() + 16.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        status.lastError?.let { err ->
            item { Banner("MELCloud-yhteysongelma: $err", WarningColor) }
        }
        ui.error?.let { err -> item { Banner(err, MaterialTheme.colorScheme.error) } }
        if (status.devices.isEmpty()) {
            item { Text("Laitteita ei ole vielä haettu.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(status.devices, key = { it.deviceId }) { d -> DeviceSection(d, status.limits, vm) }
        if (status.sensors.isNotEmpty()) {
            item { Text("Anturit", style = MaterialTheme.typography.headlineSmall) }
            status.sensorError?.let { err -> item { Banner("Anturien haku epäonnistui: $err", WarningColor) } }
            items(status.sensors, key = { "wh-" + it.id }) { SensorCard(it) }
        }
    }
}

/**
 * Measured value and set point side by side in two equal columns; the buttons sit under
 * the set point (see TempStepper), so both fit on narrow screens too.
 */
@Composable
private fun ValueAndStepper(value: String, caption: String, color: Color, stepper: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(value, style = MaterialTheme.typography.headlineLarge, color = color, maxLines = 1, softWrap = false)
            Text(caption, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Box(Modifier.weight(1f), contentAlignment = Alignment.TopCenter) { stepper() }
    }
}

@Composable
private fun SensorCard(s: Sensor) {
    Card(Modifier.fillMaxWidth().alpha(if (s.stale) 0.6f else 1f)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(s.name, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                if (s.lowBattery) Text("paristo vähissä", style = MaterialTheme.typography.labelSmall, color = WarningColor)
                if (s.stale) Text(
                    "  ei tuoretta dataa", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            s.channels.forEach { c ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(c.label, modifier = Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        "%.1f %s".format(java.util.Locale.forLanguageTag("fi-FI"), c.value, c.unit),
                        style = MaterialTheme.typography.titleLarge,
                        color = if (c.unit == "%") WaterColor else RoomColor,
                    )
                }
            }
            Text("mitattu ${fmtTime(s.ts)}", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun Banner(text: String, color: Color) {
    Card(Modifier.fillMaxWidth()) { Text(text, color = color, modifier = Modifier.padding(12.dp)) }
}

@Composable
private fun DeviceSection(d: Device, limits: Limits, vm: StatusViewModel) {
    var confirmPower by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(d.name, style = MaterialTheme.typography.headlineSmall)
                val stale = (d.dataAgeS ?: 0) > 300
                Text(
                    "${STATUS_LABELS[d.operationStatus] ?: d.operationStatus ?: "–"} · päivitetty ${fmtTime(d.ts)}" +
                        if (stale) " (vanhaa dataa)" else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (stale) WarningColor else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            when {
                // Switching off is blocked by the server: show only the state, no button
                d.power == true && !limits.allowPowerOff -> Text(
                    "Virta päällä", style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                d.power == true -> OutlinedButton(onClick = { confirmPower = true }) { Text("Sammuta") }
                else -> Button(onClick = { confirmPower = true }) { Text("Käynnistä") }
            }
        }
        d.errorCode?.let { Banner("Laitevirhe $it", CriticalColor) }

        d.zones.forEach { z ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Vyöhyke ${z.index}", style = MaterialTheme.typography.titleMedium)
                    ValueAndStepper(fmtTemp(z.roomTemp), "huonelämpö", RoomColor) {
                        TempStepper(
                            serverValue = z.targetTemp, step = 0.5, min = limits.zoneMin, max = limits.zoneMax,
                            digits = 1, enabled = d.power == true,
                            onCommit = { t -> vm.setZone(d, z.index, t) },
                        )
                    }
                }
            }
        }

        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Käyttövesi", style = MaterialTheme.typography.titleMedium)
                ValueAndStepper(fmtTemp(d.tankTemp), "varaaja", WaterColor) {
                    TempStepper(
                        serverValue = d.tankTarget, step = 1.0, min = limits.tankMin, max = limits.tankMax,
                        digits = 0, enabled = true,
                        onCommit = { t -> vm.setTank(d, t) },
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Pakotettu käyttöveden lämmitys", Modifier.weight(1f))
                    Switch(checked = d.forcedHotWater == true, onCheckedChange = { vm.setForcedHotWater(d, it) })
                }
            }
        }

        d.outdoorTemp?.let { t ->
            Card(Modifier.fillMaxWidth()) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("Ulkona", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                    Text(fmtTemp(t), style = MaterialTheme.typography.headlineMedium, color = OutdoorColor)
                }
            }
        }
        Spacer(Modifier.padding(4.dp))
    }

    if (confirmPower) {
        val on = d.power != true
        AlertDialog(
            onDismissRequest = { confirmPower = false },
            title = { Text(if (on) "Käynnistetäänkö lämpöpumppu?" else "Sammutetaanko lämpöpumppu?") },
            text = {
                if (!on) Text("Tämä pysäyttää kaikki vyöhykkeet JA käyttöveden lämmityksen.")
            },
            confirmButton = {
                TextButton(onClick = { confirmPower = false; vm.setPower(d, on) }) {
                    Text(if (on) "Käynnistä" else "Sammuta")
                }
            },
            dismissButton = { TextButton(onClick = { confirmPower = false }) { Text("Peruuta") } },
        )
    }
}
