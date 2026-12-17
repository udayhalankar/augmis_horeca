package com.reclaim.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.CancellationSignal;
import android.os.Looper;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.text.InputType;
import android.util.Base64;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * RECLAIM for Android: the RECLAIM portal from a RECLAIM server (for the pilot, the laptop running NexaHORECA), and nothing else.
 * Pages outside RECLAIM are not opened. The camera (live photo, proof photos), file uploads and downloads work as in a browser.
 * People stay signed in (the session cookie is kept on the phone), and pages can ask the app for the phone's location.
 */
public class MainActivity extends Activity {
    private static final String DEFAULT_SERVER = "http://10.112.180.235:4000";
    private static final String[] ALLOWED = {"/reclaim-portal", "/reclaim-login", "/reclaimlogin", "/reclaim-register", "/reclaim-join", "/reset-password", "/api/", "/_next/", "/favicon"};
    private static final int FILES = 1, CAMERA_FOR_PAGE = 2, CAMERA_FOR_FILES = 3, LOCATION = 4;

    private WebView web;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> pendingFiles;
    private WebChromeClient.FileChooserParams pendingParams;
    private PermissionRequest pendingPermission;
    private Uri cameraUri;
    private boolean errorShown;
    private final List<String> waitingForLocation = new ArrayList<>();

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("reclaim", MODE_PRIVATE);
        web = new WebView(this);
        FrameLayout root = new FrameLayout(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // Android 15+ draws apps under the status and navigation bars: keep RECLAIM below the clock and above the keyboard.
        root.setBackgroundColor(0xFF1E1B4B);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars());
            android.graphics.Insets ime = insets.getInsets(android.view.WindowInsets.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, ime.bottom));
            return android.view.WindowInsets.CONSUMED;
        });

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setUserAgentString(s.getUserAgentString() + " ReclaimAndroid/0.1");
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Bridge(), "ReclaimAndroid");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, type, length) -> {
            if (url.startsWith("blob:")) web.evaluateJavascript("fetch('" + url + "').then(r=>r.blob()).then(b=>{const f=new FileReader();f.onload=()=>ReclaimAndroid.saveFile(String(f.result).split(',')[1],b.type||'" + type + "','reclaim-file');f.readAsDataURL(b);})", null);
            else open(Uri.parse(url));
        });

        if (state != null) web.restoreState(state);
        else if (prefs.getString("server", null) == null) askForServer(false);
        else start();
    }

    private String server() { return prefs.getString("server", DEFAULT_SERVER); }

    private void start() { errorShown = false; web.loadUrl(server() + "/reclaim-portal"); }   // signed-in people go straight in; others are sent to sign in

    /** The address of the RECLAIM server, e.g. http://192.168.1.20:4000 (the laptop on the same Wi-Fi) or an https test tunnel. */
    private void askForServer(boolean cancelable) {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(server());
        input.setSelection(input.getText().length());
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        FrameLayout box = new FrameLayout(this); box.setPadding(pad, pad / 2, pad, 0); box.addView(input);
        AlertDialog.Builder b = new AlertDialog.Builder(this).setTitle("SevaSutra server address")
            .setMessage("The address shown on the laptop running SevaSutra.")
            .setView(box).setCancelable(cancelable)
            .setPositiveButton("Connect", (d, w) -> {
                String value = input.getText().toString().trim().replaceAll("/+$", "");
                if (!value.startsWith("http://") && !value.startsWith("https://")) value = "http://" + value;
                prefs.edit().putString("server", value).apply();
                start();
            });
        if (cancelable) b.setNegativeButton("Cancel", null);
        b.show();
    }

    private boolean sameServer(Uri uri) {
        Uri home = Uri.parse(server());
        return uri.getHost() != null && uri.getHost().equalsIgnoreCase(home.getHost()) && uri.getPort() == home.getPort();
    }

    private static boolean allowedPath(String path) {
        if (path == null) return false;
        for (String p : ALLOWED) if (path.startsWith(p)) return true;
        return false;
    }

    private void open(Uri uri) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
        catch (Exception e) { Toast.makeText(this, "No app on this phone can open this.", Toast.LENGTH_SHORT).show(); }
    }

    /** A page outside RECLAIM (e.g. a NexaHORECA staff sign-in): sign out and return to the RECLAIM sign-in. */
    private void leaveNonReclaim() {
        web.stopLoading();
        Toast.makeText(this, "This app is for SevaSutra accounts only.", Toast.LENGTH_LONG).show();
        web.evaluateJavascript("fetch('/api/auth/logout',{method:'POST'}).finally(()=>location.replace('/reclaim-login'))", null);
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl(); String scheme = uri.getScheme() == null ? "" : uri.getScheme();
            if (!scheme.equals("http") && !scheme.equals("https")) { open(uri); return true; }      // tel:, mailto:, whatsapp:
            if (!sameServer(uri)) { open(uri); return true; }                                        // other websites: the phone's browser
            if (!allowedPath(uri.getPath())) { view.loadUrl(server() + "/reclaim-portal"); return true; }
            return false;
        }

        @Override
        public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {          // also catches in-page navigation
            Uri uri = Uri.parse(url);
            if (sameServer(uri) && !allowedPath(uri.getPath()) && !"/".equals(uri.getPath())) leaveNonReclaim();
            else if (sameServer(uri) && "/".equals(uri.getPath())) view.loadUrl(server() + "/reclaim-login");
        }

        @Override
        public void onPageStarted(WebView view, String url, Bitmap icon) { errorShown = false; }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (!request.isForMainFrame() || errorShown) return;
            errorShown = true;
            view.loadData("<html><body style='font-family:sans-serif;padding:32px;color:#1e1b4b'><h2>SevaSutra cannot be reached</h2><p>Check that the laptop running RECLAIM is on, and that this phone can reach " + server() + ".</p></body></html>", "text/html", "utf-8");
            new AlertDialog.Builder(MainActivity.this).setTitle("SevaSutra cannot be reached")
                .setMessage("Server: " + server() + "\n\nOn the same Wi-Fi? Is the address right? (" + error.getDescription() + ")")
                .setPositiveButton("Try again", (d, w) -> start())
                .setNeutralButton("Change address", (d, w) -> askForServer(true))
                .setCancelable(false).show();
        }
    }

    private class Chrome extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {                               // the live photo (https servers only)
            runOnUiThread(() -> {
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) grantCamera(request);
                else { pendingPermission = request; requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_FOR_PAGE); }
            });
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (pendingFiles != null) pendingFiles.onReceiveValue(null);
            pendingFiles = callback; pendingParams = params;
            if (wantsImages(params) && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
                requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_FOR_FILES);
            else chooseFiles();
            return true;
        }
    }

    private static void grantCamera(PermissionRequest request) {
        List<String> ok = new ArrayList<>();
        for (String r : request.getResources()) if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r)) ok.add(r);
        if (ok.isEmpty()) request.deny(); else request.grant(ok.toArray(new String[0]));
    }

    private static boolean wantsImages(WebChromeClient.FileChooserParams params) {
        String[] types = params.getAcceptTypes();
        if (types == null || types.length == 0) return true;
        for (String t : types) if (t.isEmpty() || t.startsWith("image") || t.equals("*/*") || t.contains(".heic")) return true;
        return false;
    }

    /** The phone's file picker, with "take a photo" offered for image uploads (or straight to the camera when the page asks to capture). */
    private void chooseFiles() {
        WebChromeClient.FileChooserParams params = pendingParams;
        boolean camera = wantsImages(params) && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
        Intent capture = null;
        cameraUri = null;
        if (camera) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DISPLAY_NAME, "reclaim-" + System.currentTimeMillis() + ".jpg");
            v.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/SevaSutra");
            cameraUri = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
            capture = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, cameraUri)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        }
        Intent target;
        if (capture != null && params.isCaptureEnabled()) target = capture;
        else {
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
            String[] types = params.getAcceptTypes();
            List<String> mimes = new ArrayList<>();
            if (types != null) for (String t : types) if (t.contains("/")) mimes.add(t); else if (t.equals(".pdf")) mimes.add("application/pdf"); else if (t.startsWith(".hei")) mimes.add("image/*");
            if (!mimes.isEmpty()) pick.putExtra(Intent.EXTRA_MIME_TYPES, mimes.toArray(new String[0]));
            pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
            target = Intent.createChooser(pick, "Add a file");
            if (capture != null) target.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{capture});
        }
        try { startActivityForResult(target, FILES); }
        catch (Exception e) { finishFiles(null); Toast.makeText(this, "No app on this phone can choose files.", Toast.LENGTH_SHORT).show(); }
    }

    private void finishFiles(Uri[] result) {
        if (pendingFiles != null) pendingFiles.onReceiveValue(result);
        pendingFiles = null; pendingParams = null;
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        if (code != FILES) { super.onActivityResult(code, result, data); return; }
        Uri[] uris = null;
        if (result == RESULT_OK) {
            if (data != null && data.getClipData() != null) {
                uris = new Uri[data.getClipData().getItemCount()];
                for (int i = 0; i < uris.length; i++) uris[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data != null && data.getData() != null) uris = new Uri[]{data.getData()};
            else if (cameraUri != null) uris = new Uri[]{cameraUri};                                  // the photo just taken
        }
        if ((uris == null || uris[0] != cameraUri) && cameraUri != null) getContentResolver().delete(cameraUri, null, null);   // an unused camera slot
        finishFiles(uris);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        boolean granted = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        if (code == CAMERA_FOR_PAGE && pendingPermission != null) { if (granted) grantCamera(pendingPermission); else pendingPermission.deny(); pendingPermission = null; }
        if (code == CAMERA_FOR_FILES && pendingFiles != null) chooseFiles();
        if (code == LOCATION) {
            boolean any = false;
            for (int r : results) any |= r == PackageManager.PERMISSION_GRANTED;
            List<String> ids = new ArrayList<>(waitingForLocation); waitingForLocation.clear();
            for (String id : ids) { if (any) locate(id); else answer(id, 0, 0, 0, "denied"); }
        }
    }

    private boolean mayLocate() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    /** A fresh position: a recent known one if there is one, else asks every location source at once and takes the first answer.
        Falls back to an older known position after 25 seconds rather than failing. */
    @SuppressWarnings({"MissingPermission", "deprecation"})
    private void locate(String id) {
        LocationManager lm = (LocationManager) getSystemService(LOCATION_SERVICE);
        if (lm == null || !lm.isLocationEnabled()) { answer(id, 0, 0, 0, "Location is turned off. Turn on Location in your phone's quick settings, then try again."); return; }
        List<String> sources = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && lm.isProviderEnabled(LocationManager.FUSED_PROVIDER)) sources.add(LocationManager.FUSED_PROVIDER);
        if (lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) sources.add(LocationManager.NETWORK_PROVIDER);
        if (lm.isProviderEnabled(LocationManager.GPS_PROVIDER) && checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) sources.add(LocationManager.GPS_PROVIDER);
        Location best = null;
        for (String p : lm.getAllProviders()) {
            try { Location l = lm.getLastKnownLocation(p); if (l != null && (best == null || l.getTime() > best.getTime())) best = l; } catch (Exception ignored) { }
        }
        if (best != null && System.currentTimeMillis() - best.getTime() < 120_000) { answer(id, best.getLatitude(), best.getLongitude(), best.getAccuracy(), ""); return; }
        if (sources.isEmpty()) { answer(id, 0, 0, 0, "No location source is on. Turn on Location in your phone's settings, then try again."); return; }
        final Location fallback = best;
        final java.util.concurrent.atomic.AtomicBoolean done = new java.util.concurrent.atomic.AtomicBoolean(false);
        final int[] left = {sources.size()};
        android.os.Handler main = new android.os.Handler(Looper.getMainLooper());
        java.util.function.Consumer<Location> got = loc -> {
            if (loc != null) { if (!done.getAndSet(true)) answer(id, loc.getLatitude(), loc.getLongitude(), loc.getAccuracy(), ""); return; }
            if (--left[0] == 0 && !done.getAndSet(true)) {
                if (fallback != null) answer(id, fallback.getLatitude(), fallback.getLongitude(), fallback.getAccuracy(), "");
                else answer(id, 0, 0, 0, "Your location could not be found. Go outdoors or near a window and try again.");
            }
        };
        for (String p : sources) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) lm.getCurrentLocation(p, new CancellationSignal(), getMainExecutor(), got);
                else lm.requestSingleUpdate(p, got::accept, Looper.getMainLooper());
            } catch (Exception e) { got.accept(null); }
        }
        main.postDelayed(() -> {
            if (done.getAndSet(true)) return;
            if (fallback != null) answer(id, fallback.getLatitude(), fallback.getLongitude(), fallback.getAccuracy(), "");
            else answer(id, 0, 0, 0, "Your location could not be found. Go outdoors or near a window and try again.");
        }, 25_000);
    }

    private void answer(String id, double lat, double lng, float accuracy, String error) {
        String js = "window.__reclaimLocation && window.__reclaimLocation('" + id + "'," + lat + "," + lng + "," + Math.round(accuracy) + ",'" + error.replace("'", "\\'") + "')";
        runOnUiThread(() -> web.evaluateJavascript(js, null));
    }

    /** Lets RECLAIM pages save a downloaded file (proof of completion, documents) to Downloads/RECLAIM, then open it. */
    private class Bridge {
        /** The page asks for the phone's location; the answer comes back through window.__reclaimLocation(id, lat, lng, accuracy, error). */
        @JavascriptInterface
        public void getLocation(String id) {
            String safe = id == null ? "" : id.replaceAll("[^A-Za-z0-9]", "");
            if (safe.isEmpty() || safe.length() > 40) return;
            runOnUiThread(() -> {
                if (mayLocate()) locate(safe);
                else { waitingForLocation.add(safe); if (waitingForLocation.size() == 1) requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, LOCATION); }
            });
        }

        /** Opens RECLAIM's page in the phone's settings, where location can be allowed. */
        @JavascriptInterface
        public void openSettings() {
            runOnUiThread(() -> startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))));
        }

        @JavascriptInterface
        public void saveFile(String base64, String type, String name) {
            try {
                byte[] bytes = Base64.decode(base64, Base64.DEFAULT);
                ContentValues v = new ContentValues();
                v.put(MediaStore.Downloads.DISPLAY_NAME, name.replaceAll("[\\\\/:*?\"<>|]", "_"));
                v.put(MediaStore.Downloads.MIME_TYPE, type);
                v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/SevaSutra");
                Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                try (OutputStream out = getContentResolver().openOutputStream(uri)) { out.write(bytes); }
                runOnUiThread(() -> {
                    Toast.makeText(MainActivity.this, "Saved to Downloads/SevaSutra", Toast.LENGTH_SHORT).show();
                    try { startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)); }
                    catch (Exception ignored) { }
                });
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "The file could not be saved.", Toast.LENGTH_LONG).show());
            }
        }
    }

    @Override
    public void onBackPressed() { if (web.canGoBack()) web.goBack(); else super.onBackPressed(); }

    @Override
    protected void onPause() { super.onPause(); CookieManager.getInstance().flush(); }   // keep the sign-in if Android closes the app

    @Override
    protected void onSaveInstanceState(Bundle out) { super.onSaveInstanceState(out); web.saveState(out); }
}
