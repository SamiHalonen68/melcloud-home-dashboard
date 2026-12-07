package io.github.samihalonen68.lampo.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.samihalonen68.lampo.data.HELSINKI
import io.github.samihalonen68.lampo.data.SPOT_SOURCES
import io.github.samihalonen68.lampo.data.SpotDay
import io.github.samihalonen68.lampo.data.SpotPrice
import io.github.samihalonen68.lampo.data.SpotPrices
import io.github.samihalonen68.lampo.data.endInstant
import io.github.samihalonen68.lampo.data.fmtCents
import io.github.samihalonen68.lampo.data.span
import io.github.samihalonen68.lampo.data.startInstant
import java.time.Instant
import java.util.Locale
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow

private val FI = Locale.forLanguageTag("fi-FI")
private val SPOT_PAD_L = 36.dp

/** Spot prices card for the electricity tab: today/tomorrow, key figures and a chart. */
@Composable
fun SpotCard(spot: SpotPrices, selectedDay: Int, onSelectDay: (Int) -> Unit, now: Instant) {
    val day = spot.days.getOrNull(selectedDay)
    val hasTomorrow = spot.days.size > 1
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Pörssisähkö", style = MaterialTheme.typography.titleMedium)
            Text("c/kWh, sis. ALV ${"%.1f".format(FI, spot.vatPct).removeSuffix(",0")} %",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = selectedDay == 0, onClick = { onSelectDay(0) }, label = { Text("Tänään") })
                FilterChip(selected = selectedDay == 1, onClick = { onSelectDay(1) }, enabled = hasTomorrow,
                    label = { Text("Huomenna") })
            }
            spot.lastError?.let { Text("Hintojen haku epäonnistui: $it", color = WarningColor) }

            if (day == null) {
                Text("Ei vielä hintoja.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                val current = spot.current.takeIf { selectedDay == 0 }
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    current?.let { SpotFigure("Nyt", it.price, it.span(), RoomColor, Modifier.weight(1f)) }
                    SpotFigure("Keskihinta", day.avg, null, null, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    SpotFigure("Halvin", day.min.price, day.min.span(), null, Modifier.weight(1f))
                    SpotFigure("Kallein", day.max.price, day.max.span(), null, Modifier.weight(1f))
                }
                SpotBarChart(day, now)
                if (!day.complete) {
                    Text("Päivän hinnat ovat vielä osittaiset.", style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            val source = SPOT_SOURCES[spot.source] ?: spot.source ?: "–"
            Text(
                buildString {
                    if (!hasTomorrow) append("Huomisen hinnat julkaistaan noin klo 14. · ")
                    append("Lähde: $source")
                    if (spot.fallbackReason != null) append(" (varalähde)")
                    spot.lastFetch?.let { append(" · haettu ${fmtTime(it)}") }
                },
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun SpotFigure(label: String, price: Double, note: String?, color: androidx.compose.ui.graphics.Color?,
                       modifier: Modifier) {
    Column(modifier) {
        Text(label + (note?.let { " $it" } ?: ""), style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        Text(fmtCents(price), style = MaterialTheme.typography.headlineSmall,
            color = color ?: MaterialTheme.colorScheme.onSurface, maxLines = 1)
    }
}

private fun niceStep(raw: Double): Double {
    val p = 10.0.pow(floor(log10(raw)))
    val n = raw / p
    return (if (n <= 1) 1.0 else if (n <= 2) 2.0 else if (n <= 5) 5.0 else 10.0) * p
}

/**
 * One day of prices as bars. Past periods dimmed, the current one orange, negative prices below
 * the zero line, the day's average as a dashed line. Tap or drag to see a period's price.
 */
@Composable
private fun SpotBarChart(day: SpotDay, now: Instant) {
    val prices = day.prices
    if (prices.isEmpty()) return
    val barColor = if (isSystemInDarkTheme()) EnergyColorDark else EnergyColorLight
    val gridColor = MaterialTheme.colorScheme.outlineVariant
    val zeroColor = MaterialTheme.colorScheme.onSurfaceVariant
    val avgColor = MaterialTheme.colorScheme.onSurface
    val measurer = rememberTextMeasurer()
    val labelStyle = TextStyle(fontSize = 11.sp, color = zeroColor)
    var selected by remember(day) { mutableStateOf<Int?>(null) }

    val hi = maxOf(1.0, prices.maxOf { it.price })
    val lo = minOf(0.0, prices.minOf { it.price })
    val step = niceStep((hi - lo) / 4)
    val yMax = ceil(hi / step) * step
    val yMin = floor(lo / step) * step

    val sel: SpotPrice? = selected?.let { prices.getOrNull(it) }
    Text(
        if (sel == null) "Napauta kaaviota nähdäksesi jakson hinnan"
        else "${sel.span()} · ${fmtCents(sel.price)} c/kWh",
        style = MaterialTheme.typography.bodyMedium,
        color = if (sel == null) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface,
    )

    val summary = "Pörssisähkön hinta ${day.date}: keskihinta ${fmtCents(day.avg)}, " +
        "halvin ${fmtCents(day.min.price)}, kallein ${fmtCents(day.max.price)} senttiä kilowattitunnilta"
    Canvas(
        Modifier
            .fillMaxWidth()
            .height(200.dp)
            .semantics { contentDescription = summary }
            .pointerInput(day) {
                detectTapGestures { pos -> selected = spotIndexAt(pos.x, size.width.toFloat(), SPOT_PAD_L.toPx(), prices.size) }
            }
            .pointerInput(day) {
                detectHorizontalDragGestures { change, _ ->
                    selected = spotIndexAt(change.position.x, size.width.toFloat(), SPOT_PAD_L.toPx(), prices.size)
                }
            },
    ) {
        val padL = SPOT_PAD_L.toPx()
        val padB = 22.dp.toPx()
        val padT = 6.dp.toPx()
        val plotW = size.width - padL
        val plotH = size.height - padB - padT
        val slot = plotW / prices.size
        val barW = if (slot >= 3.dp.toPx()) slot - 1.dp.toPx() else slot
        fun y(v: Double) = padT + ((yMax - v) / (yMax - yMin)).toFloat() * plotH

        var v = yMin
        while (v <= yMax + 1e-9) {
            val yy = y(v)
            drawLine(if (v == 0.0) zeroColor else gridColor, Offset(padL, yy), Offset(size.width, yy),
                strokeWidth = 1.dp.toPx())
            val t = measurer.measure("%.0f".format(FI, v), labelStyle)
            drawText(t, topLeft = Offset(padL - 6.dp.toPx() - t.size.width, yy - t.size.height / 2))
            v += step
        }

        // Hour labels every 6 hours (Finnish time)
        prices.forEachIndexed { i, p ->
            val z = p.startInstant.atZone(HELSINKI)
            if (z.minute == 0 && z.hour % 6 == 0) {
                val t = measurer.measure("%02d".format(z.hour), labelStyle)
                val cx = padL + slot * i
                drawText(t, topLeft = Offset((cx - t.size.width / 2).coerceIn(0f, size.width - t.size.width),
                    size.height - t.size.height))
            }
        }

        prices.forEachIndexed { i, p ->
            val isNow = !p.startInstant.isAfter(now) && now.isBefore(p.endInstant)
            val past = !p.endInstant.isAfter(now)
            val base = if (isNow) RoomColor else barColor
            val alpha = when {
                selected != null -> if (selected == i) 1f else 0.5f
                past -> 0.35f
                else -> 1f
            }
            val top = minOf(y(p.price), y(0.0))
            val h = maxOf(1.dp.toPx(), kotlin.math.abs(y(p.price) - y(0.0)))
            drawRect(base.copy(alpha = alpha), topLeft = Offset(padL + slot * i + (slot - barW) / 2, top),
                size = Size(barW, h))
        }

        val ya = y(day.avg)
        drawLine(avgColor.copy(alpha = 0.6f), Offset(padL, ya), Offset(size.width, ya), strokeWidth = 1.dp.toPx(),
            pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 4.dp.toPx())))
    }
}

private fun spotIndexAt(x: Float, width: Float, padL: Float, n: Int): Int =
    (((x - padL) / (width - padL)) * n).toInt().coerceIn(0, n - 1)
