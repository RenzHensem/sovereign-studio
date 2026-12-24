package studio.sovereign.mobile;

import java.net.URI;
import java.net.URISyntaxException;

final class ServerUrlPolicy {
    private ServerUrlPolicy() {}

    static boolean isAllowed(String value) {
        URI uri = parse(value);
        if (uri == null) return false;
        String scheme = uri.getScheme();
        String host = uri.getHost();
        if (scheme == null || host == null || uri.getRawUserInfo() != null) return false;
        if ("https".equalsIgnoreCase(scheme)) return true;
        return isAllowedLocalHttp(uri);
    }

    static boolean mayNavigate(String currentUrl, String targetUrl) {
        if (!isAllowed(targetUrl)) return false;
        URI target = parse(targetUrl);
        if (target == null || !"http".equalsIgnoreCase(target.getScheme())) return true;
        if ("file:///android_asset/offline.html".equals(currentUrl)) return true;
        URI current = parse(currentUrl);
        return current != null
                && isAllowedLocalHttp(current)
                && current.getHost().equalsIgnoreCase(target.getHost())
                && current.getPort() == target.getPort();
    }

    private static URI parse(String value) {
        if (value == null) return null;
        try {
            return new URI(value.trim());
        } catch (URISyntaxException e) {
            return null;
        }
    }

    private static boolean isAllowedLocalHttp(URI uri) {
        String scheme = uri.getScheme();
        String host = uri.getHost();
        if (scheme == null || host == null || uri.getRawUserInfo() != null
                || !"http".equalsIgnoreCase(scheme)
                || uri.getPort() != 8770
                || uri.getRawQuery() != null
                || uri.getRawFragment() != null) return false;
        String path = uri.getRawPath();
        return (path == null || path.isEmpty() || "/".equals(path)) && isPrivateIpv4(host);
    }

    private static boolean isPrivateIpv4(String host) {
        if (!host.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")) return false;
        String[] parts = host.split("\\.");
        int[] octets = new int[4];
        try {
            for (int i = 0; i < octets.length; i++) {
                octets[i] = Integer.parseInt(parts[i]);
                if (octets[i] > 255) return false;
            }
        } catch (NumberFormatException e) {
            return false;
        }
        return octets[0] == 10
                || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168);
    }
}
