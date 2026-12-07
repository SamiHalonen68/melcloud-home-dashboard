package io.github.samihalonen68.lampo.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.samihalonen68.lampo.data.EnergyDaily
import kotlinx.coroutines.delay
import java.time.Instant
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow

private val FI = Locale.forLanguageTag("fi-FI")
private val DAY_SHORT = DateTimeFormatter.ofPattern("EEE d.M.", FI)
private val DAY_AXIS = DateTimeFormatter.ofPattern("d.M.", FI)
private val RANGES = listOf(7 to "7 vrk", 30 to "30 vrk", 90 to "90 vrk")
private val CHART_PAD_L = 36.dp      // room for the y-axis values

/** One chart day; kwh == null = no reading (empty slot). */
private data class ChartDay(val date: LocalDate, val kwh: Double?, val temperature: Double?)

private fun fmtKwh(v: Double?, digits: Int = 1): String =
    if (v == null) "–" else "%,.${digits}f".format(FI, v)

/** All days of the range, including those without a reading. */
private fun chartDays(d: EnergyDaily): List<ChartDay> {
    val byDate = d.days.associateBy { it.date }
    val start = LocalDate.parse(d.start)
    val end = LocalDate.parse(d.end)
    return generateSequence(start) { it.plusDays(1) }.takeWhile { !it.isAfter(end) }
        .map { day -> byDate[day.toString()].let { ChartDay(day, it?.kwh, it?.temperature) } }
        .toList()
}

@Composable
fun EnergyScreen(vm: EnergyViewModel, ui: EnergyUi, contentPadding: PaddingValues) {
    LaunchedEffect(Unit) { vm.load() }
    // Moves the spot chart's "now" marker every minute and reloads the prices every 15 min
    var now by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(Unit) {
        var ticks = 0
        while (true) {
            delay(60_000)
            now = Instant.now()
            if (++ticks % 15 == 0) vm.loadSpot()
        }
    }
    val data = ui.data
    val days = remember(data) { data?.let(::chartDays) ?: emptyList() }
    val measured = data?.days ?: emptyList()

    LazyColumn(
        contentPadding = PaddingValues(
            start = 16.dp, end = 16.dp,
            top = contentPadding.calculateTopPadding() + 8.dp,
            bottom = contentPadding.calculateBottomPadding() + 16.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ui.spotError?.let { item { Text("Pörssihinnat: $it", color = MaterialTheme.colorScheme.error) } }
        ui.spot?.takeIf { it.enabled }?.let { spot ->
            item(key = "spot") { SpotCard(spot, ui.spotDay, vm::selectSpotDay, now) }
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Sähkönkulutus", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
                if (data?.enabled == true) {
                    OutlinedButton(onClick = vm::refresh, enabled = !ui.refreshing) {
                        Text(if (ui.refreshing) "Haetaan…" else "Päivitä")
                    }
                }
            }
            if (ui.loading || ui.refreshing) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 8.dp))
        }
        ui.error?.let { item { Text(it, color = MaterialTheme.colorScheme.error) } }

        when {
            data == null -> {}
            !data.enabled -> item {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Helen-yhteyttä ei ole määritetty", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Lisää palvelimen asetuksiin Oma Helenin tunnukset (HELEN_USERNAME ja HELEN_PASSWORD) " +
                                "ja käynnistä palvelu uudelleen.",
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            else -> {
                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        RANGES.forEach { (d, label) ->
                            FilterChip(selected = ui.days == d, onClick = { vm.load(d) }, label = { Text(label) })
                        }
                    }
                }
                data.lastError?.let { err ->
                    item { Text("Helen-haku epäonnistui: $err", color = WarningColor) }
                }
                item {
                    val average = if (measured.isNotEmpty()) data.totalKwh / measured.size else null
                    val latest = measured.lastOrNull()
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StatCard("Yhteensä", fmtKwh(data.totalKwh, 0), "kWh", Modifier.weight(1f),
                            if (measured.size < days.size && measured.isNotEmpty()) "${measured.size} pv lukemat" else "${ui.days} vrk")
                        StatCard("Keskimäärin", fmtKwh(average), "kWh/vrk", Modifier.weight(1f))
                        StatCard("Viimeisin", fmtKwh(latest?.kwh), "kWh", Modifier.weight(1f),
                            latest?.let { LocalDate.parse(it.date).format(DAY_SHORT) })
                    }
                }
                item {
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("Kulutus päivittäin (kWh)", style = MaterialTheme.typography.titleMedium)
                            if (measured.isEmpty()) {
                                Text("Ei vielä kulutusdataa. Helen julkaisee lukemat noin vuorokauden viiveellä.",
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                            } else {
                                DailyBarChart(days)
                            }
                            Text(
                                "Lähde: Oma Helen" + (data.lastFetch?.let { " · haettu ${fmtTime(it)}" } ?: ""),
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
                if (measured.isNotEmpty()) {
                    item { Text("Päivät", style = MaterialTheme.typography.titleMedium) }
                    items(measured.reversed(), key = { it.date }) { d ->
                        Column {
                            Row(Modifier.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                                Text(LocalDate.parse(d.date).format(DAY_SHORT), modifier = Modifier.weight(1f))
                                d.temperature?.let {
                                    Text(fmtTemp(it), color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.padding(end = 16.dp))
                                }
                                Text("${fmtKwh(d.kwh, 2)} kWh", style = MaterialTheme.typography.bodyLarge)
                            }
                            HorizontalDivider()
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun StatCard(label: String, value: String, unit: String, modifier: Modifier, note: String? = null) {
    Card(modifier) {
        Column(Modifier.padding(12.dp)) {
            Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.headlineSmall, maxLines = 1, softWrap = false)
            Text(unit, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            note?.let {
                Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1, softWrap = false)
            }
        }
    }
}

private fun niceStep(raw: Double): Double {
    val p = 10.0.pow(floor(log10(raw)))
    val n = raw / p
    return (if (n <= 1) 1.0 else if (n <= 2) 2.0 else if (n <= 5) 5.0 else 10.0) * p
}

/**
 * Bar chart: bars at most 24 dp, rounded top and square base, at least a 2 dp gap.
 * Tap or drag to select a day; the selected day's details are shown above the chart.
 */
@Composable
private fun DailyBarChart(days: List<ChartDay>) {
    val barColor = if (isSystemInDarkTheme()) EnergyColorDark else EnergyColorLight
    val gridColor = MaterialTheme.colorScheme.outlineVariant
    val labelColor = MaterialTheme.colorScheme.onSurfaceVariant
    val measurer = rememberTextMeasurer()
    val labelStyle = TextStyle(fontSize = 11.sp, color = labelColor)
    var selected by remember(days) { mutableStateOf(days.indexOfLast { it.kwh != null }.takeIf { it >= 0 }) }

    val maxKwh = days.maxOf { it.kwh ?: 0.0 }
    val step = niceStep((if (maxKwh > 0) maxKwh else 1.0) / 4)
    val yMax = ceil((if (maxKwh > 0) maxKwh else 1.0) / step) * step

    // Selected day's details (replaces a hover tooltip on touch screens)
    val sel = selected?.let { days.getOrNull(it) }
    Text(
        if (sel == null) " " else buildString {
            append(sel.date.format(DAY_SHORT))
            append(" · ")
            append(if (sel.kwh != null) "${fmtKwh(sel.kwh)} kWh" else "ei lukemaa")
            sel.temperature?.let { append(" · ulkona ${fmtTemp(it)}") }
        },
        style = MaterialTheme.typography.bodyMedium,
    )

    val summary = "Pylväskaavio, ${days.size} päivää, suurin ${fmtKwh(maxKwh)} kWh"
    Canvas(
        Modifier
            .fillMaxWidth()
            .height(220.dp)
            .semantics { contentDescription = summary }
            .pointerInput(days) {
                detectTapGestures { pos -> selected = indexAt(pos.x, size.width.toFloat(), CHART_PAD_L.toPx(), days.size) }
            }
            .pointerInput(days) {
                detectHorizontalDragGestures { change, _ ->
                    selected = indexAt(change.position.x, size.width.toFloat(), CHART_PAD_L.toPx(), days.size)
                }
            },
    ) {
        val padL = CHART_PAD_L.toPx()
        val padB = 22.dp.toPx()
        val padT = 6.dp.toPx()
        val plotW = size.width - padL
        val plotH = size.height - padB - padT
        val slot = plotW / days.size
        val barW = (slot - 2.dp.toPx()).coerceIn(2.dp.toPx(), 24.dp.toPx())
        val r = 4.dp.toPx()
        fun y(v: Double) = padT + (1 - (v / yMax).toFloat()) * plotH

        // Horizontal grid lines and y-axis values
        var v = 0.0
        while (v <= yMax + 1e-9) {
            val yy = y(v)
            drawLine(gridColor, Offset(padL, yy), Offset(size.width, yy), strokeWidth = 1.dp.toPx())
            val t = measurer.measure("%.0f".format(FI, v), labelStyle)
            drawText(t, topLeft = Offset(padL - 6.dp.toPx() - t.size.width, yy - t.size.height / 2))
            v += step
        }

        // Evenly spaced dates starting from the first day (about every 56 dp)
        val every = maxOf(1, ceil(days.size / maxOf(2.0, floor(plotW / 56.dp.toPx().toDouble()))).toInt())
        for (i in days.indices step every) {
            val t = measurer.measure(days[i].date.format(DAY_AXIS), labelStyle.copy(textAlign = TextAlign.Center))
            val cx = padL + slot * i + slot / 2
            drawText(t, topLeft = Offset((cx - t.size.width / 2).coerceIn(0f, size.width - t.size.width),
                size.height - t.size.height))
        }

        // Bars: unselected ones are dimmed while a day is selected
        days.forEachIndexed { i, d ->
            val kwh = d.kwh ?: return@forEachIndexed
            if (kwh <= 0) return@forEachIndexed
            val x0 = padL + slot * i + (slot - barW) / 2
            val top = y(kwh)
            val bottom = y(0.0)
            val rr = minOf(r, barW / 2, bottom - top)
            val path = Path().apply {
                addRoundRect(
                    RoundRect(
                        left = x0, top = top, right = x0 + barW, bottom = bottom,
                        topLeftCornerRadius = CornerRadius(rr), topRightCornerRadius = CornerRadius(rr),
                        bottomLeftCornerRadius = CornerRadius.Zero, bottomRightCornerRadius = CornerRadius.Zero,
                    ),
                )
            }
            drawPath(path, if (selected == null || selected == i) barColor else barColor.copy(alpha = 0.55f))
        }

        // Marker for the selected day on the baseline (visible for a missing day too)
        selected?.let { i ->
            val cx = padL + slot * i + slot / 2
            drawRect(labelColor, topLeft = Offset(cx - barW / 2, y(0.0) + 1.dp.toPx()),
                size = Size(barW, 2.dp.toPx()))
        }
    }
}

/** The day under the touch point: x in chart coordinates, padL = left margin (y-axis values). */
private fun indexAt(x: Float, width: Float, padL: Float, n: Int): Int =
    (((x - padL) / (width - padL)) * n).toInt().coerceIn(0, n - 1)
