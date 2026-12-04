// Shared data layer of the phone and watch apps: REST API, models and session.
import java.util.Properties

// Optional pre-filled server address on the login screen, e.g. in local.properties:
//   lampo.serverUrl=https://example.com/lampo/
// Without it the field is empty and the user types the address.
val localProps = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
val defaultServerUrl: String =
    (findProperty("lampo.serverUrl") as String?) ?: localProps.getProperty("lampo.serverUrl") ?: ""

plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "io.github.samihalonen68.lampo.core"
    compileSdk = 37

    defaultConfig {
        minSdk = 26
        buildConfigField("String", "DEFAULT_SERVER_URL", "\"${defaultServerUrl.replace("\"", "")}\"")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        buildConfig = true
    }
}

dependencies {
    api(libs.retrofit)
    api(libs.retrofit.kotlinx.serialization)
    api(libs.kotlinx.serialization.json)
    api(libs.kotlinx.coroutines.android)
    api(libs.kotlinx.coroutines.play.services)
    implementation(libs.androidx.datastore.preferences)
}
