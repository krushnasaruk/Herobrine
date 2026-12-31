package `in`.takrarsetu.app

import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "in.takrarsetu.app/device")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "isEmulator" -> result.success(Build.HARDWARE in setOf("goldfish", "ranchu"))
                    else -> result.notImplemented()
                }
            }
    }
}
