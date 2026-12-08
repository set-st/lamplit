package io.github.setst.movies

import android.app.Activity
import android.content.res.ColorStateList
import android.graphics.Color
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.KeyEvent
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.net.HttpURLConnection
import java.net.URL
import javax.net.ssl.SSLException

/** The server address and the tabs at the bottom. The address is asked for on the first start, later from the Menu key, the page's Settings, the error screen
 *  or the Back dialog. Before saving, the address is checked (api/ping of the media service): a missing "movies/"
 *  or https on a plain-http server is put right by itself; anything else is explained, and "Save anyway" keeps it. */
class SettingsActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val d = resources.displayMetrics.density
        val pad = (24 * d).toInt()

        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.setPadding(pad, pad, pad, pad)
        box.setBackgroundColor(Color.rgb(15, 15, 15))

        val title = TextView(this)
        title.text = getString(R.string.settings_title)
        title.textSize = 24f
        title.setTextColor(Color.WHITE)
        box.addView(title)

        val help = TextView(this)
        help.text = getString(R.string.settings_help)
        help.textSize = 15f
        help.setTextColor(Color.rgb(170, 170, 170))
        help.setPadding(0, (8 * d).toInt(), 0, (12 * d).toInt())
        box.addView(help)

        val input = EditText(this)
        input.setSingleLine(true)
        input.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        input.imeOptions = EditorInfo.IME_ACTION_DONE
        input.setTextColor(Color.WHITE)
        input.textSize = 18f
        input.setText(Prefs.url(this).ifEmpty { "http://" })
        input.setSelection(input.text.length)
        box.addView(input)

        val err = TextView(this)
        err.setTextColor(Color.rgb(255, 120, 120))
        err.textSize = 15f
        box.addView(err)

        val row = LinearLayout(this)
        row.gravity = Gravity.START
        row.setPadding(0, (12 * d).toInt(), 0, 0)
        val save = Button(this)
        save.text = getString(R.string.save)
        val cancel = Button(this)
        cancel.text = getString(R.string.cancel)
        row.addView(save)
        row.addView(cancel)
        box.addView(row)

        var force = false          // the check failed once: the next Save keeps the address as typed
        var checking = false

        fun done() {
            if (checking) return
            var u = input.text.toString().trim()
            if (!u.startsWith("http://") && !u.startsWith("https://") || u.length < 10) {
                err.text = getString(R.string.bad_url)
                return
            }
            if (!u.endsWith("/")) u += "/"
            if (force) {
                Prefs.setUrl(this, u)
                finish()
                return
            }
            checking = true
            err.setTextColor(Color.rgb(170, 170, 170))
            err.text = getString(R.string.checking)
            Thread {
                // the address as typed, then with "movies/" added, then over http when https was typed
                val cands = mutableListOf(u)
                if (!u.trimEnd('/').endsWith("/movies")) cands.add(u + "movies/")
                if (u.startsWith("https://")) cands.toList().forEach { cands.add("http://" + it.removePrefix("https://")) }
                var ok: String? = null
                var first: String? = null
                for (c in cands) {
                    val r = probe(c)
                    if (r == null) { ok = c; break }
                    if (first == null) first = r
                }
                runOnUiThread {
                    checking = false
                    if (ok != null) {
                        Prefs.setUrl(this, ok)
                        if (ok != u) Toast.makeText(this, getString(R.string.check_fixed, ok), Toast.LENGTH_LONG).show()
                        finish()
                    } else {
                        err.setTextColor(Color.rgb(255, 120, 120))
                        err.text = first ?: ""
                        force = true
                        save.text = getString(R.string.save_anyway)
                    }
                }
            }.start()
        }
        save.setOnClickListener { done() }
        cancel.setOnClickListener { finish() }
        input.setOnEditorActionListener { _, action, ev ->
            if (action == EditorInfo.IME_ACTION_DONE || (ev != null && ev.keyCode == KeyEvent.KEYCODE_ENTER)) { done(); true } else false
        }

        input.addTextChangedListener(object : android.text.TextWatcher {    // a new address is checked again
            override fun afterTextChanged(e: android.text.Editable?) {
                if (force) { force = false; save.text = getString(R.string.save); err.text = "" }
            }
            override fun beforeTextChanged(a: CharSequence?, b: Int, c: Int, d: Int) {}
            override fun onTextChanged(a: CharSequence?, b: Int, c: Int, d: Int) {}
        })

        // tabs at the bottom of the main screen: on and off at once (at least one stays on)
        val tabsTitle = TextView(this)
        tabsTitle.text = getString(R.string.tabs_title)
        tabsTitle.textSize = 20f
        tabsTitle.setTextColor(Color.WHITE)
        tabsTitle.setPadding(0, (28 * d).toInt(), 0, 0)
        box.addView(tabsTitle)
        val tabsHelp = TextView(this)
        tabsHelp.text = getString(R.string.tabs_help)
        tabsHelp.textSize = 15f
        tabsHelp.setTextColor(Color.rgb(170, 170, 170))
        tabsHelp.setPadding(0, (8 * d).toInt(), 0, (4 * d).toInt())
        box.addView(tabsHelp)
        val keys = listOf("movies" to R.string.tab_movies, "books" to R.string.tab_books, "tube" to R.string.tab_tube)
        val boxes = ArrayList<CheckBox>()
        for ((key, label) in keys) {
            val cb = CheckBox(this)
            cb.text = getString(label)
            cb.textSize = 18f
            cb.setTextColor(Color.WHITE)
            cb.buttonTintList = ColorStateList.valueOf(Color.rgb(62, 166, 255))
            cb.isChecked = Prefs.tab(this, key)
            cb.setOnCheckedChangeListener { v, on ->
                if (!on && boxes.none { it.isChecked }) { v.isChecked = true; return@setOnCheckedChangeListener }
                Prefs.setTab(this, key, on)
            }
            boxes.add(cb)
            box.addView(cb)
        }

        val scroll = ScrollView(this)
        scroll.setBackgroundColor(Color.rgb(15, 15, 15))
        scroll.addView(box)
        setContentView(scroll)
        scroll.fitsSystemWindows = true        // clear of the status and navigation bars (Android 15 draws under them)
        input.requestFocus()
    }

    /** null when [u] is the media service, else why not (in words for the user). */
    private fun probe(u: String): String? {
        return try {
            val c = URL(u + "api/ping").openConnection() as HttpURLConnection
            c.connectTimeout = 6000
            c.readTimeout = 6000
            c.instanceFollowRedirects = true
            val code = c.responseCode
            val body = if (code == 200) c.inputStream.bufferedReader().use { it.readText() } else ""
            c.disconnect()
            if (code == 200 && body.contains("media-library")) null else getString(R.string.check_notours, "HTTP $code")
        } catch (e: SSLException) {
            getString(R.string.check_ssl)
        } catch (e: Exception) {
            getString(R.string.check_down, e.message ?: e.javaClass.simpleName)
        }
    }
}
