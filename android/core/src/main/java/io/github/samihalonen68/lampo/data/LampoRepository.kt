package io.github.samihalonen68.lampo.data

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.io.IOException
import java.util.concurrent.TimeUnit

class SessionExpiredException : Exception("Kirjaudu uudelleen")

class LampoRepository(private val store: SessionStore, scope: CoroutineScope) {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true      // e.g. LoginRequest.client = "android" is always sent
        explicitNulls = false      // null fields are omitted (AckBody(ids = null) = acknowledge all)
        coerceInputValues = true
    }

    @Volatile private var token: String? = null
    @Volatile private var baseUrl: String? = null

    /** null = still loading; token == null = not logged in */
    val session: StateFlow<Session?> = store.session.stateIn(scope, SharingStarted.Eagerly, null)

    init {
        scope.launch {
            store.session.collect {
                token = it.token
                baseUrl = normalizeUrl(it.serverUrl)
            }
        }
    }

    private val http = OkHttpClient.Builder()
        .addInterceptor { chain ->
            val t = token
            val req = if (t != null) chain.request().newBuilder().header("Authorization", "Bearer $t").build()
            else chain.request()
            chain.proceed(req)
        }
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)      // /api/refresh may include a MELCloud re-login
        .build()

    private var api: LampoApi? = null
    private var apiUrl: String? = null

    @Synchronized
    private fun apiFor(url: String): LampoApi {
        if (api == null || apiUrl != url) {
            api = Retrofit.Builder()
                .baseUrl(url)
                .client(http)
                .addConverterFactory(json.asConverterFactory("application/json; charset=UTF-8".toMediaType()))
                .build()
                .create(LampoApi::class.java)
            apiUrl = url
        }
        return api!!
    }

    val isLoggedIn: Boolean get() = token != null

    suspend fun login(serverUrl: String, password: String) {
        val url = normalizeUrl(serverUrl)
        val response = wrap { apiFor(url).login(LoginRequest(password)) }
        token = response.token
        baseUrl = url
        store.save(url, response.token)
    }

    /** Watch: adopts the session received from the phone over the Data Layer (no password on the watch). */
    suspend fun adoptSession(serverUrl: String, newToken: String) {
        val url = normalizeUrl(serverUrl)
        token = newToken
        baseUrl = url
        store.save(url, newToken)
    }

    suspend fun logout() {
        token = null
        store.clearToken()
    }

    /** Authenticated API call. 401 -> the session ends and the user returns to the login screen. */
    suspend fun <T> call(block: suspend LampoApi.() -> T): T {
        val url = baseUrl ?: throw SessionExpiredException()
        if (token == null) throw SessionExpiredException()
        return try {
            wrap { apiFor(url).block() }
        } catch (e: ApiException) {
            if (e.status == 401) {
                logout()
                throw SessionExpiredException()
            }
            throw e
        }
    }

    private suspend fun <T> wrap(block: suspend () -> T): T = try {
        block()
    } catch (e: HttpException) {
        throw ApiException(e.code(), detailOf(e) ?: "Palvelin vastasi virheellä ${e.code()}")
    } catch (e: IOException) {
        throw ApiException(0, "Ei yhteyttä palvelimeen: ${e.message ?: e.javaClass.simpleName}")
    }

    private fun detailOf(e: HttpException): String? = runCatching {
        val body = e.response()?.errorBody()?.string() ?: return null
        when (val d = json.parseToJsonElement(body).jsonObject["detail"]) {
            is JsonPrimitive -> d.content
            is JsonArray -> d.joinToString { (it as? JsonObject)?.get("msg")?.jsonPrimitive?.content ?: it.toString() }
            else -> null
        }
    }.getOrNull()

    companion object {
        fun normalizeUrl(url: String): String {
            var u = url.trim()
            if (!u.startsWith("http://") && !u.startsWith("https://")) u = "https://$u"
            if (!u.endsWith("/")) u += "/"
            return u
        }
    }
}

class ApiException(val status: Int, message: String) : Exception(message)
