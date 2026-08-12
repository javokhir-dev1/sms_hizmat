package uz.smsgateway.agent

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import uz.smsgateway.agent.service.GatewayService

/** Telefon qayta yonganda servisni avtomatik tiklaydi. */
class BootReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED &&
            intent.action != Intent.ACTION_MY_PACKAGE_REPLACED
        ) return

        val prefs = Prefs(context)
        if (prefs.enabled && prefs.isConfigured) {
            Log.i("BootReceiver", "servis tiklanmoqda")
            GatewayService.start(context)
        }
    }
}
