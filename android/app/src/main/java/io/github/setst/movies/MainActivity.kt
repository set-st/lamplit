package io.github.setst.movies

import android.annotation.SuppressLint
import android.app.UiModeManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.DialogInterface
import android.content.Intent
import android.content.IntentFilter
import android.content.res.Configuration
import android.graphics.Color
import android.net.Uri
import android.net.http.SslError
import android.os.BatteryManager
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
import android.view.inputmethod.InputMethodManager
import android.webkit.JavascriptInterface
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.google.android.material.button.MaterialButton
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.floatingactionbutton.FloatingActionButton
import com.google.android.material.navigation.NavigationBarView

/**
 * Lamplit: the sections of the home server (Movies, Music, Books, Tube) in tabs at the bottom, each in its own WebView
 * that keeps its page while another tab is open.
 * - The server address (its root, "http://host:8080/") is kept in preferences (SettingsActivity); it is asked for on
 *   the first start. A Movies address kept by an older version ("…/movies/") becomes the root by itself.
 * - Only the sections that run on the server get a tab (each is tried: its icon, as on the server's start page);
 *   tabs can also be turned off in the settings; with only one tab left the bar is hidden. The bar (Material 3) also has
 *   a gear that opens the app's settings screen; without the bar a small round button (bottom left) does that.
 * - The page learns it runs in the app from the user agent ("MediaLibApp/<version> (tv)" or "(phone)") and from
 *   window.MediaApp; on a TV it switches to its remote-control mode (arrow navigation, full-screen player).
 * - Remote keys the page cannot get by itself (media keys, Back) are passed to window.tvKey / window.tvBack.
 * - Links to other sites, intent:// and player links (VLC, "open in a player") go to other apps.
 * - A book's page in the Books tab is read on the whole screen, under the camera too (no system bars, no tab bar);
 *   the page shows the battery (window.MediaApp.battery()) and keeps clear of the camera and the rounded corners
 *   (window.MediaApp.screen()).
 */
class MainActivity : AppCompatActivity() {
    private lateinit var root: FrameLayout
    private lateinit var column: LinearLayout     // the pages and the tab bar under them
    private lateinit var pages: FrameLayout
    private lateinit var bar: BottomNavigationView
    private lateinit var fab: FloatingActionButton   // settings when there is no tab bar (a single tab on)
    private var errorView: View? = null
    private var fullView: View? = null
    private var fullCallback: WebChromeClient.CustomViewCallback? = null
    private var loadedBase = ""
    private val ui = Handler(Looper.getMainLooper())
    private var imeShown = false
    private var musicPlaying = false
    private var navBottom = 0           // height of the system navigation bar (the tab bar is drawn over it)
    private var imeBottom = 0
    private val restored = HashMap<String, String>()    // each tab's page after the activity was re-created

    /** One section of the server in its own WebView (made when the tab is first opened). */
    private inner class Tab(val key: String, val icon: Int, val label: Int) {
        var web: WebView? = null
        var done = false                     // its first page finished loading (else the watchdog shows the error screen)
        var error: Pair<String, String>? = null
        var reading = false                  // a book's page is open (Books): full screen, no tab bar
        val on: Boolean get() = Prefs.tab(this@MainActivity, key) && Prefs.shown(this@MainActivity, key)
        val home: String get() = Prefs.url(this@MainActivity) + key + "/"
    }
    private val tabs = listOf(Tab("movies", R.drawable.ic_movie, R.string.tab_movies), Tab("music", R.drawable.ic_music, R.string.tab_music),
        Tab("books", R.drawable.ic_book, R.string.tab_books), Tab("tube", R.drawable.ic_tube, R.string.tab_tube))
    private val music get() = tabs[1]
    private var cur = tabs[0]
    private val web: WebView get() = cur.web!!

    private val watchdog = Runnable { if (!cur.done && cur.error == null) fail(cur, cur.home, getString(R.string.timeout)) }

    private val isTv: Boolean get() = Prefs.tv(this)

    @SuppressLint("SetJavaScriptEnabled")
    @Suppress("DEPRECATION")         // the inset getters of Android before 11
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        root = FrameLayout(this)
        root.setBackgroundColor(Color.rgb(15, 15, 15))
        column = LinearLayout(this)
        column.orientation = LinearLayout.VERTICAL
        pages = FrameLayout(this)
        column.addView(pages, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        bar = BottomNavigationView(this)
        bar.labelVisibilityMode = NavigationBarView.LABEL_VISIBILITY_LABELED
        bar.setOnItemSelectedListener { item ->
            if (item.itemId == SETTINGS) { openSettings(); false }
            else { tabs.getOrNull(item.itemId - 1)?.let { select(it) }; true }
        }
        bar.setOnItemReselectedListener { item -> tabs.getOrNull(item.itemId - 1)?.let { if (it.web != null) home(it) } }
        column.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        // over the pages (its elevation keeps it above them and the error screen), bottom left, half transparent
        fab = FloatingActionButton(this)
        fab.size = FloatingActionButton.SIZE_MINI
        fab.setImageResource(R.drawable.ic_settings)
        fab.contentDescription = getString(R.string.settings)
        fab.alpha = 0.75f
        fab.setOnClickListener { openSettings() }
        val fl = FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.START)
        fl.setMargins(dp(12), 0, 0, dp(12))
        pages.addView(fab, fl)
        root.addView(column, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(root)
        // Android 15 draws apps under the status and navigation bars: keep the page clear of them
        // (not in full-screen video, which should cover everything).
        // The tab bar reaches under the navigation bar (its own padding); without the tab bar the pages stop above it.
        // The insets are used up here: the bar would add them once more by itself.
        root.setOnApplyWindowInsetsListener { v, insets ->
            screenInsets(insets)
            if (fullView != null || cur.reading) {
                // full-screen video, reading: the whole screen, under the camera too (the reading page keeps its
                // status lines clear of the camera and the rounded corners: MediaApp.screen())
                // a camera at a side (landscape) is kept clear of: the text runs along the whole side
                val side = if (cur.reading && Build.VERSION.SDK_INT >= 30) insets.getInsets(WindowInsets.Type.displayCutout()) else null
                v.setPadding(side?.left ?: 0, 0, side?.right ?: 0, 0)
                navBottom = 0
                imeBottom = 0
            } else if (Build.VERSION.SDK_INT >= 30) {
                val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                val ime = insets.getInsets(WindowInsets.Type.ime())     // the on-screen keyboard does not resize by itself any more
                v.setPadding(b.left, b.top, b.right, 0)
                navBottom = b.bottom
                imeBottom = ime.bottom
                imeShown = ime.bottom > b.bottom                            // no tab bar over the keyboard
            } else {
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, 0)
                navBottom = insets.systemWindowInsetBottom
            }
            showBar()
            if (Build.VERSION.SDK_INT >= 30) WindowInsets.CONSUMED else insets.consumeSystemWindowInsets()
        }

        // remote debugging of the pages (chrome://inspect) only in debug builds
        WebView.setWebContentsDebuggingEnabled((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0)
        if (savedInstanceState != null) {
            for (t in tabs) savedInstanceState.getString("url_" + t.key)?.let { restored[t.key] = it }
            tabs.firstOrNull { it.key == savedInstanceState.getString("tab") }?.let { cur = it }
            if (restored.isNotEmpty()) loadedBase = Prefs.url(this)
        } else {
            tabs.firstOrNull { it.key == Prefs.lastTab(this) }?.let { cur = it }
        }
        if (Prefs.url(this).isEmpty()) openSettings()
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

        val bridge = Bridge()
        w.setTag(R.id.bridge, bridge)
        w.addJavascriptInterface(bridge, "MediaApp")
        w.webViewClient = Client()
        w.webChromeClient = Chrome()
        // downloads go to other apps; an APK is never installed from a page (updates: the Settings screen only)
        w.setDownloadListener { url, _, _, mime, _ ->
            if (mime == Installer.APK_MIME || Uri.parse(url).path.orEmpty().endsWith(".apk")) openSettings()
            else openOutside(Uri.parse(url), mime)
        }
        w.isFocusable = true
        w.isFocusableInTouchMode = true
        return w
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString("tab", cur.key)
        // only each tab's page (the WebViews' whole states could pass the binder's size limit:
        // TransactionTooLargeException); it is opened again by select()
        for (t in tabs) t.web?.url?.let { u -> if (ours(Uri.parse(u))) outState.putString("url_" + t.key, u) }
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
        if (Prefs.keepOn(this)) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        makeBar()
        select(if (cur.on) cur else tabs.firstOrNull { it.on } ?: tabs[0])
        checkSections(url)
    }

    /** Which sections run on the server (on start, after a new address, back from elsewhere at most every 30 s):
     *  a section that stopped loses its tab, one that started gets it. */
    private var checkedAt = 0L
    private var checkedUrl = ""
    private fun checkSections(url: String) {
        val now = System.currentTimeMillis()
        if (url == checkedUrl && now - checkedAt < 30000) return
        checkedAt = now
        checkedUrl = url
        Thread {
            val found = Prefs.probeSections(url) ?: return@Thread       // the server does not answer: keep what was known
            runOnUiThread {
                if (!alive() || Prefs.url(this) != url || !Prefs.setRunning(this, found)) return@runOnUiThread
                for (t in tabs) if (!t.on) drop(t)
                makeBar()
                if (!cur.on) select(tabs.firstOrNull { it.on } ?: tabs[0])
            }
        }.start()
    }

    override fun onPause() {
        if (cur !== music) cur.web?.onPause()                   // and when the app is left
        super.onPause()
    }

    // ------------------------------------------------------------ tabs
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    companion object {
        const val SETTINGS = 100      // menu id of the gear (the tabs are 1…4)
        /** An Android package name ("org.videolan.vlc"): the only thing put into a market:// link. */
        private val PACKAGE_NAME = Regex("^[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+$")
    }

    /** Not closed yet: a background thread's or a page's late call may still touch the views. */
    private fun alive() = !isFinishing && !isDestroyed

    private fun makeBar() {
        val m = bar.menu
        m.clear()
        for ((i, t) in tabs.withIndex()) if (t.on) m.add(0, i + 1, i, t.label).setIcon(t.icon)
        // compact: the height is the icon (with the 32 dp pill around it) and the caption, plus the paddings of the
        // settings (applied in showBar); Material's own 80 dp left much empty space
        val labels = Prefs.labels(this)
        bar.labelVisibilityMode = if (labels) NavigationBarView.LABEL_VISIBILITY_LABELED
                                  else NavigationBarView.LABEL_VISIBILITY_UNLABELED
        bar.itemPaddingTop = if (labels) dp(4) else 0
        bar.itemPaddingBottom = if (labels) dp(4) else 0
        bar.minimumHeight = dp(if (labels) 56 else 32)
        m.add(0, SETTINGS, tabs.size, R.string.settings).setIcon(R.drawable.ic_settings)
        badge()
        showBar()
    }

    private fun showBar() {
        val on = tabs.count { it.on } > 1 && !imeShown && fullView == null && !cur.reading
        bar.visibility = if (on) View.VISIBLE else View.GONE
        // no bar: the round settings button instead (on a TV the Menu key opens Settings then); none while reading
        fab.visibility = if (!on && !imeShown && fullView == null && !cur.reading && Prefs.url(this).isNotEmpty()) View.VISIBLE else View.GONE
        bar.setPadding(0, if (on) dp(Prefs.barTop(this)) else 0, 0, if (on) navBottom + dp(Prefs.barBottom(this)) else 0)
        column.setPadding(0, 0, 0, if (on) 0 else maxOf(navBottom, imeBottom))
        paintBar()
    }

    /** Mark the open tab (without the selection listener, which would open it again). */
    private fun paintBar() {
        bar.menu.findItem(tabs.indexOf(cur) + 1)?.isChecked = true
    }

    /** A book's page (/read/<book>/<chapter>) is open in the Books tab: read on the whole screen, without the system
     *  bars and the tab bar (a swipe from an edge shows the system bars for a moment; Back leaves the book). */
    private fun isReading(url: String?): Boolean {
        val path = Uri.parse(url ?: return false).path ?: return false
        return Regex("/read/[0-9a-f]{12}/\\d+$").containsMatchIn(path)
    }

    private var immersed = false
    private fun readingMode() {
        val on = cur.reading && fullView == null && !isTv
        if (on != immersed) { immersed = on; immersive(on); cutoutMode(on) }
        root.requestApplyInsets()
        showBar()
    }

    /** Reading draws under the camera cutout (portrait and landscape); otherwise the system keeps the page clear of it. */
    private fun cutoutMode(under: Boolean) {
        if (Build.VERSION.SDK_INT < 28) return
        val a = window.attributes
        a.layoutInDisplayCutoutMode = if (under) WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                                      else WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_DEFAULT
        window.attributes = a
    }

    /** Where the camera cutout at the top is and how round the screen's corners are, in CSS pixels (dp), for the
     *  reading page (MediaApp.screen()); the page is told when it changes. */
    @Volatile private var screenJson = "{}"
    private fun screenInsets(insets: WindowInsets) {
        val d = resources.displayMetrics.density
        val out = StringBuilder("{")
        if (Build.VERSION.SDK_INT >= 28) {
            // the cutout at the top: a punch hole (Samsung) does not touch the edge, so: the one nearest to the top that
            // lies in the top quarter of the screen
            val h = resources.displayMetrics.heightPixels
            val r = insets.displayCutout?.boundingRects?.filter { it.height() > 0 && it.bottom < h / 4 }?.minByOrNull { it.top }
            if (r != null) out.append("\"cut\":{\"l\":${r.left / d},\"t\":${r.top / d},\"r\":${r.right / d},\"b\":${r.bottom / d}},")
        }
        if (Build.VERSION.SDK_INT >= 31) {
            val rt = maxOf(insets.getRoundedCorner(android.view.RoundedCorner.POSITION_TOP_LEFT)?.radius ?: 0,
                           insets.getRoundedCorner(android.view.RoundedCorner.POSITION_TOP_RIGHT)?.radius ?: 0)
            val rb = maxOf(insets.getRoundedCorner(android.view.RoundedCorner.POSITION_BOTTOM_LEFT)?.radius ?: 0,
                           insets.getRoundedCorner(android.view.RoundedCorner.POSITION_BOTTOM_RIGHT)?.radius ?: 0)
            out.append("\"rt\":${rt / d},\"rb\":${rb / d},")
        }
        if (out.length > 1) out.setLength(out.length - 1)
        out.append("}")
        val j = out.toString()
        if (j != screenJson) {
            screenJson = j
            if (cur.reading) cur.web?.evaluateJavascript("window.screenChanged&&window.screenChanged()", null)
        }
    }

    /** Material's badge without a number (a dot) on the Music tab while music plays, in the music page's orange. */
    private fun badge() {
        val id = tabs.indexOf(music) + 1
        if (musicPlaying && music.on) {
            val b = bar.getOrCreateBadge(id)
            b.clearNumber()
            b.backgroundColor = Color.rgb(255, 109, 0)
            b.isVisible = true
        } else {
            bar.removeBadge(id)
        }
    }

    /** Focus the button of the open tab in the bar (for a remote). */
    private fun focusBar() {
        (bar.findViewById<View>(tabs.indexOf(cur) + 1) ?: bar).requestFocus()
    }

    private fun openSettings() = startActivity(Intent(this, SettingsActivity::class.java))

    /** Show [t] (its WebView is made and its page opened the first time), or open [url] in it. */
    private fun select(t: Tab, url: String? = null) {
        if (fullView != null) exitFull()
        val first = t.web == null
        if (first) {
            val w = newWeb()
            t.web = w
            pages.addView(w, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        }
        if (t !== cur && cur !== music) cur.web?.onPause()     // Music keeps playing behind the other tabs
        cur = t
        Prefs.setLastTab(this, t.key)
        for (x in tabs) x.web?.visibility = if (x === t) View.VISIBLE else View.GONE
        t.web?.onResume()
        readingMode()
        paintBar()
        hideError()
        if (url != null) {
            restored.remove(t.key)
            home(t, url)
        } else if (first) {
            val saved = restored.remove(t.key)
            if (saved != null && ours(Uri.parse(saved))) home(t, saved) else home(t)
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
        trust(w, url)              // before the page's first script can ask (onPageStarted comes a little later)
        w.loadUrl(url)
        w.requestFocus()
    }

    private fun drop(t: Tab) {
        restored.remove(t.key)
        if (t === music && musicPlaying) { musicPlaying = false; badge() }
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
        val rootPath = Uri.parse(Prefs.url(this)).path ?: "/"
        if (!path.startsWith(rootPath)) return null
        val rest = path.removePrefix(rootPath)
        return when {
            rest.startsWith("movies") -> tabs[0]
            rest.startsWith("music") -> tabs[1]
            rest.startsWith("books") || rest.startsWith("read/") -> tabs[2]
            rest.startsWith("tube") -> tabs[3]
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
            // Menu: to the tab bar (a remote cannot leave the page with the arrows: the page moves its own focus),
            // pressed again or without the bar: Settings
            if (event.action == KeyEvent.ACTION_UP) {
                if (bar.visibility == View.VISIBLE && !bar.hasFocus()) focusBar() else openSettings()
            }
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
            // to the open tab; from Books and Tube (no player of their own here) to Music when it is open
            val to = if ((cur.key == "books" || cur.key == "tube") && music.web != null) music.web else cur.web
            if (event.action == KeyEvent.ACTION_DOWN) to?.evaluateJavascript("window.tvKey&&window.tvKey('$media')", null)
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
        if (bar.hasFocus()) { cur.web?.requestFocus(); return }      // from the tab bar back into the page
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
        MaterialAlertDialogBuilder(this)
            .setMessage(R.string.exit_q)
            .setPositiveButton(R.string.exit) { _, _ -> finish() }
            .setNeutralButton(R.string.settings) { _, _ -> openSettings() }
            .setNegativeButton(R.string.cancel, null)
            .show()
            .getButton(DialogInterface.BUTTON_POSITIVE)?.requestFocus()
    }

    /** A page of the configured server (its host and port)? */
    private fun ours(uri: Uri): Boolean {
        val scheme = uri.scheme ?: return false
        if (scheme != "http" && scheme != "https") return false
        val base = Uri.parse(Prefs.url(this))
        return base.host != null && uri.host == base.host && uri.port == base.port
    }

    /** Remember whether the page [url] that [view] now shows is one of our server's (for its Bridge, which is called
     *  on another thread and must not touch the WebView). */
    private fun trust(view: WebView, url: String?) {
        (view.getTag(R.id.bridge) as? Bridge)?.trusted = url != null && ours(Uri.parse(url))
    }

    // ------------------------------------------------------------ the page side
    /** window.MediaApp of one WebView. Its methods run on a binder thread and are offered to every page and frame the
     *  WebView shows, so each acts only while the WebView's page is one of the configured server's ([trusted], set on
     *  the UI thread when a page starts or its address changes). */
    inner class Bridge {
        @Volatile var trusted = false

        @JavascriptInterface
        fun openSettings() { if (trusted) runOnUiThread { if (alive()) this@MainActivity.openSettings() } }

        @JavascriptInterface
        fun isTv(): Boolean = trusted && isTv

        /** The Music page: playback started or stopped (a dot on the Music tab while it plays). */
        @JavascriptInterface
        fun playing(on: Boolean) { if (trusted) runOnUiThread { if (alive()) { musicPlaying = on; badge() } } }

        /** TV mode: a text field starts or ends editing (OK / up, down, Back): show or hide the on-screen keyboard. */
        @JavascriptInterface
        fun keyboard(show: Boolean) {
            if (!trusted) return
            runOnUiThread {
                if (!alive()) return@runOnUiThread
                val w = cur.web ?: return@runOnUiThread
                val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
                if (show) imm.showSoftInput(w, 0) else imm.hideSoftInputFromWindow(w.windowToken, 0)
            }
        }

        /** The camera cutout and the screen's corner radii for the reading page: {"cut": {l, t, r, b}, "rt", "rb"}. */
        @JavascriptInterface
        fun screen(): String = if (trusted) screenJson else "{}"

        /** The phone's battery for the reading page's status line: {"l": percent, "c": charging}. */
        @JavascriptInterface
        fun battery(): String {
            if (!trusted) return "{}"
            val i = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return "{}"
            val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
            val st = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
            val chg = st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL
            if (level < 0 || scale <= 0) return "{}"
            return "{\"l\":" + (level * 100 / scale) + ",\"c\":" + chg + "}"
        }

        @JavascriptInterface
        fun version(): String = if (!trusted) "" else try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (e: Exception) { "" }
    }

    inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val uri = request.url
            val scheme = uri.scheme ?: ""
            if (scheme == "http" || scheme == "https") {
                if (ours(uri)) {             // our server: stay inside
                    // a link to another section opens in its tab (when that tab is on)
                    val to = ownerOf(uri)
                    val from = tabOf(view)
                    if (to != null && from != null && to !== from && to.on && request.isForMainFrame) {
                        select(to, uri.toString())
                        return true
                    }
                    if (request.isForMainFrame) trust(view, uri.toString())
                    return false
                }
                openOutside(uri, null)
                return true
            }
            if (scheme == "intent") {
                try {
                    // as a browser does: only what a link may ask for (no explicit component or selector, no
                    // permission grants or other flags), and only activities that accept links
                    val it = Intent.parseUri(uri.toString(), Intent.URI_INTENT_SCHEME)
                    it.selector = null
                    it.component = null
                    it.flags = it.flags and Intent.FLAG_ACTIVITY_NEW_TASK
                    it.addCategory(Intent.CATEGORY_BROWSABLE)
                    try {
                        // "Open in a player" names no app: always ask which one (Android would reuse a remembered
                        // default player without asking); VLC names its package and opens directly
                        if (it.`package` == null && (it.type ?: "").startsWith("video/"))
                            startActivity(Intent.createChooser(it, getString(R.string.choose_player)))
                        else startActivity(it)
                    } catch (e: ActivityNotFoundException) {
                        // a named player (VLC) that is not installed: its store page instead
                        val pkg = it.`package`?.takeIf { p -> PACKAGE_NAME.matches(p) } ?: throw e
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

        override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
            trust(view, url)
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
            trust(view, url)
            val t = tabOf(view) ?: return
            val r = t.key == "books" && isReading(url)
            if (r != t.reading) { t.reading = r; if (t === cur) readingMode() }
        }

        override fun onPageFinished(view: WebView, url: String) {
            trust(view, url)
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
        immersed = false
        cutoutMode(false)
        readingMode()
        root.requestApplyInsets()
        fullCallback?.onCustomViewHidden()
        fullCallback = null
        cur.web?.requestFocus()
    }

    /** Back from the settings screen, a dialog or the notification shade: the system may have shown its bars again. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && (immersed || fullView != null)) immersive(true)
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
        val retry = MaterialButton(this)
        retry.text = getString(R.string.retry)
        retry.setOnClickListener { if (cur.web != null) home(cur) else recreate() }
        val set = MaterialButton(this, null, com.google.android.material.R.attr.materialButtonOutlinedStyle)
        set.text = getString(R.string.settings)
        set.setOnClickListener { openSettings() }
        row.addView(retry)
        val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.marginStart = dp(12)
        row.addView(set, lp)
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
        for (t in tabs) t.web?.let { w ->
            pages.removeView(w)
            w.destroy()
            t.web = null
        }
        super.onDestroy()
    }
}

object Prefs {
    private fun p(c: Context) = c.getSharedPreferences("app", Context.MODE_PRIVATE)

    /** The server: its root ("http://host:8080/"). An older version kept the Movies address ("…/movies/"): it is
     *  turned into the root (once, here). */
    fun url(c: Context): String {
        val kept = p(c).getString("url", "") ?: ""
        val u = serverOf(kept)
        if (u != kept) p(c).edit().putString("url", u).apply()
        return u
    }
    fun setUrl(c: Context, u: String) {
        val e = p(c).edit().putString("url", serverOf(u))
        if (serverOf(u) != url(c)) for (k in PROBE.keys) e.remove("run_$k")      // another server: found anew
        e.apply()
    }

    /** "http://host:8080/movies/" (or a section's other address) -> "http://host:8080/". */
    fun serverOf(typed: String): String {
        val u = typed.trim().trimEnd('/')
        if (u.isEmpty()) return ""
        return u.replace(Regex("/(movies|music|books|read|tube|start)$"), "") + "/"
    }

    /** The icon of each section: it loads when the section runs on the server (the start page tries them too). */
    val PROBE = linkedMapOf("movies" to "movies/favicon.png", "music" to "music/favicon.png",
        "books" to "read/_favicon.png", "tube" to "tube/favicon.png")

    /** Which sections run on the server at [root]; null when it does not answer at all. (Not on the UI thread.) */
    fun probeSections(root: String): Map<String, Boolean>? {
        val out = HashMap<String, Boolean>()
        var answered = false
        for ((k, path) in PROBE) {
            var c: java.net.HttpURLConnection? = null
            try {
                val conn = java.net.URL(root + path).openConnection() as java.net.HttpURLConnection
                c = conn
                conn.connectTimeout = 5000
                conn.readTimeout = 5000
                out[k] = conn.responseCode == 200
                answered = true
            } catch (e: Exception) { out[k] = false } finally { c?.disconnect() }
        }
        return if (answered) out else null
    }

    /** Does the section run on the server (as last found; yes until known)? */
    fun running(c: Context, key: String): Boolean = p(c).getBoolean("run_$key", true)
    /** Keep what was found; true when it changed. None found running (an unusual server): all are kept as running. */
    fun setRunning(c: Context, found: Map<String, Boolean>): Boolean {
        val m = if (found.values.none { it }) found.mapValues { true } else found
        if (m.all { running(c, it.key) == it.value }) return false
        val e = p(c).edit()
        for ((k, v) in m) e.putBoolean("run_$k", v)
        e.apply()
        return true
    }
    /** A tab for the section: it runs on the server. */
    fun shown(c: Context, key: String): Boolean = running(c, key)
    /** Is the tab on? All are on by default (on a TV too). */
    fun tab(c: Context, key: String): Boolean = p(c).getBoolean("tab_$key", true)
    fun setTab(c: Context, key: String, on: Boolean) = p(c).edit().putBoolean("tab_$key", on).apply()
    fun keepOn(c: Context): Boolean = p(c).getBoolean("keep_on", true)
    fun setKeepOn(c: Context, on: Boolean) = p(c).edit().putBoolean("keep_on", on).apply()
    fun labels(c: Context): Boolean = p(c).getBoolean("labels", true)
    fun setLabels(c: Context, on: Boolean) = p(c).edit().putBoolean("labels", on).apply()
    /** Paddings of the tab bar above and below its buttons, dp. */
    fun barTop(c: Context): Int = p(c).getInt("bar_top", 8)
    fun barBottom(c: Context): Int = p(c).getInt("bar_bottom", 8)
    fun setBar(c: Context, top: Int, bottom: Int) = p(c).edit().putInt("bar_top", top).putInt("bar_bottom", bottom).apply()
    fun lastTab(c: Context): String = p(c).getString("last_tab", "movies") ?: "movies"
    fun setLastTab(c: Context, key: String) = p(c).edit().putString("last_tab", key).apply()

    fun tv(c: Context): Boolean {
        val ui = c.getSystemService(Context.UI_MODE_SERVICE) as UiModeManager
        return ui.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION ||
            c.packageManager.hasSystemFeature("android.software.leanback")
    }
}
