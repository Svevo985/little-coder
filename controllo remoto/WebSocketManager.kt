package com.viktor.littlecoder.net

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.delay
import okhttp3.*
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class SessionInfo(val host: String, val port: String, val sessionId: String, val token: String)

data class SlashCommandInfo(val name: String, val description: String, val source: String)

sealed class RemoteEvent {
    data class AssistantDelta(val seq: Int, val text: String) : RemoteEvent()
    data class ToolCall(val seq: Int, val toolCallId: String, val name: String, val argsJson: String) : RemoteEvent()
    data class ToolResult(val seq: Int, val toolCallId: String, val name: String, val text: String, val isError: Boolean) : RemoteEvent()
    data class PermissionRequest(val seq: Int, val requestId: String, val method: String, val summary: String, val options: List<String>) : RemoteEvent()
    data class StatusUpdate(val seq: Int, val message: String, val level: String) : RemoteEvent()
    data class TurnEnd(val seq: Int) : RemoteEvent()
    data class AgentEnd(val seq: Int) : RemoteEvent()
    data class ProcessExited(val seq: Int, val code: Int?) : RemoteEvent()
    data class AvailableCommands(val commands: List<SlashCommandInfo>) : RemoteEvent()
    data class Error(val seq: Int, val message: String) : RemoteEvent()
    data class Unknown(val seq: Int, val type: String) : RemoteEvent()
}

/**
 * Gestisce la connessione WebSocket verso il gateway (raggiungibile via Tailscale),
 * con riconnessione automatica a backoff esponenziale e resume dall'ultimo seq visto.
 */
class WebSocketManager(private val session: SessionInfo) {

    private val client = OkHttpClient.Builder()
        .pingInterval(20, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    private var ws: WebSocket? = null
    private var lastSeq = 0
    private var backoffMs = 1000L
    private var manuallyClosed = false

    private val _events = MutableSharedFlow<RemoteEvent>(extraBufferCapacity = 128)
    val events: SharedFlow<RemoteEvent> = _events

    fun connect() {
        manuallyClosed = false
        val scheme = if (session.host.startsWith("https") || session.port == "443") "wss" else "ws"
        val cleanHost = session.host.removePrefix("http://").removePrefix("https://")
        val url = "$scheme://$cleanHost:${session.port}/ws/${session.sessionId}" +
                "?token=${session.token}&since=$lastSeq"
        val request = Request.Builder().url(url).build()
        ws = client.newWebSocket(request, listener)
    }

    fun sendPrompt(text: String) {
        val msg = JSONObject().put("type", "send_prompt").put("text", text)
        ws?.send(msg.toString())
    }

    fun sendAbort() {
        ws?.send(JSONObject().put("type", "abort").toString())
    }

    fun resolvePermission(requestId: String, approved: Boolean, value: String = "") {
        val msg = JSONObject()
            .put("type", "resolve_permission")
            .put("request_id", requestId)
            .put("approved", approved)
            .put("value", value)
        ws?.send(msg.toString())
    }

    fun requestCommands() {
        val msg = JSONObject().put("type", "get_commands")
        ws?.send(msg.toString())
    }

    fun close() {
        manuallyClosed = true
        ws?.close(1000, "client closing")
    }

    private val listener = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            backoffMs = 1000L
            requestCommands()
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            val json = JSONObject(text)
            val seq = json.optInt("seq", 0)
            if (seq > 0) {
                lastSeq = maxOf(lastSeq, seq)
            }
            val type = json.getString("type")
            val payload = json.optJSONObject("payload") ?: JSONObject()
            
            val event = when (type) {
                "assistant_delta" -> RemoteEvent.AssistantDelta(seq, payload.optString("text"))
                "tool_call" -> RemoteEvent.ToolCall(
                    seq,
                    payload.optString("tool_call_id"),
                    payload.optString("name"),
                    payload.optJSONObject("args")?.toString() ?: "{}"
                )
                "tool_result" -> RemoteEvent.ToolResult(
                    seq,
                    payload.optString("tool_call_id"),
                    payload.optString("name"),
                    payload.optString("text"),
                    payload.optBoolean("is_error", false)
                )
                "permission_request" -> {
                    val optsArray = payload.optJSONArray("options")
                    val optsList = mutableListOf<String>()
                    if (optsArray != null) {
                        for (i in 0 until optsArray.length()) {
                            optsList.add(optsArray.getString(i))
                        }
                    }
                    RemoteEvent.PermissionRequest(
                        seq,
                        payload.optString("id"),
                        payload.optString("method", "confirm"),
                        payload.optString("summary"),
                        optsList
                    )
                }
                "status_update" -> RemoteEvent.StatusUpdate(
                    seq,
                    payload.optString("message"),
                    payload.optString("level", "info")
                )
                "turn_end" -> RemoteEvent.TurnEnd(seq)
                "agent_end" -> RemoteEvent.AgentEnd(seq)
                "process_exited" -> RemoteEvent.ProcessExited(
                    seq, if (payload.has("code")) payload.optInt("code") else null
                )
                "available_commands" -> {
                    val cmdsArray = payload.optJSONArray("commands")
                    val cmdsList = mutableListOf<SlashCommandInfo>()
                    if (cmdsArray != null) {
                        for (i in 0 until cmdsArray.length()) {
                            val obj = cmdsArray.getJSONObject(i)
                            cmdsList.add(
                                SlashCommandInfo(
                                    name = obj.optString("name"),
                                    description = obj.optString("description", ""),
                                    source = obj.optString("source", "extension")
                                )
                            )
                        }
                    }
                    RemoteEvent.AvailableCommands(cmdsList)
                }
                "error" -> RemoteEvent.Error(seq, payload.optString("message"))
                else -> RemoteEvent.Unknown(seq, type)
            }
            _events.tryEmit(event)
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            scheduleReconnect()
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            if (!manuallyClosed) scheduleReconnect()
        }
    }

    private fun scheduleReconnect() {
        if (manuallyClosed) return
        android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
            backoffMs = (backoffMs * 2).coerceAtMost(30_000)
            connect()
        }, backoffMs)
    }
}
