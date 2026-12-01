package com.viktor.littlecoder.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.viktor.littlecoder.net.SessionInfo

/**
 * Gestisce la persistenza cifrata dei dati della sessione (host, porta, sessionId, token)
 * scansionati tramite il QR Code di pairing.
 */
object SessionStore {

    private const val PREFS_NAME = "little_coder_secure_prefs"
    private const val KEY_HOST = "session_host"
    private const val KEY_PORT = "session_port"
    private const val KEY_SESSION_ID = "session_id"
    private const val KEY_TOKEN = "session_token"

    private fun getPrefs(context: Context): SharedPreferences {
        return runCatching {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                context,
                PREFS_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SKEY_KEY_GEN,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            )
        }.getOrElse {
            // Fallback su SharedPreferences standard in caso di incompatibilità Keystore
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        }
    }

    fun save(context: Context, session: SessionInfo) {
        getPrefs(context).edit().apply {
            putString(KEY_HOST, session.host)
            putString(KEY_PORT, session.port)
            putString(KEY_SESSION_ID, session.sessionId)
            putString(KEY_TOKEN, session.token)
            apply()
        }
    }

    fun get(context: Context): SessionInfo? {
        val prefs = getPrefs(context)
        val host = prefs.getString(KEY_HOST, null) ?: return null
        val port = prefs.getString(KEY_PORT, null) ?: return null
        val sessionId = prefs.getString(KEY_SESSION_ID, null) ?: return null
        val token = prefs.getString(KEY_TOKEN, null) ?: return null
        return SessionInfo(host = host, port = port, sessionId = sessionId, token = token)
    }

    fun clear(context: Context) {
        getPrefs(context).edit().clear().apply()
    }
}
