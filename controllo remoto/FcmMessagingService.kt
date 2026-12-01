package com.viktor.littlecoder.push

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Data
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.viktor.littlecoder.data.SessionStore
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request

private const val CHANNEL_ID = "little_coder_events"

/**
 * Riceve le push FCM inviate dal gateway quando nessun client WebSocket è connesso:
 * task completato, richiesta permesso, errore. Le azioni sulla notifica (Approva/Nega)
 * eseguono una chiamata HTTP diretta al gateway via Tailscale, senza aprire l'app.
 */
class FcmMessagingService : FirebaseMessagingService() {

    override fun onNewToken(token: String) {
        val session = SessionStore.get(this) ?: return
        registerTokenWithGateway(this, session, token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val data = message.data
        val type = data["type"] ?: return
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        ensureChannel(nm)

        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)

        when (type) {
            "task_completed" -> builder
                .setContentTitle("✅ Little Coder")
                .setContentText("Sessione ${data["session_id"]} completata")

            "permission_request" -> {
                builder.setContentTitle("⚠️ Permesso richiesto")
                    .setContentText(data["summary"] ?: "Little Coder attende conferma")
                    .addAction(0, "Approva", actionIntent(data, approve = true))
                    .addAction(0, "Nega", actionIntent(data, approve = false))
            }

            "error" -> builder
                .setContentTitle("❌ Errore")
                .setContentText(data["message"] ?: "Errore nella sessione")

            else -> builder.setContentTitle("Little Coder").setContentText(type)
        }

        nm.notify(data.hashCode(), builder.build())
    }

    private fun actionIntent(data: Map<String, String>, approve: Boolean): PendingIntent {
        val intent = Intent(this, PermissionActionReceiver::class.java).apply {
            putExtra("session_id", data["session_id"])
            putExtra("request_id", data["id"])
            putExtra("approved", approve)
        }
        return PendingIntent.getBroadcast(
            this,
            (data["id"] ?: "").hashCode() + if (approve) 1 else 2,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    private fun ensureChannel(nm: NotificationManager) {
        if (nm.getNotificationChannel(CHANNEL_ID) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Eventi Little Coder", NotificationManager.IMPORTANCE_HIGH)
            )
        }
    }
}

/** Riceve il tap su Approva/Nega ed esegue la chiamata al gateway in un Worker in background. */
class PermissionActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val data = Data.Builder()
            .putString("session_id", intent.getStringExtra("session_id"))
            .putString("request_id", intent.getStringExtra("request_id"))
            .putBoolean("approved", intent.getBooleanExtra("approved", false))
            .build()
        val work = OneTimeWorkRequestBuilder<ResolvePermissionWorker>().setInputData(data).build()
        WorkManager.getInstance(context).enqueue(work)
    }
}

class ResolvePermissionWorker(ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result {
        val session = SessionStore.get(applicationContext) ?: return Result.failure()
        val sessionId = inputData.getString("session_id") ?: return Result.failure()
        val requestId = inputData.getString("request_id") ?: return Result.failure()
        val approved = inputData.getBoolean("approved", false)

        val scheme = if (session.host.startsWith("https") || session.port == "443") "https" else "http"
        val cleanHost = session.host.removePrefix("http://").removePrefix("https://")
        val url = "$scheme://$cleanHost:${session.port}/api/session/$sessionId/permission"
        val body = FormBody.Builder()
            .add("token", session.token)
            .add("request_id", requestId)
            .add("approved", approved.toString())
            .build()
        val request = Request.Builder().url(url).post(body).build()
        return try {
            OkHttpClient().newCall(request).execute().use { if (it.isSuccessful) Result.success() else Result.retry() }
        } catch (e: Exception) {
            Result.retry()
        }
    }
}

fun registerTokenWithGateway(context: Context, session: com.viktor.littlecoder.net.SessionInfo, fcmToken: String) {
    val scheme = if (session.host.startsWith("https") || session.port == "443") "https" else "http"
    val cleanHost = session.host.removePrefix("http://").removePrefix("https://")
    val url = "$scheme://$cleanHost:${session.port}/api/register_device"
    val body = FormBody.Builder()
        .add("session_id", session.sessionId)
        .add("token", session.token)
        .add("fcm_token", fcmToken)
        .build()
    val request = Request.Builder().url(url).post(body).build()
    Thread { runCatching { OkHttpClient().newCall(request).execute().close() } }.start()
}
