package uz.smsgateway.agent.api

import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.HttpURLConnection
import java.net.URL

/** Serverdan olingan bitta SMS topshirig'i. */
data class OutgoingSms(val uid: String, val phone: String, val text: String)

data class PollResult(
    val messages: List<OutgoingSms>,
    val pollIntervalSeconds: Int,
)

/** Telefondan serverga yuboriladigan hisobot. */
data class Report(val uid: String, val status: String, val error: String? = null)

class ApiException(message: String, val code: Int = 0) : Exception(message)

/**
 * Serverga HTTP orqali murojaat qiladi.
 *
 * Uchinchi tomon kutubxonasisiz -- HttpURLConnection Android'ning o'zida bor,
 * shu sabab APK kichik bo'ladi va bog'liqlik muammosi chiqmaydi.
 */
class GatewayApi(private val baseUrl: String, private val deviceToken: String) {

    suspend fun poll(max: Int = 5): PollResult = withContext(Dispatchers.IO) {
        val body = request("GET", "/api/v1/device/poll?max=$max", null)
        val json = JSONObject(body)
        val arr = json.getJSONArray("messages")

        val messages = (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            OutgoingSms(
                uid = o.getString("uid"),
                phone = o.getString("phone"),
                text = o.getString("text"),
            )
        }
        PollResult(messages, json.optInt("poll_interval_seconds", 10))
    }

    suspend fun report(reports: List<Report>) = withContext(Dispatchers.IO) {
        if (reports.isEmpty()) return@withContext

        val arr = JSONArray()
        reports.forEach { r ->
            arr.put(
                JSONObject().apply {
                    put("uid", r.uid)
                    put("status", r.status)
                    r.error?.let { put("error", it.take(255)) }
                }
            )
        }
        request("POST", "/api/v1/device/report", JSONObject().put("reports", arr))
        Unit
    }

    suspend fun heartbeat(battery: Int?, version: String): String =
        withContext(Dispatchers.IO) {
            val payload = JSONObject().apply {
                battery?.let { put("battery_level", it) }
                put("app_version", version)
            }
            request("POST", "/api/v1/device/heartbeat", payload)
        }

    private fun request(method: String, path: String, body: JSONObject?): String {
        val conn = (URL(baseUrl + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            setRequestProperty("X-Device-Token", deviceToken)
            setRequestProperty("Accept", "application/json")
            connectTimeout = 15_000
            readTimeout = 30_000
        }

        try {
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toString().toByteArray()) }
            }

            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader()?.use(BufferedReader::readText).orEmpty()

            if (code !in 200..299) {
                Log.w(TAG, "$method $path -> $code: $text")
                throw ApiException(extractDetail(text) ?: "HTTP $code", code)
            }
            return text
        } finally {
            conn.disconnect()
        }
    }

    /** FastAPI xatoni {"detail": "..."} ko'rinishida qaytaradi. */
    private fun extractDetail(body: String): String? = runCatching {
        JSONObject(body).get("detail").toString()
    }.getOrNull()

    private companion object {
        const val TAG = "GatewayApi"
    }
}
