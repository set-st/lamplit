package io.github.setst.movies

import android.os.Bundle
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.appbar.MaterialToolbar
import com.google.android.material.materialswitch.MaterialSwitch
import com.google.android.material.slider.Slider
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import javax.net.ssl.SSLException

/**
 * The app's settings screen (Material 3), opened from the gear of the bottom bar, the Menu key, the page's Settings,
 * the error screen or the Back dialog; on the first start it asks for the server address.
 * - Server: its root address. Before saving it is checked (the server's api/ping says "lamplit"; a server set up before
 *   it is known by its Movies, movies/api/ping): a section's address ("…/movies/") is cut to the server and https on a
 *   plain-http server is put right by itself; anything else is explained, and "Save anyway" keeps it.
 * - Tabs at the bottom (a section that does not run on the server is marked), their captions, the paddings of the bar,
 *   keeping the screen on: applied at once.
 * - App: the installed version and the one the server offers (api/ping "android"; an older server: movies/api/ping
 *   "apk"), with a button to install it.
 */
class SettingsActivity : AppCompatActivity() {
    private lateinit var layout: TextInputLayout
    private lateinit var input: TextInputEditText
    private lateinit var save: Button
    private var force = false          // the check failed once: the next Save keeps the address as typed
    private var checking = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_settings)
        findViewById<MaterialToolbar>(R.id.toolbar).setNavigationOnClickListener { finish() }

        layout = findViewById(R.id.addressLayout)
        input = findViewById(R.id.address)
        save = findViewById(R.id.save)
        input.setText(Prefs.url(this).ifEmpty { "http://" })
        input.setSelection(input.text?.length ?: 0)
        save.setOnClickListener { done() }
        input.setOnEditorActionListener { _, action, ev ->
            if (action == EditorInfo.IME_ACTION_DONE || (ev != null && ev.keyCode == KeyEvent.KEYCODE_ENTER)) { done(); true } else false
        }
        input.addTextChangedListener(object : android.text.TextWatcher {    // a new address is checked again
            override fun afterTextChanged(e: android.text.Editable?) {
                if (force) { force = false; save.text = getString(R.string.save) }
                layout.error = null
            }
            override fun beforeTextChanged(a: CharSequence?, b: Int, c: Int, d: Int) {}
            override fun onTextChanged(a: CharSequence?, b: Int, c: Int, d: Int) {}
        })

        // tabs: on and off at once (at least one stays on)
        val switches = listOf(
            "movies" to findViewById<MaterialSwitch>(R.id.tabMovies),
            "music" to findViewById<MaterialSwitch>(R.id.tabMusic),
            "books" to findViewById<MaterialSwitch>(R.id.tabBooks),
            "tube" to findViewById<MaterialSwitch>(R.id.tabTube))
        this.switches = switches
        for ((key, sw) in switches) {
            sw.isChecked = Prefs.tab(this, key)
            sw.setOnCheckedChangeListener { v, on ->
                if (!on && switches.none { it.second.isChecked }) { v.isChecked = true; return@setOnCheckedChangeListener }
                Prefs.setTab(this, key, on)
            }
        }

        val labels = findViewById<MaterialSwitch>(R.id.labels)
        labels.isChecked = Prefs.labels(this)
        labels.setOnCheckedChangeListener { _, on -> Prefs.setLabels(this, on) }

        // paddings of the bar, above and below the buttons
        val top = findViewById<Slider>(R.id.barTop)
        val bottom = findViewById<Slider>(R.id.barBottom)
        val topL = findViewById<TextView>(R.id.barTopLabel)
        val bottomL = findViewById<TextView>(R.id.barBottomLabel)
        top.value = (Prefs.barTop(this).coerceIn(0, 32) / 2 * 2).toFloat()   // a value off the 2 dp steps would throw
        bottom.value = (Prefs.barBottom(this).coerceIn(0, 32) / 2 * 2).toFloat()
        fun show() {
            topL.text = getString(R.string.bar_top, top.value.toInt())
            bottomL.text = getString(R.string.bar_bottom, bottom.value.toInt())
        }
        show()
        val change = Slider.OnChangeListener { _, _, _ -> show(); Prefs.setBar(this, top.value.toInt(), bottom.value.toInt()) }
        top.addOnChangeListener(change)
        bottom.addOnChangeListener(change)

        val keep = findViewById<MaterialSwitch>(R.id.keepOn)
        keep.isChecked = Prefs.keepOn(this)
        keep.setOnCheckedChangeListener { _, on -> Prefs.setKeepOn(this, on) }

        markTabs()
        showVersions(null, null)
        if (Prefs.url(this).isEmpty()) input.requestFocus() else { save.requestFocus(); serverVersion(); checkSections() }
    }

    private var switches: List<Pair<String, MaterialSwitch>> = emptyList()
    private val tabNames = mapOf("movies" to R.string.tab_movies, "music" to R.string.tab_music,
        "books" to R.string.tab_books, "tube" to R.string.tab_tube)

    /** "Books · not running on the server" for a section the server does not run (it gets no tab). */
    private fun markTabs() {
        for ((key, sw) in switches) {
            val name = getString(tabNames.getValue(key))
            sw.text = if (Prefs.running(this, key)) name else getString(R.string.not_running, name)
        }
    }

    private fun checkSections() {
        val u = Prefs.url(this)
        Thread {
            val found = Prefs.probeSections(u) ?: return@Thread
            runOnUiThread { if (alive() && Prefs.url(this) == u) { Prefs.setRunning(this, found); markTabs() } }
        }.start()
    }

    /** Not closed yet: a background thread's answer may still touch the views. */
    private fun alive() = !isFinishing && !isDestroyed

    private fun installed(): String =
        try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (e: Exception) { "" }

    /** "Installed: 1.0.7 / On the server: 1.0.8" and the button that installs the server's version. */
    private fun showVersions(server: String?, apk: String?, sha256: String? = null, size: Long = -1) {
        val mine = installed()
        var t = getString(R.string.ver_installed, mine.ifEmpty { getString(R.string.ver_unknown) })
        if (!server.isNullOrEmpty()) t += "\n" + getString(R.string.ver_server, server)
        findViewById<TextView>(R.id.version).text = t
        val b = findViewById<Button>(R.id.update)
        if (server.isNullOrEmpty() || apk == null) { b.visibility = View.GONE; return }
        b.visibility = View.VISIBLE
        b.text = if (newer(server, mine)) getString(R.string.update_to, server) else getString(R.string.reinstall)
        b.setOnClickListener { Installer.install(this, apk, sha256, size) }
    }

    private fun newer(a: String, b: String): Boolean {
        val x = a.split('.').map { it.toIntOrNull() ?: 0 }
        val y = b.split('.').map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(x.size, y.size)) {
            val p = x.getOrElse(i) { 0 }
            val q = y.getOrElse(i) { 0 }
            if (p != q) return p > q
        }
        return false
    }

    /** GET [u]: the body, "" when not 200 or no answer. (Not on the UI thread.) */
    private fun get(u: String): String {
        var c: HttpURLConnection? = null
        return try {
            val conn = URL(u).openConnection() as HttpURLConnection
            c = conn
            conn.connectTimeout = 6000
            conn.readTimeout = 6000
            if (conn.responseCode == 200) conn.inputStream.bufferedReader().use { it.readText() } else ""
        } catch (e: Exception) { "" } finally { c?.disconnect() }
    }

    /** The version of the app the server offers and its APK: the server's api/ping ({"android": {"ver", "file",
     *  "size", "sha256"}}, the file under apps/), or on an older server the Movies one ({"apk": "1.0.19"},
     *  movies/app.apk: no sha256). */
    private fun serverVersion() {
        val u = Prefs.url(this)
        Thread {
            var v = ""
            var apk: String? = null
            var sha: String? = null
            var size = -1L
            try {
                val a = JSONObject(get(u + "api/ping")).optJSONObject("android")
                val f = a?.optString("file", "") ?: ""
                if (a != null && f.isNotEmpty() && Installer.safePath("apps/$f")) {
                    v = a.optString("ver", "")
                    apk = u + "apps/" + f
                    sha = a.optString("sha256", "").ifEmpty { null }
                    size = a.optLong("size", -1L)
                }
            } catch (e: Exception) {}
            if (apk == null) try {
                v = JSONObject(get(u + "movies/api/ping")).optString("apk", "")
                if (v.isNotEmpty()) apk = u + "movies/app.apk"
            } catch (e: Exception) {}
            runOnUiThread { if (alive()) showVersions(v, apk, sha, size) }
        }.start()
    }

    private fun done() {
        if (checking) return
        val first = Prefs.url(this).isEmpty()
        var u = input.text.toString().trim()
        if (!u.startsWith("http://") && !u.startsWith("https://") || u.length < 10) {
            layout.error = getString(R.string.bad_url)
            return
        }
        u = Prefs.serverOf(u)
        if (force) { stored(u, u, first); return }
        checking = true
        layout.error = null
        layout.helperText = getString(R.string.checking)
        Thread {
            // the server as typed, then over http when https was typed
            val cands = mutableListOf(u)
            if (u.startsWith("https://")) cands.add("http://" + u.removePrefix("https://"))
            var ok: String? = null
            var why: String? = null
            for (c in cands) {
                val r = probe(c)
                if (r == null) { ok = c; break }
                if (why == null) why = r
            }
            runOnUiThread {
                if (!alive()) return@runOnUiThread
                checking = false
                layout.helperText = getString(R.string.settings_help)
                if (ok != null) stored(ok, u, first)
                else {
                    layout.error = why ?: ""
                    force = true
                    save.text = getString(R.string.save_anyway)
                }
            }
        }.start()
    }

    /** Keep [u]; on the first start go straight to the pages, else stay here and say so. */
    private fun stored(u: String, typed: String, first: Boolean) {
        Prefs.setUrl(this, u)
        if (u != input.text.toString().trim()) input.setText(u)
        force = false
        save.text = getString(R.string.save)
        Toast.makeText(this, if (u != typed) getString(R.string.check_fixed, u) else getString(R.string.saved), Toast.LENGTH_SHORT).show()
        if (first) finish() else { serverVersion(); checkSections() }
    }

    /** null when [u] is our server, else why not (in words for the user). */
    private fun probe(u: String): String? {
        var c: HttpURLConnection? = null
        return try {
            val conn = URL(u + "api/ping").openConnection() as HttpURLConnection
            c = conn
            conn.connectTimeout = 6000
            conn.readTimeout = 6000
            conn.instanceFollowRedirects = true
            val code = conn.responseCode
            val body = if (code == 200) conn.inputStream.bufferedReader().use { it.readText() } else ""
            conn.disconnect()
            c = null
            if (code == 200 && body.contains("\"lamplit\"")) null
            else if (get(u + "movies/api/ping").contains("media-library")) null      // a server set up before api/ping
            else getString(R.string.check_notours, "HTTP $code")
        } catch (e: SSLException) {
            getString(R.string.check_ssl)
        } catch (e: Exception) {
            getString(R.string.check_down, e.message ?: e.javaClass.simpleName)
        } finally {
            c?.disconnect()
        }
    }
}
