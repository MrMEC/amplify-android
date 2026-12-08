package com.markcoleman.amplify;

import android.content.Context;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import androidx.annotation.OptIn;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MediaMetadata;
import androidx.media3.common.util.UnstableApi;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.TimeZone;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The Android Auto menu. The page works out every list (Favorites, Recent Stations, For You, Top
 * Stations, podcasts...) and saves them here as one JSON snapshot -- the "catalog" -- so the car
 * can browse and play even when the page isn't running. Only a show's own episode list is fetched
 * here, live from Apple's podcast directory.
 *
 * <p>Node ids: fixed ones ("tab:home", "st:recent", ...), "fy:<id>" (a For You search), "cat:<id>"
 * (a podcast category), "show:<collectionId>". A playable item's id is "<node>|<index>|<key>",
 * which is what lets a tap queue up the rest of that list.
 */
@OptIn(markerClass = UnstableApi.class)
final class CarLibrary {
  private static final String COMPLETION_PCT =
      "androidx.media.MediaItem.Extras.COMPLETION_PERCENTAGE";
  static final String EXTRA_GUID = "amplify.guid";
  static final String EXTRA_ITEM = "amplify.item";
  static final String EXTRA_LIVE = "amplify.live";
  static final String EXTRA_PLACE = "amplify.place";
  static final String EXTRA_RECORD = "amplify.record";
  private static final Map<String, String[]> FIXED;
  private static final Map<String, String> ICONS;
  private static final Map<String, String> LIST_OF;
  private static final long NET_CACHE_MS = 1800000;
  private static final String NO_SONGS =
      "No songs yet. On your phone, open Amplify, tap Add folder and pick your music folder.";
  private static final String PLAYBACK_STATUS = "android.media.extra.PLAYBACK_STATUS";
  private static final int QUEUE_AFTER = 250;
  private static final int QUEUE_BEFORE = 50;
  private static final int RECENT_SEARCHES = 12;
  static final String ROOT = "root";
  private static final String SEARCH_SUPPORTED = "android.media.browse.SEARCH_SUPPORTED";
  private static final String STYLE_BROWSABLE = "android.media.browse.CONTENT_STYLE_BROWSABLE_HINT";
  private static final int STYLE_GRID = 2;
  private static final String STYLE_GROUP = "android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT";
  private static final int STYLE_LIST = 1;
  private static final String STYLE_PLAYABLE = "android.media.browse.CONTENT_STYLE_PLAYABLE_HINT";
  // Build 491: per-item list/grid choice (the Favorites tab's covers are grid tiles).
  private static final String STYLE_SINGLE = "android.media.browse.CONTENT_STYLE_SINGLE_ITEM_HINT";
  private static final String STYLE_SUPPORTED = "android.media.browse.CONTENT_STYLE_SUPPORTED";
  private static final Map<String, String> TITLES;
  private static int messageSeq;
  private final Context ctx;
  private JSONObject catalog = new JSONObject();
  private JSONObject library = new JSONObject();
  private JSONObject tracks = new JSONObject();
  private final Map<String, JSONObject> albumsByKey = new HashMap();
  private final Map<String, JSONObject> artistsByKey = new HashMap();
  private final Map<String, CachedList> netCache = new ConcurrentHashMap();
  private final Map<String, List<JSONObject>> adhoc =
      Collections.synchronizedMap(
          new LinkedHashMap<String, List<JSONObject>>(
              16, 0.75f, true) { // from class: com.markcoleman.amplify.CarLibrary.1
            @Override // java.util.LinkedHashMap
            protected boolean removeEldestEntry(Map.Entry<String, List<JSONObject>> entry) {
              return size() > 24;
            }
          });
  private final Map<String, JSONObject> extraShows = new ConcurrentHashMap();
  private final Map<String, JSONObject> bookInfo = new ConcurrentHashMap();
  private volatile int rootLimit = 4;

  private static final class CachedList {
    final long at = System.currentTimeMillis();
    final List<JSONObject> items;

    CachedList(List<JSONObject> list) {
      this.items = list;
    }

    boolean fresh() {
      return System.currentTimeMillis() - this.at < 1800000;
    }
  }

  CarLibrary(Context context) {
    this.ctx = context.getApplicationContext();
  }

  static File catalogFile(Context context) {
    return new File(context.getFilesDir(), "car_catalog.json");
  }

  static File libraryFile(Context context) {
    return new File(context.getFilesDir(), "car_library.json");
  }

  static void saveCatalog(Context context, String str) throws Exception {
    saveJson(catalogFile(context), str);
  }

  static void saveLibrary(Context context, String str) throws Exception {
    saveJson(libraryFile(context), str);
  }

  private static void saveJson(File f, String json) throws Exception {
    String t = json.trim();
    if (!t.startsWith("{") || !t.endsWith("}")) throw new Exception("Not a car menu");
    File part = new File(f.getPath() + ".part");
    try (FileOutputStream out = new FileOutputStream(part)) {
      out.write(json.getBytes(StandardCharsets.UTF_8));
    }
    if (!part.renameTo(f)) throw new Exception("Could not save the car menu");
  }

  /**
   * The library snapshot can be large, so the page sends it in parts: the first part starts a new
   * file, the last one moves it into place.
   */
  static synchronized void appendLibraryPart(Context c, String part, boolean first, boolean last)
      throws Exception {
    File incoming = new File(libraryFile(c).getPath() + ".incoming");
    try (FileOutputStream out = new FileOutputStream(incoming, !first)) {
      out.write(part.getBytes(StandardCharsets.UTF_8));
    }
    if (last) {
      String json = readFile(incoming);
      incoming.delete();
      saveLibrary(c, json);
    }
  }

  void reload() {
    reloadCatalog();
    reloadLibrary();
  }

  void reloadCatalog() {
    JSONObject jSONObject;
    try {
      jSONObject = new JSONObject(readFile(catalogFile(this.ctx)));
    } catch (Exception unused) {
      jSONObject = new JSONObject();
    }
    synchronized (this) {
      this.catalog = jSONObject;
      this.adhoc.clear();
    }
  }

  void reloadLibrary() {
    JSONObject jSONObject;
    try {
      jSONObject = new JSONObject(readFile(libraryFile(this.ctx)));
    } catch (Exception unused) {
      jSONObject = new JSONObject();
    }
    JSONObject jSONObjectOptJSONObject = jSONObject.optJSONObject("tracks");
    HashMap map = new HashMap();
    HashMap map2 = new HashMap();
    for (JSONObject jSONObject2 : arrayOf(jSONObject, "albums")) {
      map.put(jSONObject2.optString("key"), jSONObject2);
    }
    for (JSONObject jSONObject3 : arrayOf(jSONObject, "artists")) {
      map2.put(jSONObject3.optString("key"), jSONObject3);
    }
    synchronized (this) {
      this.library = jSONObject;
      if (jSONObjectOptJSONObject == null) {
        jSONObjectOptJSONObject = new JSONObject();
      }
      this.tracks = jSONObjectOptJSONObject;
      this.albumsByKey.clear();
      this.albumsByKey.putAll(map);
      this.artistsByKey.clear();
      this.artistsByKey.putAll(map2);
      this.adhoc.clear();
    }
  }

  synchronized double podcastSpeed() {
    double d;
    d = 1.0d;
    double dOptDouble = this.catalog.optDouble("podcastSpeed", 1.0d);
    if (dOptDouble > 0.2d && dOptDouble < 4.0d) {
      d = dOptDouble;
    }
    return d;
  }

  static {
    LinkedHashMap linkedHashMap = new LinkedHashMap();
    TITLES = linkedHashMap;
    LinkedHashMap linkedHashMap2 = new LinkedHashMap();
    FIXED = linkedHashMap2;
    LinkedHashMap linkedHashMap3 = new LinkedHashMap();
    LIST_OF = linkedHashMap3;
    LinkedHashMap linkedHashMap4 = new LinkedHashMap();
    ICONS = linkedHashMap4;
    // Build 492 (Mark): the four tabs are Favorites, Listen, Library and Podcasts. Listen keeps
    // Home's node id; Stations became a folder inside it.
    linkedHashMap.put("tab:favorites", "Favorites");
    linkedHashMap.put("tab:home", "Listen");
    linkedHashMap.put("tab:library", "Library");
    linkedHashMap.put("tab:stations", "Stations");
    linkedHashMap.put("tab:podcasts", "Podcasts");
    linkedHashMap.put("home:favorites", "Favorites");
    // Featured (Mark): first in Listen, as on the phone's Home.
    linkedHashMap.put("home:featured", "Featured");
    linkedHashMap.put("home:topartists", "Top Artists");
    linkedHashMap.put("home:madeforyou", "Made for You");
    linkedHashMap.put("home:mixes", "Daily Mixes");
    // Build 772 (Mark): artist radio -- an artist and similar artists, from the library and archive.org.
    linkedHashMap.put("home:radios", "Artist Radio");
    linkedHashMap.put("home:continue", "Continue Listening");
    linkedHashMap.put("home:recentsongs", "Recent Songs");
    linkedHashMap.put("home:latest", "Latest Podcasts");
    linkedHashMap.put("home:topstations", "Top Stations");
    // Build 310: stations around the phone (only listed while the phone sends some).
    linkedHashMap.put("home:nearme", "Stations Near Me");
    // Zen (Mark): the built-in presets, last in Listen. They play as ready-made looping mixes.
    linkedHashMap.put("home:zen", "Zen");
    linkedHashMap.put("lib:artists", "Artists");
    linkedHashMap.put("lib:albums", "Albums");
    linkedHashMap.put("lib:songs", "Songs");
    linkedHashMap.put("lib:playlists", "Playlists");
    linkedHashMap.put("lib:genres", "Genres");
    // Audiobooks (Mark): Library > Audiobooks, only while the phone says its source is on.
    linkedHashMap.put("lib:audiobooks", "Audiobooks");
    linkedHashMap.put("ab:continue", "Continue Listening");
    linkedHashMap.put("ab:popular", "Popular");
    linkedHashMap.put("st:foryou", "My Stations");
    linkedHashMap.put("st:recent", "Recent Stations");
    linkedHashMap.put("st:top", "Top Stations");
    linkedHashMap.put("pod:latest", "Latest");
    linkedHashMap.put("pod:az", "A-Z");
    linkedHashMap.put("pod:popular", "Popular");
    // Build 482 (Mark): episodes part-way through, last in the Podcasts menu (same list as Home's).
    linkedHashMap.put("pod:continue", "Continue Listening");
    linkedHashMap2.put(
        "root", new String[] {"tab:favorites", "tab:home", "tab:library", "tab:podcasts"});
    linkedHashMap2.put(
        "tab:home",
        new String[] {
          // Build 493 (Mark): Recent Songs is folded into Continue Listening; no Latest Podcasts here.
          "home:featured",
          "home:topartists",
          "home:continue",
          "tab:stations",
          "home:mixes",
          "home:radios",
          "home:madeforyou",
          "home:zen"
        });
    linkedHashMap2.put(
        "tab:library",
        new String[] {
          "lib:artists", "lib:albums", "lib:songs", "lib:playlists", "lib:genres", "lib:audiobooks"
        });
    linkedHashMap2.put(
        "tab:stations", new String[] {"st:foryou", "st:recent", "home:nearme", "st:top"});
    linkedHashMap3.put("home:favorites", "favorites");
    linkedHashMap3.put("home:featured", "featured");
    linkedHashMap3.put("feat:season", "featSeason");
    linkedHashMap3.put("home:topartists", "topArtists");
    linkedHashMap3.put("home:madeforyou", "madeForYou");
    // Build 493: songs, stations and unfinished episodes in the order played (Podcasts' own
    // Continue Listening stays episodes only).
    linkedHashMap3.put("home:continue", "recentPlays");
    linkedHashMap3.put("home:recentsongs", "recentSongs");
    linkedHashMap3.put("home:latest", "podLatest");
    linkedHashMap3.put("home:topstations", "topStations");
    linkedHashMap3.put("home:nearme", "nearMe");
    linkedHashMap3.put("st:recent", "recentStations");
    linkedHashMap3.put("st:top", "topStations");
    linkedHashMap3.put("pod:latest", "podLatest");
    linkedHashMap3.put("pod:az", "shows");
    linkedHashMap3.put("pod:popular", "popular");
    linkedHashMap3.put("pod:continue", "continue");
    linkedHashMap3.put("ab:continue", "abContinue");
    linkedHashMap4.put("tab:favorites", "ic_car_favorites");
    linkedHashMap4.put("tab:home", "ic_car_listen");
    linkedHashMap4.put("tab:library", "ic_car_library");
    linkedHashMap4.put("tab:podcasts", "ic_car_podcasts");
    linkedHashMap4.put("home:favorites", "ic_car_favorites");
    messageSeq = 0;
  }

  static List<String> fixedNodeIds() {
    ArrayList arrayList = new ArrayList(TITLES.keySet());
    arrayList.add("root");
    arrayList.add("feat:season");
    return arrayList;
  }

  static Bundle rootExtras() {
    Bundle bundle = new Bundle();
    bundle.putBoolean("android.media.browse.CONTENT_STYLE_SUPPORTED", true);
    bundle.putInt("android.media.browse.CONTENT_STYLE_BROWSABLE_HINT", 1);
    bundle.putInt("android.media.browse.CONTENT_STYLE_PLAYABLE_HINT", 1);
    bundle.putBoolean("android.media.browse.SEARCH_SUPPORTED", true);
    return bundle;
  }

  MediaItem rootItem() {
    return folder("root", "Amplify", null, null, null);
  }

  synchronized MediaItem node(String str) {
    if ("root".equals(str)) {
      return rootItem();
    }
    // The Featured season's own page, named for the season on now.
    if ("feat:season".equals(str)) {
      String name = "Featured";
      for (JSONObject card : arrayOf(catalogLists(), "featured")) {
        if (str.equals(card.optString("node"))) name = card.optString("title", name);
      }
      return folder(str, name, null, null, null);
    }
    String str2 = TITLES.get(str);
    MediaItem mediaItemFolder = null;
    if (str2 != null) {
      return folder(str, str2, null, iconUri(str), null);
    }
    if (str.startsWith("fy:")) {
      JSONObject jSONObjectFindIn = findIn("forYou", str.substring(3));
      if (jSONObjectFindIn != null) {
        mediaItemFolder =
            folder(str, jSONObjectFindIn.optString("label", "Search"), null, null, null);
      }
      return mediaItemFolder;
    }
    if (str.startsWith("cat:")) {
      JSONObject jSONObjectFindIn2 = findIn("categories", str.substring(4));
      if (jSONObjectFindIn2 != null) {
        mediaItemFolder =
            folder(str, jSONObjectFindIn2.optString("name", "Category"), null, null, null);
      }
      return mediaItemFolder;
    }
    if (str.startsWith("show:")) {
      JSONObject jSONObjectFindShow = findShow(str.substring(5));
      if (jSONObjectFindShow != null) {
        return showFolder(jSONObjectFindShow, null);
      }
      return folder(str, "Podcast", null, null, null);
    }
    if (str.startsWith("artist:")) {
      String strDec = dec(str.substring(7));
      JSONObject jSONObject = this.artistsByKey.get(strDec);
      return artistFolder(
          strDec, jSONObject == null ? "Artist" : jSONObject.optString("name", "Artist"), null);
    }
    if (str.startsWith("album:")) {
      JSONObject jSONObject2 = this.albumsByKey.get(dec(str.substring(6)));
      if (jSONObject2 == null) {
        return null;
      }
      return albumFolder(jSONObject2.optString("key"), jSONObject2.optString("title"), null);
    }
    // Build 231: a Daily Mix, Discover or Hear It Again (the day's lists from the phone).
    if (str.startsWith(MIX_PREFIX)) {
      JSONObject mix = findIn("mixes", str);
      return mix == null ? null : folder(str, mix.optString("title", "Mix"), null, null, null);
    }
    if (str.startsWith("pl:")) {
      JSONObject jSONObjectFindIn3 = findIn("playlists", dec(str.substring(3)));
      if (jSONObjectFindIn3 != null) {
        mediaItemFolder =
            folder(str, jSONObjectFindIn3.optString("label", "Playlist"), null, null, null);
      }
      return mediaItemFolder;
    }
    if (str.startsWith("genre:")) {
      return folder(str, dec(str.substring(6)), null, null, null);
    }
    if (str.startsWith(GENRE_SONGS) || SEASON_SONGS.equals(str)) {
      return folder(str, "Songs", null, null, null);
    }
    if (str.startsWith(GENRE_STATIONS) || SEASON_STATIONS.equals(str)) {
      return folder(str, "Stations", null, null, null);
    }
    if (str.startsWith("search:")) {
      return folder(str, dec(str.substring(7)), null, null, null);
    }
    if (str.startsWith("voice:")) {
      return folder(str, "Results", null, null, null);
    }
    if (str.startsWith("abcat:")) {
      return folder(str, dec(str.substring(6)), null, null, null);
    }
    if (str.startsWith("book:")) {
      JSONObject info = this.bookInfo.get(dec(str.substring(5)));
      return info != null
          ? bookFolder(info, null)
          : folder(str, "Audiobook", null, null, null);
    }
    return null;
  }

  /**
   * Build 492 (Mark): the Favorites tab is every favorite as a grid of covers, in the phone's Home
   * order. Items keep the Favorites list's ids, so playing one plays on through the favorites.
   */
  private List<MediaItem> favoritesGrid() throws JSONException {
    ArrayList<MediaItem> out = new ArrayList<>();
    List<JSONObject> favs = listItems("home:favorites");
    for (int k = 0; k < favs.size(); k++) {
      MediaItem m = toBrowseItem("home:favorites", k, favs.get(k));
      if (m != null) out.add(styled(m, null, STYLE_GRID));
    }
    if (out.isEmpty()) {
      out.add(message(emptyMessage("home:favorites")));
    }
    return out;
  }

  /** Listen > Featured: the phone's Featured cards as a grid of covers. */
  private List<MediaItem> featuredGrid() throws JSONException {
    ArrayList<MediaItem> out = new ArrayList<>();
    List<JSONObject> cards = listItems("home:featured");
    for (int k = 0; k < cards.size(); k++) {
      MediaItem m = toBrowseItem("home:featured", k, cards.get(k));
      if (m != null) out.add(styled(m, null, STYLE_GRID));
    }
    if (out.isEmpty()) {
      out.add(message("Nothing featured right now."));
    }
    return out;
  }

  /** A copy of the item with a group heading (null keeps its own) and its own list/grid style. */
  private static MediaItem styled(MediaItem m, String group, int style) {
    Bundle b = new Bundle();
    if (m.mediaMetadata.extras != null) b.putAll(m.mediaMetadata.extras);
    if (group != null) b.putString(STYLE_GROUP, group);
    b.putInt(STYLE_SINGLE, style);
    return m.buildUpon().setMediaMetadata(m.mediaMetadata.buildUpon().setExtras(b).build()).build();
  }

  void setRootLimit(int i) {
    if (i > 0) {
      this.rootLimit = i;
    }
  }

  boolean searchIsTab() {
    return this.rootLimit >= 5;
  }

  List<MediaItem> children(String str) throws JSONException {
    if ("tab:favorites".equals(str)) {
      return favoritesGrid();
    }
    if ("home:featured".equals(str)) {
      return featuredGrid();
    }
    // Mark: a genre opens to its Songs and its Stations, each in a submenu of its own (Zen stays
    // its list of sounds). Songs shows only while the library has some in the genre.
    if (str.startsWith("genre:") && !"zen".equalsIgnoreCase(dec(str.substring(6)).trim())) {
      return genreMenu(str.substring(6));
    }
    // The season's page (Featured > Christmas) is laid out the same way.
    if ("feat:season".equals(str)) {
      List<MediaItem> menu = seasonMenu();
      if (!menu.isEmpty()) return menu;
    }
    ArrayList arrayList = new ArrayList();
    String[] strArr = FIXED.get(str);
    int i = 0;
    if (strArr != null) {
      int length = strArr.length;
      while (i < length) {
        // Build 310: Stations Near Me shows only while the phone has sent stations for it.
        if ("home:nearme".equals(strArr[i]) && arrayOf(catalogLists(), "nearMe").isEmpty()) {
          i++;
          continue;
        }
        // Featured shows only while the phone has cards for it.
        if ("home:featured".equals(strArr[i]) && arrayOf(catalogLists(), "featured").isEmpty()) {
          i++;
          continue;
        }
        // Build 772: Artist Radio shows only while the phone has sent some.
        if ("home:radios".equals(strArr[i]) && !hasRadios()) {
          i++;
          continue;
        }
        // Audiobooks shows only while the phone has its source on.
        if ("lib:audiobooks".equals(strArr[i]) && !audiobooksOn()) {
          i++;
          continue;
        }
        MediaItem mediaItemNode = node(strArr[i]);
        if (mediaItemNode != null) {
          arrayList.add(mediaItemNode);
        }
        i++;
      }
    } else {
      switch (str) {
        case "lib:playlists":
          synchronized (this) {
            for (JSONObject jSONObject : arrayOf(this.catalog, "playlists")) {
              arrayList.add(
                  folder(
                      "pl:" + enc(jSONObject.optString("id")),
                      jSONObject.optString("label", "Playlist"),
                      null,
                      null,
                      null));
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(message("No playlists yet. Make one on your phone."));
            break;
          }
          break;
        // Audiobooks (Mark): Continue Listening, Popular, then a folder for each category.
        case "lib:audiobooks":
          arrayList.add(node("ab:continue"));
          arrayList.add(node("ab:popular"));
          for (String[] cat : audiobookCats()) {
            arrayList.add(folder("abcat:" + enc(cat[0]), cat[0], null, null, null));
          }
          return arrayList;
        case "tab:podcasts":
          arrayList.add(node("pod:latest"));
          synchronized (this) {
            for (JSONObject jSONObject2 : arrayOf(this.catalog, "categories")) {
              arrayList.add(
                  folder(
                      "cat:" + jSONObject2.optString("id"),
                      jSONObject2.optString("name"),
                      null,
                      null,
                      null));
            }
          }
          arrayList.add(node("pod:az"));
          arrayList.add(node("pod:popular"));
          arrayList.add(node("pod:continue"));
          return arrayList;
        case "lib:artists":
          synchronized (this) {
            for (JSONObject jSONObject3 : arrayOf(this.library, "artists")) {
              arrayList.add(
                  artistFolder(jSONObject3.optString("key"), jSONObject3.optString("name"), null));
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(
                message(
                    "No songs yet. On your phone, open Amplify, tap Add folder and pick your music"
                        + " folder."));
            return arrayList;
          }
          break;
        case "lib:albums":
          synchronized (this) {
            for (JSONObject jSONObject4 : arrayOf(this.library, "albums")) {
              arrayList.add(
                  albumFolder(jSONObject4.optString("key"), jSONObject4.optString("title"), null));
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(
                message(
                    "No songs yet. On your phone, open Amplify, tap Add folder and pick your music"
                        + " folder."));
            return arrayList;
          }
          break;
        case "lib:genres":
          synchronized (this) {
            JSONArray jSONArrayOptJSONArray = this.catalog.optJSONArray("genres");
            if (jSONArrayOptJSONArray != null) {
              while (i < jSONArrayOptJSONArray.length()) {
                String strOptString = jSONArrayOptJSONArray.optString(i, "");
                if (!strOptString.isEmpty()) {
                  arrayList.add(
                      folder("genre:" + enc(strOptString), strOptString, null, null, null));
                }
                i++;
              }
            }
          }
          // Zen (Mark): always the last genre.
          arrayList.add(folder("genre:" + enc("Zen"), "Zen", null, null, null));
          break;
        // Build 231: the day's Daily Mixes, then Discover and Hear It Again.
        case "home:mixes":
          synchronized (this) {
            for (JSONObject mix : arrayOf(this.catalog, "mixes")) {
              String id = mix.optString("id");
              if (id.startsWith(MIX_PREFIX) && !id.startsWith(RADIO_MIX_PREFIX)) {
                arrayList.add(folder(id, mix.optString("title", "Mix"), mix.optString("sub", null), null, null));
              }
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(message("Your mixes show up here once you've played some of your songs."));
            return arrayList;
          }
          break;
        // Build 772: artist radio (the phone's "Start Radio" and the artists played most).
        case "home:radios":
          synchronized (this) {
            for (JSONObject mix : arrayOf(this.catalog, "mixes")) {
              String id = mix.optString("id");
              if (id.startsWith(RADIO_MIX_PREFIX)) {
                arrayList.add(folder(id, mix.optString("title", "Radio"), mix.optString("sub", null), null, null));
              }
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(message("Start a radio from a song's menu in Amplify, or play more music, and it shows up here."));
            return arrayList;
          }
          break;
        case "st:foryou":
          synchronized (this) {
            for (JSONObject jSONObject5 : arrayOf(this.catalog, "forYou")) {
              arrayList.add(
                  folder(
                      "fy:" + jSONObject5.optString("id"),
                      jSONObject5.optString("label"),
                      null,
                      null,
                      null));
            }
          }
          if (arrayList.isEmpty()) {
            arrayList.add(message("No saved searches yet. Add one in Stations on your phone."));
            return arrayList;
          }
          break;
        default:
          List<JSONObject> listListItems = listItems(str);
          int playableCount = 0;
          while (i < listListItems.size()) {
            MediaItem browseItem = toBrowseItem(str, i, listListItems.get(i));
            if (browseItem != null) {
              arrayList.add(browseItem);
            }
            if (isPlayable(listListItems.get(i))) playableCount++;
            i++;
          }
          if (arrayList.isEmpty()) {
            arrayList.add(message(emptyMessage(str)));
            return arrayList;
          }
          // An album, a playlist or the Songs list opens with a Shuffle row that plays all of it in
          // a random order.
          // A genre's Songs and Stations always have it.
          if ((playableCount > 1
                  && (str.startsWith("album:") || str.startsWith("pl:") || str.startsWith(MIX_PREFIX)
                      || "lib:songs".equals(str)))
              || (playableCount > 0
                  && (str.startsWith(GENRE_SONGS) || str.startsWith(GENRE_STATIONS)
                      || str.startsWith("feat:season:")))) {
            arrayList.add(0, shuffleItem(str));
          }
          break;
      }
    }
    return arrayList;
  }

  private static File searchesFile(Context context) {
    return new File(context.getFilesDir(), "car_searches.json");
  }

  synchronized void rememberSearch(String query) throws Exception {
    String q = query == null ? "" : query.trim();
    if (q.isEmpty()) return;
    JSONArray old;
    try {
      old = new JSONArray(readFile(searchesFile(ctx)));
    } catch (Exception e) {
      old = new JSONArray();
    }
    // newest first, no duplicates (ignoring case), at most 12
    JSONArray next = new JSONArray().put(q);
    for (int i = 0; i < old.length() && next.length() < 12; i++) {
      String s = old.optString(i, "");
      if (!s.isEmpty() && !s.equalsIgnoreCase(q)) next.put(s);
    }
    saveJsonArray(searchesFile(ctx), next);
  }

  private static void saveJsonArray(File f, JSONArray a) throws Exception {
    File part = new File(f.getPath() + ".part");
    try (FileOutputStream out = new FileOutputStream(part)) {
      out.write(a.toString().getBytes(StandardCharsets.UTF_8));
    }
    if (!part.renameTo(f)) part.delete();
  }

  private static String emptyMessage(String str) {
    switch (str) {
      case "pod:az":
        return "You aren't following any podcasts yet.";
      case "lib:songs":
        return "No songs yet. On your phone, open Amplify, tap Add folder and pick your music"
            + " folder.";
      case "home:topartists":
        return "Artists you play most will show up here.";
      case "home:favorites":
        return "No favorites yet.";
      case "home:recentsongs":
        return "Songs you play will show up here.";
      case "pod:popular":
        return "Open Podcasts > Popular on your phone once to load this list.";
      case "st:recent":
        return "Stations you play will show up here.";
      case "home:continue":
        return "Songs, stations and episodes you play will show up here.";
      case "pod:continue":
        return "Nothing in progress.";
      case "ab:continue":
        return "Audiobooks you start will show up here.";
      default:
        return str.startsWith("book:")
            ? "Couldn't load this audiobook's sections."
            : str.startsWith("abcat:") || "ab:popular".equals(str)
                ? "Couldn't load audiobooks right now."
                : str.startsWith("show:")
            ? "Couldn't load this show's episodes."
            : str.startsWith("artist:")
                ? "No songs or stations for this artist on the phone yet."
                : str.startsWith("genre:") || str.startsWith(GENRE_SONGS)
                        || str.startsWith(GENRE_STATIONS)
                    ? "Nothing found for this genre right now."
                    : str.startsWith("search:")
                        ? "No results."
                        : str.startsWith("pl:")
                            ? "This playlist is empty."
                            : "Nothing here yet. Open Amplify on your phone to refresh.";
    }
  }

  List<JSONObject> listItems(String str) throws JSONException {
    if ("resume".equals(str)) {
      List<JSONObject> list = this.adhoc.get(str);
      return list != null ? list : Collections.emptyList();
    }
    if (str.startsWith("show:")) {
      return showEpisodes(str.substring(5));
    }
    if ("home:zen".equals(str)) {
      return zenItems();
    }
    if (str.startsWith("genre:")) {
      String zg = dec(str.substring(6));
      if ("zen".equalsIgnoreCase(zg.trim())) {
        return zenItems();
      }
      return genreItems(zg);
    }
    if (SEASON_SONGS.equals(str)) {
      return seasonItems("song");
    }
    if (SEASON_STATIONS.equals(str)) {
      return seasonItems("station");
    }
    if (str.startsWith(GENRE_SONGS)) {
      return genreSongs(dec(str.substring(GENRE_SONGS.length())), null);
    }
    if (str.startsWith(GENRE_STATIONS)) {
      return genreStationItems(dec(str.substring(GENRE_STATIONS.length())), false);
    }
    if ("ab:popular".equals(str)) {
      return audiobookSearch("ab:popular", AB_BASE);
    }
    if (str.startsWith("abcat:")) {
      String abName = dec(str.substring(6));
      for (String[] cat : audiobookCats()) {
        if (cat[0].equals(abName)) {
          return audiobookSearch(str, AB_BASE + " AND subject:(" + cat[1] + ")");
        }
      }
      return Collections.emptyList();
    }
    if (str.startsWith("book:")) {
      return bookSections(dec(str.substring(5)));
    }
    if (str.startsWith("search:")) {
      List<JSONObject> list2 = this.adhoc.get(str);
      return list2 != null ? list2 : search(dec(str.substring(7)));
    }
    if (str.startsWith("voice:")) {
      List<JSONObject> list3 = this.adhoc.get(str);
      return list3 != null ? list3 : Collections.emptyList();
    }
    // Build 773: a radio started from a song in the car.
    if (str.startsWith(SONG_RADIO_PREFIX)) {
      return radioListItems(str);
    }
    synchronized (this) {
      if ("lib:songs".equals(str)) {
        ArrayList arrayList = new ArrayList();
        JSONArray jSONArrayOptJSONArray = this.library.optJSONArray("songs");
        if (jSONArrayOptJSONArray != null) {
          for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
            arrayList.add(songRef(jSONArrayOptJSONArray.optString(i), null));
          }
        }
        return arrayList;
      }
      if (str.startsWith("artist:")) {
        return artistItems(dec(str.substring(7)));
      }
      // An artist's Radio (build 150): all of the artist's songs (played shuffled).
      if (str.startsWith(RADIO_PREFIX)) {
        return artistRadioSongs(dec(str.substring(RADIO_PREFIX.length())));
      }
      if (str.startsWith("album:")) {
        return albumItems(dec(str.substring(6)));
      }
      String str2 = LIST_OF.get(str);
      if (str2 == null && (str.startsWith("fy:") || str.startsWith("cat:"))) {
        str2 = str;
      }
      if (str2 == null && str.startsWith("pl:")) {
        str2 = "pl:" + dec(str.substring(3));
      }
      if (str2 == null && str.startsWith(MIX_PREFIX)) {
        str2 = str;
      }
      if (str2 == null) {
        return Collections.emptyList();
      }
      // Latest episodes fetched here since the phone last sent its lists (build 155).
      List<JSONObject> fresh = freshLatestFor(str2);
      if (fresh != null) return fresh;
      return arrayOf(this.catalog.optJSONObject("lists"), str2);
    }
  }

  // ---------- Latest podcasts without opening the app (build 155) ----------
  // The phone sends the car its podcast lists when the app runs. Started straight from the
  // car, those can be days old, so when they are more than half an hour old the newest
  // episode of every followed show is looked up here (Apple's podcast directory, the same
  // place the app gets them) and Latest, and each category, are rebuilt from that.
  static final long LATEST_STALE_MS = 15L * 60L * 1000L;
  // Build 760 (Mark): the car reads the shows' own RSS feeds (PodcastFeeds: the same read the app
  // and the hourly background refresh use), not Apple's directory, which trails the feeds by hours.
  // When the saved read is older than this, the car reads the feeds again itself.
  static final long FEEDS_STALE_MS = 15L * 60L * 1000L;

  /** The saved feed read, read again first when it is old (call off the main thread). */
  private JSONObject freshFeeds() {
    JSONObject f = PodcastFeeds.read(ctx);
    if (System.currentTimeMillis() - f.optLong("at", 0L) > FEEDS_STALE_MS) {
      try {
        f = PodcastFeeds.refreshAll(ctx);
      } catch (Exception ignored) {
      }
    }
    return f;
  }

  /** A followed show's episodes from the feed read, newest first ([] when its feed wasn't read). */
  private static List<JSONObject> feedEpisodesOf(JSONObject feeds, String cid) {
    List<JSONObject> out = new ArrayList<>();
    JSONObject shows = feeds == null ? null : feeds.optJSONObject("shows");
    JSONObject sh = shows == null ? null : shows.optJSONObject(cid);
    JSONArray eps = sh == null ? null : sh.optJSONArray("eps");
    if (eps == null) return out;
    for (int i = 0; i < eps.length(); i++) {
      JSONObject x = eps.optJSONObject(i);
      if (x != null && !x.optString("u").isEmpty() && !x.optString("g").isEmpty()) out.add(x);
    }
    Collections.sort(out, (a, b) -> Long.compare(parseIsoMs(b.optString("d")), parseIsoMs(a.optString("d"))));
    return out;
  }

  /** One feed episode (the page's slim form: g n d t u f s v) as the car's episode item. */
  private static JSONObject feedEpisodeItem(JSONObject x, String cid, JSONObject show, JSONObject progress) {
    try {
      String guid = x.optString("g"), epUrl = x.optString("u");
      String art = x.optString("f", "");
      if (art.isEmpty()) art = show == null ? "" : show.optString("art");
      String showName = show == null ? "" : show.optString("title");
      double dur = x.optDouble("t", 0);
      JSONObject rec = new JSONObject();
      rec.put("guid", guid);
      rec.put("collectionId", cid.matches("\\d+") ? (Object) Long.valueOf(cid) : cid);
      rec.put("collectionName", showName);
      rec.put("artistName", show == null ? "" : show.optString("sub"));
      rec.put("trackName", x.optString("n", "Untitled episode"));
      rec.put("artworkUrl", art);
      rec.put("releaseDate", x.optString("d"));
      rec.put("durationSec", dur);
      rec.put("episodeUrl", epUrl);
      rec.put("description", x.optString("s", ""));
      rec.put("isVideo", x.optInt("v", 0) == 1);
      JSONObject e = new JSONObject();
      e.put("t", "episode");
      e.put("k", "podcast:" + guid);
      e.put("guid", guid);
      e.put("title", x.optString("n", "Untitled episode"));
      e.put("sub", showName);
      e.put("art", art);
      e.put("url", epUrl);
      e.put("dur", dur);
      JSONObject pr = progress == null ? null : progress.optJSONObject(guid);
      if (pr != null) {
        e.put("pos", pr.optDouble("positionSec", 0));
        e.put("done", pr.optBoolean("completed", false));
      }
      e.put("rec", rec);
      e.put("_ms", parseIsoMs(x.optString("d")));
      return e;
    } catch (Exception ignored) {
      return null;
    }
  }
  private volatile List<JSONObject> freshLatest = null;
  private volatile long freshLatestAt = 0L;
  private final Object latestLock = new Object();
  private boolean latestBusy = false;

  private synchronized long catalogAt() {
    return this.catalog.optLong("at", 0L);
  }

  boolean hasShows() {
    return !arrayOf(catalogLists(), "shows").isEmpty();
  }

  boolean latestStale() {
    if (arrayOf(catalogLists(), "shows").isEmpty()) return false;
    long newest = Math.max(catalogAt(), freshLatestAt);
    // Build 760: also when the feeds were read (in the background) after the lists were made.
    if (PodcastFeeds.read(ctx).optLong("at", 0L) > newest) return true;
    return System.currentTimeMillis() - newest > LATEST_STALE_MS;
  }

  private synchronized JSONObject catalogLists() {
    return this.catalog.optJSONObject("lists");
  }

  /** Called with the lock held (from listItems). Null means use the phone's own list. */
  private List<JSONObject> freshLatestFor(String list) {
    List<JSONObject> fresh = this.freshLatest;
    if (fresh == null || this.freshLatestAt <= this.catalog.optLong("at", 0L)) return null;
    if ("podLatest".equals(list)) return fresh;
    if (!list.startsWith("cat:")) return null;
    // A category keeps the shows it had; their episodes come from the fresh list.
    Set<String> cids = new HashSet<>();
    for (JSONObject e : arrayOf(this.catalog.optJSONObject("lists"), list)) {
      JSONObject rec = e.optJSONObject("rec");
      if (rec != null && rec.has("collectionId")) cids.add(String.valueOf(rec.opt("collectionId")));
    }
    List<JSONObject> out = new ArrayList<>();
    for (JSONObject e : fresh) {
      JSONObject rec = e.optJSONObject("rec");
      if (rec != null && cids.contains(String.valueOf(rec.opt("collectionId")))) out.add(e);
    }
    return out;
  }

  /** Looks up every followed show's newest episode. Returns true when the lists changed. */
  boolean refreshLatestPodcasts(boolean force) {
    if (!force && !latestStale()) return false;
    synchronized (latestLock) {
      if (latestBusy) return false;
      latestBusy = true;
    }
    ExecutorService pool = Executors.newFixedThreadPool(4);
    try {
      List<JSONObject> shows = arrayOf(catalogLists(), "shows");
      List<JSONObject> old = arrayOf(catalogLists(), "podLatest");
      if (shows.isEmpty()) return false;
      final JSONObject progress = CarProgress.readAll(ctx);
      // Each show's newest episode from its own feed (build 760); Apple's directory only for a
      // show whose feed couldn't be read.
      JSONObject feeds = freshFeeds();
      Map<String, JSONObject> byShow = new LinkedHashMap<>();
      int got = 0;
      List<Future<JSONObject>> jobs = new ArrayList<>();
      for (JSONObject sh : shows) {
        final String cid = sh.optString("cid");
        final JSONObject show = sh;
        if (cid.isEmpty()) continue;
        List<JSONObject> eps = feedEpisodesOf(feeds, cid);
        JSONObject e = eps.isEmpty() ? null : feedEpisodeItem(eps.get(0), cid, show, progress);
        if (e != null) {
          byShow.put(cid, e);
          got++;
          continue;
        }
        jobs.add(pool.submit(() -> latestEpisodeOf(cid, show, progress)));
      }
      long deadline = System.currentTimeMillis() + 20000L;
      for (Future<JSONObject> f : jobs) {
        try {
          JSONObject e = f.get(Math.max(1L, deadline - System.currentTimeMillis()), TimeUnit.MILLISECONDS);
          if (e != null) {
            byShow.put(String.valueOf(e.optJSONObject("rec").opt("collectionId")), e);
            got++;
          }
        } catch (Exception ignored) {
        }
      }
      if (got == 0) return false; // offline: keep what the phone sent
      // A show that couldn't be reached keeps the episode the phone last knew of.
      for (JSONObject e : old) {
        JSONObject rec = e.optJSONObject("rec");
        if (rec == null) continue;
        String cid = String.valueOf(rec.opt("collectionId"));
        if (byShow.containsKey(cid)) continue;
        JSONObject copy = new JSONObject(e.toString());
        copy.put("_ms", parseIsoMs(rec.optString("releaseDate")));
        byShow.put(cid, copy);
      }
      List<JSONObject> eps = new ArrayList<>(byShow.values());
      Collections.sort(eps, (a, b) -> Long.compare(b.optLong("_ms"), a.optLong("_ms")));
      List<JSONObject> out = new ArrayList<>();
      for (JSONObject e : eps) {
        long ms = e.optLong("_ms");
        e.remove("_ms");
        out.add(ms > 0 ? withGroup(e, dayLabel(ms)) : e);
      }
      String before = String.valueOf(this.freshLatest != null ? this.freshLatest : old);
      this.freshLatest = out;
      this.freshLatestAt = System.currentTimeMillis();
      return !before.equals(String.valueOf(out));
    } catch (Exception ignored) {
      return false;
    } finally {
      pool.shutdownNow();
      synchronized (latestLock) {
        latestBusy = false;
      }
    }
  }

  private JSONObject latestEpisodeOf(String cid, JSONObject show, JSONObject progress) {
    try {
      String url =
          "https://itunes.apple.com/lookup?id="
              + URLEncoder.encode(cid, "UTF-8")
              + "&entity=podcastEpisode&limit=5";
      JSONObject data = new JSONObject(httpGet(url, 2 * 1024 * 1024));
      JSONArray res = data.optJSONArray("results");
      JSONObject best = null;
      long bestMs = -1L;
      if (res != null) {
        for (int i = 0; i < res.length(); i++) {
          JSONObject r = res.optJSONObject(i);
          if (r == null || !"podcastEpisode".equals(r.optString("wrapperType"))) continue;
          String epUrl = r.optString("episodeUrl", r.optString("previewUrl", ""));
          if (epUrl.isEmpty()) continue;
          long ms = parseIsoMs(r.optString("releaseDate"));
          if (ms > bestMs) {
            bestMs = ms;
            best = r;
          }
        }
      }
      if (best == null) return null;
      JSONObject r = best;
      String epUrl = r.optString("episodeUrl", r.optString("previewUrl", ""));
      String guid = r.optString("episodeGuid", epUrl);
      String art = firstNonEmpty(r, "artworkUrl600", "artworkUrl160", "artworkUrl100", "artworkUrl60");
      if (art == null || art.isEmpty()) art = show.optString("art");
      double dur = r.optLong("trackTimeMillis", 0) / 1000.0;
      String showName = r.optString("collectionName", show.optString("title"));
      JSONObject rec = new JSONObject();
      rec.put("guid", guid);
      rec.put("collectionId", r.has("collectionId") ? r.opt("collectionId") : cid);
      rec.put("collectionName", showName);
      rec.put("artistName", r.optString("artistName", show.optString("sub")));
      rec.put("trackName", r.optString("trackName", "Untitled episode"));
      rec.put("artworkUrl", art);
      rec.put("releaseDate", r.optString("releaseDate"));
      rec.put("durationSec", dur);
      rec.put("episodeUrl", epUrl);
      rec.put("description", "");
      rec.put("isVideo", "Video".equals(r.optString("episodeContentType")));
      JSONObject e = new JSONObject();
      e.put("t", "episode");
      e.put("k", "podcast:" + guid);
      e.put("guid", guid);
      e.put("title", r.optString("trackName", "Untitled episode"));
      e.put("sub", showName);
      e.put("art", art);
      e.put("url", epUrl);
      e.put("dur", dur);
      JSONObject pr = progress == null ? null : progress.optJSONObject(guid);
      if (pr != null) {
        e.put("pos", pr.optDouble("positionSec", 0));
        e.put("done", pr.optBoolean("completed", false));
      }
      e.put("rec", rec);
      e.put("_ms", bestMs);
      return e;
    } catch (Exception ignored) {
      return null;
    }
  }

  static long parseIsoMs(String iso) {
    if (iso == null || iso.isEmpty()) return 0L;
    String[] fmts = {"yyyy-MM-dd'T'HH:mm:ssX", "yyyy-MM-dd'T'HH:mm:ss.SSSX", "yyyy-MM-dd"};
    for (String f : fmts) {
      try {
        SimpleDateFormat df = new SimpleDateFormat(f, Locale.US);
        df.setTimeZone(TimeZone.getTimeZone("UTC"));
        Date d = df.parse(iso);
        if (d != null) return d.getTime();
      } catch (Exception ignored) {
      }
    }
    return 0L;
  }

  /** The same date heading the app's Latest tab uses ("Wednesday, October 7"). */
  static String dayLabel(long ms) {
    return new SimpleDateFormat("EEEE, MMMM d", Locale.getDefault()).format(new Date(ms));
  }

  private static JSONObject songRef(String str, String str2) {
    JSONObject jSONObject = new JSONObject();
    try {
      jSONObject.put("t", "song");
      jSONObject.put("id", str);
      if (str2 != null) {
        jSONObject.put("g", str2);
      }
    } catch (Exception unused) {
    }
    return jSONObject;
  }

  /** A library song that can play in the car (it has a content:// uri), or null. */
  private synchronized JSONObject track(String id) {
    JSONObject t = tracks.optJSONObject(id);
    if (t == null || t.optString("uri").isEmpty()) return null;
    return t;
  }

  private synchronized List<JSONObject> albumItems(String str) {
    ArrayList arrayList = new ArrayList();
    JSONObject jSONObject = this.albumsByKey.get(str);
    if (jSONObject == null) {
      return arrayList;
    }
    JSONArray jSONArrayOptJSONArray = jSONObject.optJSONArray("tracks");
    if (jSONArrayOptJSONArray != null) {
      for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
        arrayList.add(songRef(jSONArrayOptJSONArray.optString(i), null));
      }
    }
    return arrayList;
  }

  private synchronized List<JSONObject> artistItems(String str) {
    ArrayList arrayList = new ArrayList();
    JSONObject jSONObject = this.artistsByKey.get(str);
    if (jSONObject == null) {
      return arrayList;
    }
    // The artist's stations first, then their albums (build 48).
    Iterator<JSONObject> it = arrayOf(jSONObject, "stations").iterator();
    while (it.hasNext()) {
      arrayList.add(withGroup(it.next(), "Stations"));
    }
    JSONArray jSONArrayOptJSONArray = jSONObject.optJSONArray("albums");
    if (jSONArrayOptJSONArray != null) {
      for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
        JSONObject jSONObject2 = new JSONObject();
        try {
          jSONObject2.put("t", "album");
          jSONObject2.put("key", jSONArrayOptJSONArray.optString(i));
          jSONObject2.put("g", "Albums");
        } catch (Exception unused) {
        }
        arrayList.add(jSONObject2);
      }
    }
    // Build 751 (Mark): the artist's Now Streaming albums (archive.org), after their own albums. Each is
    // opened like an audiobook: its songs are looked up here when it is opened (bookSections).
    // Build 752: when the phone hasn't looked for them yet, the car does (streamingFromCar).
    List<JSONObject> streaming =
        jSONObject.has("streaming") ? arrayOf(jSONObject, "streaming") : streamingFromCar(str, jSONObject);
    for (JSONObject s : streaming) {
      JSONObject b = new JSONObject();
      try {
        b.put("t", "book");
        b.put("id", s.optString("id"));
        b.put("title", s.optString("title", "Album"));
        b.put("sub", s.optString("sub"));
        b.put("art", s.optString("art"));
        b.put("stream", true);
        b.put("g", "Now Streaming");
      } catch (Exception unused) {
      }
      arrayList.add(b);
    }
    return arrayList;
  }

  // ---------- Build 752 (Mark): Now Streaming looked up by the car ----------
  /** Called (on a background thread) when the car has found an artist's albums, so the lists are redrawn. */
  volatile Runnable onStreamingFound = null;
  private final Map<String, Long> streamingTried = new ConcurrentHashMap<>();
  private static final long STREAMING_RETRY_MS = 10L * 60L * 1000L;

  private List<JSONObject> streamingFromCar(String key, JSONObject artist) {
    String an = artist.optString("akaSig", "");
    JSONObject rec = CarStreaming.read(this.ctx, key);
    if (!CarStreaming.fresh(rec, an)) startStreamingSearch(key, artist, an);
    List<JSONObject> out = new ArrayList<>();
    if (rec == null || !an.equals(rec.optString("an", ""))) return out;
    String name = artist.optString("name");
    for (JSONObject it : arrayOf(rec, "items")) {
      JSONObject s = new JSONObject();
      try {
        s.put("id", it.optString("id"));
        s.put("title", StreamMatch.displayTitle(it.optString("title"), name));
        s.put("sub", StreamMatch.songsLine(it.optInt("n"), it.optString("year")));
        String art = it.optString("cover", "");
        if (art.isEmpty()) art = it.optString("found", "");
        s.put("art", art);
      } catch (Exception ignored) {
      }
      out.add(s);
    }
    return out;
  }

  private void startStreamingSearch(String key, JSONObject artist, String an) {
    long now = System.currentTimeMillis();
    Long last = this.streamingTried.get(key);
    if (last != null && now - last < STREAMING_RETRY_MS) return;
    this.streamingTried.put(key, now);
    final String name = artist.optString("name");
    final List<String> aka = new ArrayList<>();
    JSONArray a = artist.optJSONArray("aka");
    if (a != null) for (int i = 0; i < a.length(); i++) aka.add(a.optString(i));
    Thread th = new Thread(() -> {
      JSONObject rec = CarStreaming.search(name, aka, an);
      if (rec == null) return; // archive.org unreachable: tried again later
      CarStreaming.put(this.ctx, key, rec);
      Runnable r = this.onStreamingFound;
      if (r != null) r.run();
      // Then release covers for the albums without a picture of their own, and the lists are redrawn again.
      JSONArray items = rec.optJSONArray("items");
      boolean any = false;
      for (int i = 0; items != null && i < items.length(); i++) {
        JSONObject it = items.optJSONObject(i);
        if (it == null || !it.optString("cover", "").isEmpty()) continue;
        String u = CarStreaming.findCover(name, it.optString("title"));
        if (!u.isEmpty()) {
          try { it.put("found", u); } catch (Exception ignored) { }
          any = true;
        }
        try { Thread.sleep(150); } catch (InterruptedException e) { break; }
      }
      if (any) {
        CarStreaming.put(this.ctx, key, rec);
        Runnable r2 = this.onStreamingFound;
        if (r2 != null) r2.run();
      }
    }, "car-streaming");
    th.setDaemon(true);
    th.start();
  }

  private synchronized List<JSONObject> artistSongs(String str) {
    ArrayList arrayList = new ArrayList();
    JSONObject jSONObject = this.artistsByKey.get(str);
    if (jSONObject == null) {
      return arrayList;
    }
    JSONArray jSONArrayOptJSONArray = jSONObject.optJSONArray("albums");
    if (jSONArrayOptJSONArray != null) {
      for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
        arrayList.addAll(albumItems(jSONArrayOptJSONArray.optString(i)));
      }
    }
    if (arrayList.isEmpty()) {
      arrayList.addAll(arrayOf(jSONObject, "stations"));
    }
    return arrayList;
  }

  static final String GENRE_SONGS = "gsongs:";
  static final String GENRE_STATIONS = "gstations:";

  /** A genre's page in the car: its Songs and Stations submenus. */
  private List<MediaItem> genreMenu(String encoded) {
    ArrayList<MediaItem> out = new ArrayList<>();
    if (!genreSongs(dec(encoded), null).isEmpty()) {
      out.add(folder(GENRE_SONGS + encoded, "Songs", null, null, null));
    }
    out.add(folder(GENRE_STATIONS + encoded, "Stations", null, null, null));
    return out;
  }

  static final String SEASON_SONGS = "feat:season:songs";
  static final String SEASON_STATIONS = "feat:season:stations";

  /** The season's Songs and Stations submenus (only the ones with something in them). */
  private List<MediaItem> seasonMenu() throws JSONException {
    ArrayList<MediaItem> out = new ArrayList<>();
    if (!seasonItems("song").isEmpty()) {
      out.add(folder(SEASON_SONGS, "Songs", null, null, null));
    }
    if (!seasonItems("station").isEmpty()) {
      out.add(folder(SEASON_STATIONS, "Stations", null, null, null));
    }
    return out;
  }

  /** The season's songs or its stations, without the heading the combined list has. */
  private List<JSONObject> seasonItems(String type) throws JSONException {
    ArrayList<JSONObject> out = new ArrayList<>();
    for (JSONObject e : listItems("feat:season")) {
      if (type.equals(e.optString("t"))) out.add(withGroup(e, null));
    }
    return out;
  }

  /** Both together, under headings: what a spoken "play jazz" plays. */
  private List<JSONObject> genreItems(String str) throws JSONException {
    List<JSONObject> out = new ArrayList<>(genreSongs(str, "Songs"));
    out.addAll(genreStationItems(str, true));
    return out;
  }

  /** The library songs tagged with the genre. */
  private List<JSONObject> genreSongs(String str, String group) {
    ArrayList<JSONObject> arrayList = new ArrayList<>();
    String str2 = " " + norm(str) + " ";
    synchronized (this) {
      JSONArray jSONArrayOptJSONArray = this.library.optJSONArray("songs");
      if (jSONArrayOptJSONArray != null) {
        for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
          String strOptString = jSONArrayOptJSONArray.optString(i);
          JSONObject jSONObjectOptJSONObject = this.tracks.optJSONObject(strOptString);
          if (jSONObjectOptJSONObject != null) {
            String strNorm = norm(jSONObjectOptJSONObject.optString("genre"));
            if (!strNorm.isEmpty() && (" " + strNorm + " ").contains(str2)) {
              arrayList.add(songRef(strOptString, group));
            }
          }
        }
      }
    }
    return arrayList;
  }

  /** The genre's stations (and Disney's Park radio); headed: always under a "Stations" heading. */
  private List<JSONObject> genreStationItems(String str, boolean headed) throws JSONException {
    ArrayList<JSONObject> arrayList = new ArrayList<>();
    // Build 494 (Mark): the genre's stations in the order set on the phone's genre page, without
    // the ones taken out there; the Disney genre also lists Park radio (after the stations, as on
    // the phone), and a park station isn't repeated among the others.
    String tag = str.toLowerCase(Locale.ROOT).trim();
    List<JSONObject> park = Collections.emptyList();
    JSONObject prefs = null;
    synchronized (this) {
      JSONObject gp = this.catalog.optJSONObject("genrePrefs");
      if (gp != null) prefs = gp.optJSONObject(tag);
      if ("disney".equals(tag)) park = arrayOf(catalogLists(), "parkRadio");
    }
    Set<String> parkUrls = new HashSet<>();
    for (JSONObject p : park) parkUrls.add(p.optString("url"));
    List<JSONObject> stations = new ArrayList<>();
    // White Noise and Spa read several exact tags (as on the phone); every other genre one tag.
    List<String[]> asks = new ArrayList<>();
    if ("white noise".equals(tag)) {
      for (String n : new String[] {"white noise"}) asks.add(new String[] {"name", n});
      for (String x : new String[] {"white noise", "whitenoise", "brown noise", "pink noise", "rain", "rain sounds", "nature sounds", "ocean sounds", "sleep sounds", "sleep"}) asks.add(new String[] {"tagExact", x});
    } else if ("spa".equals(tag)) {
      for (String x : new String[] {"spa", "spa music", "relaxation", "meditation", "massage", "zen", "wellness"}) asks.add(new String[] {"tagExact", x});
    } else {
      asks.add(new String[] {"tag", tag});
    }
    Set<String> seenUrls = new HashSet<>();
    for (String[] ask : asks) {
      try {
        for (JSONObject st : stationSearch(ask[0], ask[1], 60)) {
          String u = st.optString("url");
          if (!parkUrls.contains(u) && seenUrls.add(u)) stations.add(st);
        }
      } catch (JSONException e) {
        if (asks.size() == 1) throw e;
      }
    }
    for (JSONObject st : applyGenrePrefs(stations, prefs)) {
      // With no Park radio to set apart, the Stations submenu needs no heading.
      arrayList.add(headed || !park.isEmpty() ? withGroup(st, "Stations") : st);
    }
    for (JSONObject p : park) {
      arrayList.add(withGroup(p, "Park radio"));
    }
    return arrayList;
  }

  /** The phone's genre-page order ("order": keys first, in that order) and removals ("hidden"). */
  private static List<JSONObject> applyGenrePrefs(List<JSONObject> list, JSONObject prefs) {
    if (prefs == null) return list;
    Set<String> hidden = new HashSet<>();
    JSONArray h = prefs.optJSONArray("hidden");
    if (h != null) for (int i = 0; i < h.length(); i++) hidden.add(h.optString(i));
    LinkedHashMap<String, JSONObject> byKey = new LinkedHashMap<>();
    for (JSONObject st : list) {
      String k = st.optString("k");
      if (!hidden.contains(k) && !byKey.containsKey(k)) byKey.put(k, st);
    }
    List<JSONObject> out = new ArrayList<>();
    Set<String> used = new HashSet<>();
    JSONArray o = prefs.optJSONArray("order");
    if (o != null) {
      for (int i = 0; i < o.length(); i++) {
        String k = o.optString(i);
        JSONObject st = byKey.get(k);
        if (st != null && used.add(k)) out.add(st);
      }
    }
    for (Map.Entry<String, JSONObject> e : byKey.entrySet()) {
      if (used.add(e.getKey())) out.add(e.getValue());
    }
    return out;
  }

  /**
   * Build 494 (Mark): a station's picture as the phone shows it -- the cover set on the phone wins
   * (looked up by station key, then by stream address), then the item's own art.
   */
  private String stationArtFor(JSONObject j) {
    JSONObject m;
    synchronized (this) {
      m = this.catalog.optJSONObject("stationArt");
    }
    if (m != null) {
      String a = m.optString(j.optString("k"), "");
      if (a.isEmpty()) a = m.optString(j.optString("url"), "");
      if (!a.isEmpty()) return a;
    }
    return j.optString("art");
  }

  private MediaItem toBrowseItem(String str, int i, JSONObject jSONObject) throws JSONException {
    String strEmptyToNull;
    JSONObject jSONObject2;
    String strOptString = jSONObject.optString("t");
    strEmptyToNull = emptyToNull(jSONObject.optString("g"));
    switch (strOptString) {
      case "artist":
        return artistFolder(
            jSONObject.optString("key"),
            jSONObject.optString("title", "Artist"),
            strEmptyToNull,
            jSONObject.optString("art"));
      case "radio":
        return radioItem(jSONObject, strEmptyToNull);
      case "feature":
        return folder(
            jSONObject.optString("node"),
            jSONObject.optString("title", "Featured"),
            emptyToNull(jSONObject.optString("sub")),
            ArtProvider.uriFor(jSONObject.optString("art")),
            strEmptyToNull);
      case "show":
        return showFolder(jSONObject, strEmptyToNull);
      case "book":
        return bookFolder(jSONObject, strEmptyToNull);
      case "album":
        synchronized (this) {
          jSONObject2 = this.albumsByKey.get(jSONObject.optString("key"));
        }
        if (jSONObject2 == null) {
          return null;
        }
        return albumFolder(
            jSONObject2.optString("key"), jSONObject2.optString("title"), strEmptyToNull);
      default:
        if (isPlayable(jSONObject)) {
          return playable(str, i, jSONObject, null);
        }
        return null;
    }
  }

  // ---------- Zen (Mark): the built-in presets, rendered as seamless looping mixes in the app ----------
  private static final String[][] ZEN_PRESETS = {
    {"rainy-night", "Rainy Night", "Rain, roof and wind"},
    {"campfire", "Campfire", "Fire, wind and birds"},
    {"seaside-dawn", "Seaside Dawn", "Ocean, gulls and birds"},
    {"forest-stream", "Forest Stream", "Stream, birds and wind"},
    {"storm", "Storm", "Thunder and rain"},
    {"cozy-cabin", "Cozy Cabin", "Fire, tin roof and rain"},
    {"deep-sleep", "Deep Sleep", "White noise and soft rain"},
    {"lighthouse", "Lighthouse", "Waves, gulls and wind"},
    {"misty-morning", "Misty Morning", "Rain, birds and stream"},
    {"deep-blue", "Deep Blue", "Stream and underwater"}
  };

  private List<JSONObject> zenItems() throws JSONException {
    List<JSONObject> out = new ArrayList<>();
    for (String[] p : ZEN_PRESETS) {
      JSONObject o = new JSONObject();
      o.put("t", "zen");
      o.put("k", "zen-" + p[0]);
      o.put("title", p[1]);
      o.put("sub", p[2]);
      o.put("art", "zenart:" + p[0]);
      o.put("url", "asset:///public/zen/car/" + p[0] + ".ogg");
      out.add(o);
    }
    return out;
  }

  private MediaItem zenPlayable(String id, JSONObject j) {
    Bundle bundle = new Bundle();
    bundle.putBoolean("amplify.live", true);
    bundle.putBoolean("amplify.zen", true);
    return new MediaItem.Builder()
        .setMediaId(id)
        .setMediaMetadata(
            new MediaMetadata.Builder()
                .setTitle(j.optString("title", "Zen"))
                .setArtist("Zen · " + j.optString("sub"))
                .setArtworkUri(ArtProvider.uriFor(j.optString("art")))
                .setIsPlayable(true)
                .setIsBrowsable(false)
                .setMediaType(1)
                .setExtras(bundle)
                .build())
        .setUri(j.optString("url"))
        .build();
  }

  private boolean isPlayable(JSONObject jSONObject) {
    String strOptString = jSONObject.optString("t");
    if ("song".equals(strOptString)) {
      return track(jSONObject.optString("id")) != null;
    }
    if ("station".equals(strOptString) || "episode".equals(strOptString) || "zen".equals(strOptString)) {
      return !jSONObject.optString("url").isEmpty();
    }
    return false;
  }

  private static String keyOf(JSONObject jSONObject, int i) {
    return "song".equals(jSONObject.optString("t"))
        ? jSONObject.optString("id", String.valueOf(i))
        : jSONObject.optString("k", String.valueOf(i));
  }

  MediaItem playable(String str, int i, JSONObject jSONObject, JSONObject jSONObject2)
      throws JSONException {
    String strOptString = jSONObject.optString("t");
    String str2 = str + "|" + i + "|" + keyOf(jSONObject, i);
    if ("song".equals(strOptString)) {
      return songItem(str2, jSONObject);
    }
    if ("zen".equals(strOptString)) {
      return zenPlayable(str2, jSONObject);
    }
    boolean zEquals = "episode".equals(strOptString);
    String strOptString2 = jSONObject.optString("url");
    Bundle bundle = new Bundle();
    bundle.putBoolean("amplify.live", !zEquals);
    if (!zEquals && !jSONObject.optString("place").isEmpty()) {
      bundle.putString("amplify.place", jSONObject.optString("place"));
    }
    bundle.putString("amplify.item", historyEntry(jSONObject).toString());
    if (zEquals) {
      bundle.putString("amplify.guid", jSONObject.optString("guid"));
      JSONObject jSONObjectOptJSONObject = jSONObject.optJSONObject("rec");
      if (jSONObjectOptJSONObject != null) {
        bundle.putString("amplify.record", jSONObjectOptJSONObject.toString());
      }
      double dOptDouble = jSONObject.optDouble("pos", 0.0d);
      double dOptDouble2 = jSONObject.optDouble("dur", 0.0d);
      if (jSONObject2 != null) {
        dOptDouble = jSONObject2.optDouble("positionSec", dOptDouble);
        dOptDouble2 = jSONObject2.optDouble("durationSec", dOptDouble2);
      }
      if (jSONObject.optBoolean("done")) {
        bundle.putInt("android.media.extra.PLAYBACK_STATUS", 2);
      } else if (dOptDouble > 5.0d && dOptDouble2 > 0.0d) {
        bundle.putInt("android.media.extra.PLAYBACK_STATUS", 1);
        bundle.putDouble(
            "androidx.media.MediaItem.Extras.COMPLETION_PERCENTAGE",
            Math.min(1.0d, dOptDouble / dOptDouble2));
      } else {
        bundle.putInt("android.media.extra.PLAYBACK_STATUS", 0);
      }
    }
    String strOptString3 = jSONObject.optString("g");
    if (!strOptString3.isEmpty()) {
      bundle.putString("android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT", strOptString3);
    }
    MediaItem.Builder uri =
        new MediaItem.Builder()
            .setMediaId(str2)
            .setMediaMetadata(
                new MediaMetadata.Builder()
                    .setTitle(jSONObject.optString("title", zEquals ? "Episode" : "Station"))
                    .setArtist(emptyToNull(jSONObject.optString("sub")))
                    .setStation(zEquals ? null : jSONObject.optString("title"))
                    .setArtworkUri(
                        ArtProvider.uriFor(
                            zEquals ? jSONObject.optString("art") : stationArtFor(jSONObject)))
                    .setIsPlayable(true)
                    .setIsBrowsable(false)
                    .setMediaType(Integer.valueOf(zEquals ? 3 : 4))
                    .setExtras(bundle)
                    .build())
            .setUri(strOptString2);
    if (strOptString2.toLowerCase(Locale.ROOT).contains(".m3u8")) {
      uri.setMimeType("application/x-mpegURL");
    }
    return uri.build();
  }

  List<MediaItem> pageQueueItems(JSONArray jSONArray) throws JSONException {
    MediaItem mediaItemPlayable;
    ArrayList arrayList = new ArrayList();
    int i = 0;
    while (i < jSONArray.length()) {
      JSONObject jSONObjectOptJSONObject = jSONArray.optJSONObject(i);
      if (jSONObjectOptJSONObject == null) {
        jSONObjectOptJSONObject = new JSONObject();
      }
      String strOptString = jSONObjectOptJSONObject.optString("t");
      int i2 = i + 1;
      String str = "pageq|" + i2 + "|" + keyOf(jSONObjectOptJSONObject, i);
      if ("song".equals(strOptString) && track(jSONObjectOptJSONObject.optString("id")) != null) {
        mediaItemPlayable = songItem(str, jSONObjectOptJSONObject);
      } else if (("station".equals(strOptString) || "episode".equals(strOptString))
          && !jSONObjectOptJSONObject.optString("url").isEmpty()) {
        mediaItemPlayable = playable("pageq", i2, jSONObjectOptJSONObject, null);
      } else {
        mediaItemPlayable =
            new MediaItem.Builder()
                .setMediaId(str)
                .setMediaMetadata(
                    new MediaMetadata.Builder()
                        .setTitle(jSONObjectOptJSONObject.optString("title", ""))
                        .setArtist(emptyToNull(jSONObjectOptJSONObject.optString("sub")))
                        .setArtworkUri(ArtProvider.uriFor(jSONObjectOptJSONObject.optString("art")))
                        .setIsPlayable(true)
                        .setIsBrowsable(false)
                        .build())
                .build();
      }
      arrayList.add(mediaItemPlayable);
      i = i2;
    }
    return arrayList;
  }

  private MediaItem songItem(String str, JSONObject jSONObject) throws JSONException {
    JSONObject jSONObjectTrack = track(jSONObject.optString("id"));
    if (jSONObjectTrack == null) {
      jSONObjectTrack = new JSONObject();
    }
    Bundle bundle = new Bundle();
    bundle.putBoolean("amplify.live", false);
    bundle.putString("amplify.item", historyEntry(jSONObject).toString());
    String strOptString = jSONObject.optString("g");
    if (!strOptString.isEmpty()) {
      bundle.putString("android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT", strOptString);
    }
    MediaMetadata.Builder extras =
        new MediaMetadata.Builder()
            .setTitle(jSONObjectTrack.optString("title", "Song"))
            .setArtist(emptyToNull(jSONObjectTrack.optString("artist")))
            .setAlbumTitle(emptyToNull(jSONObjectTrack.optString("album")))
            .setGenre(emptyToNull(jSONObjectTrack.optString("genre")))
            .setArtworkUri(ArtProvider.uriFor(jSONObjectTrack.optString("art")))
            .setIsPlayable(true)
            .setIsBrowsable(false)
            .setMediaType(1)
            .setExtras(bundle);
    double dOptDouble = jSONObjectTrack.optDouble("dur", 0.0d);
    if (dOptDouble > 0.0d) {
      extras.setDurationMs(Long.valueOf((long) (dOptDouble * 1000.0d)));
    }
    return new MediaItem.Builder()
        .setMediaId(str)
        .setMediaMetadata(extras.build())
        .setUri(jSONObjectTrack.optString("uri"))
        .build();
  }

  private static JSONObject historyEntry(JSONObject jSONObject) throws JSONException {
    JSONObject jSONObject2 = new JSONObject();
    if ("song".equals(jSONObject.optString("t"))) {
      jSONObject2.put("t", "song");
      jSONObject2.put("id", jSONObject.optString("id"));
      return jSONObject2;
    }
    if ("episode".equals(jSONObject.optString("t"))) {
      jSONObject2.put("t", "episode");
      jSONObject2.put("guid", jSONObject.optString("guid"));
      jSONObject2.put("title", jSONObject.optString("title"));
      jSONObject2.put("sub", jSONObject.optString("sub"));
      jSONObject2.put("art", jSONObject.optString("art"));
      jSONObject2.put("url", jSONObject.optString("url"));
      JSONObject jSONObjectOptJSONObject = jSONObject.optJSONObject("rec");
      if (jSONObjectOptJSONObject != null) {
        jSONObject2.put("rec", jSONObjectOptJSONObject);
        return jSONObject2;
      }
    } else {
      jSONObject2.put("t", "station");
      jSONObject2.put("k", jSONObject.optString("k"));
      jSONObject2.put("title", jSONObject.optString("title"));
      jSONObject2.put("place", jSONObject.optString("place"));
      jSONObject2.put("url", jSONObject.optString("url"));
      jSONObject2.put("art", jSONObject.optString("art"));
    }
    return jSONObject2;
  }

  private MediaItem showFolder(JSONObject jSONObject, String str) {
    return folder(
        "show:" + jSONObject.optString("cid"),
        jSONObject.optString("title", "Podcast"),
        emptyToNull(jSONObject.optString("sub")),
        ArtProvider.uriFor(jSONObject.optString("art")),
        str);
  }

  private MediaItem artistFolder(String str, String str2, String str3) {
    return artistFolder(str, str2, str3, null);
  }

  private MediaItem artistFolder(String str, String str2, String str3, String str4) {
    JSONObject jSONObject;
    synchronized (this) {
      jSONObject = this.artistsByKey.get(str);
    }
    if (jSONObject != null) {
      str2 = jSONObject.optString("name", str2);
    }
    Uri uriUriFor = ArtProvider.uriFor(str4);
    if (uriUriFor == null && jSONObject != null) {
      uriUriFor = ArtProvider.uriFor(jSONObject.optString("art"));
    }
    String str5 = "artist:" + enc(str);
    if (str2.isEmpty()) {
      str2 = "Artist";
    }
    return folder(str5, str2, null, uriUriFor, str3);
  }

  private MediaItem albumFolder(String str, String str2, String str3) {
    JSONObject jSONObject;
    synchronized (this) {
      jSONObject = this.albumsByKey.get(str);
    }
    String strEmptyToNull = jSONObject == null ? null : emptyToNull(jSONObject.optString("artist"));
    Uri uriUriFor = jSONObject != null ? ArtProvider.uriFor(jSONObject.optString("art")) : null;
    String str4 = "album:" + enc(str);
    if (str2.isEmpty()) {
      str2 = "Album";
    }
    return folder(str4, str2, strEmptyToNull, uriUriFor, str3);
  }

  private static MediaItem folder(String str, String str2, String str3, Uri uri, String str4) {
    MediaMetadata.Builder mediaType =
        new MediaMetadata.Builder()
            .setTitle(str2)
            .setArtist(str3)
            .setArtworkUri(uri)
            .setIsBrowsable(true)
            .setIsPlayable(false)
            .setMediaType(20);
    if (str4 != null) {
      Bundle bundle = new Bundle();
      bundle.putString("android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT", str4);
      mediaType.setExtras(bundle);
    }
    return new MediaItem.Builder().setMediaId(str).setMediaMetadata(mediaType.build()).build();
  }

  private static MediaItem message(String str) {
    MediaMetadata mediaMetadataBuild =
        new MediaMetadata.Builder()
            .setTitle(str)
            .setIsBrowsable(false)
            .setIsPlayable(false)
            .build();
    MediaItem.Builder builder = new MediaItem.Builder();
    StringBuilder sb = new StringBuilder("msg:");
    int i = messageSeq;
    messageSeq = i + 1;
    return builder.setMediaId(sb.append(i).toString()).setMediaMetadata(mediaMetadataBuild).build();
  }

  private Uri iconUri(String str) {
    String str2 = ICONS.get(str);
    if (str2 == null) {
      return null;
    }
    return Uri.parse("android.resource://" + this.ctx.getPackageName() + "/drawable/" + str2);
  }

  static String[] parsePlayableId(String str) {
    if (str == null) {
      return null;
    }
    String[] strArrSplit = str.split("\\|", 3);
    if (strArrSplit.length == 3) {
      return strArrSplit;
    }
    return null;
  }

  static final String SHUFFLE_PREFIX = "shuffle:";
  /** Build 231: the day's lists, ids as on the phone ("mix:dm1".."mix:dm5", "mix:discover", "mix:again"). */
  static final String MIX_PREFIX = "mix:";
  /** Build 772: artist radios are mixes whose id starts with this. */
  static final String RADIO_MIX_PREFIX = "mix:radio:";

  private synchronized boolean hasRadios() {
    for (JSONObject mix : arrayOf(this.catalog, "mixes")) {
      if (mix.optString("id").startsWith(RADIO_MIX_PREFIX)) return true;
    }
    return false;
  }
  static final String RADIO_PREFIX = "artistradio:";

  /** An artist's songs only (no stations), for their Radio. */
  private synchronized List<JSONObject> artistRadioSongs(String key) {
    ArrayList<JSONObject> out = new ArrayList<>();
    JSONObject artist = this.artistsByKey.get(key);
    if (artist == null) {
      return out;
    }
    // Just this artist's own songs (build 151): their albums can be compilations with others.
    JSONArray ids = artist.optJSONArray("radio");
    if (ids != null) {
      for (int i = 0; i < ids.length(); i++) {
        out.add(songRef(ids.optString(i), null));
      }
      return out;
    }
    JSONArray albums = artist.optJSONArray("albums");
    if (albums != null) {
      for (int i = 0; i < albums.length(); i++) {
        out.addAll(albumItems(albums.optString(i)));
      }
    }
    return out;
  }

  /**
   * An artist's Radio row (build 150): plays all of the artist's songs in a random order, through
   * the same path as an album's Shuffle row.
   */
  private MediaItem radioItem(JSONObject e, String group) {
    String key = e.optString("key");
    // Build 227: a favourite playlist uses the same row, shuffling the playlist ("pl:<id>").
    String plid = e.optString("plid", "");
    // Build 235: a favourite custom station ("fy:<id>"), its stations in a random order.
    String fyid = e.optString("fyid", "");
    Uri art = ArtProvider.uriFor(e.optString("art"));
    if (art == null && plid.isEmpty() && fyid.isEmpty()) {
      JSONObject artist;
      synchronized (this) {
        artist = this.artistsByKey.get(key);
      }
      if (artist != null) {
        art = ArtProvider.uriFor(artist.optString("art"));
      }
    }
    MediaMetadata.Builder md =
        new MediaMetadata.Builder()
            .setTitle(e.optString("title", "Radio"))
            .setArtist(!fyid.isEmpty() ? "Custom Station" : plid.isEmpty() ? "Artist Radio" : "Playlist")
            .setArtworkUri(art)
            .setIsPlayable(true)
            .setIsBrowsable(false)
            .setMediaType(MediaMetadata.MEDIA_TYPE_RADIO_STATION);
    if (group != null) {
      Bundle bundle = new Bundle();
      bundle.putString("android.media.browse.CONTENT_STYLE_GROUP_TITLE_HINT", group);
      md.setExtras(bundle);
    }
    return new MediaItem.Builder()
        .setMediaId(!fyid.isEmpty() ? SHUFFLE_PREFIX + "fy:" + fyid
            : plid.isEmpty() ? SHUFFLE_PREFIX + RADIO_PREFIX + enc(key) : SHUFFLE_PREFIX + "pl:" + enc(plid))
        .setMediaMetadata(md.build())
        .build();
  }

  /** The Shuffle row at the top of an album or playlist in the car. */
  private MediaItem shuffleItem(String listId) {
    MediaMetadata md =
        new MediaMetadata.Builder()
            .setTitle("Shuffle")
            .setArtworkUri(
                Uri.parse(
                    "android.resource://" + this.ctx.getPackageName() + "/drawable/ic_car_shuffle"))
            .setIsPlayable(true)
            .setIsBrowsable(false)
            .setMediaType(MediaMetadata.MEDIA_TYPE_MIXED)
            .build();
    return new MediaItem.Builder().setMediaId(SHUFFLE_PREFIX + listId).setMediaMetadata(md).build();
  }

  /** Every playable item of the list, in a random order (at most 500), starting at the first. */
  Queue shuffleQueue(String listId) throws JSONException {
    List<JSONObject> items = listItems(listId);
    ArrayList<Integer> idx = new ArrayList<>();
    for (int k = 0; k < items.size(); k++) {
      if (isPlayable(items.get(k))) idx.add(k);
    }
    if (idx.isEmpty()) return null;
    Collections.shuffle(idx);
    if (idx.size() > 500) idx = new ArrayList<>(idx.subList(0, 500));
    ArrayList<MediaItem> out = new ArrayList<>();
    for (int k : idx) {
      JSONObject it = items.get(k);
      MediaItem m = playable(listId, k, it, null);
      if ("station".equals(it.optString("t"))) m = resolvePlaylist(m);
      out.add(m);
    }
    return new Queue(out, 0, 0L);
  }

  Queue queueFor(String str) throws JSONException {
    if (str != null && str.startsWith(SHUFFLE_PREFIX)) {
      return shuffleQueue(str.substring(SHUFFLE_PREFIX.length()));
    }
    int i;
    int i2;
    JSONObject jSONObjectOptJSONObject;
    List<JSONObject> list;
    JSONObject jSONObject;
    double dOptDouble;
    boolean z;
    boolean zOptBoolean;
    CarLibrary carLibrary = this;
    String[] playableId = parsePlayableId(str);
    if (playableId == null) {
      return null;
    }
    String str2 = playableId[0];
    try {
      i = Integer.parseInt(playableId[1]);
    } catch (NumberFormatException unused) {
      i = 0;
    }
    String str3 = playableId[2];
    List<JSONObject> listListItems = carLibrary.listItems(str2);
    String strOptString =
        (!str2.startsWith("search:") || i < 0 || i >= listListItems.size())
            ? null
            : listListItems.get(i).optString("t");
    ArrayList arrayList = new ArrayList();
    int size = -1;
    int size2 = -1;
    for (int i3 = 0; i3 < listListItems.size(); i3++) {
      JSONObject jSONObject2 = listListItems.get(i3);
      if (carLibrary.isPlayable(jSONObject2)
          && (strOptString == null || strOptString.equals(jSONObject2.optString("t")))) {
        if (i3 == i) {
          size = arrayList.size();
        }
        if (size2 < 0 && keyOf(jSONObject2, i3).equals(str3) && (i3 == i || size < 0)) {
          size2 = arrayList.size();
        }
        arrayList.add(Integer.valueOf(i3));
      }
    }
    if (arrayList.isEmpty()) {
      return null;
    }
    if (size >= 0
        && keyOf(
                listListItems.get(((Integer) arrayList.get(size)).intValue()),
                ((Integer) arrayList.get(size)).intValue())
            .equals(str3)) {
      size2 = size;
    }
    if (size2 < 0) {
      if (size < 0) {
        size = 0;
      }
      size2 = size;
    }
    int iMax = Math.max(0, size2 - 50);
    int iMin = Math.min(arrayList.size(), size2 + 251);
    JSONObject all = CarProgress.readAll(carLibrary.ctx);
    ArrayList arrayList2 = new ArrayList();
    ArrayList arrayList3 = new ArrayList();
    int i4 = iMax;
    while (i4 < iMin) {
      int iIntValue = ((Integer) arrayList.get(i4)).intValue();
      JSONObject jSONObject3 = listListItems.get(iIntValue);
      String strOptString2 = jSONObject3.optString("t");
      if ("episode".equals(strOptString2)) {
        i2 = iMax;
        jSONObjectOptJSONObject = all.optJSONObject(jSONObject3.optString("guid"));
      } else {
        i2 = iMax;
        jSONObjectOptJSONObject = null;
      }
      MediaItem mediaItemPlayable =
          carLibrary.playable(str2, iIntValue, jSONObject3, jSONObjectOptJSONObject);
      if ("station".equals(strOptString2)) {
        mediaItemPlayable = resolvePlaylist(mediaItemPlayable);
      }
      arrayList2.add(mediaItemPlayable);
      String str4 = str2;
      int i5 = iMin;
      if (jSONObjectOptJSONObject != null) {
        list = listListItems;
        jSONObject = all;
        dOptDouble =
            jSONObjectOptJSONObject.optDouble("positionSec", jSONObject3.optDouble("pos", 0.0d));
      } else {
        list = listListItems;
        jSONObject = all;
        dOptDouble = jSONObject3.optDouble("pos", 0.0d);
      }
      if (jSONObjectOptJSONObject != null) {
        z = false;
        zOptBoolean = jSONObjectOptJSONObject.optBoolean("completed", false);
      } else {
        z = false;
        zOptBoolean = jSONObject3.optBoolean("done", false);
      }
      arrayList3.add(
          Long.valueOf(
              (!"episode".equals(strOptString2) || dOptDouble <= 5.0d || zOptBoolean)
                  ? 0L
                  : (long) (dOptDouble * 1000.0d)));
      i4++;
      str2 = str4;
      iMin = i5;
      iMax = i2;
      listListItems = list;
      all = jSONObject;
      carLibrary = this;
    }
    int i6 = size2 - iMax;
    return new Queue(arrayList2, i6, ((Long) arrayList3.get(i6)).longValue());
  }

  Queue resumeQueue(String str, JSONObject jSONObject) throws JSONException {
    Queue queueQueueFor;
    if (str != null
        && !str.isEmpty()
        && !str.startsWith("voice:")
        && (queueQueueFor = queueFor(str)) != null) {
      return queueQueueFor;
    }
    if (jSONObject == null) {
      return null;
    }
    ArrayList arrayList = new ArrayList();
    arrayList.add(jSONObject);
    this.adhoc.put("resume", arrayList);
    if (isPlayable(jSONObject)) {
      return queueFor("resume|0|" + keyOf(jSONObject, 0));
    }
    return null;
  }

  Queue resumeList(JSONArray jSONArray, int i) throws JSONException {
    if (jSONArray == null || i < 0 || i >= jSONArray.length()) {
      return null;
    }
    ArrayList arrayList = new ArrayList();
    for (int i2 = 0; i2 < jSONArray.length(); i2++) {
      JSONObject jSONObjectOptJSONObject = jSONArray.optJSONObject(i2);
      if (jSONObjectOptJSONObject == null) {
        jSONObjectOptJSONObject = new JSONObject();
      }
      arrayList.add(jSONObjectOptJSONObject);
    }
    JSONObject jSONObject = (JSONObject) arrayList.get(i);
    if (!isPlayable(jSONObject)) {
      return null;
    }
    this.adhoc.put("resume", arrayList);
    return queueFor("resume|" + i + "|" + keyOf(jSONObject, i));
  }

  static boolean sameEntry(JSONObject jSONObject, JSONObject jSONObject2) {
    if (jSONObject == null || jSONObject2 == null) {
      return false;
    }
    String strOptString = jSONObject.optString("t");
    if (!strOptString.equals(jSONObject2.optString("t"))) {
      return false;
    }
    if ("song".equals(strOptString)) {
      return jSONObject.optString("id").equals(jSONObject2.optString("id"))
          && !jSONObject.optString("id").isEmpty();
    }
    if ("episode".equals(strOptString) && !jSONObject.optString("guid").isEmpty()) {
      return jSONObject.optString("guid").equals(jSONObject2.optString("guid"));
    }
    String strOptString2 = jSONObject.optString("k");
    String strOptString3 = jSONObject2.optString("k");
    if (strOptString2.isEmpty() && strOptString3.isEmpty()) {
      return jSONObject.optString("url").equals(jSONObject2.optString("url"))
          && !jSONObject.optString("url").isEmpty();
    }
    return strOptString2.equals(strOptString3);
  }

  private Queue playList(String str, List<JSONObject> list) throws JSONException {
    if (list != null && !list.isEmpty()) {
      this.adhoc.put(str, list);
      for (int i = 0; i < list.size(); i++) {
        JSONObject jSONObject = list.get(i);
        if (isPlayable(jSONObject)) {
          return queueFor(str + "|" + i + "|" + keyOf(jSONObject, i));
        }
      }
    }
    return null;
  }

  static final class Queue {
    final List<MediaItem> items;
    final int startIndex;
    final long startPositionMs;

    Queue(List<MediaItem> list, int i, long j) {
      this.items = list;
      this.startIndex = i;
      this.startPositionMs = j;
    }
  }

  /** A .pls/.m3u station link is a small text file naming the real stream; ExoPlayer needs that. */
  private static MediaItem resolvePlaylist(MediaItem m) {
    if (m.localConfiguration == null) return m;
    String url = m.localConfiguration.uri.toString();
    String path = m.localConfiguration.uri.getPath();
    String lp = path == null ? "" : path.toLowerCase(Locale.ROOT);
    if (!lp.endsWith(".pls") && !lp.endsWith(".m3u")) return m;
    try {
      String body = httpGet(url, 64 * 1024);
      for (String line : body.split("\\r?\\n")) {
        String l = line.trim();
        int eq = l.indexOf('=');
        if (l.toLowerCase(Locale.ROOT).startsWith("file") && eq > 0) l = l.substring(eq + 1).trim();
        if (l.startsWith("http://") || l.startsWith("https://")) {
          return m.buildUpon().setUri(l).build();
        }
      }
    } catch (Exception ignored) {
      // Try the link as it is.
    }
    return m;
  }

  static String searchNode(String str) {
    return "search:" + enc(str.trim());
  }

  List<JSONObject> search(String str) throws JSONException {
    int i;
    String strSearchNode = searchNode(str);
    List<JSONObject> list = this.adhoc.get(strSearchNode);
    if (list != null) {
      return list;
    }
    String[] strArrWords = words(str);
    ArrayList arrayList = new ArrayList();
    if (strArrWords.length == 0) {
      return arrayList;
    }
    synchronized (this) {
      // Artists and albums come first: a search is usually for who or what record, and
      // the songs that match follow them.
      int i4 = 0;
      for (JSONObject jSONObject : arrayOf(this.library, "artists")) {
        if (i4 >= 10) {
          break;
        }
        if (matchesAll(jSONObject.optString("name"), strArrWords)) {
          arrayList.add(
              ref("artist", jSONObject.optString("key"), jSONObject.optString("name"), "Artists"));
          i4++;
        }
      }
      int i5 = 0;
      for (JSONObject jSONObject2 : arrayOf(this.library, "albums")) {
        if (i5 >= 10) {
          break;
        }
        if (matchesAll(
            jSONObject2.optString("title") + " " + jSONObject2.optString("artist"), strArrWords)) {
          arrayList.add(
              ref("album", jSONObject2.optString("key"), jSONObject2.optString("title"), "Albums"));
          i5++;
        }
      }
      JSONArray jSONArrayOptJSONArray = this.library.optJSONArray("songs");
      i = 0;
      if (jSONArrayOptJSONArray != null) {
        int i2 = 0;
        for (int i3 = 0; i3 < jSONArrayOptJSONArray.length() && i2 < 25; i3++) {
          JSONObject jSONObjectOptJSONObject =
              this.tracks.optJSONObject(jSONArrayOptJSONArray.optString(i3));
          if (jSONObjectOptJSONObject != null
              && matchesAll(
                  jSONObjectOptJSONObject.optString("title")
                      + " "
                      + jSONObjectOptJSONObject.optString("artist")
                      + " "
                      + jSONObjectOptJSONObject.optString("album"),
                  strArrWords)) {
            arrayList.add(songRef(jSONArrayOptJSONArray.optString(i3), "Songs"));
            i2++;
          }
        }
      }
    }
    HashSet hashSet = new HashSet();
    int i6 = 0;
    for (JSONObject jSONObject3 : knownStations()) {
      if (i6 >= 15) {
        break;
      }
      if (matchesAll(
              jSONObject3.optString("title") + " " + jSONObject3.optString("sub"), strArrWords)
          && hashSet.add(stationId(jSONObject3))) {
        arrayList.add(withGroup(jSONObject3, "Stations"));
        i6++;
      }
    }
    if (i6 < 15) {
      for (JSONObject jSONObject4 : stationSearch("name", str.trim(), 20)) {
        if (i6 >= 15) {
          break;
        }
        if (hashSet.add(stationId(jSONObject4))) {
          arrayList.add(withGroup(jSONObject4, "Stations"));
          i6++;
        }
      }
    }
    synchronized (this) {
      JSONObject jSONObjectOptJSONObject2 = this.catalog.optJSONObject("lists");
      HashSet hashSet2 = new HashSet();
      String[] strArr = {"favorites", "continue", "podLatest"};
      int i7 = 0;
      for (int i8 = 0; i8 < 3; i8++) {
        for (JSONObject jSONObject5 : arrayOf(jSONObjectOptJSONObject2, strArr[i8])) {
          if (i7 >= 10) {
            break;
          }
          if ("episode".equals(jSONObject5.optString("t"))
              && matchesAll(
                  jSONObject5.optString("title") + " " + jSONObject5.optString("sub"), strArrWords)
              && hashSet2.add(jSONObject5.optString("guid"))) {
            arrayList.add(withGroup(jSONObject5, "Episodes"));
            i7++;
          }
        }
      }
    }
    HashSet hashSet3 = new HashSet();
    synchronized (this) {
      for (JSONObject jSONObject6 : arrayOf(this.catalog.optJSONObject("lists"), "shows")) {
        if (i >= 8) {
          break;
        }
        if (matchesAll(
                jSONObject6.optString("title") + " " + jSONObject6.optString("sub"), strArrWords)
            && hashSet3.add(jSONObject6.optString("cid"))) {
          arrayList.add(withGroup(jSONObject6, "Podcasts"));
          i++;
        }
      }
    }
    if (i < 8) {
      for (JSONObject jSONObject7 : podcastSearch(str.trim())) {
        if (i >= 8) {
          break;
        }
        if (hashSet3.add(jSONObject7.optString("cid"))) {
          arrayList.add(withGroup(jSONObject7, "Podcasts"));
          i++;
        }
      }
    }
    this.adhoc.put(strSearchNode, arrayList);
    return arrayList;
  }

  List<MediaItem> searchItems(String str) throws JSONException {
    String strSearchNode = searchNode(str);
    List<JSONObject> listSearch = search(str);
    ArrayList arrayList = new ArrayList();
    for (int i = 0; i < listSearch.size(); i++) {
      MediaItem browseItem = toBrowseItem(strSearchNode, i, listSearch.get(i));
      if (browseItem != null) {
        arrayList.add(browseItem);
      }
    }
    return arrayList;
  }

  private static JSONObject ref(String str, String str2, String str3, String str4) {
    JSONObject jSONObject = new JSONObject();
    try {
      jSONObject.put("t", str);
      jSONObject.put("key", str2);
      jSONObject.put("title", str3);
      jSONObject.put("g", str4);
    } catch (Exception unused) {
    }
    return jSONObject;
  }

  private static String stationId(JSONObject jSONObject) {
    String strOptString = jSONObject.optString("k");
    return strOptString.isEmpty() ? jSONObject.optString("url") : strOptString;
  }

  private synchronized List<JSONObject> knownStations() {
    ArrayList arrayList = new ArrayList();
    JSONObject jSONObjectOptJSONObject = this.catalog.optJSONObject("lists");
    if (jSONObjectOptJSONObject == null) {
      return arrayList;
    }
    ArrayList arrayList2 = new ArrayList();
    arrayList2.add("favorites");
    arrayList2.add("recentStations");
    Iterator<String> itKeys = jSONObjectOptJSONObject.keys();
    while (itKeys.hasNext()) {
      String next = itKeys.next();
      if (next.startsWith("pl:") || next.startsWith("fy:")) {
        arrayList2.add(next);
      }
    }
    arrayList2.add("topStations");
    arrayList2.add("nearMe");
    Iterator it = arrayList2.iterator();
    while (it.hasNext()) {
      for (JSONObject jSONObject : arrayOf(jSONObjectOptJSONObject, (String) it.next())) {
        if ("station".equals(jSONObject.optString("t")) && !jSONObject.optString("url").isEmpty()) {
          arrayList.add(jSONObject);
        }
      }
    }
    return arrayList;
  }

  Queue voice(String str, Bundle bundle) throws Exception {
    Queue queuePlayList;
    String strTrim = str == null ? "" : str.trim();
    String string = bundle == null ? null : bundle.getString("android.intent.extra.focus");
    String strExtra = extra(bundle, "android.intent.extra.artist");
    String strExtra2 = extra(bundle, "android.intent.extra.album");
    String strExtra3 = extra(bundle, "android.intent.extra.title");
    String strExtra4 = extra(bundle, "android.intent.extra.genre");
    String strExtra5 = extra(bundle, "android.intent.extra.playlist");
    String str2 = "voice:" + enc(strTrim.isEmpty() ? "*" : strTrim);
    rememberSearch(
        strTrim.isEmpty()
            ? firstNonNull(strExtra3, strExtra2, strExtra, strExtra4, strExtra5, "")
            : strTrim);
    if (strTrim.isEmpty()
        && strExtra == null
        && strExtra2 == null
        && strExtra3 == null
        && strExtra4 == null) {
      Queue queuePlayList2 = playList(str2, listItems("home:favorites"));
      if (queuePlayList2 == null) {
        queuePlayList2 = playList(str2, listItems("st:recent"));
      }
      return queuePlayList2 == null ? playList(str2, listItems("lib:songs")) : queuePlayList2;
    }
    if (string == null) {
      string = "";
    }
    if (string.endsWith("/artist")
        || (strExtra != null && strExtra2 == null && strExtra3 == null)) {
      Queue queuePlayArtist = playArtist(str2, strExtra != null ? strExtra : strTrim);
      if (queuePlayArtist != null) {
        return queuePlayArtist;
      }
    }
    if (string.endsWith("/album") || (strExtra2 != null && strExtra3 == null)) {
      Queue queuePlayAlbum = playAlbum(str2, strExtra2 != null ? strExtra2 : strTrim, strExtra);
      if (queuePlayAlbum != null) {
        return queuePlayAlbum;
      }
    }
    if (string.endsWith("/genre") || strExtra4 != null) {
      Queue queuePlayList3 =
          playList(str2, genreItems(matchGenre(strExtra4 != null ? strExtra4 : strTrim)));
      if (queuePlayList3 != null) {
        return queuePlayList3;
      }
    }
    if (string.endsWith("/playlist") || strExtra5 != null) {
      Queue queuePlayPlaylist = playPlaylist(str2, strExtra5 != null ? strExtra5 : strTrim);
      if (queuePlayPlaylist != null) {
        return queuePlayPlaylist;
      }
    }
    if (string.endsWith("/audio") || strExtra3 != null) {
      Queue queuePlayList4 =
          playList(str2, songsTitled(strExtra3 != null ? strExtra3 : strTrim, strExtra));
      if (queuePlayList4 != null) {
        return queuePlayList4;
      }
    }
    if (strTrim.isEmpty()) {
      strTrim = firstNonNull(strExtra3, strExtra2, strExtra, strExtra4, strExtra5, "");
    }
    if (strTrim.isEmpty()) {
      return null;
    }
    String strStripSuffix = stripSuffix(strTrim);
    Queue queuePlayArtist2 = playArtist(str2, strTrim);
    if (queuePlayArtist2 != null) {
      return queuePlayArtist2;
    }
    Queue queuePlayAlbum2 = playAlbum(str2, strTrim, null);
    if (queuePlayAlbum2 != null) {
      return queuePlayAlbum2;
    }
    Queue queuePlayList5 = playList(str2, songsTitled(strTrim, null));
    if (queuePlayList5 != null) {
      return queuePlayList5;
    }
    String strMatchGenre = matchGenre(strStripSuffix);
    if (strMatchGenre != null
        && (queuePlayList = playList(str2, genreItems(strMatchGenre))) != null) {
      return queuePlayList;
    }
    Queue queuePlayPlaylist2 = playPlaylist(str2, strTrim);
    if (queuePlayPlaylist2 != null) {
      return queuePlayPlaylist2;
    }
    Queue queuePlayList6 = playList(str2, stationsNamed(strStripSuffix));
    if (queuePlayList6 != null) {
      return queuePlayList6;
    }
    Queue queuePlayShow = playShow(str2, strTrim);
    if (queuePlayShow != null) {
      return queuePlayShow;
    }
    String[] strArrWords = words(strTrim);
    ArrayList arrayList = new ArrayList();
    synchronized (this) {
      JSONArray jSONArrayOptJSONArray = this.library.optJSONArray("songs");
      if (jSONArrayOptJSONArray != null) {
        for (int i = 0; i < jSONArrayOptJSONArray.length() && arrayList.size() < 100; i++) {
          JSONObject jSONObjectOptJSONObject =
              this.tracks.optJSONObject(jSONArrayOptJSONArray.optString(i));
          if (jSONObjectOptJSONObject != null
              && matchesAll(
                  jSONObjectOptJSONObject.optString("title")
                      + " "
                      + jSONObjectOptJSONObject.optString("artist")
                      + " "
                      + jSONObjectOptJSONObject.optString("album"),
                  strArrWords)) {
            arrayList.add(songRef(jSONArrayOptJSONArray.optString(i), null));
          }
        }
      }
    }
    Queue queuePlayList7 = playList(str2, arrayList);
    return queuePlayList7 != null
        ? queuePlayList7
        : playList(str2, stationSearch("name", strStripSuffix, 20));
  }

  private Queue playArtist(String str, String str2) throws JSONException {
    String strReplace = norm(str2).replace(" ", "");
    String strReplace2 = norm(str2).replaceFirst("^the ", "").replace(" ", "");
    synchronized (this) {
      String[] strArr = {strReplace, strReplace2};
      for (int i = 0; i < 2; i++) {
        String str3 = strArr[i];
        if (!str3.isEmpty() && this.artistsByKey.containsKey(str3)) {
          return playList(str, artistSongs(str3));
        }
      }
      return null;
    }
  }

  private Queue playAlbum(String str, String str2, String str3) throws JSONException {
    JSONObject next;
    String strNorm = norm(str2);
    String strNorm2 = str3 == null ? null : norm(str3);
    synchronized (this) {
      Iterator<JSONObject> it = arrayOf(this.library, "albums").iterator();
      while (true) {
        if (!it.hasNext()) {
          next = null;
          break;
        }
        next = it.next();
        if (norm(next.optString("title")).equals(strNorm)
            && (strNorm2 == null || norm(next.optString("artist")).contains(strNorm2))) {
          break;
        }
      }
    }
    if (next == null) {
      return null;
    }
    return playList(str, albumItems(next.optString("key")));
  }

  private Queue playPlaylist(String str, String str2) throws JSONException {
    JSONObject next;
    String strNorm = norm(str2.replaceAll("(?i)\\s*playlist$", ""));
    synchronized (this) {
      Iterator<JSONObject> it = arrayOf(this.catalog, "playlists").iterator();
      while (true) {
        if (!it.hasNext()) {
          next = null;
          break;
        }
        next = it.next();
        if (norm(next.optString("label")).equals(strNorm)) {
          break;
        }
      }
    }
    if (next == null) {
      return null;
    }
    return playList(str, listItems("pl:" + enc(next.optString("id"))));
  }

  private Queue playShow(String str, String str2) throws JSONException {
    String strOptString;
    String[] strArrWords = words(str2.replaceAll("(?i)\\s*podcast$", ""));
    if (strArrWords.length == 0) {
      return null;
    }
    synchronized (this) {
      Iterator<JSONObject> it = arrayOf(this.catalog.optJSONObject("lists"), "shows").iterator();
      while (true) {
        if (!it.hasNext()) {
          strOptString = null;
          break;
        }
        JSONObject next = it.next();
        if (matchesAll(next.optString("title"), strArrWords)) {
          strOptString = next.optString("cid");
          break;
        }
      }
    }
    if (strOptString == null) {
      return null;
    }
    return playList(str, showEpisodes(strOptString));
  }

  private synchronized List<JSONObject> songsTitled(String str, String str2) {
    ArrayList arrayList = new ArrayList();
    String strNorm = norm(str);
    String strNorm2 = str2 == null ? null : norm(str2);
    if (strNorm.isEmpty()) {
      return arrayList;
    }
    JSONArray jSONArrayOptJSONArray = this.library.optJSONArray("songs");
    if (jSONArrayOptJSONArray == null) {
      return arrayList;
    }
    for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
      JSONObject jSONObjectOptJSONObject =
          this.tracks.optJSONObject(jSONArrayOptJSONArray.optString(i));
      if (jSONObjectOptJSONObject != null
          && norm(jSONObjectOptJSONObject.optString("title")).equals(strNorm)
          && (strNorm2 == null
              || norm(jSONObjectOptJSONObject.optString("artist")).contains(strNorm2))) {
        arrayList.add(songRef(jSONArrayOptJSONArray.optString(i), null));
      }
    }
    return arrayList;
  }

  private List<JSONObject> stationsNamed(String str) {
    String strNorm = norm(str);
    ArrayList arrayList = new ArrayList();
    ArrayList arrayList2 = new ArrayList();
    if (strNorm.isEmpty()) {
      return arrayList;
    }
    HashSet hashSet = new HashSet();
    String[] strArrWords = words(str);
    for (JSONObject jSONObject : knownStations()) {
      if (hashSet.add(stationId(jSONObject))) {
        if (norm(jSONObject.optString("title")).equals(strNorm)) {
          arrayList.add(jSONObject);
        } else if (matchesAll(jSONObject.optString("title"), strArrWords)) {
          arrayList2.add(jSONObject);
        }
      }
    }
    arrayList.addAll(arrayList2);
    return arrayList;
  }

  private synchronized String matchGenre(String str) {
    String strNorm = norm(str);
    if (strNorm.isEmpty()) {
      return null;
    }
    JSONArray jSONArrayOptJSONArray = this.catalog.optJSONArray("genres");
    if (jSONArrayOptJSONArray != null) {
      for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
        if (norm(jSONArrayOptJSONArray.optString(i)).equals(strNorm)) {
          return jSONArrayOptJSONArray.optString(i);
        }
      }
    }
    return null;
  }

  private static String stripSuffix(String str) {
    return str.replaceAll("(?i)\\s+(radio|station|stations|music|songs)$", "").trim();
  }

  private static String extra(Bundle bundle, String str) {
    if (bundle == null) {
      return null;
    }
    Object obj = bundle.get(str);
    String strTrim = obj == null ? null : String.valueOf(obj).trim();
    if (strTrim == null || strTrim.isEmpty()) {
      return null;
    }
    return strTrim;
  }

  private static String firstNonNull(String... strArr) {
    for (String str : strArr) {
      if (str != null) {
        return str;
      }
    }
    return "";
  }

  /**
   * Live radio-browser search, e.g. by="tag" (genres) or by="name". Tries each API host the page
   * uses, skips blacklisted stations and duplicate streams, caches results.
   */
  private List<JSONObject> stationSearch(String by, String term, int limit) throws JSONException {
    String cacheKey = by + ":" + term.toLowerCase(Locale.ROOT);
    CachedList cached = netCache.get(cacheKey);
    if (cached != null && cached.fresh()) return cached.items;
    List<String> hosts = new ArrayList<>();
    Set<String> blocked = new HashSet<>();
    synchronized (this) {
      JSONArray h = catalog.optJSONArray("apiHosts");
      if (h != null) for (int i = 0; i < h.length(); i++) hosts.add(h.optString(i));
      JSONArray b = catalog.optJSONArray("blacklist");
      if (b != null) for (int i = 0; i < b.length(); i++) blocked.add(b.optString(i));
    }
    if (hosts.isEmpty()) hosts.add("https://de1.api.radio-browser.info");
    for (String host : hosts) {
      try {
        String url =
            host
                + "/json/stations/search?"
                + ("tagExact".equals(by) ? "tagExact=true&tag" : by)
                + "="
                + URLEncoder.encode(term, "UTF-8")
                + "&limit="
                + limit
                + "&hidebroken=true&order=clickcount&reverse=true";
        JSONArray res = new JSONArray(httpGet(url, 2 * 1024 * 1024));
        List<JSONObject> out = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (int i = 0; i < res.length(); i++) {
          JSONObject s = res.optJSONObject(i);
          if (s == null) continue;
          String stream = s.optString("url_resolved", "");
          if (stream.isEmpty()) stream = s.optString("url", "");
          String id = s.optString("stationuuid", stream);
          if (stream.isEmpty() || blocked.contains(id) || blocked.contains(stream)) continue;
          if (!seen.add(stream)) continue;
          String[] tags = s.optString("tags", "").split(",");
          StringBuilder sub = new StringBuilder();
          for (int t = 0; t < tags.length && t < 3; t++) {
            if (tags[t].trim().isEmpty()) continue;
            if (sub.length() > 0) sub.append(", ");
            sub.append(tags[t].trim());
          }
          if (sub.length() == 0) {
            String country = s.optString("country", "");
            if (country.trim().equalsIgnoreCase("The United Arab Emirates"))
              country = "Amplify Radio";
            sub.append(country);
          }
          JSONObject e = new JSONObject();
          e.put("t", "station");
          e.put("k", id);
          e.put("title", s.optString("name", "Station").trim());
          e.put("sub", sub.toString());
          e.put("art", s.optString("favicon", ""));
          e.put("url", stream);
          out.add(e);
        }
        netCache.put(cacheKey, new CachedList(out));
        return out;
      } catch (Exception ignored) {
        // try the next host
      }
    }
    return cached != null ? cached.items : Collections.<JSONObject>emptyList();
  }

  private List<JSONObject> podcastSearch(String str) {
    String str2 = "pod:" + str.toLowerCase(Locale.ROOT);
    CachedList cachedList = this.netCache.get(str2);
    if (cachedList != null && cachedList.fresh()) {
      return cachedList.items;
    }
    ArrayList arrayList = new ArrayList();
    try {
      JSONArray jSONArrayOptJSONArray =
          new JSONObject(
                  httpGet(
                      "https://itunes.apple.com/search?media=podcast&limit=8&term="
                          + URLEncoder.encode(str, "UTF-8"),
                      2097152))
              .optJSONArray("results");
      if (jSONArrayOptJSONArray != null) {
        for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
          JSONObject jSONObjectOptJSONObject = jSONArrayOptJSONArray.optJSONObject(i);
          if (jSONObjectOptJSONObject != null
              && jSONObjectOptJSONObject.opt("collectionId") != null) {
            JSONObject jSONObject = new JSONObject();
            jSONObject.put("t", "show");
            jSONObject.put("cid", String.valueOf(jSONObjectOptJSONObject.opt("collectionId")));
            jSONObject.put("title", jSONObjectOptJSONObject.optString("collectionName", "Podcast"));
            jSONObject.put("sub", jSONObjectOptJSONObject.optString("artistName", ""));
            jSONObject.put(
                "art",
                firstNonEmpty(
                    jSONObjectOptJSONObject, "artworkUrl600", "artworkUrl100", "artworkUrl60"));
            this.extraShows.put(jSONObject.optString("cid"), jSONObject);
            arrayList.add(jSONObject);
          }
        }
      }
      this.netCache.put(str2, new CachedList(arrayList));
      return arrayList;
    } catch (Exception unused) {
      return cachedList != null ? cachedList.items : arrayList;
    }
  }

  private synchronized JSONObject findShow(String str) {
    JSONObject jSONObjectOptJSONObject = this.catalog.optJSONObject("lists");
    if (jSONObjectOptJSONObject == null) {
      return null;
    }
    String[] strArr = {"shows", "popular"};
    for (int i = 0; i < 2; i++) {
      JSONArray jSONArrayOptJSONArray = jSONObjectOptJSONObject.optJSONArray(strArr[i]);
      if (jSONArrayOptJSONArray != null) {
        for (int i2 = 0; i2 < jSONArrayOptJSONArray.length(); i2++) {
          JSONObject jSONObjectOptJSONObject2 = jSONArrayOptJSONArray.optJSONObject(i2);
          if (jSONObjectOptJSONObject2 != null
              && str.equals(jSONObjectOptJSONObject2.optString("cid"))) {
            return jSONObjectOptJSONObject2;
          }
        }
      }
    }
    return this.extraShows.get(str);
  }

  private List<JSONObject> showEpisodes(String cid) {
    // Build 760: a followed show's episodes come from its own feed, read again when old.
    JSONObject followed = null;
    for (JSONObject sh : arrayOf(catalogLists(), "shows")) {
      if (cid.equals(sh.optString("cid"))) {
        followed = sh;
        break;
      }
    }
    if (followed != null) {
      // The saved read only: the background refresh (maybeRefreshLatest) reads the feeds again and
      // tells the car its lists changed, so a browse never waits on the network here.
      List<JSONObject> eps = feedEpisodesOf(PodcastFeeds.read(ctx), cid);
      if (!eps.isEmpty()) {
        JSONObject progress = CarProgress.readAll(ctx);
        List<JSONObject> fromFeed = new ArrayList<>();
        for (JSONObject x : eps) {
          if (x.optInt("v", 0) == 1) continue; // video episodes aren't played in the car
          JSONObject e = feedEpisodeItem(x, cid, followed, progress);
          if (e == null) continue;
          e.remove("_ms");
          fromFeed.add(e);
        }
        if (!fromFeed.isEmpty()) return fromFeed;
      }
    }
    CachedList c = netCache.get("show:" + cid);
    if (c != null && c.fresh()) return c.items;
    List<JSONObject> out = new ArrayList<>();
    try {
      String url =
          "https://itunes.apple.com/lookup?id="
              + URLEncoder.encode(cid, "UTF-8")
              + "&entity=podcastEpisode&limit=40";
      JSONObject data = new JSONObject(httpGet(url, 4 * 1024 * 1024));
      JSONArray res = data.optJSONArray("results");
      JSONObject progress = CarProgress.readAll(ctx);
      if (res != null) {
        for (int i = 0; i < res.length(); i++) {
          JSONObject r = res.optJSONObject(i);
          if (r == null || !"podcastEpisode".equals(r.optString("wrapperType"))) continue;
          if ("Video".equals(r.optString("episodeContentType"))) continue;
          String epUrl = r.optString("episodeUrl", r.optString("previewUrl", ""));
          if (epUrl.isEmpty()) continue;
          String guid = r.optString("episodeGuid", epUrl);
          String art =
              firstNonEmpty(r, "artworkUrl600", "artworkUrl160", "artworkUrl100", "artworkUrl60");
          double dur = r.optLong("trackTimeMillis", 0) / 1000.0;
          JSONObject rec = new JSONObject();
          rec.put("guid", guid);
          rec.put("collectionId", r.opt("collectionId"));
          rec.put("collectionName", r.optString("collectionName"));
          rec.put("artistName", r.optString("artistName"));
          rec.put("trackName", r.optString("trackName", "Untitled episode"));
          rec.put("artworkUrl", art);
          rec.put("releaseDate", r.optString("releaseDate"));
          rec.put("durationSec", dur);
          rec.put("episodeUrl", epUrl);
          rec.put("description", "");
          JSONObject e = new JSONObject();
          e.put("t", "episode");
          e.put("k", "podcast:" + guid);
          e.put("guid", guid);
          e.put("title", r.optString("trackName", "Untitled episode"));
          e.put("sub", r.optString("collectionName"));
          e.put("art", art);
          e.put("url", epUrl);
          e.put("dur", dur);
          JSONObject pr = progress.optJSONObject(guid);
          if (pr != null) {
            e.put("pos", pr.optDouble("positionSec", 0));
            e.put("done", pr.optBoolean("completed", false));
          }
          e.put("rec", rec);
          out.add(e);
        }
      }
      netCache.put("show:" + cid, new CachedList(out));
    } catch (Exception ignored) {
      if (c != null) return c.items; // an older list beats none
    }
    return out;
  }

  // ---------- Audiobooks (Mark): Library > Audiobooks in the car ----------
  // The same books as the app's Library > Audiobooks: LibriVox's recordings on archive.org. The
  // phone sends whether the source is on, the category list, covers it has changed and the books
  // in progress; Popular, a category's books and a book's sections are looked up here (archive.org's
  // search and file list, as the app does), so they work without opening the app. A section plays
  // like a podcast episode: it keeps its place, honours the speed, and the rest of the book follows.
  private static final String AB_BASE =
      "collection:(librivoxaudio) AND mediatype:(audio) AND (language:eng OR language:English)";
  private static final String[][] AB_CATS_DEFAULT = {
    {"Classics", "classics"}, {"Mystery", "mystery"}, {"Science Fiction", "\"science fiction\""},
    {"Adventure", "adventure"}, {"Short Stories", "\"short stories\""}, {"Poetry", "poetry"},
    {"Children", "children"}, {"Romance", "romance"}, {"History", "history"},
    {"Philosophy", "philosophy"}, {"Humor", "humor"}, {"Non-fiction", "nonfiction"}
  };

  /** True while the phone has Audiobooks on (Settings > Sources); it sends nothing when off. */
  boolean audiobooksOn() {
    synchronized (this) {
      return this.catalog.optJSONObject("audiobooks") != null;
    }
  }

  private List<String[]> audiobookCats() {
    List<String[]> out = new ArrayList<>();
    synchronized (this) {
      JSONObject ab = this.catalog.optJSONObject("audiobooks");
      JSONArray cats = ab == null ? null : ab.optJSONArray("cats");
      if (cats != null) {
        for (int i = 0; i < cats.length(); i++) {
          JSONObject c = cats.optJSONObject(i);
          if (c != null && !c.optString("name").isEmpty() && !c.optString("subject").isEmpty()) {
            out.add(new String[] {c.optString("name"), c.optString("subject")});
          }
        }
      }
    }
    if (out.isEmpty()) {
      for (String[] c : AB_CATS_DEFAULT) out.add(c);
    }
    return out;
  }

  private MediaItem bookFolder(JSONObject j, String group) {
    String id = j.optString("id");
    this.bookInfo.put(id, j);
    return folder(
        "book:" + enc(id),
        j.optString("title", "Audiobook"),
        emptyToNull(j.optString("sub")),
        ArtProvider.uriFor(j.optString("art")),
        group);
  }

  /** A book's cover: the one chosen on the phone, else archive.org's picture of it. */
  private String bookArtFor(String id) {
    // A Now Streaming album (build 751): the cover the phone found for it, or none; never archive.org's
    // drawn waveform picture.
    JSONObject info = this.bookInfo.get(id);
    if (info != null && info.optBoolean("stream")) return info.optString("art", "");
    synchronized (this) {
      JSONObject ab = this.catalog.optJSONObject("audiobooks");
      JSONObject art = ab == null ? null : ab.optJSONObject("art");
      String own = art == null ? "" : art.optString(id, "");
      if (!own.isEmpty()) return own;
    }
    try {
      return "https://archive.org/services/img/" + encQ(id);
    } catch (Exception e) {
      return "";
    }
  }

  /** Changes whenever a book's cover is set, changed or cleared on the phone. */
  private String bookArtSignature() {
    synchronized (this) {
      JSONObject ab = this.catalog.optJSONObject("audiobooks");
      JSONObject art = ab == null ? null : ab.optJSONObject("art");
      return art == null ? "" : String.valueOf(art.toString().hashCode());
    }
  }

  private static String encQ(String s) throws Exception {
    return URLEncoder.encode(s, "UTF-8").replace("+", "%20");
  }

  /** archive.org gives a field as text or as a list of text; the first is the one wanted. */
  private static String firstText(Object o) {
    if (o instanceof JSONArray) {
      JSONArray a = (JSONArray) o;
      return a.length() > 0 ? firstText(a.opt(0)) : "";
    }
    if (o == null || o == JSONObject.NULL) return "";
    return String.valueOf(o).trim();
  }

  /** The most downloaded books for a query, as book rows (30). An older list beats none. */
  private List<JSONObject> audiobookSearch(String baseKey, String query) {
    // The covers chosen on the phone are part of the key: a new cover shows at once, not after the
    // half hour a list is kept.
    String cacheKey = baseKey + "|" + bookArtSignature();
    CachedList c = netCache.get(cacheKey);
    if (c != null && c.fresh()) return c.items;
    List<JSONObject> out = new ArrayList<>();
    try {
      String url =
          "https://archive.org/advancedsearch.php?q="
              + encQ(query)
              + "&fl%5B%5D=identifier&fl%5B%5D=title&fl%5B%5D=creator&fl%5B%5D=runtime"
              + "&sort%5B%5D="
              + encQ("downloads desc")
              + "&rows=30&page=1&output=json";
      JSONObject data = new JSONObject(httpGet(url, 2 * 1024 * 1024));
      JSONObject resp = data.optJSONObject("response");
      JSONArray docs = resp == null ? null : resp.optJSONArray("docs");
      if (docs != null) {
        for (int i = 0; i < docs.length(); i++) {
          JSONObject d = docs.optJSONObject(i);
          if (d == null) continue;
          String id = firstText(d.opt("identifier"));
          String title = firstText(d.opt("title"));
          if (id.isEmpty() || title.isEmpty()) continue;
          JSONObject e = new JSONObject();
          e.put("t", "book");
          e.put("id", id);
          e.put("title", title);
          e.put("sub", firstText(d.opt("creator")));
          e.put("art", bookArtFor(id));
          out.add(e);
        }
      }
      netCache.put(cacheKey, new CachedList(out));
    } catch (Exception ignored) {
      if (c != null) return c.items;
    }
    return out;
  }

  private static Integer leadingInt(String s) {
    int i = 0;
    while (i < s.length() && Character.isDigit(s.charAt(i))) i++;
    if (i == 0 || i > 9) return null;
    return Integer.valueOf(s.substring(0, i));
  }

  /** Names compared the way people count: "part 2" before "part 10". */
  private static int natCompare(String a, String b) {
    int i = 0, j = 0;
    while (i < a.length() && j < b.length()) {
      char x = a.charAt(i), y = b.charAt(j);
      if (Character.isDigit(x) && Character.isDigit(y)) {
        int i2 = i, j2 = j;
        while (i2 < a.length() && Character.isDigit(a.charAt(i2))) i2++;
        while (j2 < b.length() && Character.isDigit(b.charAt(j2))) j2++;
        String na = a.substring(i, i2).replaceFirst("^0+(?=.)", "");
        String nb = b.substring(j, j2).replaceFirst("^0+(?=.)", "");
        if (na.length() != nb.length()) return na.length() < nb.length() ? -1 : 1;
        int cmp = na.compareTo(nb);
        if (cmp != 0) return cmp;
        i = i2;
        j = j2;
      } else {
        int cmp = Character.compare(Character.toLowerCase(x), Character.toLowerCase(y));
        if (cmp != 0) return cmp;
        i++;
        j++;
      }
    }
    return Integer.compare(a.length() - i, b.length() - j);
  }

  private static double fileSeconds(String v) {
    if (v == null || v.isEmpty()) return 0;
    try {
      if (v.matches("\\d+(\\.\\d+)?")) return Math.round(Double.parseDouble(v));
      double total = 0;
      for (String part : v.split(":")) total = total * 60 + Double.parseDouble(part);
      return total;
    } catch (Exception e) {
      return 0;
    }
  }

  /** The audio files of one archive.org book: one format, the best that plays, in reading order. */
  static List<JSONObject> bookAudioFiles(JSONArray files) {
    List<JSONObject> usable = new ArrayList<>();
    if (files == null) return usable;
    for (int i = 0; i < files.length(); i++) {
      JSONObject f = files.optJSONObject(i);
      if (f == null || f.optString("name").isEmpty()) continue;
      String priv = f.optString("private", "");
      if (!priv.isEmpty() && !priv.equalsIgnoreCase("false")) continue;
      if ("metadata".equals(f.optString("source"))) continue;
      usable.add(f);
    }
    List<JSONObject> audio = new ArrayList<>();
    for (int pass = 0; pass < 4 && audio.isEmpty(); pass++) {
      for (JSONObject f : usable) {
        String fmt = f.optString("format", "").toLowerCase(Locale.ROOT);
        String name = f.optString("name").toLowerCase(Locale.ROOT);
        boolean ok;
        switch (pass) {
          case 0:
            ok = fmt.equals("vbr mp3");
            break;
          case 1:
            ok = fmt.endsWith("mp3") || name.endsWith(".mp3");
            break;
          case 2:
            ok = fmt.contains("ogg vorbis");
            break;
          default:
            ok =
                fmt.matches(".*(flac|aac|m4a|wave|opus).*")
                    || name.matches(".*\\.(flac|m4a|aac|wav|opus|oga)$");
            break;
        }
        if (ok) audio.add(f);
      }
    }
    Collections.sort(
        audio,
        (a, b) -> {
          Integer ta = leadingInt(a.optString("track", ""));
          Integer tb = leadingInt(b.optString("track", ""));
          if (ta != null && tb != null && !ta.equals(tb)) return Integer.compare(ta, tb);
          return natCompare(a.optString("name"), b.optString("name"));
        });
    return audio.size() > 200 ? new ArrayList<>(audio.subList(0, 200)) : audio;
  }

  /** A book's sections, in order, as episodes (guid "ia:<book>/<file>", as on the phone). */
  private List<JSONObject> bookSections(String id) {
    if (id.isEmpty()) return Collections.emptyList();
    String cacheKey = "book:" + id + "|" + bookArtFor(id);
    CachedList c = netCache.get(cacheKey);
    if (c != null && c.fresh()) return c.items;
    List<JSONObject> out = new ArrayList<>();
    try {
      JSONObject meta = new JSONObject(httpGet("https://archive.org/metadata/" + encQ(id), 8 * 1024 * 1024));
      JSONObject md = meta.optJSONObject("metadata");
      String bookTitle = md == null ? "" : firstText(md.opt("title"));
      if (bookTitle.isEmpty()) bookTitle = "Audiobook";
      JSONObject streamInfo = this.bookInfo.get(id);
      if (streamInfo != null && streamInfo.optBoolean("stream") && !streamInfo.optString("title").isEmpty()) {
        bookTitle = streamInfo.optString("title"); // a Now Streaming album: the title the phone shows
      }
      String author = md == null ? "" : firstText(md.opt("creator"));
      String art = bookArtFor(id);
      String base = "https://archive.org/download/" + encQ(id) + "/";
      JSONObject progress = CarProgress.readAll(ctx);
      for (JSONObject f : bookAudioFiles(meta.optJSONArray("files"))) {
        String fileName = f.optString("name");
        StringBuilder url = new StringBuilder(base);
        String[] segs = fileName.split("/");
        for (int k = 0; k < segs.length; k++) {
          if (k > 0) url.append('/');
          url.append(encQ(segs[k]));
        }
        String title = f.optString("title", "");
        if (title.isEmpty()) title = fileName.replaceFirst("\\.[^.]+$", "");
        title = title.replaceFirst("^\\s*\\d{1,3}\\s*[-.)]\\s*", "");
        if (title.isEmpty()) title = "Section";
        double dur = fileSeconds(f.optString("length", ""));
        String guid = "ia:" + id + "/" + fileName;
        JSONObject rec = new JSONObject();
        rec.put("guid", guid);
        rec.put("collectionId", "");
        rec.put("collectionName", bookTitle);
        rec.put("artistName", author);
        rec.put("trackName", title);
        rec.put("artworkUrl", art);
        rec.put("releaseDate", "");
        rec.put("durationSec", dur);
        rec.put("episodeUrl", url.toString());
        rec.put("description", "Internet Archive");
        rec.put("isVideo", false);
        JSONObject e = new JSONObject();
        e.put("t", "episode");
        e.put("k", "podcast:" + guid);
        e.put("guid", guid);
        e.put("title", title);
        e.put("sub", bookTitle);
        e.put("art", art);
        e.put("url", url.toString());
        e.put("dur", dur);
        JSONObject pr = progress.optJSONObject(guid);
        if (pr != null) {
          e.put("pos", pr.optDouble("positionSec", 0));
          e.put("done", pr.optBoolean("completed", false));
        }
        e.put("rec", rec);
        out.add(e);
      }
      netCache.put(cacheKey, new CachedList(out));
    } catch (Exception ignored) {
      if (c != null) return c.items;
    }
    return out;
  }

  private static List<JSONObject> arrayOf(JSONObject jSONObject, String str) {
    ArrayList arrayList = new ArrayList();
    JSONArray jSONArrayOptJSONArray = jSONObject == null ? null : jSONObject.optJSONArray(str);
    if (jSONArrayOptJSONArray != null) {
      for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
        JSONObject jSONObjectOptJSONObject = jSONArrayOptJSONArray.optJSONObject(i);
        if (jSONObjectOptJSONObject != null) {
          arrayList.add(jSONObjectOptJSONObject);
        }
      }
    }
    return arrayList;
  }

  private static JSONObject withGroup(JSONObject jSONObject, String str) {
    JSONObject jSONObject2 = new JSONObject();
    try {
      Iterator<String> itKeys = jSONObject.keys();
      while (itKeys.hasNext()) {
        String next = itKeys.next();
        jSONObject2.put(next, jSONObject.opt(next));
      }
      jSONObject2.put("g", str);
    } catch (Exception unused) {
    }
    return jSONObject2;
  }

  // ---------- Build 773 (Mark): a radio started from the song playing in the car ----------
  // The car's Radio button (PlaybackService) builds an endless mix of the playing song's artist and similar
  // artists, from the library and from archive.org, without the phone's app: related artists from the phone's
  // saved list (catalog "similar") or Deezer, the library from the car library snapshot, and archive.org
  // songs from the artist's Now Streaming albums (CarStreaming). The first songs are library songs, so
  // the radio starts at once; archive.org songs are looked up afterwards and slipped in (radioLoadArchive).
  static final String SONG_RADIO_PREFIX = "radio:";
  private static final String EXTRA_RADIO_ARTIST = "amplify.radioArtist";
  private static final int RADIO_BATCH = 24;
  private static final java.util.regex.Pattern RADIO_COVER =
      java.util.regex.Pattern.compile(
          "\\b(tribute|orchestra|orchestral|philharmonic|symphon\\w*|plays|performed by|covers?|karaoke|lullab\\w*|piano versions?|string quartet|made famous|in the style|workout|bootleg|soundboard|birthday show|radio show|interview|rehearsals?|outtakes?|demos?|archives?|unreleased|sessions?)\\b",
          java.util.regex.Pattern.CASE_INSENSITIVE);
  private static final java.util.regex.Pattern RADIO_LIVE =
      java.util.regex.Pattern.compile(
          "\\b(live|demo|karaoke|instrumental|remix|acoustic|rehearsal)\\b",
          java.util.regex.Pattern.CASE_INSENSITIVE);
  private static final long RADIO_SIMILAR_TTL_MS = 30L * 24 * 60 * 60 * 1000;

  interface RadioSink {
    void items(List<MediaItem> items);
  }

  private static final class RadioGroup {
    final String name;
    final int w;
    final JSONObject artist; // the library artist, or null (a related artist the library has nothing by)
    final List<JSONObject> list = new ArrayList<>();
    final Set<String> used = new HashSet<>();
    int libCount = 0;
    boolean iaDone = false;

    RadioGroup(String name, int w, JSONObject artist) {
      this.name = name;
      this.w = w;
      this.artist = artist;
    }
  }

  private static final class RadioState {
    final String name;
    final List<RadioGroup> groups = new ArrayList<>();
    boolean relatedDone = false;

    RadioState(String name) {
      this.name = name;
    }
  }

  private final Map<String, RadioState> radioStates =
      Collections.synchronizedMap(
          new LinkedHashMap<String, RadioState>(8, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, RadioState> e) {
              return size() > 4;
            }
          });
  private final Map<String, JSONObject> radioGhostCache = new ConcurrentHashMap<>();

  /** A name for matching artists: no accents, no leading "the". */
  private static String nk(String name) {
    String n = norm(name);
    return n.startsWith("the ") ? n.substring(4) : n;
  }

  private synchronized JSONObject artistByName(String name) {
    String n = nk(name);
    if (n.isEmpty()) return null;
    for (JSONObject a : this.artistsByKey.values()) {
      if (nk(a.optString("name")).equals(n)) return a;
      JSONArray aka = a.optJSONArray("aka");
      if (aka != null) {
        for (int i = 0; i < aka.length(); i++) {
          if (nk(aka.optString(i)).equals(n)) return a;
        }
      }
    }
    return null;
  }

  /** The artist of the item playing (a library song, or an archive.org song), or "". */
  String radioArtistOf(MediaItem m) {
    if (m == null || m.mediaMetadata.extras == null) return "";
    Bundle ex = m.mediaMetadata.extras;
    String made = ex.getString(EXTRA_RADIO_ARTIST, "");
    if (!made.isEmpty()) return made;
    try {
      String item = ex.getString(EXTRA_ITEM);
      JSONObject it = item == null ? null : new JSONObject(item);
      if (it != null && "song".equals(it.optString("t"))) {
        JSONObject t = track(it.optString("id"));
        String a = t == null ? "" : t.optString("artist");
        return a.isEmpty() && m.mediaMetadata.artist != null ? m.mediaMetadata.artist.toString() : a;
      }
      String rec = ex.getString(EXTRA_RECORD);
      String guid = ex.getString(EXTRA_GUID, "");
      if (rec != null && guid.startsWith("ia:")) return new JSONObject(rec).optString("artistName", "");
    } catch (Exception ignored) {
    }
    return "";
  }

  boolean radioSeedable(MediaItem m) {
    String a = radioArtistOf(m);
    return !(a.isEmpty() || norm(a).startsWith("unknown") || norm(a).startsWith("various"));
  }

  private static String radioKey(JSONObject x) {
    return "song".equals(x.optString("t")) ? "s:" + x.optString("id") : "e:" + x.optString("guid");
  }

  private List<JSONObject> radioLibSongs(JSONObject artist) {
    List<JSONObject> out = new ArrayList<>();
    if (artist == null) return out;
    for (JSONObject r : artistRadioSongs(artist.optString("key"))) {
      if (track(r.optString("id")) != null) out.add(r);
    }
    return out;
  }

  private RadioGroup radioAddGroup(RadioState st, String name, int w, JSONObject artist) {
    for (RadioGroup g : st.groups) {
      if (nk(g.name).equals(nk(name))) return g;
    }
    RadioGroup g = new RadioGroup(name, w, artist);
    List<JSONObject> lib = radioLibSongs(artist);
    g.libCount = lib.size();
    g.list.addAll(lib);
    Collections.shuffle(g.list);
    st.groups.add(g);
    return g;
  }

  // ----- related artists (the phone's saved list, then Deezer; kept a month) -----
  private File similarFile() {
    return new File(this.ctx.getFilesDir(), "car_similar.json");
  }

  private synchronized JSONObject readSimilar() {
    try {
      File f = similarFile();
      if (!f.exists()) return new JSONObject();
      return new JSONObject(readAll(new FileInputStream(f), 2 * 1024 * 1024));
    } catch (Exception e) {
      return new JSONObject();
    }
  }

  private synchronized void saveSimilar(String key, List<String> names) {
    try {
      JSONObject all = readSimilar();
      JSONObject rec = new JSONObject();
      rec.put("ts", System.currentTimeMillis());
      rec.put("names", new JSONArray(names));
      all.put(key, rec);
      if (all.length() > 150) all = new JSONObject(); // grows slowly; start over rather than prune
      all.put(key, rec);
      File f = similarFile(), part = new File(f.getPath() + ".part");
      try (FileOutputStream out = new FileOutputStream(part)) {
        out.write(all.toString().getBytes(StandardCharsets.UTF_8));
      }
      part.renameTo(f);
    } catch (Exception ignored) {
    }
  }

  private List<String> relatedArtists(String name, JSONObject libArtist) {
    List<String> out = new ArrayList<>();
    // The phone's own list (kept by the app for Daily Mixes), when this is a library artist.
    if (libArtist != null) {
      JSONObject sim = this.catalog.optJSONObject("similar");
      JSONArray a = sim == null ? null : sim.optJSONArray(libArtist.optString("key"));
      if (a != null && a.length() > 0) {
        for (int i = 0; i < a.length(); i++) out.add(a.optString(i));
        return out;
      }
    }
    String k = nk(name);
    JSONObject rec = readSimilar().optJSONObject(k);
    if (rec != null && System.currentTimeMillis() - rec.optLong("ts") < RADIO_SIMILAR_TTL_MS) {
      JSONArray a = rec.optJSONArray("names");
      for (int i = 0; a != null && i < a.length(); i++) out.add(a.optString(i));
      return out;
    }
    try {
      JSONObject s =
          new JSONObject(
              httpGet("https://api.deezer.com/search/artist?limit=5&q=" + URLEncoder.encode(name, "UTF-8"), 256 * 1024));
      JSONArray d = s.optJSONArray("data");
      long id = 0;
      for (int i = 0; d != null && i < d.length(); i++) {
        JSONObject a = d.optJSONObject(i);
        if (a != null && nk(a.optString("name")).equals(k)) {
          id = a.optLong("id");
          break;
        }
      }
      if (id != 0) {
        JSONObject r = new JSONObject(httpGet("https://api.deezer.com/artist/" + id + "/related?limit=40", 512 * 1024));
        JSONArray rd = r.optJSONArray("data");
        for (int i = 0; rd != null && i < rd.length(); i++) {
          String n = rd.optJSONObject(i) == null ? "" : rd.optJSONObject(i).optString("name");
          if (!n.isEmpty()) out.add(n);
        }
      }
      saveSimilar(k, out);
    } catch (Exception e) {
      if (rec != null) {
        JSONArray a = rec.optJSONArray("names");
        for (int i = 0; a != null && i < a.length(); i++) out.add(a.optString(i));
      }
    }
    return out;
  }

  /** Library artists sharing a genre tag with the seed, when too few related ones are in the library. */
  private synchronized List<JSONObject> radioGenreKin(JSONObject seed, Set<String> haveKeys) {
    Set<String> genres = new HashSet<>();
    for (JSONObject r : radioLibSongs(seed)) {
      JSONObject t = track(r.optString("id"));
      if (t != null) for (String g : t.optString("genre").toLowerCase(Locale.ROOT).split("[;/,]")) if (!g.trim().isEmpty()) genres.add(g.trim());
    }
    List<JSONObject> out = new ArrayList<>();
    if (genres.isEmpty()) return out;
    List<JSONObject> all = new ArrayList<>(this.artistsByKey.values());
    Collections.shuffle(all);
    for (JSONObject a : all) {
      if (out.size() >= 6) break;
      if (haveKeys.contains(a.optString("key"))) continue;
      List<JSONObject> lib = radioLibSongs(a);
      if (lib.size() < 3) continue;
      boolean kin = false;
      for (int i = 0; i < Math.min(5, lib.size()) && !kin; i++) {
        JSONObject t = track(lib.get(i).optString("id"));
        if (t == null) continue;
        for (String g : t.optString("genre").toLowerCase(Locale.ROOT).split("[;/,]")) if (genres.contains(g.trim())) { kin = true; break; }
      }
      if (kin) out.add(a);
    }
    return out;
  }

  private void radioAddRelated(RadioState st, JSONObject seed, List<String> related) {
    Set<String> have = new HashSet<>();
    for (RadioGroup g : st.groups) if (g.artist != null) have.add(g.artist.optString("key"));
    int inLib = 0, ghosts = 0;
    for (String rn : related) {
      if (nk(rn).equals(nk(st.name))) continue;
      JSONObject a = artistByName(rn);
      if (a != null) {
        if (have.contains(a.optString("key")) || radioLibSongs(a).size() < 2 || inLib >= 14) continue;
        have.add(a.optString("key"));
        radioAddGroup(st, a.optString("name", rn), inLib < 3 ? 2 : 1, a);
        inLib++;
      } else if (ghosts < 3) {
        radioAddGroup(st, rn, 1, null);
        ghosts++;
      }
    }
    if (inLib < 4) {
      for (JSONObject a : radioGenreKin(seed, have)) radioAddGroup(st, a.optString("name"), 1, a);
    }
  }

  // ----- mixing -----
  private int radioLeft(RadioGroup g, Set<String> avoid) {
    int n = 0;
    for (JSONObject x : g.list) {
      String k = radioKey(x);
      if (!g.used.contains(k) && !avoid.contains(k)) n++;
    }
    return n;
  }

  private List<JSONObject> radioCompose(RadioState st, int n, Set<String> avoid) {
    List<JSONObject> out = new ArrayList<>();
    java.util.Random rnd = new java.util.Random();
    String last = null;
    int guard = 0;
    while (out.size() < n && guard++ < n * 8) {
      List<RadioGroup> live = new ArrayList<>();
      for (RadioGroup g : st.groups) if (radioLeft(g, avoid) > 0) live.add(g);
      if (live.isEmpty()) {
        for (RadioGroup g : st.groups) {
          g.used.clear();
          Collections.shuffle(g.list, rnd);
        }
        for (RadioGroup g : st.groups) if (radioLeft(g, avoid) > 0) live.add(g);
        if (live.isEmpty()) break;
      }
      List<RadioGroup> pool = new ArrayList<>();
      for (RadioGroup g : live) if (!g.name.equals(last)) pool.add(g);
      if (pool.isEmpty()) pool = live;
      int total = 0;
      for (RadioGroup g : pool) total += g.w;
      int r = rnd.nextInt(Math.max(1, total));
      RadioGroup pick = pool.get(0);
      for (RadioGroup g : pool) {
        r -= g.w;
        if (r < 0) {
          pick = g;
          break;
        }
      }
      JSONObject t = null;
      for (JSONObject x : pick.list) {
        String k = radioKey(x);
        if (!pick.used.contains(k) && !avoid.contains(k)) {
          t = x;
          pick.used.add(k);
          avoid.add(k);
          break;
        }
      }
      if (t == null) continue;
      out.add(t);
      last = pick.name;
    }
    return out;
  }

  /** One radio song as a queue item: a library song, or an archive.org song that plays like a song. */
  private MediaItem radioItem(String listId, int idx, JSONObject x) throws JSONException {
    MediaItem m = playable(listId, idx, x, null);
    if ("song".equals(x.optString("t"))) return m;
    Bundle b = new Bundle();
    if (m.mediaMetadata.extras != null) b.putAll(m.mediaMetadata.extras);
    b.remove(EXTRA_GUID);
    b.remove(EXTRA_RECORD);
    b.remove(PLAYBACK_STATUS);
    b.remove(COMPLETION_PCT);
    b.putBoolean(EXTRA_LIVE, false);
    b.putString(EXTRA_RADIO_ARTIST, x.optString("artist"));
    MediaMetadata md =
        m.mediaMetadata
            .buildUpon()
            .setArtist(emptyToNull(x.optString("artist")))
            .setAlbumTitle(emptyToNull(x.optString("sub")))
            .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
            .setExtras(b)
            .build();
    return m.buildUpon().setMediaMetadata(md).build();
  }

  private List<MediaItem> radioItems(String listId, List<JSONObject> list, List<JSONObject> add) throws JSONException {
    List<MediaItem> out = new ArrayList<>();
    int base = list.size();
    for (int i = 0; i < add.size(); i++) out.add(radioItem(listId, base + i, add.get(i)));
    list.addAll(add);
    return out;
  }

  private List<JSONObject> radioList(String listId) {
    List<JSONObject> l = this.adhoc.get(listId);
    if (l == null) {
      l = new java.util.concurrent.CopyOnWriteArrayList<>();
      this.adhoc.put(listId, l);
    }
    return l;
  }

  /** The list a radio's queue items point into; rebuilt (library songs only) if the car has forgotten it. */
  private List<JSONObject> radioListItems(String listId) {
    List<JSONObject> l = this.adhoc.get(listId);
    if (l != null) return l;
    try {
      RadioState st = radioStates.get(listId);
      if (st == null) {
        String name = dec(listId.substring(SONG_RADIO_PREFIX.length()));
        if (name.isEmpty()) return Collections.emptyList();
        st = new RadioState(name);
        JSONObject seed = artistByName(name);
        radioAddGroup(st, name, 3, seed);
        radioStates.put(listId, st);
        radioAddRelated(st, seed, relatedArtists(name, seed));
        st.relatedDone = true;
      }
      List<JSONObject> list = radioList(listId);
      radioItems(listId, list, radioCompose(st, RADIO_BATCH * 2, new HashSet<String>()));
      return list;
    } catch (Exception e) {
      return Collections.emptyList();
    }
  }

  /**
   * Starts a radio from the item playing: the first batch, library songs only (and the related artists
   * already known), to replace what follows it. Null when there is nothing to build. Off the main thread.
   */
  List<MediaItem> radioStart(MediaItem seedItem) throws Exception {
    String name = radioArtistOf(seedItem);
    if (name.isEmpty()) return null;
    String listId = SONG_RADIO_PREFIX + enc(name);
    JSONObject seed = artistByName(name);
    RadioState st = new RadioState(name);
    radioAddGroup(st, name, 3, seed);
    // Related artists already on hand (the phone's list, or kept from before); Deezer is asked afterwards.
    JSONObject sim = this.catalog.optJSONObject("similar");
    boolean known = (seed != null && sim != null && sim.optJSONArray(seed.optString("key")) != null)
        || readSimilar().optJSONObject(nk(name)) != null;
    if (known) {
      radioAddRelated(st, seed, relatedArtists(name, seed));
      st.relatedDone = true;
    } else if (seed != null) {
      Set<String> have = new HashSet<>();
      have.add(seed.optString("key"));
      for (JSONObject a : radioGenreKin(seed, have)) radioAddGroup(st, a.optString("name"), 1, a);
    }
    Set<String> avoid = new HashSet<>();
    avoid.add(radioKeyOfItem(seedItem));
    List<JSONObject> first = radioCompose(st, RADIO_BATCH, avoid);
    this.adhoc.remove(listId);
    radioStates.put(listId, st);
    return radioItems(listId, radioList(listId), first);
  }

  private static String radioKeyOfItem(MediaItem m) {
    try {
      String item = m.mediaMetadata.extras == null ? null : m.mediaMetadata.extras.getString(EXTRA_ITEM);
      JSONObject it = item == null ? null : new JSONObject(item);
      if (it != null) return radioKey(it);
    } catch (Exception ignored) {
    }
    return "";
  }

  /** The next batch for an endless radio. */
  List<MediaItem> radioMore(String listId) throws Exception {
    RadioState st = radioStates.get(listId);
    if (st == null) {
      radioListItems(listId); // the car forgot this radio: rebuilt for the next top-up
      return null;
    }
    List<JSONObject> list = radioList(listId);
    int[] windows = {40, 12, 4, 1};
    List<JSONObject> more = new ArrayList<>();
    for (int w : windows) {
      Set<String> avoid = new HashSet<>();
      for (int i = Math.max(0, list.size() - w); i < list.size(); i++) avoid.add(radioKey(list.get(i)));
      more = radioCompose(st, RADIO_BATCH, avoid);
      if (!more.isEmpty()) break;
    }
    if (more.isEmpty()) return null;
    return radioItems(listId, list, more);
  }

  // ----- archive.org (after the radio has started) -----
  private void radioLoadGroupArchive(RadioGroup g) {
    if (g.iaDone) return;
    g.iaDone = true;
    JSONObject rec = null;
    try {
      if (g.artist != null) {
        String key = g.artist.optString("key"), an = g.artist.optString("akaSig", "");
        rec = CarStreaming.read(this.ctx, key);
        if (!CarStreaming.fresh(rec, an)) {
          List<String> aka = new ArrayList<>();
          JSONArray ak = g.artist.optJSONArray("aka");
          for (int i = 0; ak != null && i < ak.length(); i++) aka.add(ak.optString(i));
          JSONObject r = CarStreaming.search(g.name, aka, an);
          if (r != null) {
            CarStreaming.put(this.ctx, key, r);
            rec = r;
          }
        }
      } else {
        rec = this.radioGhostCache.get(nk(g.name));
        if (rec == null) {
          rec = CarStreaming.search(g.name, new ArrayList<String>(), "");
          if (rec != null) this.radioGhostCache.put(nk(g.name), rec);
        }
      }
    } catch (Exception ignored) {
    }
    if (rec == null) return;
    Set<String> have = new HashSet<>();
    for (JSONObject x : radioLibSongs(g.artist)) {
      JSONObject t = track(x.optString("id"));
      if (t != null) have.add(norm(t.optString("title")));
    }
    List<JSONObject> ia = new ArrayList<>();
    int albums = 0;
    for (JSONObject it : arrayOf(rec, "items")) {
      if (albums >= 3) break;
      String title = it.optString("title");
      if (RADIO_COVER.matcher(title).find()) continue;
      albums++;
      for (JSONObject e : bookSections(it.optString("id"))) {
        String st = e.optString("title");
        String nt = norm(st);
        if (nt.isEmpty() || have.contains(nt) || RADIO_LIVE.matcher(st).find()) continue;
        have.add(nt);
        try {
          JSONObject c = new JSONObject(e.toString());
          c.put("artist", g.name);
          c.put("sub", it.optString("title"));
          ia.add(c);
        } catch (Exception ignored) {
        }
      }
    }
    Collections.shuffle(ia);
    int cap = g.libCount > 0 ? Math.max(3, Math.round(g.libCount * 0.6f)) : ia.size();
    g.list.addAll(ia.size() > cap ? ia.subList(0, cap) : ia);
    Collections.shuffle(g.list);
  }

  /** Up to n songs of one group not yet in the queue, put on the end of the radio's list. */
  private List<MediaItem> radioSprinkle(String listId, RadioState st, RadioGroup g, int n, boolean archiveOnly)
      throws JSONException {
    List<JSONObject> list = radioList(listId);
    Set<String> inList = new HashSet<>();
    for (JSONObject x : list) inList.add(radioKey(x));
    List<JSONObject> pick = new ArrayList<>();
    for (JSONObject x : g.list) {
      if (pick.size() >= n) break;
      String k = radioKey(x);
      if (inList.contains(k) || g.used.contains(k)) continue;
      if (archiveOnly && "song".equals(x.optString("t"))) continue;
      pick.add(x);
      g.used.add(k);
    }
    return radioItems(listId, list, pick);
  }

  /**
   * The rest of a radio, off the main thread: Deezer's related artists when they weren't known, then
   * archive.org songs for the artist and a few related ones. Each find goes to the sink (a few songs to
   * slip into what is queued).
   */
  void radioLoadArchive(String listId, RadioSink sink) {
    RadioState st = radioStates.get(listId);
    if (st == null) return;
    try {
      JSONObject seed = artistByName(st.name);
      if (!st.relatedDone) {
        st.relatedDone = true;
        int before = st.groups.size();
        radioAddRelated(st, seed, relatedArtists(st.name, seed));
        List<MediaItem> fresh = new ArrayList<>();
        for (int i = before; i < st.groups.size() && fresh.size() < 5; i++) {
          fresh.addAll(radioSprinkle(listId, st, st.groups.get(i), 2, false));
        }
        if (!fresh.isEmpty() && radioStates.get(listId) == st) sink.items(fresh);
      }
      List<RadioGroup> order = new ArrayList<>();
      if (!st.groups.isEmpty()) order.add(st.groups.get(0));
      for (RadioGroup g : st.groups) if (g.artist == null && !order.contains(g)) order.add(g);
      for (RadioGroup g : st.groups) if (g.artist != null && order.size() < 5 && !order.contains(g)) order.add(g);
      for (RadioGroup g : order) {
        if (radioStates.get(listId) != st) return; // another radio started
        radioLoadGroupArchive(g);
        List<MediaItem> fresh = radioSprinkle(listId, st, g, 4, true);
        if (!fresh.isEmpty()) sink.items(fresh);
      }
    } catch (Exception ignored) {
    }
  }

  static String enc(String str) {
    return Base64.encodeToString(str.getBytes(StandardCharsets.UTF_8), 11);
  }

  static String dec(String str) {
    try {
      return new String(Base64.decode(str, 10), StandardCharsets.UTF_8);
    } catch (Exception unused) {
      return "";
    }
  }

  static String norm(String str) {
    if (str == null) {
      return "";
    }
    return Normalizer.normalize(str, Normalizer.Form.NFD)
        .replaceAll("\\p{M}+", "")
        .toLowerCase(Locale.ROOT)
        .replace("&", " and ")
        .replaceAll("[^a-z0-9]+", " ")
        .trim();
  }

  private static String[] words(String str) {
    String strNorm = norm(str);
    return strNorm.isEmpty() ? new String[0] : strNorm.split(" ");
  }

  private static boolean matchesAll(String str, String[] strArr) {
    if (strArr.length == 0) {
      return false;
    }
    String str2 = " " + norm(str) + " ";
    for (String str3 : strArr) {
      if (!str2.contains(" " + str3)) {
        return false;
      }
    }
    return true;
  }

  private synchronized JSONObject findIn(String str, String str2) {
    JSONArray jSONArrayOptJSONArray = this.catalog.optJSONArray(str);
    if (jSONArrayOptJSONArray == null) {
      return null;
    }
    for (int i = 0; i < jSONArrayOptJSONArray.length(); i++) {
      JSONObject jSONObjectOptJSONObject = jSONArrayOptJSONArray.optJSONObject(i);
      if (jSONObjectOptJSONObject != null && str2.equals(jSONObjectOptJSONObject.optString("id"))) {
        return jSONObjectOptJSONObject;
      }
    }
    return null;
  }

  private static String firstNonEmpty(JSONObject jSONObject, String... strArr) {
    for (String str : strArr) {
      String strOptString = jSONObject.optString(str, "");
      if (!strOptString.isEmpty()) {
        return strOptString;
      }
    }
    return "";
  }

  private static String emptyToNull(String str) {
    if (str == null || str.isEmpty()) {
      return null;
    }
    return str;
  }

  static String readFile(File file) throws FileNotFoundException, IOException {
    FileInputStream fileInputStream = new FileInputStream(file);
    try {
      String all = readAll(fileInputStream, Integer.MAX_VALUE);
      fileInputStream.close();
      return all;
    } catch (Throwable th) {
      try {
        fileInputStream.close();
      } catch (Throwable th2) {
        th.addSuppressed(th2);
      }
      throw th;
    }
  }

  static String readAll(InputStream inputStream, int i) throws IOException {
    StringBuilder sb = new StringBuilder();
    BufferedReader bufferedReader =
        new BufferedReader(new InputStreamReader(inputStream, StandardCharsets.UTF_8));
    try {
      char[] cArr = new char[8192];
      do {
        int i2 = bufferedReader.read(cArr);
        if (i2 <= 0) {
          break;
        }
        sb.append(cArr, 0, i2);
      } while (sb.length() <= i);
      bufferedReader.close();
      return sb.toString();
    } catch (Throwable th) {
      try {
        bufferedReader.close();
      } catch (Throwable th2) {
        th.addSuppressed(th2);
      }
      throw th;
    }
  }

  static String httpGet(String str, int i) throws Exception {
    HttpURLConnection httpURLConnection = (HttpURLConnection) new URL(str).openConnection();
    try {
      httpURLConnection.setConnectTimeout(8000);
      httpURLConnection.setReadTimeout(12000);
      httpURLConnection.setRequestProperty("User-Agent", "Amplify/1.0 (Android)");
      if (httpURLConnection.getResponseCode() != 200) {
        throw new Exception("HTTP " + httpURLConnection.getResponseCode());
      }
      return readAll(httpURLConnection.getInputStream(), i);
    } finally {
      httpURLConnection.disconnect();
    }
  }
}
