package io.github.samihalonen68.lampo.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.samihalonen68.lampo.data.Alert

@Composable
fun AlertsScreen(ui: AlertsUi, vm: StatusViewModel, contentPadding: PaddingValues, onTestNotification: () -> Unit) {
    LaunchedEffect(Unit) { vm.loadAlerts() }
    LazyColumn(
        contentPadding = PaddingValues(
            start = 16.dp, end = 16.dp,
            top = contentPadding.calculateTopPadding() + 8.dp,
            bottom = contentPadding.calculateBottomPadding() + 16.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Hälytykset", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
                OutlinedButton(onClick = vm::loadAlerts) { Text("Päivitä") }
                OutlinedButton(onClick = vm::acknowledgeAll, modifier = Modifier.padding(start = 8.dp)) { Text("Kuittaa kaikki") }
            }
            if (ui.loading) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 8.dp))
            TextButton(onClick = onTestNotification, modifier = Modifier.padding(top = 4.dp)) {
                Text("Lähetä testi-ilmoitus tähän puhelimeen")
            }
        }
        ui.error?.let { item { Text(it, color = MaterialTheme.colorScheme.error) } }
        if (!ui.loading && ui.alerts.isEmpty() && ui.error == null) {
            item { Text("Ei hälytyksiä.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(ui.alerts, key = { it.id }) { AlertCard(it) }
    }
}

@Composable
private fun AlertCard(a: Alert) {
    val color = when (a.severity) {
        "critical" -> CriticalColor
        "warning" -> WarningColor
        else -> MaterialTheme.colorScheme.secondary
    }
    Card(
        Modifier.fillMaxWidth(),
        colors = if (a.acknowledged) CardDefaults.cardColors()
        else CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(a.ruleName, style = MaterialTheme.typography.titleSmall, color = color, modifier = Modifier.weight(1f))
                Text(
                    when {
                        a.active -> "aktiivinen"
                        a.tsResolved != null -> "päättynyt"
                        else -> ""
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = if (a.active) color else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(a.message, style = MaterialTheme.typography.bodyMedium)
            Text(
                fmtTime(a.tsTriggered) + (a.tsResolved?.let { " – ${fmtTime(it)}" } ?: "") +
                    if (!a.acknowledged) " · kuittaamaton" else "",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}
