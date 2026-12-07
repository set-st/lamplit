package io.github.setst.movies

import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.KeyEvent
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/** The server address: asked for on the first start, later from the Menu key, the page's Settings or the error screen. */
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

        fun done() {
            var u = input.text.toString().trim()
            if (!u.startsWith("http://") && !u.startsWith("https://") || u.length < 10) {
                err.text = getString(R.string.bad_url)
                return
            }
            if (!u.endsWith("/") && !u.substringAfter("://").contains("/")) u += "/"
            Prefs.setUrl(this, u)
            finish()
        }
        save.setOnClickListener { done() }
        cancel.setOnClickListener { finish() }
        input.setOnEditorActionListener { _, action, ev ->
            if (action == EditorInfo.IME_ACTION_DONE || (ev != null && ev.keyCode == KeyEvent.KEYCODE_ENTER)) { done(); true } else false
        }

        val scroll = ScrollView(this)
        scroll.setBackgroundColor(Color.rgb(15, 15, 15))
        scroll.addView(box)
        setContentView(scroll)
        scroll.fitsSystemWindows = true        // clear of the status and navigation bars (Android 15 draws under them)
        input.requestFocus()
    }
}
