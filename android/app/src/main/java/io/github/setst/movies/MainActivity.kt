package io.github.setst.movies

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.app.Activity
import android.app.UiModeManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.net.Uri
import android.net.http.SslError
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/**
 * The whole app: the media service in a full-screen WebView, plus tabs at the bottom for the other services of the same
 * server (Books, Tube), each in its own WebView that keeps its page while another tab is open.
 * - The server address is kept in preferences (SettingsActivity); it is asked for on the first start. It is the
 *   Movies address (".../movies/"); the other tabs are the same server with "books/" and "tube/" instead.
 * - Tabs can be turned off in the settings; with only one tab left the bar is hidden.
 * - The page learns it runs in the app from the user agent ("MediaLibApp/<version> (tv)" or "(phone)") and from
 *   window.MediaApp; on a TV it switches to its remote-control mode (arrow navigation, full-screen player).
 * - Remote keys the page cannot get by itself (media keys, Back) are passed to window.tvKey / window.tvBack.
 * - Links to other sites, intent:// and player links (VLC, "open in a player") go to other apps.
 */
class MainActivity : Activity() {
    private lateinit var root: FrameLayout
    private lateinit var column: LinearLayout     // the pages and the tab bar under them
    private lateinit var pages: FrameLayout
    private lateinit var bar: LinearLayout
    private var errorView: View? = null
    private var fullView: View? = null
    private var fullCallback: WebChromeClient.CustomViewCallback? = null
    private var loadedBase = ""
    private val ui = Handler(Looper.getMainLooper())
    private var imeShown = false
    private val restored = HashMap<String, Bundle>()    // WebView states after the activity was re-created

    /** One section of the server in its own WebView (made when the tab is first opened). */
    private inner class Tab(val key: String, val icon: String, val label: Int) {
        var web: WebView? = null
        var done = false                     // its first page finished loading (else the watchdog shows the error screen)
        var error: Pair<String, String>? = null
        var button: View? = null
        val on: Boolean get() = Prefs.tab(this@MainActivity, key)
        val home: String get() = if (key == "movies") Prefs.url(this@MainActivity) else Prefs.root(this@MainActivity) + key + "/"
    }
    private val tabs = listOf(Tab("movies", "🎬", R.string.tab_movies), Tab("books", "📚", R.string.tab_books), Tab("tube", "▶", R.string.tab_tube))
    private var cur = tabs[0]
    private val web: WebView get() = cur.web!!

    private val watchdog = Runnable { if (!cur.done && cur.error == null) fail(cur, cur.home, getString(R.string.timeout)) }

    private val isTv: Boolean get() = Prefs.tv(this)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        root = FrameLayout(this)
        root.setBackgroundColor(Color.rgb(15, 15, 15))
        column = LinearLayout(this)
        column.orientation = LinearLayout.VERTICAL
        pages = FrameLayout(this)
        column.addView(pages, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        bar = LinearLayout(this)
        bar.orientation = LinearLayout.HORIZONTAL
        bar.setBackgroundColor(Color.rgb(33, 33, 33))
        column.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(56)))
        root.addView(column, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(root)
        // Android 15 draws apps under the status and navigation bars: keep the page clear of them
        // (not in full-screen video, which should cover everything)
        root.setOnApplyWindowInsetsListener { v, insets ->
            if (fullView != null) {
                v.setPadding(0, 0, 0, 0)
            } else if (Build.VERSION.SDK_INT >= 30) {
                val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                val ime = insets.getInsets(WindowInsets.Type.ime())     // the on-screen keyboard does not resize by itself any more
                v.setPadding(b.left, b.top, b.right, maxOf(b.bottom, ime.bottom))
                val shown = ime.bottom > b.bottom                           // no tab bar over the keyboard
                if (shown != imeShown) { imeShown = shown; showBar() }
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
        }

        WebView.setWebContentsDebuggingEnabled(true)
        if (savedInstanceState != null) {
            for (t in tabs) savedInstanceState.getBundle("web_" + t.key)?.let { restored[t.key] = it }
            tabs.firstOrNull { it.key == savedInstanceState.getString("tab") }?.let { cur = it }
            if (restored.isNotEmpty()) loadedBase = Prefs.url(this)
        } else {
            tabs.firstOrNull { it.key == Prefs.lastTab(this) }?.let { cur = it }
        }
        if (Prefs.url(this).isEmpty()) startActivity(Intent(this, SettingsActivity::class.java))
        // the pages are opened by onResume (it also follows changes made in the settings)
    }

    private fun newWeb(): WebView {
        val w = WebView(this)
        w.setBackgroundColor(Color.rgb(15, 15, 15))
        val st = w.settings
        st.javaScriptEnabled = true
        st.domStorageEnabled = true
        st.mediaPlaybackRequiresUserGesture = false      // autoplay of the next episode
        st.loadWithOverviewMode = true
        st.useWideViewPort = true
        val version = try { packageManager.getPackageInfo(packageName, 0).versionName } catch (e: Exception) { "1" }
        st.userAgentString = st.userAgentString + " MediaLibApp/" + version + (if (isTv) " (tv)" else " (phone)")

        w.addJavascriptInterface(Bridge(), "MediaApp")
        w.webViewClient = Client()
        w.webChromeClient = Chrome()
        w.setDownloadListener { url, _, _, mime, _ ->
            if (mime == Installer.APK_MIME || Uri.parse(url).path.orEmpty().endsWith(".apk")) Installer.install(this, url)
            else openOutside(Uri.parse(url), mime)
        }
        w.isFocusable = true
        w.isFocusableInTouchMode = true
        return w
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString("tab", cur.key)
        for (t in tabs) t.web?.let { w -> val b = Bundle(); w.saveState(b); outState.putBundle("web_" + t.key, b) }
    }

    override fun onResume() {
        super.onResume()
        val url = Prefs.url(this)
        if (url.isEmpty()) {
            if (errorView == null) showError("—", getString(R.string.settings_help))
            return
        }
        if (url != loadedBase) {             // first start or the address was changed: every tab starts again
            for (t in tabs) drop(t)
            loadedBase = url
        }
        for (t in tabs) if (!t.on) drop(t)   // tabs turned off in the settings
        makeBar()
        select(if (cur.on) cur else tabs.firstOrNull { it.on } ?: tabs[0])
    }

    override fun onPause() {
        cur.web?.onPause()
        super.onPause()
    }

    // ------------------------------------------------------------ tabs
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun makeBar() {
        bar.removeAllViews()
        for (t in tabs) {
            t.button = null
            if (!t.on) continue
            val b = LinearLayout(this)
            b.orientation = LinearLayout.VERTICAL
            b.gravity = Gravity.CENTER
            b.isFocusable = true
            b.isClickable = true
            val icon = TextView(this)
            icon.text = t.icon
            icon.textSize = 20f
            icon.gravity = Gravity.CENTER
            val name = TextView(this)
            name.text = getString(t.label)
            name.textSize = 12f
            name.gravity = Gravity.CENTER
            b.addView(icon)
            b.addView(name)
            b.setOnClickListener { if (t === cur && t.web != null) home(t) else select(t) }
            b.setOnFocusChangeListener { _, _ -> paintBar() }
            bar.addView(b, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f))
            t.button = b
        }
        showBar()
    }

    private fun showBar() {
        bar.visibility = if (tabs.count { it.on } > 1 && !imeShown) View.VISIBLE else View.GONE
        paintBar()
    }

    private fun paintBar() {
        for (t in tabs) {
            val b = t.button as? LinearLayout ?: continue
            val c = if (t === cur) Color.rgb(62, 166, 255) else Color.rgb(170, 170, 170)
            (b.getChildAt(1) as TextView).setTextColor(c)
            (b.getChildAt(0) as TextView).alpha = if (t === cur) 1f else 0.6f
            b.setBackgroundColor(if (b.isFocused) Color.rgb(60, 60, 60) else Color.TRANSPARENT)
        }
    }

    /** Show [t] (its WebView is made and its page opened the first time), or open [url] in it. */
    private fun select(t: Tab, url: String? = null) {
        if (fullView != null) exitFull()
        val first = t.web == null
        if (first) {
            val w = newWeb()
            t.web = w
            pages.addView(w, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        }
        if (t !== cur) cur.web?.onPause()
        cur = t
        Prefs.setLastTab(this, t.key)
        for (x in tabs) x.web?.visibility = if (x === t) View.VISIBLE else View.GONE
        t.web?.onResume()
        paintBar()
        hideError()
        if (url != null) {
            restored.remove(t.key)
            home(t, url)
        } else if (first) {
            val saved = restored.remove(t.key)
            if (saved != null) { t.web?.restoreState(saved); t.done = true } else home(t)
        } else {
            t.error?.let { showError(it.first, it.second) }
        }
        web.requestFocus()
    }

    /** Open the start page of [t] (also on a tap on the tab that is already open). */
    private fun home(t: Tab, url: String = t.home) {
        val w = t.web ?: return
        t.done = false
        t.error = null
        if (t === cur) {
            hideError()
            ui.removeCallbacks(watchdog)
            ui.postDelayed(watchdog, 30000)
        }
        w.loadUrl(url)
        w.requestFocus()
    }

    private fun drop(t: Tab) {
        restored.remove(t.key)
        val w = t.web ?: return
        pages.removeView(w)
        w.destroy()
        t.web = null
        t.done = false
        t.error = null
    }

    private fun tabOf(v: WebView): Tab? = tabs.firstOrNull { it.web === v }

    /** The tab a page of our server belongs to (null: none, e.g. the wall panel at "/"). */
    private fun ownerOf(uri: Uri): Tab? {
        val path = uri.path ?: return null
        val rootPath = Uri.parse(Prefs.root(this)).path ?: "/"
        val moviesPath = Uri.parse(Prefs.url(this)).path ?: "/movies/"
        if (moviesPath.trimEnd('/').isNotEmpty() && path.startsWith(moviesPath.trimEnd('/'))) return tabs[0]
        if (!path.startsWith(rootPath)) return null
        val rest = path.removePrefix(rootPath)
        return when {
            rest.startsWith("books") || rest.startsWith("read/") -> tabs[1]
            rest.startsWith("tube") -> tabs[2]
            else -> null
        }
    }

    private fun fail(t: Tab, url: String, what: String) {
        t.error = Pair(url, what)
        if (t === cur) showError(url, what)
    }

    // ------------------------------------------------------------ keys
    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val code = event.keyCode
        if (code == KeyEvent.KEYCODE_MENU || code == KeyEvent.KEYCODE_SETTINGS) {
            if (event.action == KeyEvent.ACTION_UP) startActivity(Intent(this, SettingsActivity::class.java))
            return true
        }
        val media = when (code) {
            KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_HEADSETHOOK -> "playpause"
            KeyEvent.KEYCODE_MEDIA_PLAY -> "play"
            KeyEvent.KEYCODE_MEDIA_PAUSE -> "pause"
            KeyEvent.KEYCODE_MEDIA_STOP -> "pause"
            KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> "ff"
            KeyEvent.KEYCODE_MEDIA_REWIND -> "rew"
            KeyEvent.KEYCODE_MEDIA_NEXT -> "next"
            KeyEvent.KEYCODE_MEDIA_PREVIOUS -> "prev"
            else -> null
        }
        if (media != null && errorView == null) {
            if (event.action == KeyEvent.ACTION_DOWN) cur.web?.evaluateJavascript("window.tvKey&&window.tvKey('$media')", null)
            return true
        }
        if (code == KeyEvent.KEYCODE_BACK) {
            if (event.action == KeyEvent.ACTION_UP) back()
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    /** Back: leave full screen, else let the page close its player/panel, else go back, else return to the first
     *  tab, else leave the app. */
    private fun back() {
        if (fullView != null) { exitFull(); return }
        val first = tabs.firstOrNull { it.on }
        if (errorView != null) { if (first != null && first !== cur) select(first) else finish(); return }
        val w = cur.web ?: return
        w.evaluateJavascript("(window.tvBack&&window.tvBack())?'1':'0'") { r ->
            if (r != null && r.contains("1")) return@evaluateJavascript
            if (w.canGoBack()) w.goBack()
            else if (first != null && first !== cur) select(first)
            else askExit()
        }
    }

    /** Back with nowhere to go back to: leave, or change the server address (a TV remote may have no Menu key,
     *  and a wrong address may show a page without our Settings). */
    private fun askExit() {
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setMessage(R.string.exit_q)
            .setPositiveButton(R.string.exit) { _, _ -> finish() }
            .setNeutralButton(R.string.settings) { _, _ -> startActivity(Intent(this, SettingsActivity::class.java)) }
            .setNegativeButton(R.string.cancel, null)
            .show()
            .getButton(AlertDialog.BUTTON_POSITIVE)?.requestFocus()
    }

    // ------------------------------------------------------------ the page side
    inner class Bridge {
        @JavascriptInterface
        fun openSettings() { runOnUiThread { startActivity(Intent(this@MainActivity, SettingsActivity::class.java)) } }

        @JavascriptInterface
        fun isTv(): Boolean = isTv

        /** Settings page: download this app's APK from the server and hand it to the system installer. */
        @JavascriptInterface
        fun installApk(url: String) { runOnUiThread { Installer.install(this@MainActivity, url) } }

        @JavascriptInterface
        fun version(): String = try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (e: Exception) { "" }
    }

    inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val uri = request.url
            val scheme = uri.scheme ?: ""
            if (scheme == "http" || scheme == "https") {
                val base = Uri.parse(Prefs.url(this@MainActivity))
                if (uri.host == base.host && uri.port == base.port) {             // our server: stay inside
                    // a link to another section opens in its tab (when that tab is on)
                    val to = ownerOf(uri)
                    val from = tabOf(view)
                    if (to != null && from != null && to !== from && to.on && request.isForMainFrame) {
                        select(to, uri.toString())
                        return true
                    }
                    return false
                }
                openOutside(uri, null)
                return true
            }
            if (scheme == "intent") {
                try {
                    val it = Intent.parseUri(uri.toString(), Intent.URI_INTENT_SCHEME)
                    it.addCategory(Intent.CATEGORY_BROWSABLE)
                    it.component = null
                    try {
                        // "Open in a player" names no app: always ask which one (Android would reuse a remembered
                        // default player without asking); VLC names its package and opens directly
                        if (it.`package` == null && (it.type ?: "").startsWith("video/"))
                            startActivity(Intent.createChooser(it, getString(R.string.choose_player)))
                        else startActivity(it)
                    } catch (e: ActivityNotFoundException) {
                        // a named player (VLC) that is not installed: its store page instead
                        val pkg = it.`package` ?: throw e
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$pkg")))
                    }
                } catch (e: Exception) {
                    toast(getString(R.string.no_app))
                }
                return true
            }
            openOutside(uri, null)
            return true
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            val t = tabOf(view) ?: return
            if (request.isForMainFrame) fail(t, request.url.toString(), error.description?.toString() ?: "")
        }

        /** https to a server that has none (or a bad certificate): the page would just stay black. */
        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            handler.cancel()
            val t = tabOf(view) ?: return
            fail(t, error.url ?: t.home, getString(R.string.ssl_error))
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
            val t = tabOf(view) ?: return
            if (request.isForMainFrame && response.statusCode >= 400)
                fail(t, request.url.toString(), "HTTP " + response.statusCode + " " + (response.reasonPhrase ?: ""))
        }

        override fun onPageFinished(view: WebView, url: String) {
            val t = tabOf(view) ?: return
            if (t.error == null) { t.done = true; if (t === cur) ui.removeCallbacks(watchdog) }
        }
    }

    inner class Chrome : WebChromeClient() {
        override fun onShowCustomView(view: View, callback: CustomViewCallback) {
            if (fullView != null) { callback.onCustomViewHidden(); return }
            fullView = view
            fullCallback = callback
            root.addView(view, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            column.visibility = View.GONE
            immersive(true)
            root.requestApplyInsets()
        }

        override fun onHideCustomView() { exitFull() }
    }

    private fun exitFull() {
        val v = fullView ?: return
        root.removeView(v)
        fullView = null
        column.visibility = View.VISIBLE
        immersive(false)
        root.requestApplyInsets()
        fullCallback?.onCustomViewHidden()
        fullCallback = null
        cur.web?.requestFocus()
    }

    @Suppress("DEPRECATION")
    private fun immersive(on: Boolean) {
        window.decorView.systemUiVisibility = if (on)
            View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        else View.SYSTEM_UI_FLAG_VISIBLE
    }

    private fun openOutside(uri: Uri, mime: String?) {
        val it = Intent(Intent.ACTION_VIEW)
        if (mime != null && mime.isNotEmpty()) it.setDataAndType(uri, mime) else it.data = uri
        try { startActivity(it) } catch (e: ActivityNotFoundException) { toast(getString(R.string.no_app)) }
    }

    // ------------------------------------------------------------ "cannot open" screen
    private fun showError(url: String, what: String) {
        hideError()
        ui.removeCallbacks(watchdog)
        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.gravity = Gravity.CENTER
        box.setBackgroundColor(Color.rgb(15, 15, 15))
        val pad = (24 * resources.displayMetrics.density).toInt()
        box.setPadding(pad, pad, pad, pad)
        val msg = TextView(this)
        msg.text = getString(R.string.load_error, url, what)
        msg.setTextColor(Color.WHITE)
        msg.textSize = 18f
        msg.gravity = Gravity.CENTER
        box.addView(msg)
        val row = LinearLayout(this)
        row.gravity = Gravity.CENTER
        row.setPadding(0, pad, 0, 0)
        val retry = Button(this)
        retry.text = getString(R.string.retry)
        retry.setOnClickListener { if (cur.web != null) home(cur) else recreate() }
        val set = Button(this)
        set.text = getString(R.string.settings)
        set.setOnClickListener { startActivity(Intent(this, SettingsActivity::class.java)) }
        row.addView(retry)
        row.addView(set)
        box.addView(row)
        pages.addView(box, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        errorView = box
        retry.requestFocus()
    }

    private fun hideError() {
        errorView?.let { pages.removeView(it) }
        errorView = null
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    override fun onDestroy() {
        ui.removeCallbacks(watchdog)
        for (t in tabs) t.web?.destroy()
        super.onDestroy()
    }
}

object Prefs {
    private fun p(c: Context) = c.getSharedPreferences("app", Context.MODE_PRIVATE)
    fun url(c: Context): String = p(c).getString("url", "") ?: ""
    fun setUrl(c: Context, u: String) = p(c).edit().putString("url", u).apply()

    /** The server itself: the Movies address without its "movies/" (e.g. https://host/movies/ -> https://host/). */
    fun root(c: Context): String {
        val u = url(c).trimEnd('/')
        return if (u.endsWith("/movies")) u.removeSuffix("movies") else "$u/"
    }

    /** Is the tab on? All are on by default, except Books and Tube on a TV (its remote has no use for them). */
    fun tab(c: Context, key: String): Boolean = p(c).getBoolean("tab_$key", key == "movies" || !tv(c))
    fun setTab(c: Context, key: String, on: Boolean) = p(c).edit().putBoolean("tab_$key", on).apply()
    fun lastTab(c: Context): String = p(c).getString("last_tab", "movies") ?: "movies"
    fun setLastTab(c: Context, key: String) = p(c).edit().putString("last_tab", key).apply()

    fun tv(c: Context): Boolean {
        val ui = c.getSystemService(Context.UI_MODE_SERVICE) as UiModeManager
        return ui.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION ||
            c.packageManager.hasSystemFeature("android.software.leanback")
    }
}
