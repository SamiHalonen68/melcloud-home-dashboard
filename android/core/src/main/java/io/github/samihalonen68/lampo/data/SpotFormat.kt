package io.github.samihalonen68.lampo.data

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Spot prices are always shown in Finnish time, like the market day they belong to. */
val HELSINKI: ZoneId = ZoneId.of("Europe/Helsinki")
private val FI = Locale.forLanguageTag("fi-FI")
private val HM = DateTimeFormatter.ofPattern("HH:mm", FI)

val SPOT_SOURCES = mapOf("entsoe" to "ENTSO-E", "elering" to "Elering (Nord Pool)")

val SpotPrice.startInstant: Instant get() = Instant.parse(ts)
val SpotPrice.endInstant: Instant get() = startInstant.plusSeconds(minutes * 60L)

/** 5.123 -> "5,12" (c/kWh) */
fun fmtCents(v: Double?): String = if (v == null) "–" else "%.2f".format(FI, v)

/** Start time of the period in Finnish time, e.g. "03:15". */
fun SpotPrice.startHm(): String = startInstant.atZone(HELSINKI).format(HM)

/** Period in Finnish time, e.g. "12:15–12:30". */
fun SpotPrice.span(): String = "${startHm()}–${endInstant.atZone(HELSINKI).format(HM)}"

/** The period that contains the given moment (for a "now" price without refetching). */
fun SpotDay.priceAt(t: Instant = Instant.now()): SpotPrice? =
    prices.firstOrNull { !it.startInstant.isAfter(t) && t.isBefore(it.endInstant) }

/** The day whose date is today in Finnish time, if the server has it. */
fun SpotPrices.today(): SpotDay? {
    val today = LocalDate.now(HELSINKI).toString()
    return days.firstOrNull { it.date == today }
}
