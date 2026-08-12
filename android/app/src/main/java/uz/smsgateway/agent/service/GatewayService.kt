package uz.smsgateway.agent.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.BatteryManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import uz.smsgateway.agent.BuildConfig
import uz.smsgateway.agent.MainActivity
import uz.smsgateway.agent.Prefs
import uz.smsgateway.agent.R
import uz.smsgateway.agent.api.GatewayApi
import uz.smsgateway.agent.api.Report
import uz.smsgateway.agent.sms.SendOutcome
import uz.smsgateway.agent.sms.SmsSender
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentLinkedQueue

/**
 * Doimiy ishlaydigan servis: serverdan xabar so'raydi, SMS yuboradi,
 * natijani qaytaradi.
 */
class GatewayService : Service() {

    private lateinit var prefs: Prefs
    private lateinit var sender: SmsSender
    private var api: GatewayApi? = null
    private var wakeLock: PowerManager.WakeLock? = null

    private val scope = CoroutineScope(SupervisorJob())
    private var loopJob: Job? = null

    /** Keyingi so'rovda yuboriladigan hisobotlar (delivery report'lar ham). */
    private val outbox = ConcurrentLinkedQueue<Report>()

    private var pollIntervalMs = 10_000L
    private var consecutiveErrors = 0
    private var sentCount = 0

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        sender = SmsSender(this, prefs.subscriptionId) { uid, ok, reason ->
            // Yetkazilganlik hisoboti keyinroq keladi -- navbatga qo'yamiz.
            outbox.add(Report(uid, if (ok) "delivered" else "failed", reason))
            log(if (ok) "yetkazildi" else "yetkazilmadi: $reason")
        }
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopEverything()
            return START_NOT_STICKY
        }

        if (!prefs.isConfigured) {
            log("sozlamalar to'liq emas -- server manzili yoki token yo'q")
            stopEverything()
            return START_NOT_STICKY
        }

        startForeground(NOTIFICATION_ID, buildNotification("Ishga tushmoqda..."))

        if (loopJob?.isActive != true) {
            api = GatewayApi(prefs.serverUrl, prefs.deviceToken)
            sender.start()
            acquireWakeLock()
            _running.value = true
            loopJob = scope.launch { runLoop() }
        }

        // Tizim servisni o'ldirsa, qayta ishga tushirsin.
        return START_STICKY
    }

    private suspend fun runLoop() {
        var cycle = 0

        while (scope.isActive) {
            try {
                acquireWakeLock()  // muddatni uzaytiradi
                flushReports()

                val result = api!!.poll(max = 5)
                pollIntervalMs = result.pollIntervalSeconds.coerceIn(3, 300) * 1000L
                consecutiveErrors = 0

                for (sms in result.messages) {
                    log("yuborilmoqda: ${maskPhone(sms.phone)}")
                    when (val outcome = sender.send(sms)) {
                        is SendOutcome.Sent -> {
                            outbox.add(Report(sms.uid, "sent"))
                            sentCount++
                            log("operatorga topshirildi: ${maskPhone(sms.phone)}")
                        }
                        is SendOutcome.Failed -> {
                            outbox.add(Report(sms.uid, "failed", outcome.reason))
                            log("xato: ${outcome.reason}")
                        }
                    }
                    flushReports()
                    // Operator spam deb hisoblamasligi uchun kichik tanaffus.
                    delay(BETWEEN_SMS_DELAY_MS)
                }

                if (cycle % HEARTBEAT_EVERY_CYCLES == 0) sendHeartbeat()

                updateNotification(
                    if (result.messages.isEmpty()) "Kutilmoqda (yuborilgan: $sentCount)"
                    else "Yuborilgan: $sentCount"
                )
                cycle++
                delay(pollIntervalMs)

            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                consecutiveErrors++
                val backoff = backoffMs()
                log("ulanish xatosi: ${e.message} -- ${backoff / 1000}s dan keyin qayta")
                updateNotification("Ulanish yo'q (${consecutiveErrors}-urinish)")
                delay(backoff)
            }
        }
    }

    /** Serverga ulanib bo'lmasa, so'rov chastotasini asta-sekin kamaytiramiz. */
    private fun backoffMs(): Long {
        val multiplier = 1L shl minOf(consecutiveErrors - 1, 5)  // 1,2,4,...,32
        return minOf(pollIntervalMs * multiplier, MAX_BACKOFF_MS)
    }

    private suspend fun flushReports() {
        if (outbox.isEmpty()) return

        val batch = buildList {
            while (size < 50) add(outbox.poll() ?: break)
        }
        if (batch.isEmpty()) return

        try {
            api!!.report(batch)
        } catch (e: Exception) {
            // Yuborib bo'lmadi -- yo'qotmaslik uchun navbatga qaytaramiz.
            outbox.addAll(batch)
            throw e
        }
    }

    private suspend fun sendHeartbeat() {
        runCatching { api!!.heartbeat(batteryLevel(), BuildConfig.VERSION_NAME) }
    }

    private fun batteryLevel(): Int? {
        val bm = getSystemService(Context.BATTERY_SERVICE) as? BatteryManager ?: return null
        val level = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        return level.takeIf { it in 0..100 }
    }

    private fun stopEverything() {
        _running.value = false
        loopJob?.cancel()
        loopJob = null
        sender.stop()
        releaseWakeLock()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        _running.value = false
        sender.stop()
        releaseWakeLock()
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    // --- Wake lock ---

    /**
     * Har siklda muddat bilan qayta olinadi. Muddatsiz olinsa va servis
     * g'ayritabiiy to'xtasa, lock osilib qolib batareyani yeb qo'yadi.
     */
    private fun acquireWakeLock() {
        val lock = wakeLock ?: run {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SmsGateway::loop")
                .also { it.setReferenceCounted(false); wakeLock = it }
        }
        lock.acquire(WAKELOCK_TIMEOUT_MS)
    }

    private fun releaseWakeLock() {
        runCatching { if (wakeLock?.isHeld == true) wakeLock?.release() }
        wakeLock = null
    }

    // --- Bildirishnoma ---

    private fun createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(
            CHANNEL_ID,
            "SMS Gateway servisi",
            NotificationManager.IMPORTANCE_LOW,  // ovozsiz
        ).apply { description = "Servis ishlab turganini bildiradi" }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val stop = PendingIntent.getService(
            this, 1, Intent(this, GatewayService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION") Notification.Builder(this)
        }

        return builder
            .setContentTitle("SMS Gateway ishlayapti")
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(
                Notification.Action.Builder(null as Icon?, "To'xtatish", stop).build()
            )
            .build()
    }

    private fun updateNotification(text: String) {
        getSystemService(NotificationManager::class.java)
            .notify(NOTIFICATION_ID, buildNotification(text))
    }

    private fun log(message: String) {
        Log.i(TAG, message)
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        _logs.value = (listOf("$stamp  $message") + _logs.value).take(MAX_LOG_LINES)
    }

    companion object {
        private const val TAG = "GatewayService"
        private const val CHANNEL_ID = "gateway_service"
        private const val NOTIFICATION_ID = 1001
        private const val ACTION_STOP = "uz.smsgateway.agent.STOP"

        private const val BETWEEN_SMS_DELAY_MS = 2_000L
        private const val MAX_BACKOFF_MS = 300_000L
        private const val HEARTBEAT_EVERY_CYCLES = 6
        private const val MAX_LOG_LINES = 100
        private const val WAKELOCK_TIMEOUT_MS = 10 * 60 * 1000L

        private val _running = MutableStateFlow(false)
        val running: StateFlow<Boolean> = _running.asStateFlow()

        private val _logs = MutableStateFlow<List<String>>(emptyList())
        val logs: StateFlow<List<String>> = _logs.asStateFlow()

        fun start(context: Context) {
            val intent = Intent(context, GatewayService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            context.startService(
                Intent(context, GatewayService::class.java).setAction(ACTION_STOP)
            )
        }

        /** Raqamning o'rtasini yashiradi -- loglarda to'liq raqam turmasin. */
        fun maskPhone(phone: String): String =
            if (phone.length < 8) phone
            else phone.take(5) + "*".repeat(phone.length - 7) + phone.takeLast(2)
    }
}
