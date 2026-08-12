package uz.smsgateway.agent

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import uz.smsgateway.agent.api.GatewayApi
import uz.smsgateway.agent.databinding.ActivityMainBinding
import uz.smsgateway.agent.service.GatewayService

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var prefs: Prefs

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { granted ->
        if (granted[Manifest.permission.SEND_SMS] == true) {
            startService()
        } else {
            toast(getString(R.string.err_sms_permission))
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        prefs = Prefs(this)
        binding.serverUrlInput.setText(prefs.serverUrl)
        binding.tokenInput.setText(prefs.deviceToken)

        binding.toggleButton.setOnClickListener { onToggle() }
        binding.testButton.setOnClickListener { onTest() }
        binding.batteryButton.setOnClickListener { requestBatteryExemption() }

        observeService()
    }

    private fun observeService() {
        lifecycleScope.launch {
            GatewayService.running.collect { running ->
                binding.statusText.setText(
                    if (running) R.string.status_running else R.string.status_stopped
                )
                binding.toggleButton.setText(
                    if (running) R.string.btn_stop else R.string.btn_start
                )
                // Ishlab turganda sozlamalarni tasodifan o'zgartirmasin.
                binding.serverUrlInput.isEnabled = !running
                binding.tokenInput.isEnabled = !running
            }
        }
        lifecycleScope.launch {
            GatewayService.logs.collect { lines ->
                binding.logText.text = lines.joinToString("\n")
            }
        }
    }

    /** Kiritilgan qiymatlarni saqlaydi. Bo'sh bo'lsa false qaytaradi. */
    private fun saveInputs(): Boolean {
        val url = binding.serverUrlInput.text.toString().trim()
        val token = binding.tokenInput.text.toString().trim()

        if (url.isEmpty() || token.isEmpty()) {
            toast(getString(R.string.err_fill_fields))
            return false
        }
        prefs.serverUrl = if (url.startsWith("http")) url else "http://$url"
        prefs.deviceToken = token
        return true
    }

    private fun onToggle() {
        if (GatewayService.running.value) {
            prefs.enabled = false
            GatewayService.stop(this)
            return
        }
        if (!saveInputs()) return

        val missing = requiredPermissions().filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isEmpty()) startService() else permissionLauncher.launch(missing.toTypedArray())
    }

    private fun requiredPermissions(): List<String> = buildList {
        add(Manifest.permission.SEND_SMS)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            add(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    private fun startService() {
        prefs.enabled = true
        GatewayService.start(this)
    }

    /** Sozlamalar to'g'riligini SMS yubormasdan tekshiradi. */
    private fun onTest() {
        if (!saveInputs()) return

        binding.testButton.isEnabled = false
        lifecycleScope.launch {
            val api = GatewayApi(prefs.serverUrl, prefs.deviceToken)
            runCatching { api.heartbeat(null, BuildConfig.VERSION_NAME) }
                .onSuccess { toast("Ulandi. Server javobi: $it") }
                .onFailure { toast("Xato: ${it.message}") }
            binding.testButton.isEnabled = true
        }
    }

    /**
     * Batareya optimizatsiyasi yoqilgan bo'lsa, Android servisni uxlatib
     * qo'yadi va SMS'lar kechikadi.
     */
    @SuppressLint("BatteryLife")
    private fun requestBatteryExemption() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return

        val pm = getSystemService(PowerManager::class.java)
        if (pm.isIgnoringBatteryOptimizations(packageName)) {
            toast(getString(R.string.msg_battery_already))
            return
        }
        runCatching {
            startActivity(
                Intent(
                    Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:$packageName"),
                )
            )
        }.onFailure {
            // Ba'zi qurilmalarda bu ekran yo'q -- umumiy sozlamalarni ochamiz.
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    private fun toast(text: String) =
        Toast.makeText(this, text, Toast.LENGTH_LONG).show()
}
