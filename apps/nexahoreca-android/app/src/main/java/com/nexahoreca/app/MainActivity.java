package com.nexahoreca.app;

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
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Environment;
import android.os.Looper;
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

import org.json.JSONArray;

import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * NexaHORECA for Android. One code base makes three apps (see app/build.gradle):
 *  - Shop: the business storefront, for customer accounts;
 *  - Supplier: the supplier portal, for supplier accounts;
 *  - Staff: the business workspace in phone layout, for staff accounts.
 * Each app opens only its own pages and signs out an account of another kind. The camera (photos, barcode pictures),
 * file uploads and downloads work as in a browser; pages can ask for the phone's location; people stay signed in.
 */
public class MainActivity extends Activity {
    private static final String DEFAULT_SERVER = "http://10.112.180.235:4000";
    private static final String MODE = BuildConfig.MODE;
    private static final List<String> COMMON = Arrays.asList("/api/", "/_next/", "/favicon.ico", "/reset-password");
    /** Pages the Staff app never opens: the customer storefront, the supplier portal and SevaSutra. */
    private static final List<String> NOT_STAFF = Arrays.asList("/shop", "/supplier", "/supplierlogin", "/supplier-registration", "/supplier-opt-out", "/reclaim");
    private static final int FILES = 1, CAMERA_FOR_PAGE = 2, CAMERA_FOR_FILES = 3, LOCATION = 4;

    private WebView web;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> pendingFiles;
    private WebChromeClient.FileChooserParams pendingParams;
    private PermissionRequest pendingPermission;
    private Uri cameraUri;
    private boolean errorShown;
    private String lastPath = "";
    private final List<String> waitingForLocation = new ArrayList<>();

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("nexahoreca", MODE_PRIVATE);
        web = new WebView(this);
        FrameLayout root = new FrameLayout(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // Android 15+ draws apps under the status and navigation bars: keep the page below the clock and above the keyboard.
        root.setBackgroundColor(getColor(R.color.brand_dark));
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
        s.setUserAgentString(s.getUserAgentString() + " NexaHORECAAndroid/0.1 (" + MODE + ")");   // pages can tell which app they are in
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Bridge(), "NexaAndroid");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, type, length) -> {
            if (url.startsWith("blob:")) web.evaluateJavascript("fetch('" + url + "').then(r=>r.blob()).then(b=>{const f=new FileReader();f.onload=()=>NexaAndroid.saveFile(String(f.result).split(',')[1],b.type||'" + type + "','nexahoreca-file');f.readAsDataURL(b);})", null);
            else open(Uri.parse(url));
        });

        if (state != null) web.restoreState(state);
        else if (prefs.getString("server", null) == null) askForServer(false);
        else start();
    }

    private String server() { return prefs.getString("server", DEFAULT_SERVER); }

    private void start() { errorShown = false; web.loadUrl(server() + BuildConfig.START); }

    /** The address of the NexaHORECA server, e.g. http://192.168.1.20:4000 (the laptop on the same Wi-Fi) or an https address. */
    private void askForServer(boolean cancelable) {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(server());
        input.setSelection(input.getText().length());
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        FrameLayout box = new FrameLayout(this); box.setPadding(pad, pad / 2, pad, 0); box.addView(input);
        AlertDialog.Builder b = new AlertDialog.Builder(this).setTitle("NexaHORECA server address")
            .setMessage("The address of the computer running NexaHORECA.")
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

    private static boolean starts(String path, List<String> prefixes) {
        for (String p : prefixes) if (p.endsWith("/") ? path.startsWith(p) : path.equals(p) || path.startsWith(p + "/")) return true;   // "/shop" covers /shop and /shop/…, not /shopping
        return false;
    }

    /** Whether this app opens the page: Shop and Supplier list their pages; Staff opens everything except the others' pages. */
    static boolean allowedPath(String path) {
        if (path == null || path.isEmpty()) return false;
        if (starts(path, COMMON)) return true;
        if (MODE.equals("staff")) return !starts(path, NOT_STAFF);
        return starts(path, Arrays.asList(BuildConfig.PATHS.split(",")));
    }

    private void open(Uri uri) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
        catch (Exception e) { Toast.makeText(this, "No app on this phone can open this.", Toast.LENGTH_SHORT).show(); }
    }

    /** Which kind of account this app is for, given the signed-in person's permissions. */
    static boolean rightAccount(List<String> permissions) {
        boolean customer = permissions.contains("commerce.customer"), supplier = permissions.contains("srm.portal"), seva = permissions.contains("reclaim.portal");
        switch (MODE) {
            case "shop": return customer;
            case "supplier": return supplier;
            default: return !customer && !supplier && !seva;
        }
    }

    private static String wrongAccountText() {
        switch (MODE) {
            case "shop": return "This app is for business customers. Staff use NexaHORECA Staff; suppliers use NexaHORECA Supplier.";
            case "supplier": return "This app is for suppliers. Staff use NexaHORECA Staff; customers use NexaHORECA Shop.";
            default: return "This app is for NexaHORECA staff. Customers use NexaHORECA Shop; suppliers use NexaHORECA Supplier.";
        }
    }

    /** After each page: who is signed in? An account of another kind is signed out here and sent back to the start. */
    private void checkAccount() {
        web.evaluateJavascript("fetch('/api/auth/me',{credentials:'same-origin',cache:'no-store'}).then(r=>r.ok?r.json():null)"
            + ".then(u=>NexaAndroid.account(u?JSON.stringify(u.permissions||[]):'')).catch(()=>{})", null);
    }

    private void signOut(String message) {
        web.stopLoading();
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
        web.evaluateJavascript("fetch('/api/auth/logout',{method:'POST'}).finally(()=>location.replace('" + BuildConfig.START + "'))", null);
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl(); String scheme = uri.getScheme() == null ? "" : uri.getScheme();
            if (!scheme.equals("http") && !scheme.equals("https")) { open(uri); return true; }      // tel:, mailto:, whatsapp:, maps
            if (!sameServer(uri)) { open(uri); return true; }                                        // other websites: the phone's browser
            if ("/".equals(uri.getPath()) || !allowedPath(uri.getPath())) { view.loadUrl(server() + BuildConfig.START); return true; }
            return false;
        }

        @Override
        public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {          // also catches in-page navigation
            Uri uri = Uri.parse(url);
            if (!sameServer(uri)) return;
            String path = uri.getPath() == null ? "" : uri.getPath(), before = lastPath; lastPath = path;
            if ("/".equals(path) || !allowedPath(path)) view.loadUrl(server() + BuildConfig.START);
            // staff sign-in ends on the desktop overview; in the Staff app, go to the phone home instead
            else if (MODE.equals("staff") && "/dashboard".equals(path) && before.startsWith("/login")) view.loadUrl(server() + BuildConfig.START);
        }

        @Override
        public void onPageStarted(WebView view, String url, Bitmap icon) { errorShown = false; }

        @Override
        public void onPageFinished(WebView view, String url) { if (sameServer(Uri.parse(url))) checkAccount(); }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (!request.isForMainFrame() || errorShown) return;
            errorShown = true;
            view.loadData("<html><body style='font-family:sans-serif;padding:32px;color:#16364e'><h2>" + BuildConfig.TITLE + " cannot reach the server</h2><p>Check that the computer running NexaHORECA is on, and that this phone can reach " + server() + ".</p></body></html>", "text/html", "utf-8");
            new AlertDialog.Builder(MainActivity.this).setTitle("NexaHORECA cannot be reached")
                .setMessage("Server: " + server() + "\n\nOn the same Wi-Fi? Is the address right? (" + error.getDescription() + ")")
                .setPositiveButton("Try again", (d, w) -> start())
                .setNeutralButton("Change address", (d, w) -> askForServer(true))
                .setCancelable(false).show();
        }
    }

    private class Chrome extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {                               // live camera (barcode scanning on https servers)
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
            v.put(MediaStore.Images.Media.DISPLAY_NAME, "nexahoreca-" + System.currentTimeMillis() + ".jpg");
            v.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/NexaHORECA");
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
        String js = "window.__nexaLocation && window.__nexaLocation('" + id + "'," + lat + "," + lng + "," + Math.round(accuracy) + ",'" + error.replace("'", "\\'") + "')";
        runOnUiThread(() -> web.evaluateJavascript(js, null));
    }

    /** What pages can ask of the app. */
    private class Bridge {
        /** Which app this is: shop, supplier or staff. */
        @JavascriptInterface
        public String app() { return MODE; }

        /** The signed-in person's permissions (a JSON list), or "" when no one is signed in. */
        @JavascriptInterface
        public void account(String permissionsJson) {
            if (permissionsJson == null || permissionsJson.isEmpty()) return;
            try {
                JSONArray a = new JSONArray(permissionsJson); List<String> p = new ArrayList<>();
                for (int i = 0; i < a.length(); i++) p.add(a.getString(i));
                if (!rightAccount(p)) runOnUiThread(() -> signOut(wrongAccountText()));
            } catch (Exception ignored) { }
        }

        /** The page asks for the phone's location; the answer comes back through window.__nexaLocation(id, lat, lng, accuracy, error). */
        @JavascriptInterface
        public void getLocation(String id) {
            String safe = id == null ? "" : id.replaceAll("[^A-Za-z0-9]", "");
            if (safe.isEmpty() || safe.length() > 40) return;
            runOnUiThread(() -> {
                if (mayLocate()) locate(safe);
                else { waitingForLocation.add(safe); if (waitingForLocation.size() == 1) requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, LOCATION); }
            });
        }

        /** Opens this app's page in the phone's settings, where location or camera can be allowed. */
        @JavascriptInterface
        public void openSettings() {
            runOnUiThread(() -> startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))));
        }

        /** Saves a downloaded file (invoices, statements, delivery notes) to Downloads/NexaHORECA, then opens it. */
        @JavascriptInterface
        public void saveFile(String base64, String type, String name) {
            try {
                byte[] bytes = Base64.decode(base64, Base64.DEFAULT);
                ContentValues v = new ContentValues();
                v.put(MediaStore.Downloads.DISPLAY_NAME, name.replaceAll("[\\\\/:*?\"<>|]", "_"));
                v.put(MediaStore.Downloads.MIME_TYPE, type);
                v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/NexaHORECA");
                Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                try (OutputStream out = getContentResolver().openOutputStream(uri)) { out.write(bytes); }
                runOnUiThread(() -> {
                    Toast.makeText(MainActivity.this, "Saved to Downloads/NexaHORECA", Toast.LENGTH_SHORT).show();
                    try { startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)); }
                    catch (Exception ignored) { }
                });
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "The file could not be saved.", Toast.LENGTH_LONG).show());
            }
        }

        /** The page's "Change server" link. */
        @JavascriptInterface
        public void changeServer() { runOnUiThread(() -> askForServer(true)); }
    }

    @Override
    public void onBackPressed() { if (web.canGoBack()) web.goBack(); else super.onBackPressed(); }

    @Override
    protected void onPause() { super.onPause(); CookieManager.getInstance().flush(); }   // keep the sign-in if Android closes the app

    @Override
    protected void onSaveInstanceState(Bundle out) { super.onSaveInstanceState(out); web.saveState(out); }
}
