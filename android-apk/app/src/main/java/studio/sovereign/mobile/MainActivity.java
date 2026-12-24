package studio.sovereign.mobile;

import android.app.Activity;
import android.os.Bundle;
import android.graphics.Color;
import android.os.Handler;
import android.os.Looper;
import android.content.SharedPreferences;
import android.view.View;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebResourceRequest;
import android.webkit.WebViewClient;
import android.webkit.JavascriptInterface;

public class MainActivity extends Activity {
    private WebView webView;
    private static final String PREFS = "sovereign_prefs";
    private static final String PUBLIC_URL_KEY = "public_url";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.rgb(8, 10, 16));
        getWindow().setNavigationBarColor(Color.rgb(8, 10, 16));
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(8, 10, 16));
        webView.setWebChromeClient(new WebChromeClient());
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        webView.setLayerType(View.LAYER_TYPE_HARDWARE, null);
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !ServerUrlPolicy.isAllowed(request.getUrl().toString());
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        android.webkit.WebResourceError error) {
                if (request.isForMainFrame()) {
                    view.loadUrl("file:///android_asset/offline.html");
                }
            }

            @Override
            public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                view.setBackgroundColor(Color.rgb(8, 10, 16));
            }
        });
        setContentView(webView);
        webView.addJavascriptInterface(new PublicUrlBridge(), "SovereignAndroid");
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String publicUrl = prefs.getString(PUBLIC_URL_KEY, "").trim();
        if (ServerUrlPolicy.isAllowed(publicUrl)) {
            webView.loadUrl(publicUrl);
        } else {
            webView.loadUrl("file:///android_asset/offline.html");
        }

    }

    public final class PublicUrlBridge {
        @JavascriptInterface
        public void setPublicUrl(String publicUrl) {
            if (publicUrl == null) return;
            String value = publicUrl.trim();
            if (!ServerUrlPolicy.isAllowed(value)) return;
            getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putString(PUBLIC_URL_KEY, value)
                    .apply();
        }

        @JavascriptInterface
        public void openPublicUrl(String publicUrl) {
            if (publicUrl == null) return;
            String value = publicUrl.trim();
            if (!ServerUrlPolicy.isAllowed(value)) return;
            runOnUiThread(() -> webView.loadUrl(value));
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
