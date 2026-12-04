package io.github.samihalonen68.lampo.ui

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val TIME = DateTimeFormatter.ofPattern("d.M. HH:mm", Locale.forLanguageTag("fi-FI"))

fun fmtTemp(v: Double?, digits: Int = 1): String =
    if (v == null) "–" else "%.${digits}f °C".format(Locale.forLanguageTag("fi-FI"), v)

/** Server times are UTC in ISO format -> local time */
fun fmtTime(iso: String?): String = iso?.let {
    runCatching { OffsetDateTime.parse(it).atZoneSameInstant(ZoneId.systemDefault()).format(TIME) }.getOrNull()
} ?: "–"
