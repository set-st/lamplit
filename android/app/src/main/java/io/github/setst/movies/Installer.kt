package io.github.setst.movies

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.widget.Toast
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Installs a newer build of this app from the server (Settings page -> APK) without a browser or a file manager,
 * which Google TV does not have: the APK is streamed into a PackageInstaller session and the system shows its
 * usual "Update this app?" dialog (and, the first time, asks to allow installing from this app).
 */
object Installer {
    const val APK_MIME = "application/vnd.android.package-archive"
    @Volatile private var busy = false

    private const val TAG = "Installer"
    private val SHA256_HEX = Regex("^[0-9a-fA-F]{64}$")
    /** A path under the server's root: plain names joined by "/" (no "..", "?", "#", "\\", "//"), ending in ".apk". */
    private val APK_PATH = Regex("^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*\\.apk$")

    /** Is [rel] (the APK's path under the server's root, e.g. "apps/android/lamplit.apk") a plain file path? */
    fun safePath(rel: String): Boolean = APK_PATH.matches(rel) && !rel.contains("..")

    /** Only an APK of the configured server (its apps/…/lamplit.apk, or movies/app.apk of an older one), started from
     *  the Settings screen. [sha256] (hex) and [size] are what the server's api/ping lists for it: the download is
     *  refused when it does not match them; an older server lists neither (then only logged). */
    fun install(ctx: Context, url: String, sha256: String?, size: Long) {
        val app = ctx.applicationContext
        val root = Prefs.url(app)
        if (busy || root.isEmpty() || !url.startsWith(root) || !safePath(url.removePrefix(root))) return
        val want = sha256?.takeIf { SHA256_HEX.matches(it) }?.lowercase()
        if (want == null) Log.w(TAG, "the server lists no sha256 for $url: installing it unchecked")
        busy = true
        toast(app, app.getString(R.string.apk_downloading))
        Thread {
            var session: PackageInstaller.Session? = null
            var c: HttpURLConnection? = null
            try {
                val pi = app.packageManager.packageInstaller
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(app.packageName)
                val id = pi.createSession(params)
                session = pi.openSession(id)
                val conn = URL(url).openConnection() as HttpURLConnection
                c = conn
                conn.connectTimeout = 15000
                conn.readTimeout = 30000
                conn.instanceFollowRedirects = false      // only the server's own file (a redirect is an error)
                if (conn.responseCode != 200) throw Exception("HTTP " + conn.responseCode)
                val len = if (size > 0) size else conn.contentLengthLong
                val digest = MessageDigest.getInstance("SHA-256")
                var got = 0L
                conn.inputStream.use { inp ->
                    session.openWrite("app.apk", 0, len).use { out ->
                        val buf = ByteArray(65536)
                        while (true) {
                            val n = inp.read(buf)
                            if (n < 0) break
                            digest.update(buf, 0, n)
                            out.write(buf, 0, n)
                            got += n
                        }
                        session.fsync(out)
                    }
                }
                if (got == 0L || (len > 0 && got != len)) throw Exception("incomplete download")
                if (want != null) {
                    val have = digest.digest().joinToString("") { "%02x".format(it) }
                    if (have != want) throw Exception("the download is damaged (sha256 mismatch)")
                }
                var flags = PendingIntent.FLAG_UPDATE_CURRENT
                if (Build.VERSION.SDK_INT >= 31) flags = flags or PendingIntent.FLAG_MUTABLE   // the system adds the result
                val done = PendingIntent.getBroadcast(app, id, Intent(app, InstallReceiver::class.java), flags)
                session.commit(done.intentSender)
                session.close()
            } catch (e: Exception) {
                try { session?.abandon() } catch (_: Exception) {}
                toast(app, app.getString(R.string.apk_failed, e.message ?: e.toString()))
            } finally {
                try { c?.disconnect() } catch (_: Exception) {}
                busy = false
            }
        }.start()
    }

    fun toast(ctx: Context, s: String) = Handler(Looper.getMainLooper()).post { Toast.makeText(ctx, s, Toast.LENGTH_LONG).show() }
}

/** The installer's answer: show its confirmation dialog, or say why it failed (on success the app is restarted). */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        when (val st = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm: Intent? = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                                       else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                if (confirm != null) {
                    confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    try { ctx.startActivity(confirm) } catch (e: Exception) { Installer.toast(ctx, ctx.getString(R.string.apk_failed, e.toString())) }
                }
            }
            PackageInstaller.STATUS_SUCCESS -> {}
            PackageInstaller.STATUS_FAILURE_ABORTED -> {}   // the user said no
            else -> Installer.toast(ctx, ctx.getString(R.string.apk_failed,
                intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "status $st"))
        }
    }
}
