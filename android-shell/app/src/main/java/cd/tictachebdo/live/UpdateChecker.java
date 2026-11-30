package cd.tictachebdo.live;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Compare versionName locale à la dernière Release GitHub.
 * Téléchargement APK exclusivement depuis github.com/.../releases/...
 */
final class UpdateChecker {
    private static final String GITHUB_API_LATEST =
            "https://api.github.com/repos/stickrdc-paulin/tictac-live/releases/latest";
    private static final String INDEX_URL =
            "https://raw.githubusercontent.com/stickrdc-paulin/tictac-live/main/downloads/index.json";
    private static final String RELEASES_PREFIX =
            "https://github.com/stickrdc-paulin/tictac-live/releases/";
    private static final String STABLE_APK =
            "https://github.com/stickrdc-paulin/tictac-live/releases/latest/download/TICTAC-LIVE.apk";

    private UpdateChecker() {
    }

    static void checkAsync(Activity activity) {
        new Thread(() -> {
            try {
                String local = localVersion(activity);
                JSONObject androidMeta = fetchAndroidMeta();
                if (androidMeta == null) {
                    return;
                }
                String remote = androidMeta.optString("version", "").trim();
                if (remote.isEmpty() || !isNewer(remote, local)) {
                    return;
                }
                String download = androidMeta.optString("download", "").trim();
                if (!isGithubReleaseDownload(download)) {
                    download = androidMeta.optString("github_release", "").trim();
                }
                if (!isGithubReleaseDownload(download)) {
                    download = STABLE_APK;
                }
                final String url = download;
                final String ver = remote;
                activity.runOnUiThread(() -> {
                    Toast.makeText(
                            activity,
                            "Nouvelle version " + ver + " disponible — téléchargement…",
                            Toast.LENGTH_LONG
                    ).show();
                    try {
                        activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                    } catch (Exception ignored) {
                    }
                });
            } catch (Exception ignored) {
            }
        }, "tictac-update").start();
    }

    private static String localVersion(Activity activity) {
        try {
            PackageInfo pi = activity.getPackageManager()
                    .getPackageInfo(activity.getPackageName(), 0);
            return pi.versionName != null ? pi.versionName : "0.0.0";
        } catch (PackageManager.NameNotFoundException e) {
            return "0.0.0";
        }
    }

    private static JSONObject fetchAndroidMeta() {
        JSONObject fromApi = fromGithubApi();
        if (fromApi != null) {
            return fromApi;
        }
        return fromIndexJson();
    }

    private static JSONObject fromGithubApi() {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(GITHUB_API_LATEST).openConnection();
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(4000);
            conn.setRequestProperty("Accept", "application/vnd.github+json");
            conn.setRequestProperty("User-Agent", "TICTAC-LIVE-UpdateChecker");
            if (conn.getResponseCode() != 200) {
                return null;
            }
            JSONObject data = new JSONObject(readBody(conn));
            String tag = data.optString("tag_name", "").trim();
            if (tag.isEmpty()) {
                return null;
            }
            String ver = tag.replaceFirst("^[vV]", "");
            String download = pickAndroidAsset(data.optJSONArray("assets"), ver);
            JSONObject out = new JSONObject();
            out.put("version", ver);
            out.put("download", download);
            out.put("github_release", download);
            return out;
        } catch (Exception ignored) {
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static String pickAndroidAsset(JSONArray assets, String ver) {
        if (assets != null) {
            String preferredVersioned = "TICTAC-LIVE-" + ver + ".apk";
            String preferredStable = "TICTAC-LIVE.apk";
            String versionedUrl = null;
            String stableUrl = null;
            String anyApk = null;
            for (int i = 0; i < assets.length(); i++) {
                JSONObject a = assets.optJSONObject(i);
                if (a == null) {
                    continue;
                }
                String name = a.optString("name", "");
                String url = a.optString("browser_download_url", "").trim();
                if (!isGithubReleaseDownload(url)) {
                    continue;
                }
                if (preferredVersioned.equals(name)) {
                    versionedUrl = url;
                } else if (preferredStable.equals(name)) {
                    stableUrl = url;
                } else if (name.toLowerCase().endsWith(".apk") && anyApk == null) {
                    anyApk = url;
                }
            }
            if (stableUrl != null) {
                return stableUrl;
            }
            if (versionedUrl != null) {
                return versionedUrl;
            }
            if (anyApk != null) {
                return anyApk;
            }
        }
        return STABLE_APK;
    }

    private static JSONObject fromIndexJson() {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(INDEX_URL).openConnection();
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(4000);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("User-Agent", "TICTAC-LIVE-UpdateChecker");
            if (conn.getResponseCode() != 200) {
                return null;
            }
            JSONObject root = new JSONObject(readBody(conn));
            JSONObject android = root.optJSONObject("android");
            if (android == null || !android.has("version")) {
                return null;
            }
            String download = android.optString("download", "").trim();
            String githubRelease = android.optString("github_release", "").trim();
            if (!isGithubReleaseDownload(download) && !isGithubReleaseDownload(githubRelease)) {
                android.put("download", STABLE_APK);
                android.put("github_release", STABLE_APK);
            } else if (!isGithubReleaseDownload(download)) {
                android.put("download", githubRelease);
            }
            return android;
        } catch (Exception ignored) {
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static String readBody(HttpURLConnection conn) throws Exception {
        StringBuilder sb = new StringBuilder();
        try (BufferedReader br = new BufferedReader(
                new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
        }
        return sb.toString();
    }

    static boolean isGithubReleaseDownload(String url) {
        return url != null && url.startsWith(RELEASES_PREFIX);
    }

    static boolean isNewer(String remote, String local) {
        return compareSemver(remote, local) > 0;
    }

    private static int compareSemver(String a, String b) {
        int[] aa = parse(a);
        int[] bb = parse(b);
        for (int i = 0; i < 3; i++) {
            if (aa[i] != bb[i]) {
                return Integer.compare(aa[i], bb[i]);
            }
        }
        return 0;
    }

    private static int[] parse(String v) {
        String[] parts = (v == null ? "" : v.trim()).split("\\.");
        int[] out = new int[3];
        for (int i = 0; i < 3; i++) {
            try {
                out[i] = i < parts.length ? Integer.parseInt(parts[i].replaceAll("[^0-9].*$", "")) : 0;
            } catch (NumberFormatException e) {
                out[i] = 0;
            }
        }
        return out;
    }
}
