package com.viktor.littlecoder.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import com.google.firebase.messaging.FirebaseMessaging
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.common.InputImage
import com.viktor.littlecoder.data.SessionStore
import com.viktor.littlecoder.net.SessionInfo
import com.viktor.littlecoder.push.registerTokenWithGateway
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * Scansiona il QR generato da POST /api/pair sul gateway, salva la sessione
 * in modo cifrato e registra subito il token FCM del dispositivo.
 */
class PairingActivity : ComponentActivity() {

    private val executor = Executors.newSingleThreadExecutor()
    private var handled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { ScannerScreen() }
    }

    @Composable
    fun ScannerScreen() {
        AndroidView(modifier = Modifier.fillMaxSize(), factory = { ctx ->
            val previewView = PreviewView(ctx)
            val cameraProviderFuture = ProcessCameraProvider.getInstance(ctx)
            cameraProviderFuture.addListener({
                val provider = cameraProviderFuture.get()
                val preview = androidx.camera.core.Preview.Builder().build()
                    .also { it.setSurfaceProvider(previewView.surfaceProvider) }
                val analysis = ImageAnalysis.Builder().build().also {
                    it.setAnalyzer(executor, ::analyzeFrame)
                }
                provider.unbindAll()
                provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            }, androidx.core.content.ContextCompat.getMainExecutor(ctx))
            previewView
        })
    }

    private fun analyzeFrame(imageProxy: androidx.camera.core.ImageProxy) {
        if (handled) { imageProxy.close(); return }
        val mediaImage = imageProxy.image
        if (mediaImage != null) {
            val image = InputImage.fromMediaImage(mediaImage, imageProxy.imageInfo.rotationDegrees)
            BarcodeScanning.getClient().process(image)
                .addOnSuccessListener { barcodes ->
                    barcodes.firstOrNull()?.rawValue?.let { onQrScanned(it) }
                }
                .addOnCompleteListener { imageProxy.close() }
        } else {
            imageProxy.close()
        }
    }

    private fun onQrScanned(payload: String) {
        if (handled) return
        val json = runCatching { JSONObject(payload) }.getOrNull() ?: return
        val session = SessionInfo(
            host = json.getString("host"),
            port = json.getString("port"),
            sessionId = json.getString("session_id"),
            token = json.getString("token")
        )
        handled = true
        SessionStore.save(this, session)

        FirebaseMessaging.getInstance().token.addOnSuccessListener { fcmToken ->
            registerTokenWithGateway(this, session, fcmToken)
        }

        startActivity(Intent(this, ChatActivity::class.java))
        finish()
    }
}
