package com.markcoleman.amplify;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Build 752 (Mark): the Now Streaming rules of the app (www/index.html: nsMatches, aaMatches, nsTitle,
 * nsKey, nsLookupTitle, nsTitleOk, nsArtistOk, nsUploadedCover), for the car's own lookups. Plain text
 * only, so it can be checked without Android. Keep in step with the page's versions.
 */
final class StreamMatch {
  private StreamMatch() {}

  static final Pattern AA_BAD =
      Pattern.compile(
          "\\b(covers?|karaoke|tutorial|lesson|reaction|parody|tribute|lyrics?|ytpmv|mash-?up|type beat|how to play)\\b",
          Pattern.CASE_INSENSITIVE);
  static final Pattern NS_BAD =
      Pattern.compile(
          "\\b(audiobooks?|podcasts?|interviews?|chapters?|sermons?|full album reaction|sample pack|ringtones?|instrumentals? only|backing tracks?)\\b",
          Pattern.CASE_INSENSITIVE);
  static final Pattern BAD_COLL =
      Pattern.compile(
          "^(librivoxaudio|audio_bookspoetry|audiobooks|audio_podcast|podcasts|audio_religion|radioprograms|oldtimeradio|radio|audio_news|prelinger)$",
          Pattern.CASE_INSENSITIVE);
  static final Pattern LIVEISH =
      Pattern.compile(
          "\\b(live|concert|bootleg|session|sessions|demo|demos|rehearsals?|unplugged|tour|sbd|aud|soundboard|radio|broadcast|interview)\\b",
          Pattern.CASE_INSENSITIVE);
  private static final Pattern MUSIC_WORD =
      Pattern.compile("\\b(official|music video|live|concert|unplugged|mtv)\\b", Pattern.CASE_INSENSITIVE);
  private static final String FMT =
      "(?:flac|mp3|ogg|m4a|wav|aac|alac|lossless|(?:16|24)\\s*-?\\s*bit|\\d{2,3}\\s*k(?:bps)?|v0|cbr|vbr)";

  static String norm(String s) {
    String t = Normalizer.normalize(s == null ? "" : s, Normalizer.Form.NFD).replaceAll("[\\u0300-\\u036f]", "");
    t = t.toLowerCase(Locale.ROOT).replaceAll("[\\u2010-\\u2015]", "-").replace("&", " and ");
    return t.replaceAll("[^a-z0-9\\- ]", " ").replaceAll("\\s+", " ").trim();
  }

  static String sanitizeArtist(String name) {
    if (name == null) return "";
    return name.replaceAll("\\s*\\([^)]*\\)", "")
        .replaceAll("\\s*\\[[^\\]]*\\]", "")
        .replaceAll("(?i)\\s*\\b(feat|ft|featuring|with)\\b\\.?\\s.*$", "")
        .replaceAll("\\s*[,;&/]\\s*$", "")
        .replaceAll("\\s{2,}", " ")
        .trim();
  }

  static boolean aaMatches(String name, String title, String creator) {
    String na = norm(name), bare = na.replaceFirst("^the ", "");
    if (na.isEmpty() || AA_BAD.matcher(title == null ? "" : title).find()) return false;
    String t = norm(title), cr = norm(creator);
    boolean byCreator = cr.equals(na) || cr.equals(bare);
    if (byCreator && (bare.indexOf(' ') >= 0 || MUSIC_WORD.matcher(title == null ? "" : title).find())) return true;
    for (String n : new String[] {na, bare}) {
      if (t.startsWith(n + " - ") || t.startsWith(n + " live") || t.startsWith(n + " official")
          || t.startsWith(n + " in concert") || t.startsWith(n + " music video")
          || t.contains("- " + n + " -") || (t.length() > n.length() + 3 && t.endsWith(" - " + n))) {
        return true;
      }
    }
    return false;
  }

  static boolean matches(String name, String title, String creator, List<String> collections) {
    String raw = title == null ? "" : title;
    if (NS_BAD.matcher(raw).find() || AA_BAD.matcher(raw).find()) return false;
    if (collections != null) for (String c : collections) if (BAD_COLL.matcher(c).find()) return false;
    if (aaMatches(name, title, creator)) return true;
    String na = norm(name), bare = na.replaceFirst("^the ", ""), t = norm(title);
    return bare.indexOf(' ') >= 0 && (t.startsWith(na + " ") || t.startsWith(bare + " "));
  }

  private static String ytDisplayTitle(String title, String artist) {
    String t = title == null ? "" : title;
    String clean =
        t.replaceAll("(?i)\\s*[\\(\\[][^\\)\\]]*\\b(official|video|4k|hd|remaster(ed)?)\\b[^\\)\\]]*[\\)\\]]", "").trim();
    String a = sanitizeArtist(artist);
    if (!a.isEmpty()) {
      String q = Pattern.quote(a);
      Pattern re = Pattern.compile("^" + q + "(?![\\w])[^\\u2013\\u2014|]*?\\s[-\\u2013\\u2014|]\\s+", Pattern.CASE_INSENSITIVE);
      if (!re.matcher(clean).find()) re = Pattern.compile("^" + q + "\\s*[-\\u2013\\u2014:|]\\s*", Pattern.CASE_INSENSITIVE);
      clean = re.matcher(clean).replaceFirst("");
    }
    return clean.isEmpty() ? t : clean;
  }

  /** "Dua Lipa Live from the Royal Albert Hall (2024) FLAC" -> "Live from the Royal Albert Hall (2024)". */
  static String displayTitle(String title, String artist) {
    String raw = title == null ? "" : title;
    String t = ytDisplayTitle(raw, artist);
    String a = sanitizeArtist(artist);
    if (!a.isEmpty() && t.equals(raw)) {
      String s = Pattern.compile("^" + Pattern.quote(a) + "(?![\\w])\\s*", Pattern.CASE_INSENSITIVE).matcher(t).replaceFirst("").trim();
      if (!s.isEmpty()) t = s;
    }
    t = Pattern.compile("\\s*[\\(\\[]\\s*" + FMT + "(?:[\\s,/+&-]+" + FMT + ")*\\s*[\\)\\]]", Pattern.CASE_INSENSITIVE)
        .matcher(t).replaceAll("");
    t = Pattern.compile("(?:\\s+|[-\\u2013\\u2014,]\\s*)" + FMT + "(?:[\\s,/+&-]+" + FMT + ")*\\s*$", Pattern.CASE_INSENSITIVE)
        .matcher(t).replaceFirst("").trim();
    return t.isEmpty() ? raw : t;
  }

  /** One per release: the FLAC and the MP3 upload of an album have the same key. */
  static String dedupeKey(String title, String artist) {
    String k = norm(displayTitle(title, artist))
        .replaceAll("\\b(19|20)\\d\\d\\b", "")
        .replaceAll("\\b(the|deluxe|edition|remastered|official)\\b", "")
        .replaceAll("[^a-z0-9]+", "");
    return k.isEmpty() ? norm(title) : k;
  }

  static String lookupTitle(String title, String artist) {
    String t = displayTitle(title, artist)
        .replaceAll("\\s*[\\(\\[][^\\)\\]]*[\\)\\]]", " ")
        .replaceAll("(?i)\\b(multitracks?|stems?|multi-?track|remaster(?:ed)?|deluxe|edition|expanded|bonus)\\b", " ")
        .replaceAll("\\b(19|20)\\d\\d\\b", " ");
    return t.replaceAll("\\s+", " ").trim();
  }

  static String normTitle(String t) {
    return (t == null ? "" : t).toLowerCase(Locale.ROOT).replace("&", "and").replaceAll("[^a-z0-9]+", "");
  }

  static String plainTitle(String t) {
    return (t == null ? "" : t).replaceAll("(?i)\\s*[\\(\\[](?:feat|ft|with|from)[^\\)\\]]*[\\)\\]]", "").trim();
  }

  static String mainArtist(String a) {
    String[] p = (a == null ? "" : a).split("(?i)\\s+(?:featuring|feat\\.?|ft\\.?|with|x|&|and|\\+|,)\\s+|,\\s*|\\s*/\\s*");
    return p.length > 0 ? p[0].trim() : "";
  }

  static boolean titleOk(String want, String got) {
    String w = normTitle(want), g = normTitle(plainTitle(got).replaceAll("\\s*[\\(\\[][^\\)\\]]*[\\)\\]]", " "));
    if (w.length() < 3 || g.length() < 3) return false;
    if (w.equals(g)) return true;
    String a = w.length() < g.length() ? w : g, b = w.length() < g.length() ? g : w;
    return b.startsWith(a) && (double) a.length() / b.length() >= 0.6;
  }

  static boolean artistOk(String want, String got) {
    String w = norm(mainArtist(want)).replaceFirst("^the ", ""), g = norm(got).replaceFirst("^the ", "");
    return !w.isEmpty() && !g.isEmpty() && (w.equals(g) || g.startsWith(w) || w.startsWith(g));
  }

  private static final Pattern PER_TRACK_PNG = Pattern.compile("_\\d+(\\.\\w+)?\\.png$", Pattern.CASE_INSENSITIVE);

  /** A picture the uploader supplied (not one archive.org drew: thumbnails, waveforms, spectrograms). */
  static boolean isUploadedCover(String name, String format, String source, long size) {
    if (name == null || !"original".equals(source)) return false;
    String fmt = format == null ? "" : format;
    if (PER_TRACK_PNG.matcher(name).find() && fmt.equals("PNG")) return false;
    String lower = name.toLowerCase(Locale.ROOT);
    if (!lower.matches(".*\\.(jpe?g|png)$") || lower.matches(".*(thumb|_itemimage|__ia_thumb|waveform|spectrogram).*")) return false;
    if (fmt.toLowerCase(Locale.ROOT).matches(".*(item (tile|image)|thumbnail).*")) return false;
    return size >= 15000 && size < 6000000;
  }

  static int coverRank(String name) {
    return (name == null ? "" : name).toLowerCase(Locale.ROOT).matches(".*(cover|front|folder|artwork|album).*") ? 0 : 1;
  }

  static String songsLine(int n, String year) {
    return n + (n == 1 ? " song" : " songs") + (year == null || year.isEmpty() ? "" : " \u00b7 " + year);
  }

  /** The names searched: the artist's own and the "Also known as" ones (five at most). */
  static List<String> names(String name, List<String> aka) {
    List<String> out = new ArrayList<>();
    List<String> keys = new ArrayList<>();
    List<String> all = new ArrayList<>();
    all.add(name);
    if (aka != null) all.addAll(aka);
    for (String n : all) {
      String c = sanitizeArtist(n).replaceAll("[\"\\\\]", " ").replaceAll("\\s+", " ").trim();
      String k = norm(c);
      if (c.isEmpty() || keys.contains(k)) continue;
      keys.add(k);
      out.add(c);
      if (out.size() >= 5) break;
    }
    return out;
  }

  static boolean featuredCredit(String name) {
    String s = name == null ? "" : name;
    return Pattern.compile("\\s(?:feat\\.?|ft\\.?|featuring)\\s", Pattern.CASE_INSENSITIVE).matcher(s).find()
        || Pattern.compile("[\\(\\[]\\s*(?:feat|ft|featuring)\\b", Pattern.CASE_INSENSITIVE).matcher(s).find();
  }

  static String bigItunesArt(String url) {
    if (url == null) return "";
    Matcher m = Pattern.compile("/\\d+x\\d+bb\\.").matcher(url);
    return m.find() ? m.replaceFirst("/1000x1000bb.") : url;
  }
}
