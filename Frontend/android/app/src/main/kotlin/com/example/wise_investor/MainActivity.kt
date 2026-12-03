package com.example.wise_investor

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val channelName = "wiseinvestor/broker_auth"
    private var brokerAuthChannel: MethodChannel? = null
    private var pendingCallbackUri: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        captureCallbackIntent(intent)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "launchAuthUrl" -> {
                    val url = call.argument<String>("url")
                    if (url.isNullOrBlank()) {
                        result.success(false)
                        return@setMethodCallHandler
                    }
                    try {
                        val parsed = Uri.parse(url)
                        val scheme = parsed.scheme?.lowercase()
                        if (scheme != "https" && scheme != "http") {
                            result.success(false)
                            return@setMethodCallHandler
                        }
                        val viewIntent = Intent(Intent.ACTION_VIEW, parsed).apply {
                            addCategory(Intent.CATEGORY_BROWSABLE)
                        }
                        if (viewIntent.resolveActivity(packageManager) != null) {
                            startActivity(viewIntent)
                            result.success(true)
                        } else {
                            result.success(false)
                        }
                    } catch (_: Exception) {
                        result.success(false)
                    }
                }
                "consumePendingCallbackUri" -> {
                    val uri = pendingCallbackUri
                    pendingCallbackUri = null
                    result.success(uri)
                }
                else -> result.notImplemented()
            }
        }
        brokerAuthChannel = channel
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        captureCallbackIntent(intent)
    }

    private fun captureCallbackIntent(intent: Intent?) {
        val data = intent?.data ?: return
        if (data.scheme == "wiseinvestor" && data.host == "broker-callback") {
            val uriString = data.toString()
            pendingCallbackUri = uriString
            brokerAuthChannel?.invokeMethod("onCallbackUri", uriString)
        }
    }
}
