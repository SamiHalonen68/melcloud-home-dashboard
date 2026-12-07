package io.github.samihalonen68.lampo.wear

import androidx.concurrent.futures.SuspendToFutureAdapter
import androidx.wear.protolayout.ActionBuilders
import androidx.wear.protolayout.ColorBuilders.argb
import androidx.wear.protolayout.DimensionBuilders.dp
import androidx.wear.protolayout.DimensionBuilders.expand
import androidx.wear.protolayout.DimensionBuilders.sp
import androidx.wear.protolayout.LayoutElementBuilders
import androidx.wear.protolayout.ModifiersBuilders
import androidx.wear.protolayout.ResourceBuilders
import androidx.wear.protolayout.TimelineBuilders
import androidx.wear.tiles.RequestBuilders
import androidx.wear.tiles.TileBuilders
import androidx.wear.tiles.TileService
import com.google.common.util.concurrent.ListenableFuture
import io.github.samihalonen68.lampo.data.EnergyDay
import io.github.samihalonen68.lampo.data.SpotDay
import io.github.samihalonen68.lampo.data.Status
import io.github.samihalonen68.lampo.data.fmtCents
import io.github.samihalonen68.lampo.data.priceAt
import io.github.samihalonen68.lampo.data.startHm
import io.github.samihalonen68.lampo.data.today
import kotlinx.coroutines.Dispatchers
import java.util.Locale

/**
 * Tile: room temperature, set point, hot water, outdoor temperature, the previous day's
 * electricity consumption and today's spot prices. Tapping opens the app.
 * The system refreshes the tile about every 10 minutes (and when it becomes visible).
 */
class LampoTileService : TileService() {

    override fun onTileRequest(requestParams: RequestBuilders.TileRequest): ListenableFuture<TileBuilders.Tile> =
        SuspendToFutureAdapter.launchFuture(Dispatchers.IO) {
            val app = application as WearApp
            val loggedIn = app.repository.isLoggedIn
            val status = runCatching { if (loggedIn) app.repository.call { status() } else null }.getOrNull()
            // Latest day's electricity consumption (Oma Helen); absent if the feature is disabled
            val energy = runCatching {
                if (loggedIn) app.repository.call { energyDaily(days = 2) }.takeIf { it.enabled }?.days?.lastOrNull()
                else null
            }.getOrNull()
            // Today's spot prices; absent if disabled or not fetched yet
            val spot = runCatching {
                if (loggedIn) app.repository.call { spotPrices(days = 1) }.takeIf { it.enabled }?.today() else null
            }.getOrNull()
            TileBuilders.Tile.Builder()
                .setResourcesVersion(RESOURCES_VERSION)
                .setFreshnessIntervalMillis(10 * 60 * 1000L)
                .setTileTimeline(TimelineBuilders.Timeline.fromLayoutElement(layout(status, energy, spot, loggedIn)))
                .build()
        }

    override fun onTileResourcesRequest(
        requestParams: RequestBuilders.ResourcesRequest,
    ): ListenableFuture<ResourceBuilders.Resources> =
        SuspendToFutureAdapter.launchFuture {
            ResourceBuilders.Resources.Builder().setVersion(RESOURCES_VERSION).build()
        }

    private fun layout(st: Status?, energy: EnergyDay?, spot: SpotDay?, loggedIn: Boolean): LayoutElementBuilders.LayoutElement {
        val column = LayoutElementBuilders.Column.Builder()
            .setHorizontalAlignment(LayoutElementBuilders.HORIZONTAL_ALIGN_CENTER)
        val d = st?.devices?.firstOrNull()
        if (d == null) {
            column.addContent(text("Lampo", 18f, ROOM))
            column.addContent(text(if (loggedIn) "Ei yhteyttä" else "Kirjaudu puhelimessa", 13f, MUTED))
        } else {
            val z = d.zones.firstOrNull()
            column.addContent(text(fmtTemp(z?.roomTemp), 30f, ROOM))
            column.addContent(text("huone · tavoite ${fmtTemp(z?.targetTemp)}", 12f, MUTED))
            column.addContent(spacer(6f))
            column.addContent(text("Vesi ${fmtTemp(d.tankTemp, 0)}", 16f, WATER))
            d.outdoorTemp?.let { column.addContent(text("Ulkona ${fmtTemp(it)}", 16f, OUTDOOR)) }
            energy?.let { e ->
                column.addContent(text("Sähkö ${energyDayLabel(e.date)} ${fmtKwh(e.kwh)}", 14f, ENERGY_ARGB.toInt()))
            }
            // Spot prices (c/kWh): now and average, then cheapest and most expensive with start times
            spot?.let { s ->
                val now = s.priceAt()?.let { "nyt ${fmtCents(it.price)} · " } ?: ""
                column.addContent(text("${now}ka ${fmtCents(s.avg)} c", 12f, ENERGY_ARGB.toInt()))
                column.addContent(text("↓${fmtCents(s.min.price)} ${s.min.startHm()} · ↑${fmtCents(s.max.price)} ${s.max.startHm()}",
                    12f, MUTED))
            }
            if (st.unacknowledgedAlerts > 0) {
                column.addContent(spacer(4f))
                column.addContent(text("⚠ ${st.unacknowledgedAlerts} hälytystä", 12f, WARN))
            }
        }
        val open = ModifiersBuilders.Clickable.Builder()
            .setId("open")
            .setOnClick(
                ActionBuilders.LaunchAction.Builder()
                    .setAndroidActivity(
                        ActionBuilders.AndroidActivity.Builder()
                            .setPackageName(packageName)
                            .setClassName(MainActivity::class.java.name)
                            .build()
                    ).build()
            ).build()
        return LayoutElementBuilders.Box.Builder()
            .setWidth(expand()).setHeight(expand())
            .setModifiers(ModifiersBuilders.Modifiers.Builder().setClickable(open).build())
            .addContent(column.build())
            .build()
    }

    private fun text(s: String, size: Float, color: Int) = LayoutElementBuilders.Text.Builder()
        .setText(s)
        .setFontStyle(LayoutElementBuilders.FontStyle.Builder().setSize(sp(size)).setColor(argb(color)).build())
        .build()

    private fun spacer(h: Float) = LayoutElementBuilders.Spacer.Builder().setHeight(dp(h)).build()

    private companion object {
        const val RESOURCES_VERSION = "1"
        const val ROOM = 0xFFE8743B.toInt()
        const val WATER = 0xFF3BA7D9.toInt()
        const val OUTDOOR = 0xFFAAB6C6.toInt()
        const val MUTED = 0xFF9AA4B2.toInt()
        const val WARN = 0xFFD99A2B.toInt()
    }
}

@Suppress("unused")
private val FI = Locale.forLanguageTag("fi-FI")
