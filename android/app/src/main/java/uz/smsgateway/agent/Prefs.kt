package uz.smsgateway.agent

import android.content.Context

/** Server manzili, qurilma tokeni va servis holati. */
class Prefs(context: Context) {

    private val sp = context.applicationContext
        .getSharedPreferences("sms_gateway", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = sp.getString(KEY_URL, "") ?: ""
        set(value) = sp.edit().putString(KEY_URL, value.trim().trimEnd('/')).apply()

    var deviceToken: String
        get() = sp.getString(KEY_TOKEN, "") ?: ""
        set(value) = sp.edit().putString(KEY_TOKEN, value.trim()).apply()

    /** Foydalanuvchi servisni yoqganmi -- telefon qayta yonganda shunga qaraymiz. */
    var enabled: Boolean
        get() = sp.getBoolean(KEY_ENABLED, false)
        set(value) = sp.edit().putBoolean(KEY_ENABLED, value).apply()

    /** Ikkinchi SIM'ni tanlash uchun. -1 = tizim standarti. */
    var subscriptionId: Int
        get() = sp.getInt(KEY_SUB_ID, -1)
        set(value) = sp.edit().putInt(KEY_SUB_ID, value).apply()

    val isConfigured: Boolean
        get() = serverUrl.isNotEmpty() && deviceToken.isNotEmpty()

    private companion object {
        const val KEY_URL = "server_url"
        const val KEY_TOKEN = "device_token"
        const val KEY_ENABLED = "enabled"
        const val KEY_SUB_ID = "subscription_id"
    }
}
