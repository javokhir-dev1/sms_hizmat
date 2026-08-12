package uz.smsgateway.agent.sms

import android.annotation.SuppressLint
import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.telephony.SmsManager
import android.util.Log
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.withTimeout
import uz.smsgateway.agent.api.OutgoingSms
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

sealed interface SendOutcome {
    object Sent : SendOutcome
    data class Failed(val reason: String) : SendOutcome
}

/**
 * SMS'ni yuboradi va operator javobini kutadi.
 *
 * Uzun matn bir nechta qismga bo'linadi -- barcha qismlar muvaffaqiyatli
 * ketgandagina xabar "sent" hisoblanadi. "Delivered" hisoboti keyinroq,
 * ba'zan bir necha daqiqadan keyin keladi, shuning uchun u alohida
 * callback orqali xabar qilinadi.
 */
class SmsSender(
    private val context: Context,
    private val subscriptionId: Int = -1,
    private val onDelivered: (uid: String, ok: Boolean, reason: String?) -> Unit,
) {

    private data class PendingSend(
        val total: Int,
        val deferred: CompletableDeferred<SendOutcome>,
        val done: AtomicInteger = AtomicInteger(0),
    )

    private val pending = ConcurrentHashMap<String, PendingSend>()
    private val requestCounter = AtomicInteger(0)
    private var registered = false

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            val uid = intent?.getStringExtra(EXTRA_UID) ?: return
            when (intent.action) {
                ACTION_SENT -> handleSent(uid, resultCode)
                ACTION_DELIVERED -> handleDelivered(uid, resultCode)
            }
        }
    }

    @SuppressLint("UnspecifiedRegisterReceiverFlag")
    fun start() {
        if (registered) return
        val filter = IntentFilter().apply {
            addAction(ACTION_SENT)
            addAction(ACTION_DELIVERED)
        }
        // Android 14'dan boshlab receiver eksport holatini aniq ko'rsatish shart.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            context.registerReceiver(receiver, filter)
        }
        registered = true
    }

    fun stop() {
        if (!registered) return
        runCatching { context.unregisterReceiver(receiver) }
        registered = false
        pending.clear()
    }

    /** SMS yuboradi va "operatorga topshirildi" javobini kutadi. */
    suspend fun send(sms: OutgoingSms): SendOutcome {
        val manager = smsManager() ?: return SendOutcome.Failed("SmsManager mavjud emas")

        val parts = manager.divideMessage(sms.text)
        val deferred = CompletableDeferred<SendOutcome>()
        pending[sms.uid] = PendingSend(total = parts.size, deferred = deferred)

        val sentIntents = ArrayList<PendingIntent>(parts.size)
        val deliveredIntents = ArrayList<PendingIntent>(parts.size)
        repeat(parts.size) {
            sentIntents.add(pendingIntent(ACTION_SENT, sms.uid))
            deliveredIntents.add(pendingIntent(ACTION_DELIVERED, sms.uid))
        }

        return try {
            manager.sendMultipartTextMessage(
                sms.phone, null, parts, sentIntents, deliveredIntents
            )
            Log.i(TAG, "yuborildi: ${sms.phone} (${parts.size} qism)")

            // Operator javob bermasa cheksiz kutib qolmaslik uchun.
            withTimeout(SEND_TIMEOUT_MS) { deferred.await() }
        } catch (e: TimeoutCancellationException) {
            pending.remove(sms.uid)
            SendOutcome.Failed("operator javobi ${SEND_TIMEOUT_MS / 1000}s ichida kelmadi")
        } catch (e: Exception) {
            pending.remove(sms.uid)
            Log.e(TAG, "yuborishda xato: ${sms.uid}", e)
            SendOutcome.Failed(e.message ?: e.javaClass.simpleName)
        }
    }

    private fun handleSent(uid: String, resultCode: Int) {
        val entry = pending[uid] ?: return

        if (resultCode != Activity.RESULT_OK) {
            pending.remove(uid)
            entry.deferred.complete(SendOutcome.Failed(sentErrorText(resultCode)))
            return
        }
        // Barcha qismlar ketganda tugallangan hisoblanadi.
        if (entry.done.incrementAndGet() >= entry.total) {
            pending.remove(uid)
            entry.deferred.complete(SendOutcome.Sent)
        }
    }

    private fun handleDelivered(uid: String, resultCode: Int) {
        val ok = resultCode == Activity.RESULT_OK
        onDelivered(uid, ok, if (ok) null else "yetkazilmadi (kod $resultCode)")
    }

    private fun pendingIntent(action: String, uid: String): PendingIntent {
        val intent = Intent(action)
            .setPackage(context.packageName)
            .putExtra(EXTRA_UID, uid)

        var flags = PendingIntent.FLAG_UPDATE_CURRENT
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            flags = flags or PendingIntent.FLAG_IMMUTABLE
        }
        // Har bir qism uchun alohida requestCode -- aks holda Android
        // PendingIntent'larni bir xil deb hisoblab, ustiga yozib yuboradi.
        return PendingIntent.getBroadcast(
            context, requestCounter.incrementAndGet(), intent, flags
        )
    }

    @Suppress("DEPRECATION")
    private fun smsManager(): SmsManager? = runCatching {
        val base = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            context.getSystemService(SmsManager::class.java)
        } else {
            SmsManager.getDefault()
        }
        if (subscriptionId >= 0) {
            SmsManager.getSmsManagerForSubscriptionId(subscriptionId)
        } else {
            base
        }
    }.getOrNull()

    private fun sentErrorText(code: Int): String = when (code) {
        SmsManager.RESULT_ERROR_GENERIC_FAILURE -> "umumiy xato"
        SmsManager.RESULT_ERROR_NO_SERVICE -> "tarmoq yo'q"
        SmsManager.RESULT_ERROR_NULL_PDU -> "PDU bo'sh"
        SmsManager.RESULT_ERROR_RADIO_OFF -> "radio o'chiq (parvoz rejimi?)"
        else -> "xato kodi $code"
    }

    private companion object {
        const val TAG = "SmsSender"
        const val ACTION_SENT = "uz.smsgateway.agent.SMS_SENT"
        const val ACTION_DELIVERED = "uz.smsgateway.agent.SMS_DELIVERED"
        const val EXTRA_UID = "uid"
        const val SEND_TIMEOUT_MS = 60_000L
    }
}
