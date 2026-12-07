package io.github.samihalonen68.lampo.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Mirrors the backend REST API (backend/app/api.py, core/models.py).

@Serializable
data class LoginRequest(val password: String, val client: String = "android")

@Serializable
data class LoginResponse(val token: String, @SerialName("expires_in") val expiresIn: Long)

@Serializable
data class Zone(
    val index: Int,
    @SerialName("room_temp") val roomTemp: Double? = null,
    @SerialName("target_temp") val targetTemp: Double? = null,
    val mode: String? = null,
)

@Serializable
data class Device(
    @SerialName("device_id") val deviceId: String,
    val name: String,
    val ts: String? = null,
    val power: Boolean? = null,
    val standby: Boolean? = null,
    @SerialName("operation_status") val operationStatus: String? = null,
    val zones: List<Zone> = emptyList(),
    @SerialName("tank_temp") val tankTemp: Double? = null,
    @SerialName("tank_target") val tankTarget: Double? = null,
    @SerialName("forced_hot_water") val forcedHotWater: Boolean? = null,
    @SerialName("outdoor_temp") val outdoorTemp: Double? = null,
    @SerialName("error_code") val errorCode: String? = null,
    @SerialName("data_age_s") val dataAgeS: Int? = null,
)

@Serializable
data class Limits(
    @SerialName("zone_min") val zoneMin: Double = 10.0,
    @SerialName("zone_max") val zoneMax: Double = 28.0,
    @SerialName("tank_min") val tankMin: Double = 40.0,
    @SerialName("tank_max") val tankMax: Double = 60.0,
    /** The server blocks switching off by default; the UI then shows only the state. */
    @SerialName("allow_power_off") val allowPowerOff: Boolean = false,
)

/** One measurement channel of an external sensor (TFA WeatherHub / Mobile Alerts), e.g. t2 = "Ulkona". */
@Serializable
data class SensorChannel(
    val key: String,
    val label: String,
    val value: Double,
    val unit: String,
)

@Serializable
data class Sensor(
    val id: String,
    val name: String,
    val ts: String? = null,
    @SerialName("low_battery") val lowBattery: Boolean = false,
    val stale: Boolean = false,
    val channels: List<SensorChannel> = emptyList(),
)

@Serializable
data class Status(
    val devices: List<Device> = emptyList(),
    @SerialName("last_poll") val lastPoll: String? = null,
    @SerialName("last_error") val lastError: String? = null,
    val limits: Limits = Limits(),
    @SerialName("unacknowledged_alerts") val unacknowledgedAlerts: Int = 0,
    val sensors: List<Sensor> = emptyList(),
    @SerialName("sensor_error") val sensorError: String? = null,
)

@Serializable
data class TempBody(val temperature: Double)

@Serializable
data class EnabledBody(val enabled: Boolean)

@Serializable
data class OkResponse(val ok: Boolean = true)

@Serializable
data class Alert(
    val id: Long,
    @SerialName("rule_name") val ruleName: String,
    @SerialName("device_id") val deviceId: String,
    val severity: String,
    val message: String,
    val value: String? = null,
    @SerialName("ts_triggered") val tsTriggered: String,
    @SerialName("ts_resolved") val tsResolved: String? = null,
    val active: Boolean = false,
    val acknowledged: Boolean = false,
)

@Serializable
data class AckBody(val ids: List<Long>? = null)

@Serializable
data class AckResponse(val acknowledged: Int = 0)

@Serializable
data class PushRegisterBody(val token: String, val platform: String = "android", val name: String? = null)

@Serializable
data class PushRegisterResponse(val ok: Boolean = true, @SerialName("fcm_enabled") val fcmEnabled: Boolean = false)

@Serializable
data class PushTokenBody(val token: String)

@Serializable
data class PushTestResponse(val ok: Boolean = false, val sent: Int = 0, val gone: Int = 0, val error: Int = 0)

/** Daily electricity consumption (Oma Helen). date = day in Finnish time, YYYY-MM-DD. */
@Serializable
data class EnergyDay(
    val date: String,
    val kwh: Double,
    @SerialName("spot_price") val spotPrice: Double? = null,
    val temperature: Double? = null,
)

/** GET /api/energy/daily: range start..end (ending yesterday); missing days are not listed. */
@Serializable
data class EnergyDaily(
    val enabled: Boolean = false,
    val start: String,
    val end: String,
    val days: List<EnergyDay> = emptyList(),
    @SerialName("total_kwh") val totalKwh: Double = 0.0,
    @SerialName("last_fetch") val lastFetch: String? = null,
    @SerialName("last_error") val lastError: String? = null,
)

@Serializable
data class EnergyRefreshResponse(val ok: Boolean = false, @SerialName("last_error") val lastError: String? = null)

/** One spot market period: ts = start (UTC ISO), price in c/kWh incl. VAT. */
@Serializable
data class SpotPrice(val ts: String, val minutes: Int = 60, val price: Double)

/** One Finnish calendar day of spot prices. avg is time-weighted. */
@Serializable
data class SpotDay(
    val date: String,
    val complete: Boolean = false,
    val avg: Double,
    val min: SpotPrice,
    val max: SpotPrice,
    val prices: List<SpotPrice> = emptyList(),
)

/** GET /api/spot/prices: days from today on (tomorrow only once published). */
@Serializable
data class SpotPrices(
    val enabled: Boolean = false,
    val source: String? = null,
    @SerialName("vat_pct") val vatPct: Double = 0.0,
    val days: List<SpotDay> = emptyList(),
    val current: SpotPrice? = null,
    @SerialName("fallback_reason") val fallbackReason: String? = null,
    @SerialName("last_fetch") val lastFetch: String? = null,
    @SerialName("last_error") val lastError: String? = null,
)

/** UI names (Finnish) for MELCloud operation modes (same as in the web frontend). */
val STATUS_LABELS = mapOf(
    "Stop" to "Seis",
    "HotWater" to "Lämmittää käyttövettä",
    "Heating" to "Lämmittää",
    "Cooling" to "Jäähdyttää",
    "Defrost" to "Sulatus",
    "FrostProtect" to "Jäätymissuojaus",
    "FreezeStat" to "Jäätymissuojaus",
    "Legionella" to "Legionellasuojaus",
    "Idle" to "Lepotila",
)
