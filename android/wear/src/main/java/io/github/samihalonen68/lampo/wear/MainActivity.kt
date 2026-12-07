package io.github.samihalonen68.lampo.wear

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.wear.compose.foundation.lazy.ScalingLazyColumn
import androidx.wear.compose.foundation.lazy.items
import androidx.wear.compose.foundation.lazy.rememberScalingLazyListState
import androidx.wear.compose.material3.AppScaffold
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.CircularProgressIndicator
import androidx.wear.compose.material3.FilledTonalButton
import androidx.wear.compose.material3.ListHeader
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.ScreenScaffold
import androidx.wear.compose.material3.Text
import androidx.wear.compose.navigation.SwipeDismissableNavHost
import androidx.wear.compose.navigation.composable
import androidx.wear.compose.navigation.rememberSwipeDismissableNavController
import io.github.samihalonen68.lampo.data.Alert
import io.github.samihalonen68.lampo.data.Device
import io.github.samihalonen68.lampo.data.Limits
import io.github.samihalonen68.lampo.data.STATUS_LABELS
import io.github.samihalonen68.lampo.data.Sensor
import io.github.samihalonen68.lampo.data.fmtCents
import io.github.samihalonen68.lampo.data.priceAt
import io.github.samihalonen68.lampo.data.span
import kotlinx.coroutines.delay
import java.time.Instant
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as WearApp
        setContent {
            MaterialTheme {
                AppScaffold { WearRoot(app) }
            }
        }
    }
}

@Composable
private fun WearRoot(app: WearApp) {
    val session by app.repository.session.collectAsStateWithLifecycle()
    val s = session
    when {
        s == null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        s.token == null -> WaitForPhone(app)
        else -> WearNav(app)
    }
}

/** The watch gets the login from the phone's Lampo app over the Data Layer. */
@Composable
private fun WaitForPhone(app: WearApp) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(true) }
    var tried by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { app.pullSessionFromPhone(); busy = false; tried = true }

    Column(
        Modifier.fillMaxSize().padding(horizontal = 24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("Lampo", style = MaterialTheme.typography.titleLarge, color = RoomColor)
        Text(
            if (busy) "Haetaan kirjautumista puhelimelta…" else "Kirjaudu puhelimen Lampo-sovelluksessa",
            style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center,
            modifier = Modifier.padding(vertical = 8.dp),
        )
        if (!busy && tried) {
            FilledTonalButton(onClick = {
                busy = true
                scope.launch { app.pullSessionFromPhone(); busy = false }
            }) { Text("Yritä uudelleen") }
        }
    }
}

@Composable
private fun WearNav(app: WearApp) {
    val vm: WearViewModel = viewModel { WearViewModel(app.repository) }
    val nav = rememberSwipeDismissableNavController()
    SwipeDismissableNavHost(navController = nav, startDestination = "status") {
        composable("status") { StatusScreen(vm, onAlerts = { nav.navigate("alerts") }) }
        composable("alerts") { AlertsScreen(vm) }
    }
}

@Composable
private fun StatusScreen(vm: WearViewModel, onAlerts: () -> Unit) {
    val status by vm.status.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val message by vm.message.collectAsStateWithLifecycle()
    val energy by vm.energy.collectAsStateWithLifecycle()
    val lifecycleOwner = LocalLifecycleOwner.current

    // Refreshes every 30 s while the app is visible (saves battery)
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                vm.loadStatus(); delay(30_000)
            }
        }
    }
    // Electricity consumption changes once a day and spot prices once a day: fetch on open and
    // rarely after that. The "now" price is picked locally from today's prices every minute.
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                vm.loadEnergy(); vm.loadSpot(); delay(10 * 60_000)
            }
        }
    }
    val spot by vm.spot.collectAsStateWithLifecycle()
    var now by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                now = Instant.now(); delay(60_000)
            }
        }
    }

    val listState = rememberScalingLazyListState()
    ScreenScaffold(scrollState = listState) { contentPadding ->
        ScalingLazyColumn(state = listState, contentPadding = contentPadding, modifier = Modifier.fillMaxSize()) {
            val st = status
            message?.let { m -> item { Text(m, color = MaterialTheme.colorScheme.primary, textAlign = TextAlign.Center) } }
            if (st == null) {
                item {
                    if (error != null) Text(error ?: "", color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
                    else CircularProgressIndicator()
                }
                return@ScalingLazyColumn
            }
            st.devices.forEach { d -> deviceItems(d, st.limits, vm) }
            energy?.let { e ->
                item(key = "energy") { BigValue(fmtKwh(e.kwh), "sähkö ${energyDayLabel(e.date)}", EnergyColor) }
            }
            spot?.let { day ->
                item(key = "spot-h") { ListHeader { Text("Pörssisähkö c/kWh") } }
                day.priceAt(now)?.let { p ->
                    item(key = "spot-now") { BigValue(fmtCents(p.price), "nyt ${p.span()}", RoomColor) }
                }
                item(key = "spot-avg") { SpotRow("Keskihinta", fmtCents(day.avg), null) }
                item(key = "spot-min") { SpotRow("Halvin", fmtCents(day.min.price), day.min.span()) }
                item(key = "spot-max") { SpotRow("Kallein", fmtCents(day.max.price), day.max.span()) }
            }
            if (st.sensors.isNotEmpty()) {
                item { ListHeader { Text("Anturit") } }
                items(st.sensors, key = { "wh-" + it.id }) { SensorRow(it) }
            }
            item {
                Button(onClick = onAlerts, modifier = Modifier.fillMaxWidth()) {
                    Text(if (st.unacknowledgedAlerts > 0) "Hälytykset (${st.unacknowledgedAlerts})" else "Hälytykset")
                }
            }
            item {
                FilledTonalButton(onClick = vm::refreshNow, enabled = !refreshing, modifier = Modifier.fillMaxWidth()) {
                    Text(if (refreshing) "Päivitetään…" else "Päivitä")
                }
            }
        }
    }
}

private fun androidx.wear.compose.foundation.lazy.ScalingLazyListScope.deviceItems(d: Device, limits: Limits, vm: WearViewModel) {
    item {
        ListHeader {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(d.name)
                Text(
                    "${STATUS_LABELS[d.operationStatus] ?: d.operationStatus ?: "–"} · ${fmtTime(d.ts)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
    d.zones.forEach { z ->
        item { BigValue(fmtTemp(z.roomTemp), "huone", RoomColor) }
        item {
            WearStepper(z.targetTemp, 0.5, limits.zoneMin, limits.zoneMax, 1, d.power == true) { t ->
                vm.setZone(d, z.index, t)
            }
        }
    }
    item { BigValue(fmtTemp(d.tankTemp), "käyttövesi", WaterColor) }
    item {
        WearStepper(d.tankTarget, 1.0, limits.tankMin, limits.tankMax, 0, true) { t -> vm.setTank(d, t) }
    }
    d.outdoorTemp?.let { t -> item { BigValue(fmtTemp(t), "ulkona", OutdoorColor) } }
}

@Composable
private fun BigValue(value: String, caption: String, color: Color) {
    Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.fillMaxWidth()) {
        Text(value, style = MaterialTheme.typography.displaySmall, color = color, maxLines = 1)
        Text(caption, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun SpotRow(label: String, value: String, time: String?) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            time?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        Text(value, style = MaterialTheme.typography.titleMedium, color = EnergyColor)
    }
}

@Composable
private fun SensorRow(s: Sensor) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(s.name, style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
            if (s.lowBattery) Text("paristo", style = MaterialTheme.typography.labelSmall, color = WarningColor)
        }
        s.channels.forEach { c ->
            Row {
                Text(c.label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f),
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("%.1f %s".format(java.util.Locale.forLanguageTag("fi-FI"), c.value, c.unit),
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (c.unit == "%") WaterColor else RoomColor)
            }
        }
    }
}

@Composable
private fun AlertsScreen(vm: WearViewModel) {
    val alerts by vm.alerts.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { vm.loadAlerts() }
    val listState = rememberScalingLazyListState()
    ScreenScaffold(scrollState = listState) { contentPadding ->
        ScalingLazyColumn(state = listState, contentPadding = contentPadding, modifier = Modifier.fillMaxSize()) {
            item { ListHeader { Text("Hälytykset") } }
            if (alerts.isEmpty()) item { Text("Ei hälytyksiä", color = MaterialTheme.colorScheme.onSurfaceVariant) }
            items(alerts, key = { it.id }) { AlertRow(it) }
            if (alerts.any { !it.acknowledged }) {
                item {
                    FilledTonalButton(onClick = vm::acknowledgeAll, modifier = Modifier.fillMaxWidth()) {
                        Text("Kuittaa kaikki")
                    }
                }
            }
        }
    }
}

@Composable
private fun AlertRow(a: Alert) {
    val color = when (a.severity) {
        "critical" -> MaterialTheme.colorScheme.error
        "warning" -> WarningColor
        else -> MaterialTheme.colorScheme.primary
    }
    Column(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp)) {
        Text(a.ruleName, style = MaterialTheme.typography.titleSmall, color = color)
        Text(a.message, style = MaterialTheme.typography.bodySmall, maxLines = 3)
        Text(
            fmtTime(a.tsTriggered) + if (a.active) " · aktiivinen" else "",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
