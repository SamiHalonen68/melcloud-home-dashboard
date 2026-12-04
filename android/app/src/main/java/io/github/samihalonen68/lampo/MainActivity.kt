package io.github.samihalonen68.lampo

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.foundation.layout.size
import androidx.compose.material3.IconButton
import androidx.compose.ui.unit.dp
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import io.github.samihalonen68.lampo.push.Notifications
import io.github.samihalonen68.lampo.push.PushRegistrar
import io.github.samihalonen68.lampo.ui.AlertsScreen
import io.github.samihalonen68.lampo.ui.EnergyScreen
import io.github.samihalonen68.lampo.ui.EnergyViewModel
import io.github.samihalonen68.lampo.ui.LampoTheme
import io.github.samihalonen68.lampo.ui.LoginScreen
import io.github.samihalonen68.lampo.ui.StatusScreen
import io.github.samihalonen68.lampo.ui.StatusViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val openAlerts = mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        handleIntent(intent)
        val app = application as LampoApp
        setContent {
            LampoTheme {
                Surface(Modifier.fillMaxSize()) { LampoRoot(app, openAlerts) }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** Tapping a notification opens the alerts tab */
    private fun handleIntent(intent: Intent?) {
        if (intent?.getStringExtra(Notifications.EXTRA_OPEN) == Notifications.OPEN_ALERTS) openAlerts.value = true
    }
}

private const val TAB_STATUS = 0
private const val TAB_ENERGY = 1
private const val TAB_ALERTS = 2

/** Lightning icon (Material Symbols "Bolt"); not included in material-icons-core. */
private val BoltIcon: ImageVector = ImageVector.Builder("Bolt", 24.dp, 24.dp, 24f, 24f).apply {
    addPath(
        addPathNodes(
            "M11 21h-1l1-7H7.5c-0.58 0-0.57-0.32-0.38-0.66 0.19-0.34 0.05-0.08 0.07-0.12" +
                "C8.48 10.94 10.42 7.54 13 3h1l-1 7h3.5c0.49 0 0.56 0.33 0.47 0.51l-0.07 0.15" +
                "C12.96 17.55 11 21 11 21z",
        ),
        fill = SolidColor(Color.Black),
    )
}.build()

@Composable
private fun LampoRoot(app: LampoApp, openAlerts: MutableState<Boolean>) {
    val session by app.repository.session.collectAsStateWithLifecycle()
    val s = session
    when {
        s == null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        s.token == null -> LoginScreen(app.repository, s.serverUrl, onLoggedIn = {})
        else -> MainScreen(app, openAlerts)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MainScreen(app: LampoApp, openAlerts: MutableState<Boolean>) {
    val vm: StatusViewModel = viewModel { StatusViewModel(app.repository) }
    val statusUi by vm.status.collectAsStateWithLifecycle()
    val alertsUi by vm.alerts.collectAsStateWithLifecycle()
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    // Notification permission (Android 13+) and FCM token registration after login
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 && !Notifications.canPost(context)) {
            permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        PushRegistrar.register(context, app.repository)
    }

    // The status refreshes every 20 s while the app is visible
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                vm.loadStatus()
                delay(20_000)
            }
        }
    }

    LaunchedEffect(Unit) { vm.messages.collect { snackbar.showSnackbar(it) } }

    if (openAlerts.value) {
        tab = TAB_ALERTS
        openAlerts.value = false
    }
    val energyVm: EnergyViewModel = viewModel { EnergyViewModel(app.repository) }
    val energyUi by energyVm.ui.collectAsStateWithLifecycle()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Lampo") },
                actions = {
                    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
                    IconButton(onClick = vm::refreshNow, enabled = !refreshing) {
                        if (refreshing) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                        else Icon(Icons.Filled.Refresh, contentDescription = "Päivitä")
                    }
                    TextButton(onClick = {
                        scope.launch {
                            PushRegistrar.unregister(context, app.repository)
                            app.repository.logout()
                        }
                    }) { Text("Kirjaudu ulos") }
                },
            )
        },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = tab == TAB_STATUS, onClick = { tab = TAB_STATUS },
                    icon = { Icon(Icons.Filled.Home, contentDescription = null) }, label = { Text("Tila") },
                )
                NavigationBarItem(
                    selected = tab == TAB_ENERGY, onClick = { tab = TAB_ENERGY },
                    icon = { Icon(BoltIcon, contentDescription = null) }, label = { Text("Sähkö") },
                )
                NavigationBarItem(
                    selected = tab == TAB_ALERTS, onClick = { tab = TAB_ALERTS },
                    icon = {
                        val unacked = statusUi.status?.unacknowledgedAlerts ?: 0
                        BadgedBox(badge = { if (unacked > 0) Badge { Text("$unacked") } }) {
                            Icon(Icons.Filled.Notifications, contentDescription = null)
                        }
                    },
                    label = { Text("Hälytykset") },
                )
            }
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { padding ->
        when (tab) {
            TAB_STATUS -> StatusScreen(statusUi, vm, padding)
            TAB_ENERGY -> EnergyScreen(energyVm, energyUi, padding)
            else -> AlertsScreen(alertsUi, vm, padding, onTestNotification = {
                vm.sendTestNotification { PushRegistrar.register(context, app.repository) }
            })
        }
    }
}
