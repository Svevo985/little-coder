package com.viktor.littlecoder.ui

import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import com.viktor.littlecoder.data.SessionStore
import com.viktor.littlecoder.net.RemoteEvent
import com.viktor.littlecoder.net.SessionInfo
import com.viktor.littlecoder.net.SlashCommandInfo
import com.viktor.littlecoder.net.WebSocketManager
import kotlinx.coroutines.launch

sealed class ChatItem {
    data class UserMessage(val text: String) : ChatItem()
    data class AssistantMessage(val id: String, var text: String, var isComplete: Boolean = false) : ChatItem()
    data class ToolExecution(
        val toolCallId: String,
        val name: String,
        val argsJson: String,
        var resultText: String = "",
        var isError: Boolean = false,
        var isFinished: Boolean = false
    ) : ChatItem()
    data class StatusLog(val message: String, val level: String) : ChatItem()
    data class PermissionCard(
        val id: String,
        val method: String,
        val summary: String,
        val options: List<String>
    ) : ChatItem()
}

class ChatActivity : ComponentActivity() {

    private var sessionInfo: SessionInfo? = null
    private var wsManager: WebSocketManager? = null

    private val chatItems = mutableStateListOf<ChatItem>()
    private var isAgentRunning by mutableStateOf(false)
    private var isConnected by mutableStateOf(false)
    private var availableCommands = mutableStateListOf<SlashCommandInfo>()
    private var activePermissionCard by mutableStateOf<ChatItem.PermissionCard?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val session = SessionStore.get(this)
        if (session == null) {
            startActivity(Intent(this, PairingActivity::class.java))
            finish()
            return
        }
        sessionInfo = session
        wsManager = WebSocketManager(session)

        // Comandi predefiniti fallback (compresi comandi metodologici del Trio)
        availableCommands.addAll(
            listOf(
                SlashCommandInfo("planner", "Trio Loop: Analisi, scomposizione e criteri di accettazione", "trio"),
                SlashCommandInfo("coder", "Trio Loop: Implementazione fedele del piano e fix mirati", "trio"),
                SlashCommandInfo("critic", "Trio Loop: Review, esecuzione test e verdetto", "trio"),
                SlashCommandInfo("workflow", "Trio Loop: Mostra lo stato del ciclo e verdetto", "trio"),
                SlashCommandInfo("compact", "Compatta la memoria della conversazione", "system"),
                SlashCommandInfo("help", "Mostra l'aiuto dei comandi slash", "system"),
                SlashCommandInfo("clear", "Pulisce la cronologia visiva", "system")
            )
        )

        lifecycleScope.launch {
            wsManager?.events?.collect { event ->
                handleRemoteEvent(event)
            }
        }

        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = Color(0xFF89B4FA),
                    surface = Color(0xFF1E1E2E),
                    background = Color(0xFF181825),
                    onBackground = Color(0xFFCDD6F4)
                )
            ) {
                ChatScreen(
                    items = chatItems,
                    isConnected = isConnected,
                    isAgentRunning = isAgentRunning,
                    activePermission = activePermissionCard,
                    commands = availableCommands,
                    onSend = { text -> sendPrompt(text) },
                    onAbort = { sendAbort() },
                    onResolvePermission = { reqId, approved, valStr ->
                        resolvePermission(reqId, approved, valStr)
                    },
                    onUnpair = {
                        SessionStore.clear(this)
                        startActivity(Intent(this, PairingActivity::class.java))
                        finish()
                    }
                )
            }
        }
    }

    override fun onResume() {
        super.onResume()
        wsManager?.connect()
        isConnected = true
    }

    override fun onPause() {
        super.onPause()
        // Mantiene la connessione o riconnette al resume
    }

    override fun onDestroy() {
        super.onDestroy()
        wsManager?.close()
    }

    private fun handleRemoteEvent(event: RemoteEvent) {
        when (event) {
            is RemoteEvent.AssistantDelta -> {
                isAgentRunning = true
                val last = chatItems.lastOrNull()
                if (last is ChatItem.AssistantMessage && !last.isComplete) {
                    last.text += event.text
                    // Trigger recomposition
                    val idx = chatItems.size - 1
                    chatItems[idx] = last.copy(text = last.text)
                } else {
                    chatItems.add(ChatItem.AssistantMessage(id = event.seq.toString(), text = event.text))
                }
            }

            is RemoteEvent.ToolCall -> {
                isAgentRunning = true
                chatItems.add(
                    ChatItem.ToolExecution(
                        toolCallId = event.toolCallId,
                        name = event.name,
                        argsJson = event.argsJson
                    )
                )
            }

            is RemoteEvent.ToolResult -> {
                val idx = chatItems.indexOfLast { it is ChatItem.ToolExecution && it.toolCallId == event.toolCallId }
                if (idx != -1) {
                    val tool = chatItems[idx] as ChatItem.ToolExecution
                    chatItems[idx] = tool.copy(
                        resultText = event.text,
                        isError = event.isError,
                        isFinished = true
                    )
                }
            }

            is RemoteEvent.PermissionRequest -> {
                val card = ChatItem.PermissionCard(
                    id = event.requestId,
                    method = event.method,
                    summary = event.summary,
                    options = event.options
                )
                activePermissionCard = card
                chatItems.add(card)
            }

            is RemoteEvent.StatusUpdate -> {
                chatItems.add(ChatItem.StatusLog(event.message, event.level))
            }

            is RemoteEvent.TurnEnd, is RemoteEvent.AgentEnd -> {
                isAgentRunning = false
                val last = chatItems.lastOrNull()
                if (last is ChatItem.AssistantMessage) {
                    last.isComplete = true
                }
            }

            is RemoteEvent.ProcessExited -> {
                isAgentRunning = false
                chatItems.add(ChatItem.StatusLog("Processo completato (code: ${event.code})", "info"))
            }

            is RemoteEvent.AvailableCommands -> {
                if (event.commands.isNotEmpty()) {
                    availableCommands.clear()
                    availableCommands.addAll(event.commands)
                }
            }

            is RemoteEvent.Error -> {
                chatItems.add(ChatItem.StatusLog("Errore: ${event.message}", "error"))
            }

            else -> {}
        }
    }

    private fun sendPrompt(text: String) {
        if (text.isBlank()) return
        chatItems.add(ChatItem.UserMessage(text))
        isAgentRunning = true
        wsManager?.sendPrompt(text)
    }

    private fun sendAbort() {
        wsManager?.sendAbort()
        isAgentRunning = false
        Toast.makeText(this, "Comando di ABORT inviato a Little Coder", Toast.LENGTH_SHORT).show()
    }

    private fun resolvePermission(requestId: String, approved: Boolean, value: String = "") {
        wsManager?.resolvePermission(requestId, approved, value)
        if (activePermissionCard?.id == requestId) {
            activePermissionCard = null
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    items: List<ChatItem>,
    isConnected: Boolean,
    isAgentRunning: Boolean,
    activePermission: ChatItem.PermissionCard?,
    commands: List<SlashCommandInfo>,
    onSend: (String) -> Unit,
    onAbort: () -> Unit,
    onResolvePermission: (String, Boolean, String) -> Unit,
    onUnpair: () -> Unit
) {
    var inputText by remember { mutableStateOf("") }
    var showSlashMenu by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()

    LaunchedEffect(items.size) {
        if (items.isNotEmpty()) {
            listState.animateScrollToItem(items.size - 1)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("Little Coder Remote", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(
                                modifier = Modifier
                                    .size(8.dp)
                                    .background(
                                        if (isConnected) Color(0xFFA6E3A1) else Color(0xFFF38BA8),
                                        shape = RoundedCornerShape(50)
                                    )
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                text = if (isAgentRunning) "In elaborazione..." else if (isConnected) "Connesso" else "Disconnesso",
                                fontSize = 12.sp,
                                color = Color.Gray
                            )
                        }
                    }
                },
                actions = {
                    if (isAgentRunning) {
                        Button(
                            onClick = onAbort,
                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFF38BA8)),
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp)
                        ) {
                            Icon(Icons.Default.Stop, contentDescription = "STOP", tint = Color.White)
                            Spacer(modifier = Modifier.width(4.dp))
                            Text("STOP", fontWeight = FontWeight.Bold, color = Color.White)
                        }
                    }
                    IconButton(onClick = onUnpair) {
                        Icon(Icons.Default.QrCodeScanner, contentDescription = "Nuovo Pairing")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color(0xFF1E1E2E))
            )
        },
        containerColor = Color(0xFF181825)
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            // Lista Messaggi
            LazyColumn(
                state = listState,
                modifier = Modifier
                    .weight(1f)
                    .padding(horizontal = 12.dp)
            ) {
                items(items) { item ->
                    Spacer(modifier = Modifier.height(8.dp))
                    when (item) {
                        is ChatItem.UserMessage -> UserBubble(item.text)
                        is ChatItem.AssistantMessage -> AssistantBubble(item.text)
                        is ChatItem.ToolExecution -> ToolBubble(item)
                        is ChatItem.StatusLog -> StatusBubble(item)
                        is ChatItem.PermissionCard -> PermissionBubble(item, onResolvePermission)
                    }
                }
            }

            // Menu Popover Comandi Slash
            if (showSlashMenu) {
                SlashCommandMenu(
                    commands = commands,
                    onSelect = { cmd ->
                        inputText = "/${cmd.name} "
                        showSlashMenu = false
                    },
                    onDismiss = { showSlashMenu = false }
                )
            }

            // Scheda di Permesso Attiva in Evidenza
            activePermission?.let { perm ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF313244)),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(8.dp)
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text("⚠️ Permesso richiesto", fontWeight = FontWeight.Bold, color = Color(0xFFFAB387))
                        Text(perm.summary, fontSize = 14.sp, color = Color.White)
                        Spacer(modifier = Modifier.height(8.dp))
                        Row {
                            Button(
                                onClick = { onResolvePermission(perm.id, true, "") },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFA6E3A1)),
                                modifier = Modifier.weight(1f)
                            ) {
                                Text("Approva", color = Color.Black, fontWeight = FontWeight.Bold)
                            }
                            Spacer(modifier = Modifier.width(8.dp))
                            Button(
                                onClick = { onResolvePermission(perm.id, false, "") },
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFF38BA8)),
                                modifier = Modifier.weight(1f)
                            ) {
                                Text("Nega", color = Color.White, fontWeight = FontWeight.Bold)
                            }
                        }
                    }
                }
            }

            // Input Bar
            Surface(
                color = Color(0xFF1E1E2E),
                tonalElevation = 4.dp
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    IconButton(onClick = { showSlashMenu = !showSlashMenu }) {
                        Text("/", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Color(0xFF89B4FA))
                    }

                    OutlinedTextField(
                        value = inputText,
                        onValueChange = {
                            inputText = it
                            if (it.startsWith("/") && !showSlashMenu) {
                                showSlashMenu = true
                            }
                        },
                        placeholder = { Text("Chiedi a Little Coder o usa /...") },
                        modifier = Modifier.weight(1f),
                        maxLines = 4,
                        shape = RoundedCornerShape(20.dp)
                    )

                    Spacer(modifier = Modifier.width(8.dp))

                    IconButton(
                        onClick = {
                            onSend(inputText)
                            inputText = ""
                            showSlashMenu = false
                        },
                        enabled = inputText.isNotBlank()
                    ) {
                        Icon(
                            Icons.Default.Send,
                            contentDescription = "Invia",
                            tint = if (inputText.isNotBlank()) Color(0xFF89B4FA) else Color.Gray
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun UserBubble(text: String) {
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Surface(
            color = Color(0xFF89B4FA),
            shape = RoundedCornerShape(16.dp, 16.dp, 2.dp, 16.dp),
            modifier = Modifier.widthIn(max = 280.dp)
        ) {
            Text(text, modifier = Modifier.padding(12.dp), color = Color(0xFF11111B), fontSize = 15.sp)
        }
    }
}

@Composable
fun AssistantBubble(text: String) {
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Surface(
            color = Color(0xFF313244),
            shape = RoundedCornerShape(16.dp, 16.dp, 16.dp, 2.dp),
            modifier = Modifier.fillMaxWidth(0.9f)
        ) {
            Text(text, modifier = Modifier.padding(12.dp), color = Color(0xFFCDD6F4), fontSize = 15.sp)
        }
    }
}

@Composable
fun ToolBubble(tool: ChatItem.ToolExecution) {
    var expanded by remember { mutableStateOf(false) }

    Surface(
        color = Color(0xFF181825),
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .clickable { expanded = !expanded }
    ) {
        Column(modifier = Modifier.padding(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    imageVector = if (tool.isFinished) (if (tool.isError) Icons.Default.Error else Icons.Default.CheckCircle) else Icons.Default.Build,
                    contentDescription = null,
                    tint = if (tool.isFinished) (if (tool.isError) Color(0xFFF38BA8) else Color(0xFFA6E3A1)) else Color(0xFFFAB387),
                    modifier = Modifier.size(16.dp)
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text("Tool: ${tool.name}", fontWeight = FontWeight.Bold, fontSize = 13.sp, color = Color(0xFF89B4FA))
                Spacer(modifier = Modifier.weight(1f))
                Icon(
                    imageVector = if (expanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore,
                    contentDescription = null,
                    tint = Color.Gray
                )
            }
            if (expanded) {
                Spacer(modifier = Modifier.height(4.dp))
                Text("Args: ${tool.argsJson}", fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = Color.LightGray)
                if (tool.resultText.isNotBlank()) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text("Result: ${tool.resultText}", fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = Color(0xFFA6E3A1))
                }
            }
        }
    }
}

@Composable
fun StatusBubble(status: ChatItem.StatusLog) {
    Text(
        text = "ℹ️ ${status.message}",
        fontSize = 12.sp,
        color = Color.Gray,
        modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
    )
}

@Composable
fun PermissionBubble(perm: ChatItem.PermissionCard, onResolve: (String, Boolean, String) -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = Color(0xFF45475A)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(10.dp)) {
            Text("🔒 Richiesta Autorizzazione [${perm.method}]", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = Color(0xFFFAB387))
            Text(perm.summary, fontSize = 14.sp, color = Color.White)
            Spacer(modifier = Modifier.height(6.dp))
            Row {
                Button(
                    onClick = { onResolve(perm.id, true, "") },
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFA6E3A1)),
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Approva", color = Color.Black)
                }
                Spacer(modifier = Modifier.width(8.dp))
                Button(
                    onClick = { onResolve(perm.id, false, "") },
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFF38BA8)),
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Nega", color = Color.White)
                }
            }
        }
    }
}

@Composable
fun SlashCommandMenu(
    commands: List<SlashCommandInfo>,
    onSelect: (SlashCommandInfo) -> Unit,
    onDismiss: () -> Unit
) {
    Surface(
        color = Color(0xFF313244),
        shape = RoundedCornerShape(12.dp),
        tonalElevation = 8.dp,
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(max = 220.dp)
            .padding(8.dp)
    ) {
        LazyColumn(modifier = Modifier.padding(4.dp)) {
            items(commands) { cmd ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { onSelect(cmd) }
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("/${cmd.name}", fontWeight = FontWeight.Bold, color = Color(0xFF89B4FA), fontSize = 15.sp)
                    Spacer(modifier = Modifier.width(12.dp))
                    Text(cmd.description, fontSize = 13.sp, color = Color.LightGray, maxLines = 1)
                }
                Divider(color = Color(0xFF45475A))
            }
        }
    }
}
