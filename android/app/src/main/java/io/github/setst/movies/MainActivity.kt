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
 * The whole app: the media service in a full-screen WebView.
 * - The server address is kept in preferences (SettingsActivity); it is asked for on the first start.
 * - The page learns it runs in the app from the user agent ("MediaLibApp/<version> (tv)" or "(phone)") and from
 *   window.MediaApp; on a TV it switches to its remote-control mode (arrow navigation, full-screen player).
 * - Remote keys the page cannot get by itself (media keys, Back) are passed to window.tvKey / window.tvBack.
 * - Links to other sites, intent:// and player links (VLC, "open in a player") go to other apps.
 */
class MainActivity : Activity() {
    private lateinit var root: FrameLayout
    private lateinit var web: WebView
    private var errorView: View? = null
    private var fullView: View? = null
    private var fullCallback: WebChromeClient.CustomViewCallback? = null
    private var loadedBase = ""
    private val ui = Handler(Looper.getMainLooper())
    private var pageDone = false      // the first page finished loading (else the watchdog shows the error screen)
    private val watchdog = Runnable { if (!pageDone && errorView == null) showError(loadedBase, getString(R.string.timeout)) }

    private val isTv: Boolean
        get() {
            val ui = getSystemService(Context.UI_MODE_SERVICE) as UiModeManager
            return ui.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION ||
                packageManager.hasSystemFeature("android.software.leanback")
        }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        root = FrameLayout(this)
        root.setBackgroundColor(Color.rgb(15, 15, 15))
        web = WebView(this)
        web.setBackgroundColor(Color.rgb(15, 15, 15))
        root.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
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
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
        }

        WebView.setWebContentsDebuggingEnabled(true)
        val st = web.settings
        st.javaScriptEnabled = true
        st.domStorageEnabled = true
        st.mediaPlaybackRequiresUserGesture = false      // autoplay of the next episode
        st.loadWithOverviewMode = true
        st.useWideViewPort = true
        val version = try { packageManager.getPackageInfo(packageName, 0).versionName } catch (e: Exception) { "1" }
        st.userAgentString = st.userAgentString + " MediaLibApp/" + version + (if (isTv) " (tv)" else " (phone)")

        web.addJavascriptInterface(Bridge(), "MediaApp")
        web.webViewClient = Client()
        web.webChromeClient = Chrome()
        web.setDownloadListener { url, _, _, mime, _ ->
            if (mime == Installer.APK_MIME || Uri.parse(url).path.orEmpty().endsWith(".apk")) Installer.install(this, url)
            else openOutside(Uri.parse(url), mime)
        }
        web.isFocusable = true
        web.isFocusableInTouchMode = true

        if (Prefs.url(this).isEmpty()) {
            startActivity(Intent(this, SettingsActivity::class.java))
        } else if (savedInstanceState != null) {
            web.restoreState(savedInstanceState)
            loadedBase = Prefs.url(this)
        } else {
            load()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        web.saveState(outState)
    }

    override fun onResume() {
        super.onResume()
        web.onResume()
        val url = Prefs.url(this)
        if (url.isNotEmpty() && url != loadedBase) load()   // first start or the address was changed
        else if (url.isEmpty() && errorView == null) showError("—", getString(R.string.settings_help))
    }

    override fun onPause() {
        web.onPause()
        super.onPause()
    }

    private fun load() {
        hideError()
        loadedBase = Prefs.url(this)
        pageDone = false
        ui.removeCallbacks(watchdog)
        ui.postDelayed(watchdog, 30000)
        web.loadUrl(loadedBase)
        web.requestFocus()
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
            if (event.action == KeyEvent.ACTION_DOWN) web.evaluateJavascript("window.tvKey&&window.tvKey('$media')", null)
            return true
        }
        if (code == KeyEvent.KEYCODE_BACK) {
            if (event.action == KeyEvent.ACTION_UP) back()
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    /** Back: leave full screen, else let the page close its player/panel, else go back, else leave the app. */
    private fun back() {
        if (fullView != null) { exitFull(); return }
        if (errorView != null) { finish(); return }
        web.evaluateJavascript("(window.tvBack&&window.tvBack())?'1':'0'") { r ->
            if (r != null && r.contains("1")) return@evaluateJavascript
            if (web.canGoBack()) web.goBack() else askExit()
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
                if (uri.host == base.host && uri.port == base.port) return false   // our server: stay inside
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
            if (request.isForMainFrame) showError(request.url.toString(), error.description?.toString() ?: "")
        }

        /** https to a server that has none (or a bad certificate): the page would just stay black. */
        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            handler.cancel()
            showError(error.url ?: loadedBase, getString(R.string.ssl_error))
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
            if (request.isForMainFrame && response.statusCode >= 400)
                showError(request.url.toString(), "HTTP " + response.statusCode + " " + (response.reasonPhrase ?: ""))
        }

        override fun onPageFinished(view: WebView, url: String) {
            if (errorView == null) { pageDone = true; ui.removeCallbacks(watchdog) }
        }
    }

    inner class Chrome : WebChromeClient() {
        override fun onShowCustomView(view: View, callback: CustomViewCallback) {
            if (fullView != null) { callback.onCustomViewHidden(); return }
            fullView = view
            fullCallback = callback
            root.addView(view, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            web.visibility = View.GONE
            immersive(true)
            root.requestApplyInsets()
        }

        override fun onHideCustomView() { exitFull() }
    }

    private fun exitFull() {
        val v = fullView ?: return
        root.removeView(v)
        fullView = null
        web.visibility = View.VISIBLE
        immersive(false)
        root.requestApplyInsets()
        fullCallback?.onCustomViewHidden()
        fullCallback = null
        web.requestFocus()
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
        retry.setOnClickListener { load() }
        val set = Button(this)
        set.text = getString(R.string.settings)
        set.setOnClickListener { startActivity(Intent(this, SettingsActivity::class.java)) }
        row.addView(retry)
        row.addView(set)
        box.addView(row)
        root.addView(box, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        errorView = box
        retry.requestFocus()
    }

    private fun hideError() {
        errorView?.let { root.removeView(it) }
        errorView = null
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    override fun onDestroy() {
        ui.removeCallbacks(watchdog)
        web.destroy()
        super.onDestroy()
    }
}

object Prefs {
    fun url(c: Context): String = c.getSharedPreferences("app", Context.MODE_PRIVATE).getString("url", "") ?: ""
    fun setUrl(c: Context, u: String) = c.getSharedPreferences("app", Context.MODE_PRIVATE).edit().putString("url", u).apply()
}
