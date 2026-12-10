package io.github.setst.movies

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import java.net.HttpURLConnection
import java.net.URL

/**
 * Installs a newer build of this app from the server (Settings page -> APK) without a browser or a file manager,
 * which Google TV does not have: the APK is streamed into a PackageInstaller session and the system shows its
 * usual "Update this app?" dialog (and, the first time, asks to allow installing from this app).
 */
object Installer {
    const val APK_MIME = "application/vnd.android.package-archive"
    @Volatile private var busy = false

    /** Only an APK of the configured server (its apps/…/lamplit.apk, or movies/app.apk of an older one), started from
     *  the Settings screen. */
    fun install(ctx: Context, url: String) {
        val app = ctx.applicationContext
        val root = Prefs.url(app)
        if (busy || root.isEmpty() || !url.startsWith(root) || !url.endsWith(".apk") || url.contains("..")) return
        busy = true
        toast(app, app.getString(R.string.apk_downloading))
        Thread {
            var session: PackageInstaller.Session? = null
            try {
                val pi = app.packageManager.packageInstaller
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(app.packageName)
                val id = pi.createSession(params)
                session = pi.openSession(id)
                val c = URL(url).openConnection() as HttpURLConnection
                c.connectTimeout = 15000
                c.readTimeout = 30000
                if (c.responseCode != 200) throw Exception("HTTP " + c.responseCode)
                val len = c.contentLengthLong
                c.inputStream.use { inp ->
                    session.openWrite("app.apk", 0, len).use { out ->
                        inp.copyTo(out, 65536)
                        session.fsync(out)
                    }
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
