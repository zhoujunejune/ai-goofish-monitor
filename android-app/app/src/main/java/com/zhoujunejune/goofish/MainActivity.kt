package com.zhoujunejune.goofish

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.view.Gravity
import android.view.WindowManager
import android.webkit.HttpAuthHandler
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.text.InputType
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

class MainActivity : Activity() {
    private val consoleUrl = "https://goofish.47-237-135-203.sslip.io/"
    private val consoleHost = "goofish.47-237-135-203.sslip.io"
    private val bg = Color.rgb(7, 17, 31)
    private val panel = Color.rgb(12, 27, 46)
    private lateinit var webView: WebView
    private lateinit var statusText: TextView
    private lateinit var securePrefs: android.content.SharedPreferences
    private var mainFrameLoadError: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = bg
        window.navigationBarColor = bg
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        securePrefs = securePreferences()
        buildInterface()
        if (savedInstanceState == null) webView.loadUrl(consoleUrl)
        else webView.restoreState(savedInstanceState)
    }

    private fun securePreferences(): android.content.SharedPreferences {
        val masterKey = MasterKey.Builder(this)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        return EncryptedSharedPreferences.create(
            this, "goofish_secure_settings", masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    private fun buildInterface() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(bg)
        }
        val toolbar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(18), 0, dp(14), 0)
            setBackgroundColor(panel)
        }
        val brand = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val title = TextView(this).apply {
            text = "闲鱼智控"
            textSize = 19f
            setTextColor(Color.WHITE)
            typeface = Typeface.DEFAULT_BOLD
        }
        statusText = TextView(this).apply {
            text = "安全连接 · 阿里云监控中心"
            textSize = 11f
            setTextColor(Color.rgb(148, 163, 184))
        }
        brand.addView(title)
        brand.addView(statusText)
        toolbar.addView(brand, LinearLayout.LayoutParams(0, dp(56), 1f))
        val refresh = TextView(this).apply {
            text = "⟳"
            textSize = 29f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setOnClickListener { webView.reload() }
        }
        toolbar.addView(refresh, LinearLayout.LayoutParams(dp(44), dp(56)))

        webView = WebView(this).apply {
            setBackgroundColor(bg)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.databaseEnabled = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.javaScriptCanOpenWindowsAutomatically = false
            settings.setSupportMultipleWindows(false)
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                settings.safeBrowsingEnabled = true
            }
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onReceivedHttpAuthRequest(view: WebView?, handler: HttpAuthHandler, host: String, realm: String) {
                    if (host != consoleHost) { handler.cancel(); return }
                    val savedUser = securePrefs.getString("basic_user", null)
                    val savedPass = securePrefs.getString("basic_pass", null)
                    if (!savedUser.isNullOrBlank() && !savedPass.isNullOrBlank()) handler.proceed(savedUser, savedPass)
                    else askForGatewayCredentials(handler)
                }

                override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                    super.onPageStarted(view, url, favicon)
                    mainFrameLoadError = null
                    statusText.text = "正在连接生产监控服务…"
                }

                override fun onPageFinished(view: WebView?, url: String?) {
                    super.onPageFinished(view, url)
                    if (mainFrameLoadError == null) {
                        statusText.text = "页面已加载 · 生产监控服务"
                        applyDarkTheme()
                    }
                }

                override fun onReceivedError(
                    view: WebView?,
                    request: WebResourceRequest?,
                    error: android.webkit.WebResourceError?
                ) {
                    super.onReceivedError(view, request, error)
                    if (request?.isForMainFrame == true) {
                        val detail = error?.description?.toString() ?: "网络连接失败"
                        mainFrameLoadError = detail
                        statusText.text = "连接失败 · $detail"
                    }
                }

                override fun onReceivedHttpError(
                    view: WebView?,
                    request: WebResourceRequest?,
                    errorResponse: android.webkit.WebResourceResponse?
                ) {
                    super.onReceivedHttpError(view, request, errorResponse)
                    if (request?.isForMainFrame == true) {
                        mainFrameLoadError = "HTTP ${errorResponse?.statusCode ?: "错误"}"
                        statusText.text = "服务器返回异常 · $mainFrameLoadError"
                    }
                }

                override fun onReceivedSslError(view: WebView?, handler: SslErrorHandler?, error: android.net.http.SslError?) {
                    handler?.cancel()
                    statusText.text = "HTTPS 证书校验失败"
                }

                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val uri = request?.url ?: return false
                    if (uri.host == consoleHost) return false
                    return try { startActivity(Intent(Intent.ACTION_VIEW, uri)); true } catch (_: Exception) { true }
                }
            }
        }

        val nav = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setBackgroundColor(panel)
            setPadding(dp(4), dp(7), dp(4), dp(7))
        }
        addNavItem(nav, "总览", "/dashboard")
        addNavItem(nav, "任务", "/tasks")
        addNavItem(nav, "商品", "/results")
        addNavItem(nav, "设置", "/settings")
        root.addView(toolbar, LinearLayout.LayoutParams(-1, dp(56)))
        root.addView(webView, LinearLayout.LayoutParams(-1, 0, 1f))
        root.addView(nav, LinearLayout.LayoutParams(-1, dp(58)))
        setContentView(root)
    }

    private fun addNavItem(container: LinearLayout, label: String, path: String) {
        val item = TextView(this).apply {
            text = label
            textSize = 13f
            gravity = Gravity.CENTER
            setTextColor(Color.rgb(203, 213, 225))
            setOnClickListener {
                val target = consoleUrl.trimEnd('/') + path
                webView.evaluateJavascript("window.location.href = " + jsString(target), null)
            }
        }
        container.addView(item, LinearLayout.LayoutParams(0, dp(42), 1f))
    }

    private fun askForGatewayCredentials(handler: HttpAuthHandler) {
        val form = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(12), dp(22), 0)
        }
        val user = EditText(this).apply {
            hint = "账号"; setSingleLine(true); setText("admin")
            setTextColor(Color.WHITE); setHintTextColor(Color.GRAY)
        }
        val pass = EditText(this).apply {
            hint = "控制台密码"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            setSingleLine(true); setTextColor(Color.WHITE); setHintTextColor(Color.GRAY)
        }
        form.addView(user); form.addView(pass)
        AlertDialog.Builder(this, AlertDialog.THEME_DEVICE_DEFAULT_DARK)
            .setTitle("连接闲鱼监控中心")
            .setMessage("请输入控制台访问凭据。凭据将加密保存在本机。")
            .setView(form).setCancelable(false)
            .setNegativeButton("取消") { _, _ -> handler.cancel() }
            .setPositiveButton("连接") { _, _ ->
                val username = user.text.toString().trim()
                val password = pass.text.toString()
                if (username.isBlank() || password.isBlank()) handler.cancel()
                else {
                    securePrefs.edit().putString("basic_user", username)
                        .putString("basic_pass", password).apply()
                    handler.proceed(username, password)
                }
            }.show()
    }

    private fun applyDarkTheme() {
        val css = """
            :root { color-scheme:dark !important; }
            html,body,#app { background:#07111f !important; color:#e5edf8 !important; }
            body { --background:222.2 84% 4.9%; --foreground:210 40% 98%; --card:222.2 45% 10%; --card-foreground:210 40% 98%; --popover:222.2 45% 10%; --popover-foreground:210 40% 98%; --secondary:217.2 32.6% 17.5%; --secondary-foreground:210 40% 98%; --muted:217.2 32.6% 17.5%; --muted-foreground:215 20.2% 65.1%; --accent:217.2 32.6% 17.5%; --accent-foreground:210 40% 98%; --border:217.2 32.6% 20%; --input:217.2 32.6% 20%; }
            .bg-white,.bg-slate-50,.bg-slate-100,.bg-slate-200 { background-color:#0c1b2e !important; }
            .text-slate-900,.text-slate-800,.text-slate-700,.text-slate-600 { color:#e2e8f0 !important; }
            .text-slate-500,.text-slate-400 { color:#94a3b8 !important; }
            .border-slate-100,.border-slate-200,.border-slate-300 { border-color:#23364d !important; }
            header,aside { background-color:rgba(12,27,46,.94) !important; border-color:#23364d !important; }
            .app-surface { background:rgba(12,27,46,.88) !important; border-color:#23364d !important; }
            .app-surface-subtle { background:rgba(12,27,46,.65) !important; border-color:#23364d !important; }
            input,textarea,select { background:#07111f !important; color:#f8fafc !important; border-color:#334155 !important; }
            table tr { border-color:#23364d !important; }
            a,button { -webkit-tap-highlight-color:transparent; }
            ::selection { background:#0f766e !important; color:#fff !important; }
        """.trimIndent()
        val encoded = android.util.Base64.encodeToString(css.toByteArray(Charsets.UTF_8), android.util.Base64.NO_WRAP)
        webView.evaluateJavascript(
            "(function(){document.documentElement.classList.add('dark');var s=document.getElementById('goofish-native-dark');if(!s){s=document.createElement('style');s.id='goofish-native-dark';document.head.appendChild(s);}s.textContent=atob('$encoded');})();",
            null
        )
    }

    private fun jsString(value: String): String =
        "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    @Deprecated("Deprecated in Android API")
    override fun onBackPressed() {
        if (::webView.isInitialized && webView.canGoBack()) webView.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        if (::webView.isInitialized) { webView.stopLoading(); webView.destroy() }
        super.onDestroy()
    }
}
