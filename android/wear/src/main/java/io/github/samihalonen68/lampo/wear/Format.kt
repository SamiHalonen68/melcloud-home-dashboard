package io.github.samihalonen68.lampo.wear

import androidx.compose.ui.graphics.Color
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val FI = Locale.forLanguageTag("fi-FI")
private val TIME = DateTimeFormatter.ofPattern("HH:mm", FI)

val RoomColor = Color(0xFFE8743B)
val WaterColor = Color(0xFF3BA7D9)
val OutdoorColor = Color(0xFFAAB6C6)
val WarningColor = Color(0xFFD99A2B)
const val ENERGY_ARGB = 0xFF22A99A          // same color as on the phone and the web (dark background)
val EnergyColor = Color(ENERGY_ARGB)

private val DAY = DateTimeFormatter.ofPattern("d.M.", FI)

fun fmtTemp(v: Double?, digits: Int = 1): String = if (v == null) "–" else "%.${digits}f °C".format(FI, v)

fun fmtKwh(v: Double): String = "%.1f kWh".format(FI, v)

/** "eilen" (yesterday) if the reading is from yesterday; otherwise the date (Helen may be late). */
fun energyDayLabel(isoDate: String): String = runCatching {
    val d = LocalDate.parse(isoDate)
    if (d == LocalDate.now().minusDays(1)) "eilen" else d.format(DAY)
}.getOrDefault(isoDate)

fun fmtTime(iso: String?): String = iso?.let {
    runCatching { OffsetDateTime.parse(it).atZoneSameInstant(ZoneId.systemDefault()).format(TIME) }.getOrNull()
} ?: "–"
