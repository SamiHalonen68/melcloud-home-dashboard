package io.github.samihalonen68.lampo.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import io.github.samihalonen68.lampo.core.BuildConfig
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Session(val serverUrl: String, val token: String?)

private val Context.sessionDataStore by preferencesDataStore("session")

/** Server address and login token. The token is encrypted with an Android Keystore key. */
class SessionStore(private val context: Context) {
    private val keyUrl = stringPreferencesKey("server_url")
    private val keyToken = stringPreferencesKey("token_enc")

    val session: Flow<Session> = context.sessionDataStore.data.map { p ->
        Session(
            serverUrl = p[keyUrl] ?: BuildConfig.DEFAULT_SERVER_URL,
            token = p[keyToken]?.let { TokenCipher.decrypt(it) },
        )
    }

    suspend fun save(serverUrl: String, token: String) {
        context.sessionDataStore.edit {
            it[keyUrl] = serverUrl
            it[keyToken] = TokenCipher.encrypt(token)
        }
    }

    suspend fun clearToken() {
        context.sessionDataStore.edit { it.remove(keyToken) }
    }
}

private object TokenCipher {
    private const val ALIAS = "lampo_session_token"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return gen.generateKey()
    }

    fun encrypt(plain: String): String {
        val c = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, key()) }
        val out = c.iv + c.doFinal(plain.toByteArray())
        return Base64.encodeToString(out, Base64.NO_WRAP)
    }

    /** null if the key is gone (e.g. app data cleared) -> log in again */
    fun decrypt(encoded: String): String? = runCatching {
        val bytes = Base64.decode(encoded, Base64.NO_WRAP)
        val c = Cipher.getInstance(TRANSFORMATION)
        c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes, 0, 12))
        String(c.doFinal(bytes, 12, bytes.size - 12))
    }.getOrNull()
}
