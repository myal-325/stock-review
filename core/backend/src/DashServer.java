import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.zip.GZIPOutputStream;

/**
 * 个人站后端：静态文件 + 只读数据接口 + 内容管理（登录 / 文章 / 图片上传）。
 *
 * 接口：
 *   GET  /api/data          复盘看板数据（构建期产物）
 *   GET  /api/health        探活
 *   GET  /api/content       站点内容（文章 + 图集），公开读
 *   POST /api/login         口令换 cookie（HttpOnly）
 *   GET  /api/auth          当前是否已登录
 *   POST /api/logout        退出
 *   POST /api/content       保存内容（需登录）
 *   POST /api/upload        上传图片（需登录，multipart，≤8MB）
 *   DELETE /api/image       删除图集图片（需登录，?name=）
 *
 * 用法：java DashServer.java --port 8899 --web webapp/web --data out/webdata.json --out out
 */
public class DashServer {

    static Path webRoot = Paths.get("web").toAbsolutePath().normalize();
    static Path dataFile = Paths.get("out/webdata.json").toAbsolutePath();
    static Path outDir = Paths.get("out").toAbsolutePath();
    static Path contentFile;
    static Path uploadDir;
    static Path pinFile;
    static Path saltFile;

    static final long MAX_CONTENT = 4L * 1024 * 1024;
    static final long MAX_UPLOAD = 8L * 1024 * 1024;
    static final String COOKIE = "wxauth";
    static final Map<String, String> MIME = new HashMap<>();

    static volatile long dataMtime = -1L;
    static volatile byte[] dataRaw = null;
    static volatile byte[] dataGz = null;

    static String pin = "";
    static String token = "";
    static final SecureRandom RND = new SecureRandom();
    static final Map<String, long[]> LOGIN_FAIL = new ConcurrentHashMap<>(); // ip -> {fails, until}

    public static void main(String[] args) throws Exception {
        int port = 8899;
        for (int i = 0; i < args.length - 1; i++) {
            switch (args[i]) {
                case "--port" -> port = Integer.parseInt(args[++i]);
                case "--web" -> webRoot = Paths.get(args[++i]).toAbsolutePath().normalize();
                case "--data" -> dataFile = Paths.get(args[++i]).toAbsolutePath();
                case "--out" -> outDir = Paths.get(args[++i]).toAbsolutePath();
                default -> throw new IllegalArgumentException("未知参数 " + args[i]);
            }
        }
        MIME.put("html", "text/html; charset=utf-8");
        MIME.put("js", "application/javascript; charset=utf-8");
        MIME.put("css", "text/css; charset=utf-8");
        MIME.put("json", "application/json; charset=utf-8");
        MIME.put("svg", "image/svg+xml");
        MIME.put("png", "image/png");
        MIME.put("jpg", "image/jpeg");
        MIME.put("jpeg", "image/jpeg");
        MIME.put("webp", "image/webp");
        MIME.put("gif", "image/gif");
        MIME.put("ico", "image/x-icon");
        MIME.put("woff2", "font/woff2");
        MIME.put("mp3", "audio/mpeg");

        Files.createDirectories(outDir);
        contentFile = outDir.resolve("content.json");
        uploadDir = webRoot.resolve("uploads");
        pinFile = outDir.resolve("admin.pin");
        saltFile = outDir.resolve("admin.salt");
        Files.createDirectories(uploadDir);
        initAuth();

        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/", DashServer::handle);
        server.setExecutor(Executors.newFixedThreadPool(8));
        server.start();
        System.out.printf("dash-web 已启动 http://127.0.0.1:%d/  web=%s  data=%s  out=%s%n",
                port, webRoot, dataFile, outDir);
        System.out.println("管理口令文件：" + pinFile + "（未设置则自动生成）");
    }

    static void initAuth() throws IOException {
        if (!Files.exists(saltFile)) {
            byte[] b = new byte[16];
            RND.nextBytes(b);
            Files.writeString(saltFile, hex(b));
            try { Files.setPosixFilePermissions(saltFile, java.nio.file.attribute.PosixFilePermissions.fromString("rw-------")); } catch (Exception ignored) {}
        }
        if (!Files.exists(pinFile)) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < 6; i++) sb.append(RND.nextInt(10));
            Files.writeString(pinFile, sb.toString());
            try { Files.setPosixFilePermissions(pinFile, java.nio.file.attribute.PosixFilePermissions.fromString("rw-------")); } catch (Exception ignored) {}
            System.out.println("[auth] 已生成 6 位管理口令 → " + pinFile);
        }
        pin = Files.readString(pinFile).trim();
        String salt = Files.readString(saltFile).trim();
        token = sha256(pin + ":" + salt);
    }

    static void handle(HttpExchange ex) {
        String path = ex.getRequestURI().getPath();
        String method = ex.getRequestMethod().toUpperCase(Locale.ROOT);
        try {
            switch (path) {
                case "/api/data" -> { sendData(ex); return; }
                case "/api/health" -> {
                    sendJson(ex, 200, "{\"ok\":true,\"dataMtime\":" + dataMtime + ",\"bytes\":"
                            + (dataRaw == null ? 0 : dataRaw.length) + ",\"content\":" + Files.exists(contentFile) + "}");
                    return;
                }
                case "/api/content" -> {
                    if ("GET".equals(method)) { sendContent(ex); return; }
                    if ("POST".equals(method)) { saveContent(ex); return; }
                    sendJson(ex, 405, "{\"error\":\"method\"}");
                    return;
                }
                case "/api/login" -> { login(ex); return; }
                case "/api/logout" -> { logout(ex); return; }
                case "/api/auth" -> { sendJson(ex, 200, "{\"authed\":" + authed(ex) + "}"); return; }
                case "/api/upload" -> { upload(ex); return; }
                case "/api/image" -> { deleteImage(ex); return; }
                default -> { }
            }
            sendStatic(ex, path);
        } catch (Exception e) {
            System.err.println("[err] " + method + " " + path + " " + e);
            try {
                sendJson(ex, 500, "{\"error\":\"" + esc(String.valueOf(e)) + "\"}");
            } catch (IOException ignored) {
                // 客户端已断开
            }
        }
    }

    /* ================= 内容 ================= */

    static void sendContent(HttpExchange ex) throws IOException {
        if (!Files.exists(contentFile)) {
            sendJson(ex, 200, "{\"articles\":[],\"images\":[]}");
            return;
        }
        byte[] body = Files.readAllBytes(contentFile);
        send(ex, 200, "application/json; charset=utf-8", body, true);
    }

    static void saveContent(HttpExchange ex) throws IOException {
        if (!authed(ex)) { sendJson(ex, 401, "{\"error\":\"unauthorized\"}"); return; }
        byte[] body = readBody(ex, MAX_CONTENT + 1);
        if (body.length > MAX_CONTENT) { sendJson(ex, 413, "{\"error\":\"too large\"}"); return; }
        String s = new String(body, StandardCharsets.UTF_8).trim();
        // 轻量校验：必须是对象，且包含 articles / images 两个数组
        if (!s.startsWith("{") || !s.endsWith("}") || !s.contains("\"articles\"") || !s.contains("\"images\"")) {
            sendJson(ex, 400, "{\"error\":\"invalid content json\"}");
            return;
        }
        if (Files.exists(contentFile)) {
            Files.copy(contentFile, outDir.resolve("content.json.bak"), StandardCopyOption.REPLACE_EXISTING);
        }
        Files.writeString(contentFile, s);
        sendJson(ex, 200, "{\"ok\":true,\"bytes\":" + body.length + "}");
    }

    /* ================= 图片 ================= */

    static void upload(HttpExchange ex) throws IOException {
        if (!authed(ex)) { sendJson(ex, 401, "{\"error\":\"unauthorized\"}"); return; }
        byte[] body = readBody(ex, MAX_UPLOAD + 1024 * 1024);
        String ct = ex.getRequestHeaders().getFirst("Content-Type");
        if (ct == null || !ct.startsWith("multipart/form-data")) { sendJson(ex, 400, "{\"error\":\"multipart only\"}"); return; }
        Part p = parseMultipart(body, ct);
        if (p == null) { sendJson(ex, 400, "{\"error\":\"no file\"}"); return; }
        String ext = extOf(p.filename);
        if (!ext.matches("jpg|jpeg|png|webp|gif")) { sendJson(ex, 400, "{\"error\":\"only jpg/png/webp/gif\"}"); return; }
        if (p.data.length > MAX_UPLOAD) { sendJson(ex, 413, "{\"error\":\"too large (max 8MB)\"}"); return; }
        String stamp = String.valueOf(Instant.now().toEpochMilli());
        String name = stamp + "-" + Integer.toHexString(RND.nextInt(0x10000)) + "." + ext;
        Files.write(uploadDir.resolve(name), p.data);
        sendJson(ex, 200, "{\"ok\":true,\"name\":\"" + name + "\",\"url\":\"/uploads/" + name
                + "\",\"bytes\":" + p.data.length + "}");
    }

    static void deleteImage(HttpExchange ex) throws IOException {
        if (!authed(ex)) { sendJson(ex, 401, "{\"error\":\"unauthorized\"}"); return; }
        Map<String, String> q = query(ex.getRequestURI().getRawQuery());
        String name = q.get("name");
        if (name == null || !name.matches("[A-Za-z0-9._-]{3,80}")) { sendJson(ex, 400, "{\"error\":\"bad name\"}"); return; }
        Path f = uploadDir.resolve(name).normalize();
        boolean ok = f.startsWith(uploadDir) && Files.deleteIfExists(f);
        sendJson(ex, 200, "{\"ok\":" + ok + "}");
    }

    /* ================= 登录 ================= */

    static void login(HttpExchange ex) throws IOException {
        String ip = ipOf(ex);
        long now = System.currentTimeMillis();
        long[] st = LOGIN_FAIL.get(ip);
        if (st != null && st[1] > now) {
            sendJson(ex, 429, "{\"error\":\"too many attempts\",\"retryAfter\":" + ((st[1] - now) / 1000) + "}");
            return;
        }
        String body = new String(readBody(ex, 8192), StandardCharsets.UTF_8);
        String got = "";
        Map<String, String> f = parseForm(body);
        if (f.containsKey("pin")) got = f.get("pin");
        else {
            int i = body.indexOf("\"pin\"");
            if (i >= 0) {
                int c = body.indexOf(':', i);
                if (c > 0) got = body.substring(c + 1).replaceAll("[\"}\\s]", "");
            }
        }
        if (sha256(got.trim() + ":" + Files.readString(saltFile).trim()).equals(token) && !got.isBlank()) {
            LOGIN_FAIL.remove(ip);
            ex.getResponseHeaders().add("Set-Cookie",
                    COOKIE + "=" + token + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800");
            sendJson(ex, 200, "{\"ok\":true}");
        } else {
            long[] s2 = (st == null) ? new long[]{0, 0} : st;
            s2[0]++;
            if (s2[0] >= 5) { s2[1] = now + 5 * 60_000L; s2[0] = 0; }
            LOGIN_FAIL.put(ip, s2);
            sendJson(ex, 401, "{\"error\":\"bad pin\"}");
        }
    }

    static void logout(HttpExchange ex) throws IOException {
        ex.getResponseHeaders().add("Set-Cookie", COOKIE + "=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0");
        sendJson(ex, 200, "{\"ok\":true}");
    }

    static boolean authed(HttpExchange ex) {
        String c = ex.getRequestHeaders().getFirst("Cookie");
        if (c == null) return false;
        for (String kv : c.split(";")) {
            String[] p = kv.trim().split("=", 2);
            if (p.length == 2 && COOKIE.equals(p[0]) && p[1].equals(token)) return true;
        }
        return false;
    }

    /* ================= 工具 ================= */

    record Part(String filename, byte[] data) {}

    static Part parseMultipart(byte[] body, String ct) {
        String boundary = null;
        for (String s : ct.split(";")) {
            s = s.trim();
            if (s.startsWith("boundary=")) boundary = s.substring(9).replace("\"", "");
        }
        if (boundary == null) return null;
        byte[] b = ("--" + boundary).getBytes(StandardCharsets.ISO_8859_1);
        int pos = indexOf(body, b, 0);
        while (pos >= 0) {
            int head = pos + b.length;
            if (head + 1 < body.length && body[head] == '-' && body[head + 1] == '-') break;
            int next = indexOf(body, b, head);
            if (next < 0) break;
            int segStart = head;
            int headerEnd = indexOf(body, new byte[]{'\r', '\n', '\r', '\n'}, segStart);
            if (headerEnd > 0 && headerEnd < next) {
                String headers = new String(body, segStart, headerEnd - segStart, StandardCharsets.UTF_8);
                int dataStart = headerEnd + 4;
                int dataEnd = next - 2; // 去掉尾部 CRLF
                String fn = null;
                for (String line : headers.split("\r\n")) {
                    if (line.toLowerCase(Locale.ROOT).startsWith("content-disposition")) {
                        int i = line.indexOf("filename=\"");
                        if (i >= 0) fn = line.substring(i + 10, line.indexOf('"', i + 10));
                    }
                }
                if (fn != null && dataEnd >= dataStart) {
                    byte[] data = new byte[dataEnd - dataStart];
                    System.arraycopy(body, dataStart, data, 0, data.length);
                    return new Part(fn, data);
                }
            }
            pos = next;
        }
        return null;
    }

    static int indexOf(byte[] src, byte[] pat, int from) {
        outer:
        for (int i = from; i <= src.length - pat.length; i++) {
            for (int j = 0; j < pat.length; j++) if (src[i + j] != pat[j]) continue outer;
            return i;
        }
        return -1;
    }

    static byte[] readBody(HttpExchange ex, long limit) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream(8192);
        byte[] buf = new byte[8192];
        long total = 0;
        try (var in = ex.getRequestBody()) {
            int n;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > limit) throw new IOException("body too large");
                bos.write(buf, 0, n);
            }
        }
        return bos.toByteArray();
    }

    static Map<String, String> query(String raw) {
        Map<String, String> m = new HashMap<>();
        if (raw == null) return m;
        for (String kv : raw.split("&")) {
            int i = kv.indexOf('=');
            if (i > 0) m.put(URLDecoder.decode(kv.substring(0, i), StandardCharsets.UTF_8),
                    URLDecoder.decode(kv.substring(i + 1), StandardCharsets.UTF_8));
        }
        return m;
    }

    static Map<String, String> parseForm(String body) {
        Map<String, String> m = new HashMap<>();
        for (String kv : body.split("&")) {
            int i = kv.indexOf('=');
            if (i > 0) m.put(URLDecoder.decode(kv.substring(0, i), StandardCharsets.UTF_8),
                    URLDecoder.decode(kv.substring(i + 1), StandardCharsets.UTF_8));
        }
        return m;
    }

    static String ipOf(HttpExchange ex) {
        String h = ex.getRequestHeaders().getFirst("CF-Connecting-IP");
        if (h == null) h = ex.getRequestHeaders().getFirst("X-Forwarded-For");
        if (h == null) h = String.valueOf(ex.getRemoteAddress().getAddress());
        return h.split(",")[0].trim();
    }

    static String extOf(String fn) {
        int d = fn.lastIndexOf('.');
        return d < 0 ? "" : fn.substring(d + 1).toLowerCase(Locale.ROOT);
    }

    static String sha256(String s) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return hex(md.digest(s.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(String.format("%02x", x));
        return sb.toString();
    }

    static String esc(String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ");
    }

    static void sendJson(HttpExchange ex, int code, String json) throws IOException {
        send(ex, code, "application/json; charset=utf-8", json.getBytes(StandardCharsets.UTF_8), true);
    }

    /* ================= 原有：看板数据与静态 ================= */

    static void sendData(HttpExchange ex) throws IOException {
        long mtime = Files.exists(dataFile) ? Files.getLastModifiedTime(dataFile).toMillis() : 0L;
        if (mtime != dataMtime || dataRaw == null) {
            synchronized (DashServer.class) {
                if (mtime != dataMtime || dataRaw == null) {
                    if (!Files.exists(dataFile)) {
                        sendJson(ex, 503, "{\"error\":\"webdata.json 不存在\"}");
                        return;
                    }
                    byte[] raw = Files.readAllBytes(dataFile);
                    dataRaw = raw;
                    dataGz = gzip(raw);
                    dataMtime = mtime;
                }
            }
        }
        send(ex, 200, "application/json; charset=utf-8", dataRaw, true);
    }

    static void sendStatic(HttpExchange ex, String path) throws IOException {
        String rel = path.equals("/") ? "index.html" : path.substring(1);
        Path file = webRoot.resolve(rel).normalize();
        if (!file.startsWith(webRoot) || !Files.isRegularFile(file)) {
            file = webRoot.resolve("index.html");
        }
        if (!Files.isRegularFile(file)) {
            send(ex, 404, "text/plain; charset=utf-8", "web root 里没有 index.html".getBytes(StandardCharsets.UTF_8), false);
            return;
        }
        String name = file.getFileName().toString();
        int dot = name.lastIndexOf('.');
        String type = MIME.getOrDefault(dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT),
                "application/octet-stream");
        byte[] body = Files.readAllBytes(file);
        boolean cached = rel.startsWith("vendor/") || rel.startsWith("uploads/") || rel.startsWith("assets/");
        send(ex, 200, type, body, !cached && rel.endsWith(".html"));
    }

    static void send(HttpExchange ex, int code, String type, byte[] body, boolean allowGzip) throws IOException {
        Headers h = ex.getResponseHeaders();
        String enc = h.getFirst("Accept-Encoding");
        byte[] payload = body;
        if (allowGzip && enc != null && enc.contains("gzip") && body.length > 1024) {
            payload = (body == dataRaw && dataGz != null) ? dataGz : gzip(body);
            h.set("Content-Encoding", "gzip");
            h.set("Vary", "Accept-Encoding");
        }
        h.set("Content-Type", type);
        h.set("Cache-Control", allowGzip ? "no-cache" : "public, max-age=86400");
        h.set("X-Content-Type-Options", "nosniff");
        ex.sendResponseHeaders(code, payload.length);
        try (OutputStream os = ex.getResponseBody()) {
            os.write(payload);
        }
    }

    static byte[] gzip(byte[] raw) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream(Math.max(64, raw.length / 3));
        try (GZIPOutputStream gz = new GZIPOutputStream(bos, 8192)) {
            gz.write(raw);
        }
        return bos.toByteArray();
    }
}
