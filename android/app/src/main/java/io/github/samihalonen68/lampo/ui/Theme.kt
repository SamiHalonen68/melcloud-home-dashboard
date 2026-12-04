package io.github.samihalonen68.lampo.ui

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext

// Same colors as the web UI: room temperature orange, hot water blue
val RoomColor = Color(0xFFE8743B)
val WaterColor = Color(0xFF3BA7D9)
val OutdoorColor = Color(0xFF8E9BAE)
val CriticalColor = Color(0xFFD9473B)
val WarningColor = Color(0xFFD99A2B)
// Electricity: the web color on dark backgrounds, a darker one on light (contrast ≥ 3:1)
val EnergyColorDark = Color(0xFF22A99A)
val EnergyColorLight = Color(0xFF0B9484)

private val Dark = darkColorScheme(
    primary = RoomColor,
    secondary = WaterColor,
    background = Color(0xFF14181F),
    surface = Color(0xFF1B212B),
    surfaceVariant = Color(0xFF242C38),
)
private val Light = lightColorScheme(
    primary = Color(0xFFB8521F),
    secondary = Color(0xFF1C7BA6),
)

@Composable
fun LampoTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    val context = LocalContext.current
    val scheme = when {
        Build.VERSION.SDK_INT >= 31 -> if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        dark -> Dark
        else -> Light
    }
    MaterialTheme(colorScheme = scheme, content = content)
}
