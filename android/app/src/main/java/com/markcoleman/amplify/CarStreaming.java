package com.markcoleman.amplify;

import android.content.Context;
import java.io.File;
import java.io.FileOutputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Build 752 (Mark): an artist's Now Streaming albums looked up by the car itself, for an artist the
 * phone hasn't found them for yet (the same archive.org searches and rules as the app; see
 * StreamMatch). What is found is kept in car_streaming.json, which the phone reads back
 * (AmplifyPlayer.carStreaming) so the artist's page has them too.
 *
 * <p>Record: { key: { ts, an, items: [{ id, title, creator, year, n, cover, found }] } }. "cover" is the
 * item's own uploaded picture; "found" a release cover from Deezer or iTunes; neither is archive.org's
 * drawn waveform.
 */
final class CarStreaming {
  private CarStreaming() {}

  static final long TTL_MS = 7L * 24 * 60 * 60 * 1000;
  static final long MISS_TTL_MS = 2L * 24 * 60 * 60 * 1000;
  static final int MAX_ITEMS = 30, MAX_CANDIDATES = 60, MIN_SONGS = 4, MAX_ARTISTS = 150;
  private static final Object LOCK = new Object();

  static File file(Context ctx) {
    return new File(ctx.getFilesDir(), "car_streaming.json");
  }

  static JSONObject readAll(Context ctx) {
    synchronized (LOCK) {
      try {
        File f = file(ctx);
        if (!f.exists()) return new JSONObject();
        return new JSONObject(CarLibrary.readAll(new java.io.FileInputStream(f), 8 * 1024 * 1024));
      } catch (Exception e) {
        return new JSONObject();
      }
    }
  }

  static JSONObject read(Context ctx, String key) {
    return readAll(ctx).optJSONObject(key);
  }

  static boolean fresh(JSONObject rec, String an) {
    if (rec == null || !an.equals(rec.optString("an", ""))) return false;
    JSONArray items = rec.optJSONArray("items");
    long age = System.currentTimeMillis() - rec.optLong("ts", 0);
    return age < (items != null && items.length() > 0 ? TTL_MS : MISS_TTL_MS);
  }

  static void put(Context ctx, String key, JSONObject rec) {
    synchronized (LOCK) {
      try {
        JSONObject all = readAll(ctx);
        all.put(key, rec);
        if (all.length() > MAX_ARTISTS) {
          List<String> keys = new ArrayList<>();
          java.util.Iterator<String> it = all.keys();
          while (it.hasNext()) keys.add(it.next());
          final JSONObject a = all;
          Collections.sort(keys, (x, y) -> Long.compare(a.optJSONObject(x).optLong("ts"), a.optJSONObject(y).optLong("ts")));
          for (int i = 0; i < keys.size() - MAX_ARTISTS; i++) all.remove(keys.get(i));
        }
        File f = file(ctx), tmp = new File(f.getPath() + ".tmp");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
          out.write(all.toString().getBytes(StandardCharsets.UTF_8));
        }
        if (!tmp.renameTo(f)) {
          try (FileOutputStream out = new FileOutputStream(f)) {
            out.write(all.toString().getBytes(StandardCharsets.UTF_8));
          }
        }
      } catch (Exception ignored) {
      }
    }
  }

  private static String enc(String s) throws Exception {
    return URLEncoder.encode(s, "UTF-8").replace("+", "%20");
  }

  private static String searchUrl(String q, int page) throws Exception {
    return "https://archive.org/advancedsearch.php?q=" + enc(q)
        + "&fl%5B%5D=identifier&fl%5B%5D=title&fl%5B%5D=mediatype&fl%5B%5D=creator&fl%5B%5D=year&fl%5B%5D=downloads&fl%5B%5D=collection"
        + "&sort%5B%5D=" + enc("downloads desc") + "&rows=100&page=" + page + "&output=json";
  }

  private static String text(Object o) {
    if (o instanceof JSONArray) {
      JSONArray a = (JSONArray) o;
      return a.length() > 0 ? text(a.opt(0)) : "";
    }
    return o == null || o == JSONObject.NULL ? "" : String.valueOf(o).trim();
  }

  private static final class Doc {
    String id, title, creator, year;
    long downloads;
    List<String> collections = new ArrayList<>();
    int n;
    String cover = "";
  }

  /** The albums for one artist (and their other names): a new record, or null when archive.org can't be reached. */
  static JSONObject search(String name, List<String> aka, String an) {
    List<String> names = StreamMatch.names(name, aka);
    if (names.isEmpty() || StreamMatch.featuredCredit(name)) return null;
    String am = "mediatype:(audio OR etree)";
    String noBooks =
        "NOT collection:(librivoxaudio OR audio_bookspoetry OR audio_podcast OR podcasts OR audio_religion OR radioprograms OR oldtimeradio)";
    List<String> urls = new ArrayList<>();
    try {
      for (String n : names) {
        for (int pg = 1; pg <= 2; pg++) {
          urls.add(searchUrl("creator:\"" + n + "\" AND " + am + " AND " + noBooks, pg));
          urls.add(searchUrl("title:\"" + n + "\" AND " + am + " AND " + noBooks, pg));
        }
      }
    } catch (Exception e) {
      return null;
    }
    ExecutorService pool = Executors.newFixedThreadPool(8);
    try {
      List<Future<String>> fs = new ArrayList<>();
      for (String u : urls) fs.add(pool.submit(() -> CarLibrary.httpGet(u, 4 * 1024 * 1024)));
      Map<String, Doc> byId = new LinkedHashMap<>();
      int answered = 0;
      for (Future<String> f : fs) {
        String body;
        try {
          body = f.get(30, TimeUnit.SECONDS);
        } catch (Exception e) {
          continue;
        }
        answered++;
        JSONObject resp = new JSONObject(body).optJSONObject("response");
        JSONArray docs = resp == null ? null : resp.optJSONArray("docs");
        if (docs == null) continue;
        for (int i = 0; i < docs.length(); i++) {
          JSONObject x = docs.optJSONObject(i);
          if (x == null) continue;
          String id = text(x.opt("identifier")), title = text(x.opt("title"));
          if (id.isEmpty() || title.isEmpty() || byId.containsKey(id) || "movies".equals(text(x.opt("mediatype")))) continue;
          Doc d = new Doc();
          d.id = id;
          d.title = title;
          d.creator = text(x.opt("creator"));
          String y = text(x.opt("year"));
          d.year = y.length() > 4 ? y.substring(0, 4) : y;
          d.downloads = x.optLong("downloads", 0);
          Object col = x.opt("collection");
          if (col instanceof JSONArray) {
            for (int k = 0; k < ((JSONArray) col).length(); k++) d.collections.add(((JSONArray) col).optString(k));
          } else if (col != null && col != JSONObject.NULL) d.collections.add(String.valueOf(col));
          byId.put(id, d);
        }
      }
      if (answered == 0) return null;
      List<Doc> cands = new ArrayList<>();
      for (Doc d : byId.values()) {
        for (String n : names) {
          if (StreamMatch.matches(n, d.title, d.creator, d.collections)) {
            cands.add(d);
            break;
          }
        }
      }
      Collections.sort(cands, (a, b) -> Long.compare(b.downloads, a.downloads));
      if (cands.size() > MAX_CANDIDATES) cands = new ArrayList<>(cands.subList(0, MAX_CANDIDATES));
      // Each candidate's songs, most downloaded first, ten at a time; stops once enough albums are found.
      final AtomicInteger albums = new AtomicInteger(0);
      final Map<String, Boolean> keys = Collections.synchronizedMap(new HashMap<>());
      final List<Doc> work = cands;
      List<Future<Doc>> checks = new ArrayList<>();
      ExecutorService meta = Executors.newFixedThreadPool(10);
      try {
        for (Doc d : work) {
          checks.add(meta.submit(() -> {
            if (albums.get() >= MAX_ITEMS) return null;
            JSONObject m = new JSONObject(CarLibrary.httpGet("https://archive.org/metadata/" + enc(d.id), 8 * 1024 * 1024));
            JSONArray files = m.optJSONArray("files");
            d.n = CarLibrary.bookAudioFiles(files).size();
            if (d.n < MIN_SONGS) return null;
            d.cover = uploadedCover(d.id, files);
            if (keys.put(StreamMatch.dedupeKey(d.title, names.get(0)), Boolean.TRUE) == null) albums.incrementAndGet();
            return d;
          }));
        }
        List<Doc> found = new ArrayList<>();
        for (Future<Doc> f : checks) {
          try {
            Doc d = f.get(40, TimeUnit.SECONDS);
            if (d != null) found.add(d);
          } catch (Exception ignored) {
          }
        }
        // One per album: the upload with more songs.
        Map<String, Integer> seen = new HashMap<>();
        List<Doc> items = new ArrayList<>();
        for (Doc d : found) {
          String k = StreamMatch.dedupeKey(d.title, names.get(0));
          Integer at = seen.get(k);
          if (at != null) {
            if (d.n > items.get(at).n) items.set(at, d);
            continue;
          }
          seen.put(k, items.size());
          items.add(d);
        }
        JSONArray out = new JSONArray();
        for (int i = 0; i < items.size() && i < MAX_ITEMS; i++) {
          Doc d = items.get(i);
          JSONObject o = new JSONObject();
          o.put("id", d.id);
          o.put("title", d.title);
          o.put("creator", d.creator);
          o.put("year", d.year);
          o.put("n", d.n);
          o.put("cover", d.cover);
          o.put("found", "");
          out.put(o);
        }
        JSONObject rec = new JSONObject();
        rec.put("ts", System.currentTimeMillis());
        rec.put("an", an == null ? "" : an);
        rec.put("items", out);
        return rec;
      } finally {
        meta.shutdownNow();
      }
    } catch (Exception e) {
      return null;
    } finally {
      pool.shutdownNow();
    }
  }

  private static String uploadedCover(String id, JSONArray files) throws Exception {
    if (files == null) return "";
    JSONObject best = null;
    for (int i = 0; i < files.length(); i++) {
      JSONObject f = files.optJSONObject(i);
      if (f == null) continue;
      String priv = f.optString("private", "");
      if (!priv.isEmpty() && !priv.equalsIgnoreCase("false")) continue;
      if (!StreamMatch.isUploadedCover(f.optString("name"), f.optString("format"), f.optString("source"), f.optLong("size", 0))) continue;
      if (best == null) {
        best = f;
        continue;
      }
      int r = StreamMatch.coverRank(f.optString("name")) - StreamMatch.coverRank(best.optString("name"));
      if (r < 0 || (r == 0 && f.optLong("size", 0) > best.optLong("size", 0))) best = f;
    }
    if (best == null) return "";
    StringBuilder u = new StringBuilder("https://archive.org/download/").append(enc(id)).append('/');
    String[] segs = best.optString("name").split("/");
    for (int k = 0; k < segs.length; k++) {
      if (k > 0) u.append('/');
      u.append(enc(segs[k]));
    }
    return u.toString();
  }

  /** A release cover for an album without its own picture: Deezer, then iTunes. "" when none matches. */
  static String findCover(String artist, String rawTitle) {
    if (StreamMatch.LIVEISH.matcher(rawTitle == null ? "" : rawTitle).find()) return "";
    String a = StreamMatch.mainArtist(artist).replaceAll("[\"\\\\]", " ").trim();
    String t = StreamMatch.lookupTitle(rawTitle, artist).replaceAll("[\"\\\\]", " ").trim();
    if (a.isEmpty() || t.isEmpty()) return "";
    try {
      JSONObject d = new JSONObject(CarLibrary.httpGet("https://api.deezer.com/search/album?limit=15&q=" + enc(a + " " + t), 2 * 1024 * 1024));
      JSONArray data = d.optJSONArray("data");
      if (data != null) {
        for (int i = 0; i < data.length(); i++) {
          JSONObject r = data.optJSONObject(i);
          if (r == null) continue;
          JSONObject ar = r.optJSONObject("artist");
          if (StreamMatch.artistOk(a, ar == null ? "" : ar.optString("name")) && StreamMatch.titleOk(t, r.optString("title"))) {
            String u = r.optString("cover_xl", r.optString("cover_big", r.optString("cover_medium", "")));
            if (!u.isEmpty()) return u;
          }
        }
      }
    } catch (Exception ignored) {
    }
    try {
      JSONObject d = new JSONObject(CarLibrary.httpGet(
          "https://itunes.apple.com/search?media=music&entity=album&limit=10&country=US&term=" + enc(a + " " + t), 2 * 1024 * 1024));
      JSONArray res = d.optJSONArray("results");
      if (res != null) {
        for (int i = 0; i < res.length(); i++) {
          JSONObject r = res.optJSONObject(i);
          if (r == null) continue;
          if (StreamMatch.artistOk(a, r.optString("artistName")) && StreamMatch.titleOk(t, r.optString("collectionName"))) {
            String u = r.optString("artworkUrl100", "");
            if (!u.isEmpty()) return StreamMatch.bigItunesArt(u);
          }
        }
      }
    } catch (Exception ignored) {
    }
    return "";
  }
}
