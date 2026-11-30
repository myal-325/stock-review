import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.zip.GZIPOutputStream;

/**
 * 复盘看板后端：静态文件 + 一个只读数据接口。
 *
 * 复盘不需要实时行情，所以后端只做三件事：
 *   1) 把 web/ 下的静态文件发出去（index.html / app.js / style.css / vendor）
 *   2) GET /api/data   → 原样返回构建期生成的 out/webdata.json（按 mtime 缓存 + gzip）
 *   3) GET /api/health → 探活
 *
 * 用法（JDK 11+ 可直接跑单文件源码）：
 *   java DashServer.java --port 8900 --web webapp/web --data out/webdata.json
 */
public class DashServer {

    static Path webRoot = Paths.get("webapp/web").toAbsolutePath();
    static Path dataFile = Paths.get("out/webdata.json").toAbsolutePath();

    static volatile long dataMtime = -1L;
    static volatile byte[] dataRaw = null;
    static volatile byte[] dataGz = null;

    static final Map<String, String> MIME = Map.of(
            "html", "text/html; charset=utf-8",
            "js", "application/javascript; charset=utf-8",
            "css", "text/css; charset=utf-8",
            "json", "application/json; charset=utf-8",
            "svg", "image/svg+xml",
            "png", "image/png",
            "jpg", "image/jpeg",
            "ico", "image/x-icon",
            "woff2", "font/woff2");

    public static void main(String[] args) throws Exception {
        int port = 8900;
        for (int i = 0; i < args.length - 1; i++) {
            switch (args[i]) {
                case "--port" -> port = Integer.parseInt(args[++i]);
                case "--web" -> webRoot = Paths.get(args[++i]).toAbsolutePath();
                case "--data" -> dataFile = Paths.get(args[++i]).toAbsolutePath();
                default -> throw new IllegalArgumentException("未知参数 " + args[i]);
            }
        }
        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/", DashServer::handle);
        server.setExecutor(Executors.newFixedThreadPool(8));
        server.start();
        System.out.printf("dash-web 已启动 http://127.0.0.1:%d/  web=%s  data=%s%n",
                port, webRoot, dataFile);
    }

    static void handle(HttpExchange ex) {
        String path = ex.getRequestURI().getPath();
        try {
            if ("/api/data".equals(path)) {
                sendData(ex);
                return;
            }
            if ("/api/health".equals(path)) {
                long mt = dataMtime;
                String body = "{\"ok\":true,\"dataMtime\":" + mt + ",\"bytes\":" + (dataRaw == null ? 0 : dataRaw.length) + "}";
                send(ex, 200, "application/json; charset=utf-8", body.getBytes(StandardCharsets.UTF_8), true);
                return;
            }
            sendStatic(ex, path);
        } catch (Exception e) {
            System.err.println("[err] " + path + " " + e);
            try {
                send(ex, 500, "text/plain; charset=utf-8", ("error: " + e).getBytes(StandardCharsets.UTF_8), false);
            } catch (IOException ignored) {
                // 客户端已断开
            }
        }
    }

    static void sendData(HttpExchange ex) throws IOException {
        long mtime = Files.exists(dataFile) ? Files.getLastModifiedTime(dataFile).toMillis() : 0L;
        if (mtime != dataMtime || dataRaw == null) {
            synchronized (DashServer.class) {
                if (mtime != dataMtime || dataRaw == null) {
                    if (!Files.exists(dataFile)) {
                        send(ex, 503, "application/json; charset=utf-8",
                                "{\"error\":\"webdata.json 不存在，先跑 python tools/build_webdata.py\"}"
                                        .getBytes(StandardCharsets.UTF_8), true);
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
            file = webRoot.resolve("index.html"); // SPA 兜底
        }
        if (!Files.isRegularFile(file)) {
            send(ex, 404, "text/plain; charset=utf-8", "web root 里没有 index.html".getBytes(StandardCharsets.UTF_8), false);
            return;
        }
        String ext = file.getFileName().toString();
        int dot = ext.lastIndexOf('.');
        String type = MIME.getOrDefault(dot < 0 ? "" : ext.substring(dot + 1).toLowerCase(),
                "application/octet-stream");
        byte[] body = Files.readAllBytes(file);
        boolean cacheable = rel.startsWith("vendor/");
        send(ex, 200, type, body, !cacheable);
    }

    static void send(HttpExchange ex, int code, String type, byte[] body, boolean allowGzip) throws IOException {
        String enc = ex.getRequestHeaders().getFirst("Accept-Encoding");
        boolean gz = allowGzip && enc != null && enc.contains("gzip") && body.length > 1024;
        byte[] payload = body;
        if (gz) {
            payload = (dataRaw != null && body == dataRaw) ? (dataGz != null ? dataGz : gzip(body)) : gzip(body);
            ex.getResponseHeaders().set("Content-Encoding", "gzip");
            ex.getResponseHeaders().set("Vary", "Accept-Encoding");
        }
        ex.getResponseHeaders().set("Content-Type", type);
        ex.getResponseHeaders().set("Cache-Control", allowGzip ? "no-cache" : "public, max-age=86400");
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
