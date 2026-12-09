package com.markcoleman.amplify;

import android.app.Activity;
import android.app.PictureInPictureParams;
import android.content.ComponentName;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.DocumentsContract;
import android.util.Base64;
import android.util.Rational;
import android.view.Window;
import android.view.WindowManager;
import androidx.activity.result.ActivityResult;
import androidx.annotation.Nullable;
import androidx.annotation.OptIn;
import androidx.core.content.ContextCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.markcoleman.amplify.vlc.VlcEngine;
import com.markcoleman.amplify.vlc.VlcSessionPlayer;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MediaMetadata;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.TrackSelectionParameters;
import androidx.media3.common.Tracks;
import androidx.media3.common.VideoSize;
import androidx.media3.common.text.Cue;
import androidx.media3.common.text.CueGroup;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.session.MediaController;
import androidx.media3.session.SessionToken;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import com.getcapacitor.PermissionState;
import android.location.Location;
import com.google.common.util.concurrent.ListenableFuture;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/**
 * Bridge between the web app and the native player. The page keeps its whole playback logic (queue,
 * reconnects, podcast resume); a small shim in the page stands in for its <audio> element and turns
 * element calls into these methods, and these events back into element events.
 */
@OptIn(markerClass = UnstableApi.class)
// Build 310: "location" is the coarse (city-level) permission, for Stations Near Me.
@CapacitorPlugin(
    name = "AmplifyPlayer",
    permissions = {
      @Permission(alias = "location", strings = {android.Manifest.permission.ACCESS_COARSE_LOCATION})
    })
public class AmplifyPlayerPlugin extends Plugin implements SkipAwarePlayer.Remote {
  private static final long CACHE_LIMIT_BYTES = 629145600;
  private static final List<String> FOLDER_EXTS =
      Arrays.asList(
          "mp3", "m4a", "m4b", "mp4", "aac", "flac", "ogg", "oga", "opus", "wav", "wma", "aiff",
          "aif", "jpg", "jpeg", "png", "webp", "gif",
          // Music videos beside the songs (build 152): listed on their artist's page.
          "m4v", "avi", "mkv", "mov", "wmv", "mpg", "mpeg", "3gp", "flv", "webm");
  private static final int FOLDER_MAX_DEPTH = 12;
  private static final int FOLDER_MAX_FILES = 20000;
  private boolean attached;
  private int carSeq;
  private ListenableFuture<MediaController> controllerFuture;
  private String currentId;
  private boolean lastLive;
  private MediaMetadata lastMeta;
  // Build 238: a song's own cover picture (from the page), so a cast song shows it on the TV.
  @Nullable private byte[] lastArtBytes;
  private final Handler main = new Handler(Looper.getMainLooper());
  private final List<Runnable> pending = new ArrayList();
  private final Player.Listener exoListener = new ExoListener();
  // Video: whether what is loaded carries a picture, its size, and the view that shows it.
  private boolean hasVideo;
  private int videoW, videoH;
  private float videoRatio = 1f;
  private VideoOverlay video;
  private final Runnable progressTick =
      () -> {
        this.progressTick();
      };

  // ---- Google Cast (build 194) ----
  // While castActive, the current item (currentId) plays on the Chromecast: the phone's player is
  // stopped and its events are ignored, and play/pause/seek/stop and the state the page sees come
  // from the Chromecast instead (castSnapshot). Only internet streams are cast.
  @Nullable private CastBridge cast;
  private boolean castActive;
  private String castErrorSentFor;
  private String castUrl;
  private boolean castLiveHint;
  // Build 264: the page says the item has a length (a video of your own, or Plex's conversion of
  // one, which is an .m3u8 but not live), so the Chromecast starts it where asked and it ends.
  private boolean castVodHint;
  private boolean castVideoHint;
  private boolean castPlay;
  private long castStartMs;
  private final Runnable castLoadNow = () -> castSafe("load", this::castLoadNow);
  private final CastBridge.Listener castListener =
      new CastBridge.Listener() {
        @Override public void onCastChanged() { castSafe("changed", () -> notifyListeners("cast", castInfoObj())); }
        @Override public void onCastSessionStarted() { castSafe("takeOver", AmplifyPlayerPlugin.this::castTakeOver); }
        @Override public void onCastSessionEnded(long positionMs, boolean wasPlaying) { castSafe("giveBack", () -> castGiveBack(positionMs)); }
        @Override public void onCastStatus() { castSafe("status", AmplifyPlayerPlugin.this::onCastStatus); }
      };

  /** The plugin, once loaded (build 223: an opened music file is handed to it). */
  static volatile AmplifyPlayerPlugin instance;

  /** Build 223: a music file opened from another app is ready; the page asks for it. */
  void openedFileReady() {
    try { notifyListeners("openfile", new JSObject()); } catch (Throwable ignored) { }
  }

  // ---- Stations Near Me (build 310) ----
  private JSObject locationAccessObj() {
    JSObject o = new JSObject();
    PermissionState st = getPermissionState("location");
    o.put("state", st == null ? "prompt" : st.toString());
    return o;
  }

  /** {state: granted | denied | prompt | prompt-with-rationale}, without asking. */
  @PluginMethod
  public void locationAccess(PluginCall call) {
    call.resolve(locationAccessObj());
  }

  /** Asks for the coarse location permission (when not already granted); resolves as locationAccess. */
  @PluginMethod
  public void requestLocationAccess(PluginCall call) {
    if (getPermissionState("location") == PermissionState.GRANTED) {
      call.resolve(locationAccessObj());
      return;
    }
    requestPermissionForAlias("location", call, "locationAccessDone");
  }

  @PermissionCallback
  private void locationAccessDone(PluginCall call) {
    call.resolve(locationAccessObj());
  }

  /** {maxAgeMs, timeoutMs} -> {lat, lon, accuracy, at}; rejects DENIED, OFF, TIMEOUT or UNAVAILABLE. */
  @PluginMethod
  public void getLocation(PluginCall call) {
    if (getPermissionState("location") != PermissionState.GRANTED) {
      call.reject("Location access isn't allowed", "DENIED");
      return;
    }
    long maxAge = (long) (double) call.getDouble("maxAgeMs", 900000.0);
    long timeout = (long) (double) call.getDouble("timeoutMs", 20000.0);
    main.post(
        () ->
            NearbyLocation.get(
                getContext(),
                maxAge,
                timeout,
                (Location loc, String err) -> {
                  if (loc == null) {
                    call.reject("No location", err == null ? "UNAVAILABLE" : err);
                    return;
                  }
                  JSObject o = new JSObject();
                  o.put("lat", loc.getLatitude());
                  o.put("lon", loc.getLongitude());
                  o.put("accuracy", (double) loc.getAccuracy());
                  o.put("at", loc.getTime());
                  call.resolve(o);
                }));
  }

  /** Opens Amplify's page in Android's Settings (to allow a permission turned down for good). */
  @PluginMethod
  public void openAppSettings(PluginCall call) {
    try {
      Intent i =
          new Intent(
              android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
              Uri.fromParts("package", getContext().getPackageName(), null));
      i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
      getContext().startActivity(i);
      call.resolve();
    } catch (Exception e) {
      call.reject("Couldn't open Settings");
    }
  }

  // ---- sleep timer (build 230; the timer itself is SleepTimer, in PlaybackService) ----
  private JSObject sleepObj(boolean fired) {
    JSObject o = new JSObject();
    PlaybackService s = PlaybackService.instance;
    SleepTimer t = s == null ? null : s.sleep;
    o.put("active", t != null && t.active());
    o.put("endOfItem", t != null && t.isEndOfItem());
    o.put("until", t == null ? 0 : t.until());
    o.put("remaining", t == null ? 0 : t.remainingMs());
    o.put("fired", fired);
    o.put("at", System.currentTimeMillis());
    return o;
  }

  /** {ms} stops playback after ms (fading out at the end); {endOfItem:true} at the end of what is playing; {ms:0} turns it off. */
  // Build 600: the visualizer -- on while it shows (the audio is only measured then), and the
  // levels of what is being heard now.
  @PluginMethod
  public void setViz(PluginCall call) {
    Viz.enabled = Boolean.TRUE.equals(call.getBoolean("on", false));
    call.resolve();
  }

  @PluginMethod
  public void vizLevels(PluginCall call) {
    JSObject r = new JSObject();
    float[] b = Viz.current();
    if (b != null) {
      com.getcapacitor.JSArray a = new com.getcapacitor.JSArray();
      for (float v : b) {
        try { a.put(Math.round(v * 1000) / 1000.0); } catch (Exception ignored) {}
      }
      r.put("bands", a);
    }
    r.put("on", Viz.enabled);
    call.resolve(r);
  }

  @PluginMethod
  public void setSleep(PluginCall call) {
    long ms = Math.max(0L, (long) (double) call.getDouble("ms", 0.0));
    boolean end = Boolean.TRUE.equals(call.getBoolean("endOfItem", false));
    main.post(
        () -> {
          PlaybackService s = PlaybackService.instance;
          if (s == null) {
            call.reject("The player isn't running");
            return;
          }
          if (ms > 0 || end) s.sleep.set(ms, end);
          else s.sleep.cancel();
          call.resolve(sleepObj(false));
        });
  }

  /** Build 231: volume leveling on or off ({on}); {} just reports it. */
  /**
   * Build 237: true while a Favorites cover on Home is pressed to drag it. MainActivity's long
   * click listener on the WebView answers with this, so Android's own long press (a picture's
   * menu or drag) doesn't take the touch away from the drag.
   */
  static volatile boolean holdingTile = false;
  private static long holdSince = 0;

  static boolean holdingTile() {
    // Never stuck on: a press doesn't last a minute.
    if (holdingTile && System.currentTimeMillis() - holdSince > 60000) holdingTile = false;
    return holdingTile;
  }

  /** Build 337: the tour's welcome voice, played by the phone itself (see WelcomeVoice). */
  @PluginMethod
  public void playWelcomeVoice(PluginCall call) {
    String res = WelcomeVoice.play(getContext(), "public/tour-welcome.wav");
    if (res.startsWith("error")) {
      call.reject(res);
      return;
    }
    JSObject o = new JSObject();
    o.put("status", res);
    call.resolve(o);
  }

  @PluginMethod
  public void stopWelcomeVoice(PluginCall call) {
    WelcomeVoice.stop();
    call.resolve();
  }

  @PluginMethod
  public void holdTouch(PluginCall call) {
    holdingTile = Boolean.TRUE.equals(call.getBoolean("on", false));
    holdSince = System.currentTimeMillis();
    call.resolve();
  }

  /** Build 240: the equalizer preset ({preset} to change it); answers {preset, presets}. */
  @PluginMethod
  public void setEq(PluginCall call) {
    String p = call.getString("preset", null);
    if (p != null) PlaybackService.setEq(getContext(), p);
    else {
      // Before the player has started, the saved choice is read here.
      String saved = getContext().getSharedPreferences(PlaybackService.AUDIO_PREFS, Context.MODE_PRIVATE)
          .getString(PlaybackService.KEY_EQ, null);
      if (saved != null && !saved.equals(Equalizer.preset())) Equalizer.setPreset(saved);
    }
    JSObject o = new JSObject();
    o.put("preset", Equalizer.preset());
    JSArray names = new JSArray();
    for (String n : Equalizer.PRESETS.keySet()) names.put(n);
    o.put("presets", names);
    call.resolve(o);
  }

  @PluginMethod
  public void setLeveling(PluginCall call) {
    Boolean on = call.getBoolean("on", null);
    if (on != null) PlaybackService.setLeveling(getContext(), on);
    JSObject o = new JSObject();
    o.put("on", Leveler.enabled);
    call.resolve(o);
  }

  // Build 658: podcast skip lengths in seconds ({back, fwd}); answers what's in force.
  @PluginMethod
  public void setPodcastSkip(PluginCall call) {
    Integer back = call.getInt("back", null);
    Integer fwd = call.getInt("fwd", null);
    if (back == null || fwd == null) PlaybackService.loadPodcastSkip(getContext());
    else PlaybackService.setPodcastSkip(getContext(), back, fwd);
    JSObject o = new JSObject();
    o.put("back", PlaybackService.podcastBackSec);
    o.put("fwd", PlaybackService.podcastFwdSec);
    call.resolve(o);
  }

  @PluginMethod
  public void sleepInfo(PluginCall call) {
    main.post(() -> call.resolve(sleepObj(false)));
  }

  /** The timer went off: stop whatever is playing, and tell the page as a pause from outside. */
  void sleepPause() {
    try {
      if (castActive && cast != null) {
        castPlay = false;
        cast.pause();
      } else if (VlcEngine.isActive()) VlcEngine.pause();
      else {
        ExoPlayer p = exo();
        if (p != null) p.setPlayWhenReady(false);
      }
      emitState(true);
    } catch (Throwable t) {
      CrashLog.note(getContext(), "sleep pause", t);
    }
  }

  void sleepChanged(boolean fired) {
    try { notifyListeners("sleep", sleepObj(fired)); } catch (Throwable ignored) { }
  }

  private static boolean sleepHold() {
    PlaybackService s = PlaybackService.instance;
    return s != null && s.sleep.endHold;
  }

  @PluginMethod
  public void takeOpenedFile(PluginCall call) {
    JSObject o = OpenedFile.take();
    call.resolve(o == null ? new JSObject() : o);
  }

  @Override // com.getcapacitor.Plugin
  public void load() {
    instance = this;
    this.main.post(
        () -> {
          this.connect();
          CrashLog.install(getContext());
          installCastFileSource();
          try {
            this.cast = new CastBridge(getContext(), this.castListener);
            if (!this.cast.supported()) this.cast = null;
            else this.cast.setDiscovery(true);
          } catch (Throwable t) {
            this.cast = null;
          }
        });
  }

  @Override
  protected void handleOnResume() {
    super.handleOnResume();
    pageAwake = true;
    main.post(() -> { if (cast != null) cast.setDiscovery(true); });
  }

  @Override
  protected void handleOnPause() {
    super.handleOnPause();
    pageAwake = false;
    main.post(() -> { if (cast != null) cast.setDiscovery(false); });
  }

  /** Build 196: an error while casting is recorded (Check storage) and never closes the app. */
  private void castSafe(String where, Runnable r) {
    try {
      r.run();
    } catch (Throwable t) {
      CrashLog.note(getContext(), "plugin " + where, t);
    }
  }

  /** The error that closed the app last time (once), and errors caught since (Check storage). */
  @PluginMethod
  public void lastCrash(PluginCall call) {
    JSObject o = new JSObject();
    o.put("text", CrashLog.take(getContext(), false));
    o.put("caught", CrashLog.take(getContext(), true));
    call.resolve(o);
  }

  private JSObject castInfoObj() {
    JSObject o = new JSObject();
    CastBridge c = cast;
    o.put("supported", c != null);
    o.put("available", c != null && c.devicesAvailable());
    o.put("connecting", c != null && c.connecting());
    o.put("connected", c != null && c.connected());
    String name = c == null ? null : c.deviceName();
    o.put("device", name == null ? "" : name);
    o.put("active", castActive);
    return o;
  }

  @PluginMethod
  public void castInfo(PluginCall call) {
    main.post(() -> call.resolve(castInfoObj()));
  }

  /** The Cast button: the device picker, or (while casting) the device's panel with Stop casting. */
  @PluginMethod
  public void castPick(PluginCall call) {
    main.post(
        () -> {
          if (cast == null || getActivity() == null) {
            call.reject("Cast isn't available on this phone");
            return;
          }
          try {
            cast.showPicker(getActivity());
            call.resolve();
          } catch (Throwable t) {
            CrashLog.note(getContext(), "plugin picker", t);
            call.reject(String.valueOf(t.getMessage()));
          }
        });
  }

  @PluginMethod
  public void castEnd(PluginCall call) {
    main.post(
        () -> {
          if (cast != null) cast.endSession();
          call.resolve();
        });
  }

  /** Plays url on the Chromecast as the current item (the phone's player stops). */
  private void startCast(String url, String id, boolean play, long startMs, boolean live, boolean isVideo) {
    leaveVlc();
    SkipAwarePlayer sp = sessionPlayer();
    if (sp != null) {
      sp.exitNativeMode();
      sp.clearOnAir();
    }
    castActive = true;
    castErrorSentFor = null;
    currentId = id;
    castUrl = url;
    castLiveHint = live;
    castVideoHint = isVideo;
    castPlay = play;
    castStartMs = startMs;
    ExoPlayer e = exo();
    if (e != null) {
      e.stop();
      e.clearMediaItems();
    }
    hasVideo = false;
    videoW = videoH = 0;
    if (this.video != null) this.video.hide();
    // The page sends the title and picture just before or after the address: give it a moment.
    main.removeCallbacks(castLoadNow);
    main.postDelayed(castLoadNow, 350L);
    if (cast != null) {
      cast.loading = true;
      cast.wantPlay = play;
    }
    emitState(false);
  }

  private void castLoadNow() {
    if (!castActive || cast == null || castUrl == null) return;
    String title = "", artist = "", art = null;
    MediaMetadata m = lastMeta;
    if (m != null) {
      if (m.title != null) title = m.title.toString();
      if (m.artist != null) artist = m.artist.toString();
      if (lastArtHttp != null) art = lastArtHttp;
      else if (m.artworkUri != null) art = m.artworkUri.toString();
    }
    final boolean local = CastRelay.isLocal(castUrl);
    final boolean live = !local && !castVodHint && CastBridge.liveFor(castUrl, castLiveHint || lastLive);
    final String url = castUrl, t = title, ar = artist, im = art;
    final boolean video = castVideoHint;
    // Build 238: a song or video on the phone: the phone serves it to the Chromecast.
    if (local) {
      final byte[] artBytes = (im == null || !im.startsWith("http")) ? lastArtBytes : null;
      new Thread(() -> {
        String target = null, artUrl = im, ext = "mp3", why = null;
        try {
          String base = CastRelay.get().start();
          ext = CastRelay.extFor(url, localName(url), video);
          target = CastRelay.get().wrapFile(url, ext);
          if (artBytes != null && artBytes.length > 0) {
            String ae = CastRelay.sniffExt(artBytes, Math.min(artBytes.length, 64), false);
            artUrl = CastRelay.get().wrapBytes(artBytes, ae.equals("png") ? "png" : "jpg");
          }
          CrashLog.info(getContext(), "cast a file from the phone (" + ext + ") through " + base);
        } catch (Throwable e) {
          why = String.valueOf(e.getMessage() != null ? e.getMessage() : e);
          CrashLog.info(getContext(), "can't cast a file from the phone (" + e + "): it plays on the phone");
        }
        final String to = target, au = artUrl, kind = ext, whyNot = why;
        main.post(() -> castSafe("loadFile", () -> {
          if (!castActive || cast == null || !url.equals(castUrl)) return;
          if (to == null) { castBackToPhone(whyNot); return; }
          relayAwake(true);
          boolean isVideo = video || CastRelay.isVideoExt(kind);
          cast.load(to, false, t, ar, au, castStartMs, castPlay, isVideo, CastRelay.mimeForExt(kind));
        }));
      }, "cast-file").start();
      return;
    }
    // Build 199: Pluto only lets its own pages read its playlists: the phone hands them over.
    if (CastRelay.needed(url)) {
      new Thread(() -> {
        String target = url;
        try {
          String base = CastRelay.get().start();
          target = CastRelay.get().wrap(url);
          CrashLog.info(getContext(), "cast through the phone's relay " + base);
        } catch (Throwable e) {
          CrashLog.info(getContext(), "cast relay unavailable (" + e + "), casting directly");
        }
        final String to = target;
        final boolean relayed = !to.equals(url);
        main.post(() -> castSafe("loadRelay", () -> {
          if (!castActive || cast == null || !url.equals(castUrl)) return;
          relayAwake(relayed);
          cast.load(to, live, t, ar, im, castStartMs, castPlay, true, "application/x-mpegURL");
        }));
      }, "cast-relay-start").start();
      return;
    }
    relayAwake(false);
    if (!CastBridge.needsSniff(url, video)) {
      cast.load(url, live, t, ar, im, castStartMs, castPlay, video, null);
      return;
    }
    // Build 198: the address doesn't say what it is: look at the stream first.
    new Thread(() -> {
      final String mime = CastBridge.sniffMime(url, video);
      main.post(() -> castSafe("loadSniffed", () -> {
        if (!castActive || cast == null || !url.equals(castUrl)) return;
        cast.load(url, live, t, ar, im, castStartMs, castPlay, video || mime.startsWith("video/"), mime);
      }));
    }, "cast-sniff").start();
  }

  /**
   * Build 238: a file couldn't be cast (no Wi-Fi address for the phone, say): it plays on the
   * phone from where it was, and the page is told why.
   */
  private void castBackToPhone(@Nullable String why) {
    boolean play = castPlay;
    long pos = castStartMs;
    if (cast != null) cast.loading = false;
    castGiveBack(pos);
    ExoPlayer e = exo();
    if (play && e != null) e.setPlayWhenReady(true);
    JSObject o = new JSObject();
    o.put("message", "Couldn\u2019t cast this from the phone" + (why != null && !why.isEmpty() ? " (" + why + ")" : "") + ", so it\u2019s playing here");
    notifyListeners("castNote", o);
  }

  /** Build 238: the relay reads Android's documents (content://) as well as plain files. */
  private void installCastFileSource() {
    final ContentResolver cr = getContext().getContentResolver();
    final CastRelay.FileSource plain = CastRelay.fileSource;
    CastRelay.fileSource = new CastRelay.FileSource() {
      @Override public long size(String uri) throws Exception {
        if (!uri.startsWith("content:")) return plain.size(uri);
        try (android.content.res.AssetFileDescriptor afd = cr.openAssetFileDescriptor(Uri.parse(uri), "r")) {
          if (afd != null && afd.getLength() >= 0) return afd.getLength();
        }
        try (Cursor c = cr.query(Uri.parse(uri), new String[] {android.provider.OpenableColumns.SIZE}, null, null, null)) {
          if (c != null && c.moveToFirst() && !c.isNull(0)) return c.getLong(0);
        }
        return -1;
      }
      @Override public java.io.InputStream open(String uri, long offset) throws Exception {
        if (!uri.startsWith("content:")) return plain.open(uri, offset);
        android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(Uri.parse(uri), "r");
        if (pfd == null) throw new java.io.FileNotFoundException(uri);
        android.os.ParcelFileDescriptor.AutoCloseInputStream in = new android.os.ParcelFileDescriptor.AutoCloseInputStream(pfd);
        if (offset > 0) in.getChannel().position(offset);
        return in;
      }
    };
  }

  /** Build 238: a document's file name (its extension says what it is). */
  @Nullable private String localName(String uri) {
    if (uri == null || !uri.startsWith("content:")) return null;
    try (Cursor c = getContext().getContentResolver().query(Uri.parse(uri), new String[] {android.provider.OpenableColumns.DISPLAY_NAME}, null, null, null)) {
      if (c != null && c.moveToFirst() && !c.isNull(0)) return c.getString(0);
    } catch (Throwable ignored) {
      // No name: the first bytes decide.
    }
    return null;
  }

  // Build 199: while the relay feeds the Chromecast, the phone keeps its Wi-Fi and processor
  // awake (screen off included); released when casting moves on or ends.
  private android.os.PowerManager.WakeLock relayWake;
  private android.net.wifi.WifiManager.WifiLock relayWifi;
  private void relayAwake(boolean on) {
    try {
      if (on) {
        if (relayWake == null) {
          android.os.PowerManager pm = (android.os.PowerManager) getContext().getSystemService(Context.POWER_SERVICE);
          relayWake = pm.newWakeLock(android.os.PowerManager.PARTIAL_WAKE_LOCK, "Amplify:castRelay");
          relayWake.setReferenceCounted(false);
        }
        if (relayWifi == null) {
          android.net.wifi.WifiManager wm = (android.net.wifi.WifiManager) getContext().getApplicationContext().getSystemService(Context.WIFI_SERVICE);
          int mode = Build.VERSION.SDK_INT >= 29 ? android.net.wifi.WifiManager.WIFI_MODE_FULL_LOW_LATENCY : android.net.wifi.WifiManager.WIFI_MODE_FULL_HIGH_PERF;
          relayWifi = wm.createWifiLock(mode, "Amplify:castRelay");
          relayWifi.setReferenceCounted(false);
        }
        if (!relayWake.isHeld()) relayWake.acquire(6L * 60 * 60 * 1000);
        if (!relayWifi.isHeld()) relayWifi.acquire();
      } else {
        if (relayWake != null && relayWake.isHeld()) relayWake.release();
        if (relayWifi != null && relayWifi.isHeld()) relayWifi.release();
      }
    } catch (Throwable e) {
      CrashLog.note(getContext(), "relay locks", e);
    }
  }

  /** Build 198: the cast log (attempts, outcomes, errors), read fresh for Check storage. */
  @PluginMethod
  public void castLog(PluginCall call) {
    JSObject o = new JSObject();
    o.put("caught", CrashLog.take(getContext(), true));
    call.resolve(o);
  }

  /** A session started: what the phone is playing (a stream) moves to the Chromecast. */
  private void castTakeOver() {
    if (castActive || cast == null || currentId == null) return;
    castVodHint = false;
    // Build 238: a video of your own playing in VLC moves to the Chromecast too, where it was.
    if (VlcEngine.isActive()) {
      String vu = VlcEngine.sourceUriString();
      if (vu == null || !CastRelay.isLocal(vu)) return;
      startCast(vu, currentId, VlcEngine.isPlaying(), Math.max(0L, VlcEngine.positionMs()), false, true);
      return;
    }
    SkipAwarePlayer sp = sessionPlayer();
    if (sp != null && sp.isNativeMode()) return; // Android Auto's own queue stays in the car
    ExoPlayer e = exo();
    if (e == null) return;
    MediaItem cur = e.getCurrentMediaItem();
    if (cur == null || cur.localConfiguration == null) return;
    String url = cur.localConfiguration.uri.toString();
    boolean local = CastRelay.isLocal(url);
    if (!CastBridge.castable(url) && !local) return;
    boolean playing = e.getPlayWhenReady();
    boolean live = !local && (e.isCurrentMediaItemLive() || e.getDuration() == C.TIME_UNSET);
    long pos = live ? 0L : Math.max(0L, e.getCurrentPosition());
    // Build 264: what the phone's player knows has a length isn't sent as live (an .m3u8 can be either).
    castVodHint = !live;
    startCast(url, currentId, playing, pos, live, hasVideo);
  }

  /** The session ended: the item comes back to the phone, paused where the Chromecast was. */
  private void castGiveBack(long positionMs) {
    main.removeCallbacks(castLoadNow);
    relayAwake(false);
    if (!castActive) return;
    castActive = false;
    String url = castUrl;
    ExoPlayer e = exo();
    if (url == null || e == null || currentId == null) return;
    boolean live = !CastRelay.isLocal(url) && !castVodHint && CastBridge.liveFor(url, castLiveHint || lastLive);
    MediaItem.Builder b = new MediaItem.Builder().setUri(url).setMediaId(currentId);
    if (url.toLowerCase().contains(".m3u8")) b.setMimeType("application/x-mpegURL");
    if (lastMeta != null) b.setMediaMetadata(lastMeta);
    e.setMediaItem(b.build(), live ? 0L : Math.max(0L, positionMs));
    e.prepare();
    e.setPlayWhenReady(false);
    main.removeCallbacks(progressTick);
    emitState(true);
  }

  private void onCastStatus() {
    if (!castActive || cast == null || currentId == null) return;
    int ps = cast.playerState();
    String failNote = cast.takeFailNote();
    if (failNote != null
        || (ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_IDLE
            && cast.idleReason() == com.google.android.gms.cast.MediaStatus.IDLE_REASON_ERROR)) {
      if (castErrorSentFor != null && castErrorSentFor.equals(currentId) && failNote == null) return;
      castErrorSentFor = currentId;
      JSObject o = new JSObject();
      o.put("id", currentId);
      // Not a network code (2xxx): the page mustn't keep retrying what the Chromecast refused.
      o.put("code", 4005);
      // Build 495: or the Roku.
      String kind = cast.kindName();
      o.put("name", kind + " couldn't play it" + (failNote != null ? " (" + failNote + ")" : ""));
      o.put("message", "The " + kind + " couldn't play this" + (failNote != null ? " (" + failNote + ")" : ""));
      o.put("cast", true);
      notifyListeners("error", o);
      return;
    }
    emitState(true);
    main.removeCallbacks(progressTick);
    if (ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_PLAYING) main.postDelayed(progressTick, 500);
  }

  private JSObject castSnapshot() {
    JSObject o = new JSObject();
    o.put("id", currentId);
    o.put("onAirTitle", "");
    o.put("onAirArtist", "");
    CastBridge c = cast;
    int ps = c == null ? 0 : c.playerState();
    long d = c == null ? -1L : c.duration();
    // Build 238: a file from the phone always has a length (its address may not say so).
    boolean live = c != null && !CastRelay.isLocal(castUrl)
        && !castVodHint
        && (c.live() || CastBridge.liveFor(castUrl == null ? "" : castUrl, castLiveHint || lastLive));
    o.put("position", (c == null ? 0L : c.position()) / 1000.0d);
    o.put("duration", live || d <= 0 ? -1.0d : d / 1000.0d);
    o.put("live", live);
    boolean playing = ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_PLAYING;
    o.put("isPlaying", playing);
    o.put("playWhenReady", c != null && c.wantPlay);
    String st;
    if (playing || ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_PAUSED) st = "ready";
    else if (ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_BUFFERING
        || ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_LOADING
        || (c != null && c.loading)) st = "buffering";
    else if (ps == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_IDLE
        && c != null && c.idleReason() == com.google.android.gms.cast.MediaStatus.IDLE_REASON_FINISHED) st = "ended";
    else st = "idle";
    o.put("state", st);
    o.put("at", System.currentTimeMillis());
    o.put("cast", true);
    String name = c == null ? null : c.deviceName();
    o.put("castDevice", name == null ? "" : name);
    return o;
  }

  public void connect() {
    ListenableFuture<MediaController> listenableFutureBuildAsync =
        new MediaController.Builder(
                getContext(),
                new SessionToken(
                    getContext(),
                    new ComponentName(getContext(), (Class<?>) PlaybackService.class)))
            .buildAsync();
    this.controllerFuture = listenableFutureBuildAsync;
    listenableFutureBuildAsync.addListener(
        this::attach, ContextCompat.getMainExecutor(getContext()));
  }

  public void attach() {
    PlaybackService playbackService = PlaybackService.instance;
    if (playbackService == null) {
      this.main.postDelayed(this::attach, 100L);
      return;
    }
    playbackService.player.setRemote(this);
    playbackService.player.setOnNativeModeStart(
        () -> {
          this.onCarTookOver();
        });
    playbackService.player.setOnAirListener(
        (StreamTitle streamTitle) -> {
          this.emitOnAir(streamTitle);
        });
    playbackService.exo.addListener(this.exoListener);
    VlcEngine.setListener(this.vlcListener);
    this.attached = true;
    ArrayList arrayList = new ArrayList(this.pending);
    this.pending.clear();
    Iterator it = arrayList.iterator();
    while (it.hasNext()) {
      ((Runnable) it.next()).run();
    }
  }

  @Override // com.getcapacitor.Plugin
  protected void handleOnDestroy() {
    this.main.post(
        () -> {
          PlaybackService playbackService = PlaybackService.instance;
          if (playbackService != null) {
            playbackService.player.setRemote(null);
            playbackService.player.setOnNativeModeStart(null);
            playbackService.player.setOnAirListener(null);
            playbackService.exo.removeListener(this.exoListener);
          }
          if (VlcEngine.getListener() == this.vlcListener) VlcEngine.setListener(null);
          this.attached = false;
          this.main.removeCallbacks(this.progressTick);
          if (this.video != null) {
            this.video.release();
            this.video = null;
          }
          ListenableFuture<MediaController> listenableFuture = this.controllerFuture;
          if (listenableFuture != null) {
            MediaController.releaseFuture(listenableFuture);
          }
        });
  }

  private ExoPlayer exo() {
    PlaybackService playbackService = PlaybackService.instance;
    if (playbackService == null) {
      return null;
    }
    return playbackService.exo;
  }

  public SkipAwarePlayer sessionPlayer() {
    PlaybackService playbackService = PlaybackService.instance;
    if (playbackService == null) {
      return null;
    }
    return playbackService.player;
  }

  private void run(final PluginCall pluginCall, final Runnable runnable) {
    this.main.post(
        () -> {
          Runnable runnable2 =
              () -> {
                try {
                  runnable.run();
                } catch (Exception e) {
                  pluginCall.reject(String.valueOf(e.getMessage()));
                }
              };
          if (!this.attached || exo() == null) {
            this.pending.add(runnable2);
          } else {
            runnable2.run();
          }
        });
  }

  /** Build 207: false while the app is in the background (its page may not run until it returns). */
  private volatile boolean pageAwake = true;

  @Override
  public boolean onRemote(String action) {
    if (!hasListeners("remote")) return false;
    // Build 207: Pause from the home screen widget, the notification or the lock screen used to
    // wait for the page, which Android holds while the app is in the background, so nothing
    // happened until the app was opened again. Pause and Stop now stop the sound here at once;
    // Play does too while the app is in the background. The page is still told, so it catches
    // up (its handlers do nothing when it already matches).
    try {
      if ("pause".equals(action) || "stop".equals(action)) nativePauseNow();
      else if ("play".equals(action) && !pageAwake) nativePlayNow();
    } catch (Throwable t) {
      CrashLog.note(getContext(), "plugin remote " + action, t);
    }
    JSObject o = new JSObject();
    o.put("action", action);
    notifyListeners("remote", o);
    return true;
  }

  private void onMain(Runnable r) {
    if (Looper.myLooper() == Looper.getMainLooper()) r.run();
    else main.post(r);
  }

  /** Same as pause() below, without a call from the page. */
  private void nativePauseNow() {
    onMain(
        () -> {
          if (castActive && cast != null) {
            castPlay = false;
            cast.pause();
          } else if (VlcEngine.isActive()) VlcEngine.pause();
          else {
            ExoPlayer p = exo();
            if (p != null) p.setPlayWhenReady(false);
          }
        });
  }

  /**
   * Same as play() below, for a Play pressed while the app is in the background. A stream that
   * failed is left for the page, which starts it over properly when it next runs.
   */
  private void nativePlayNow() {
    onMain(
        () -> {
          if (VlcEngine.isActive()) {
            VlcEngine.play();
            return;
          }
          if (castActive && cast != null) {
            if (cast.loading || cast.playerState() == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_IDLE) return;
            castPlay = true;
            cast.play();
            return;
          }
          ExoPlayer p = exo();
          if (p == null || p.getMediaItemCount() == 0 || p.getPlayerError() != null) return;
          if (p.getPlaybackState() == Player.STATE_IDLE) return;
          if (p.getPlaybackState() == Player.STATE_ENDED) return;
          p.setPlayWhenReady(true);
        });
  }

  @PluginMethod
  public void load(final PluginCall pluginCall) {
    final String string = pluginCall.getString("url");
    final String string2 = pluginCall.getString("id", "");
    final boolean zEquals = Boolean.TRUE.equals(pluginCall.getBoolean("play", false));
    final double dDoubleValue = pluginCall.getDouble("start", Double.valueOf(0.0d)).doubleValue();
    Double dValueOf = Double.valueOf(1.0d);
    final Double d = pluginCall.getDouble("rate", dValueOf);
    final Double d2 = pluginCall.getDouble("volume", dValueOf);
    // A video of your own can bring subtitle files from beside it, and says whether subtitles
    // should show.
    final JSArray subs = pluginCall.getArray("subs");
    final Boolean textOff = pluginCall.getBoolean("textOff", null);
    // Build 159: a video of your own plays in VLC, in the same place and with the same controls.
    final boolean useVlc = "vlc".equals(pluginCall.getString("engine", ""));
    final boolean vlcHw = !Boolean.FALSE.equals(pluginCall.getBoolean("hw", true));
    // Privacy mode: not played while the car is connected.
    final boolean priv = Boolean.TRUE.equals(pluginCall.getBoolean("priv", false));
    CarPrivacy.privateItem = priv;
    if (priv && CarPrivacy.carConnected(getContext())) {
      run(
          pluginCall,
          () -> {
            CarPrivacy.privateItem = false;
            leaveVlc();
            SkipAwarePlayer sp = sessionPlayer();
            if (sp == null || !sp.isNativeMode()) {
              ExoPlayer p = exo();
              if (p != null) {
                p.stop();
                p.clearMediaItems();
              }
            }
            notifyPrivateCar();
            pluginCall.resolve();
          });
    } else if (string == null || string.isEmpty()) {
      pluginCall.reject("No url");
    } else if (useVlc && !(cast != null && cast.connected() && CastRelay.isLocal(string))) {
      run(
          pluginCall,
          () -> {
            leaveCast();
            loadInVlc(string, string2, zEquals, dDoubleValue, d, d2, subs, textOff, vlcHw);
            pluginCall.resolve();
          });
    } else {
      run(
          pluginCall,
          () -> {
            // Build 194: while casting, a stream goes to the Chromecast. Build 238: so does a
            // song or video on the phone (served to it by CastRelay); a video meant for VLC too.
            boolean local = CastRelay.isLocal(string);
            if (cast != null && cast.connected() && (CastBridge.castable(string) || local)) {
              try {
                castVodHint = Boolean.TRUE.equals(pluginCall.getBoolean("castVod", false));
                startCast(string, string2, zEquals, (long) (dDoubleValue * 1000.0d),
                    !local && Boolean.TRUE.equals(pluginCall.getBoolean("castLive", false)),
                    useVlc || Boolean.TRUE.equals(pluginCall.getBoolean("castVideo", false)));
                pluginCall.resolve();
                return;
              } catch (Throwable t) {
                // Casting it failed: it plays on the phone instead.
                CrashLog.note(getContext(), "plugin startCast", t);
                castActive = false;
              }
            }
            leaveCast();
            leaveVlc();
            ExoPlayer exoPlayerExo = exo();
            SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
            if (skipAwarePlayerSessionPlayer != null) {
              skipAwarePlayerSessionPlayer.exitNativeMode();
              skipAwarePlayerSessionPlayer.clearOnAir();
            }
            MediaItem.Builder mediaId = new MediaItem.Builder().setUri(string).setMediaId(string2);
            if (string.toLowerCase().contains(".m3u8")) {
              mediaId.setMimeType("application/x-mpegURL");
            }
            List<MediaItem.SubtitleConfiguration> side = subtitleConfigs(subs);
            if (!side.isEmpty()) mediaId.setSubtitleConfigurations(side);
            // Each item starts from its own tracks: no track picked by hand for the last one.
            TrackSelectionParameters.Builder tp =
                exoPlayerExo
                    .getTrackSelectionParameters()
                    .buildUpon()
                    .clearOverridesOfType(C.TRACK_TYPE_TEXT)
                    .clearOverridesOfType(C.TRACK_TYPE_AUDIO);
            if (textOff != null) tp.setTrackTypeDisabled(C.TRACK_TYPE_TEXT, textOff);
            exoPlayerExo.setTrackSelectionParameters(tp.build());
            if (this.video != null) this.video.setCues(null);
            this.currentId = string2;
            // A new item: whether it has a picture is for its own tracks to say.
            this.hasVideo = false;
            this.videoW = this.videoH = 0;
            this.videoRatio = 1f;
            if (this.video != null) this.video.hide();
            exoPlayerExo.setMediaItem(mediaId.build(), (long) (dDoubleValue * 1000.0d));
            exoPlayerExo.setPlaybackSpeed(d.floatValue());
            exoPlayerExo.setVolume(d2.floatValue());
            exoPlayerExo.prepare();
            exoPlayerExo.setPlayWhenReady(zEquals);
            pluginCall.resolve();
          });
    }
  }

  @PluginMethod
  public void play(PluginCall call) {
    run(
        call,
        () -> {
          if (VlcEngine.isActive()) {
            VlcEngine.play();
            call.resolve();
            return;
          }
          if (castActive && cast != null) {
            castPlay = true;
            if (cast.loading) cast.wantPlay = true;
            else if (cast.playerState() == com.google.android.gms.cast.MediaStatus.PLAYER_STATE_IDLE) castLoadNow();
            else cast.play();
            call.resolve();
            return;
          }
          ExoPlayer p = exo();
          if (p.getMediaItemCount() == 0) {
            call.reject("Nothing loaded");
            return;
          }
          if (p.getPlaybackState() == Player.STATE_IDLE) p.prepare();
          if (p.getPlaybackState() == Player.STATE_ENDED) p.seekToDefaultPosition();
          p.setPlayWhenReady(true);
          call.resolve();
        });
  }

  @PluginMethod
  public void pause(PluginCall call) {
    run(
        call,
        () -> {
          if (castActive && cast != null) {
            castPlay = false;
            cast.pause();
          } else if (VlcEngine.isActive()) VlcEngine.pause();
          else exo().setPlayWhenReady(false);
          call.resolve();
        });
  }

  @PluginMethod
  public void stop(final PluginCall pluginCall) {
    run(
        pluginCall,
        () -> {
          ExoPlayer exoPlayerExo = exo();
          leaveCast();
          this.currentId = null;
          leaveVlc();
          exoPlayerExo.stop();
          exoPlayerExo.clearMediaItems();
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          if (skipAwarePlayerSessionPlayer != null) {
            skipAwarePlayerSessionPlayer.setOverrideMetadata(null, false);
            skipAwarePlayerSessionPlayer.setSkipEnabled(false, false, false);
            skipAwarePlayerSessionPlayer.setPageQueue(null, null);
          }
          this.lastMeta = null;
          pluginCall.resolve();
        });
  }

  @PluginMethod
  public void seek(PluginCall call) {
    double pos = call.getDouble("position", 0.0);
    run(
        call,
        () -> {
          if (castActive && cast != null) {
            castStartMs = (long) (pos * 1000);
            cast.seek((long) (pos * 1000));
          } else if (VlcEngine.isActive()) VlcEngine.seekTo((long) (pos * 1000));
          else exo().seekTo((long) (pos * 1000));
          call.resolve();
        });
  }

  @PluginMethod
  public void setVolume(PluginCall call) {
    Double v = call.getDouble("volume", 1.0);
    run(
        call,
        () -> {
          if (VlcEngine.isActive()) VlcEngine.setVolume(v.floatValue());
          else exo().setVolume(v.floatValue());
          call.resolve();
        });
  }

  @PluginMethod
  public void setRate(PluginCall call) {
    Double r = call.getDouble("rate", 1.0);
    run(
        call,
        () -> {
          if (VlcEngine.isActive()) VlcEngine.changeRate(Math.max(0.25f, r.floatValue()));
          else exo().setPlaybackSpeed(Math.max(0.25f, r.floatValue()));
          call.resolve();
        });
  }

  @PluginMethod
  public void setSkip(final PluginCall pluginCall) {
    final boolean zEquals = Boolean.TRUE.equals(pluginCall.getBoolean("next", false));
    final boolean zEquals2 = Boolean.TRUE.equals(pluginCall.getBoolean("prev", false));
    final boolean zEquals3 = Boolean.TRUE.equals(pluginCall.getBoolean("podcast", false));
    run(
        pluginCall,
        () -> {
          sessionPlayer().setSkipEnabled(zEquals, zEquals2, zEquals3);
          pluginCall.resolve();
        });
  }

  private JSObject onAirJson(StreamTitle streamTitle) {
    String str;
    JSObject jSObject = new JSObject();
    jSObject.put("id", this.currentId);
    String str2 = "";
    jSObject.put("title", streamTitle == null ? "" : streamTitle.title);
    if (streamTitle == null) {
      str = "";
    } else {
      str = streamTitle.artist;
    }
    jSObject.put("artist", str);
    if (streamTitle != null) {
      str2 = streamTitle.raw;
    }
    jSObject.put("raw", str2);
    return jSObject;
  }

  public void emitOnAir(StreamTitle streamTitle) {
    if (this.currentId == null) {
      return;
    }
    notifyListeners("onair", onAirJson(streamTitle));
  }

  @PluginMethod
  public void onAirNow(final PluginCall pluginCall) {
    run(
        pluginCall,
        () -> {
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          pluginCall.resolve(
              onAirJson(
                  skipAwarePlayerSessionPlayer == null
                      ? null
                      : skipAwarePlayerSessionPlayer.getOnAir()));
        });
  }

  private volatile String lastArtHttp = null;

  @PluginMethod
  public void setMetadata(final PluginCall pluginCall) {
    MediaMetadata.Builder isPlayable =
        new MediaMetadata.Builder()
            .setTitle(pluginCall.getString("title", ""))
            .setArtist(pluginCall.getString("artist", ""))
            .setAlbumTitle(pluginCall.getString("album", ""))
            .setIsPlayable(true);
    final boolean zEquals = Boolean.TRUE.equals(pluginCall.getBoolean("live", false));
    String string = pluginCall.getString("artUrl");
    String string2 = pluginCall.getString("artData");
    this.lastArtHttp = null;
    if (string2 != null && !string2.isEmpty()) {
      byte[] bArrShrinkArt = shrinkArt(string2);
      if (bArrShrinkArt != null) {
        isPlayable.setArtworkData(bArrShrinkArt, 3);
      }
      this.lastArtBytes = bArrShrinkArt;
    } else if (string != null && string.startsWith("http")) {
      isPlayable.setArtworkUri(ArtProvider.uriFor(string));
      this.lastArtHttp = string;
      this.lastArtBytes = null;
    } else {
      this.lastArtBytes = null;
    }
    final MediaMetadata mediaMetadataBuild = isPlayable.build();
    run(
        pluginCall,
        () -> {
          String str;
          this.lastMeta = mediaMetadataBuild;
          this.lastLive = zEquals;
          VlcSessionPlayer vsp = VlcSessionPlayer.getCurrent();
          if (vsp != null) vsp.setMetadata(mediaMetadataBuild);
          sessionPlayer().setOverrideMetadata(mediaMetadataBuild, zEquals);
          ExoPlayer exoPlayerExo = exo();
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          MediaItem currentMediaItem =
              exoPlayerExo == null ? null : exoPlayerExo.getCurrentMediaItem();
          if (currentMediaItem != null
              && skipAwarePlayerSessionPlayer != null
              && !skipAwarePlayerSessionPlayer.isNativeMode()
              && (str = this.currentId) != null
              && str.equals(currentMediaItem.mediaId)) {
            try {
              exoPlayerExo.replaceMediaItem(
                  exoPlayerExo.getCurrentMediaItemIndex(),
                  currentMediaItem.buildUpon().setMediaMetadata(mediaMetadataBuild).build());
            } catch (Exception unused) {
            }
          }
          pluginCall.resolve();
        });
  }

  private static byte[] shrinkArt(String str) {
    try {
      byte[] bArrDecode = Base64.decode(str, 0);
      Bitmap bitmapDecodeByteArray =
          BitmapFactory.decodeByteArray(bArrDecode, 0, bArrDecode.length);
      if (bitmapDecodeByteArray == null) {
        return null;
      }
      int iMax = Math.max(bitmapDecodeByteArray.getWidth(), bitmapDecodeByteArray.getHeight());
      if (iMax > 512) {
        float f = 512.0f / iMax;
        bitmapDecodeByteArray =
            Bitmap.createScaledBitmap(
                bitmapDecodeByteArray,
                Math.max(1, Math.round(bitmapDecodeByteArray.getWidth() * f)),
                Math.max(1, Math.round(bitmapDecodeByteArray.getHeight() * f)),
                true);
      }
      ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
      bitmapDecodeByteArray.compress(Bitmap.CompressFormat.JPEG, 85, byteArrayOutputStream);
      return byteArrayOutputStream.toByteArray();
    } catch (Exception unused) {
      return null;
    }
  }

  private File cacheDir() {
    File file = new File(getContext().getCacheDir(), "audio");
    if (!file.exists()) {
      file.mkdirs();
    }
    return file;
  }

  private static String safeKey(String str) {
    return str == null ? "" : str.replaceAll("[^A-Za-z0-9_-]", "");
  }

  @PluginMethod
  public void cacheCheck(PluginCall call) {
    String key = safeKey(call.getString("key"));
    JSObject o = new JSObject();
    File f = new File(cacheDir(), key + ".bin");
    if (!key.isEmpty() && f.exists() && f.length() > 0) {
      f.setLastModified(System.currentTimeMillis());
      o.put("url", Uri.fromFile(f).toString());
    }
    call.resolve(o);
  }

  @PluginMethod
  public void cacheWrite(PluginCall call) {
    String key = safeKey(call.getString("key"));
    String data = call.getString("data", "");
    boolean first = Boolean.TRUE.equals(call.getBoolean("first", false));
    if (key.isEmpty()) {
      call.reject("Bad key");
      return;
    }
    try (FileOutputStream out = new FileOutputStream(new File(cacheDir(), key + ".part"), !first)) {
      out.write(Base64.decode(data, Base64.DEFAULT));
      call.resolve();
    } catch (Exception e) {
      call.reject("Write failed: " + e.getMessage());
    }
  }

  @PluginMethod
  public void cacheFinish(PluginCall call) {
    String key = safeKey(call.getString("key"));
    File part = new File(cacheDir(), key + ".part");
    File done = new File(cacheDir(), key + ".bin");
    if (key.isEmpty() || !part.exists()) {
      call.reject("Nothing written");
      return;
    }
    done.delete();
    if (!part.renameTo(done)) {
      call.reject("Rename failed");
      return;
    }
    trimCache(done);
    JSObject o = new JSObject();
    o.put("url", Uri.fromFile(done).toString());
    call.resolve(o);
  }

  private void trimCache(File file) {
    File[] fileArrListFiles = cacheDir().listFiles();
    if (fileArrListFiles == null) {
      return;
    }
    Arrays.sort(
        fileArrListFiles,
        (Object obj, Object obj2) -> {
          return Long.compare(((File) obj).lastModified(), ((File) obj2).lastModified());
        });
    long length = 0;
    for (File file2 : fileArrListFiles) {
      length += file2.length();
    }
    for (File file3 : fileArrListFiles) {
      if (length <= 629145600) {
        return;
      }
      if (!file3.equals(file)) {
        length -= file3.length();
        file3.delete();
      }
    }
  }

  @PluginMethod
  public void pickMusicFolder(PluginCall call) {
    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    i.addFlags(
        Intent.FLAG_GRANT_READ_URI_PERMISSION
            | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    startActivityForResult(call, i, "onMusicFolderPicked");
  }

  @ActivityCallback
  private void onMusicFolderPicked(PluginCall call, ActivityResult result) {
    if (call == null) return;
    Intent data = result.getData();
    if (result.getResultCode() != Activity.RESULT_OK || data == null || data.getData() == null) {
      JSObject o = new JSObject();
      o.put("cancelled", true);
      call.resolve(o);
      return;
    }
    Uri tree = data.getData();
    ContentResolver cr = getContext().getContentResolver();
    try {
      // Write too, when given, so Info & Tags can save edited tags into the songs.
      int keep =
          Intent.FLAG_GRANT_READ_URI_PERMISSION
              | (data.getFlags() & Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
      cr.takePersistableUriPermission(tree, keep);
    } catch (Exception ignored) {
      try {
        cr.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION);
      } catch (Exception ignored2) {
        // A one-off grant is still enough to import from.
      }
    }
    new Thread(
            () -> {
              try {
                call.resolve(walkTree(cr, tree));
              } catch (Exception e) {
                call.reject("Could not read that folder: " + e.getMessage());
              }
            })
        .start();
  }

  // ---- Automatic backups (build 373, see BackupFiles) ----
  // The folder is picked once (read and write kept); the page decides when to back up and
  // hands over the text. A folder whose access has gone rejects with code NO_ACCESS.
  @PluginMethod
  public void pickBackupFolder(PluginCall call) {
    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    i.addFlags(
        Intent.FLAG_GRANT_READ_URI_PERMISSION
            | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    startActivityForResult(call, i, "onBackupFolderPicked");
  }

  @ActivityCallback
  private void onBackupFolderPicked(PluginCall call, ActivityResult result) {
    if (call == null) return;
    Intent data = result.getData();
    if (result.getResultCode() != Activity.RESULT_OK || data == null || data.getData() == null) {
      JSObject o = new JSObject();
      o.put("cancelled", true);
      call.resolve(o);
      return;
    }
    Uri tree = data.getData();
    ContentResolver cr = getContext().getContentResolver();
    try {
      cr.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
    } catch (Exception e) {
      call.reject("Amplify wasn't allowed to save in that folder", "NO_ACCESS");
      return;
    }
    JSObject o = new JSObject();
    o.put("treeUri", tree.toString());
    o.put("name", displayName(cr, BackupFiles.rootDoc(tree)));
    call.resolve(o);
  }

  private boolean backupAccess(Uri tree) {
    for (android.content.UriPermission p : getContext().getContentResolver().getPersistedUriPermissions()) {
      if (p.getUri().equals(tree) && p.isWritePermission() && p.isReadPermission()) return true;
    }
    return false;
  }

  private JSObject backupEntry(BackupFiles.Entry e) {
    JSObject f = new JSObject();
    f.put("name", e.name);
    f.put("uri", e.uri.toString());
    f.put("size", e.size);
    f.put("lastModified", e.modified);
    return f;
  }

  @PluginMethod
  public void backupWrite(PluginCall call) {
    String treeS = call.getString("tree"), name = call.getString("name"), text = call.getString("text");
    int keep = call.getInt("keep", 8);
    if (treeS == null || name == null || text == null) { call.reject("tree, name and text"); return; }
    new Thread(() -> {
      try {
        Uri tree = Uri.parse(treeS);
        if (!backupAccess(tree)) { call.reject("No access to the backup folder", "NO_ACCESS"); return; }
        java.util.List<String> removed = new java.util.ArrayList<>();
        BackupFiles.Entry e = BackupFiles.write(getContext().getContentResolver(), tree, name, text, keep, removed);
        JSObject o = backupEntry(e);
        JSArray r = new JSArray();
        for (String n : removed) r.put(n);
        o.put("removed", r);
        call.resolve(o);
      } catch (SecurityException se) {
        call.reject("No access to the backup folder", "NO_ACCESS");
      } catch (Exception ex) {
        call.reject(String.valueOf(ex.getMessage()));
      }
    }).start();
  }

  @PluginMethod
  public void backupList(PluginCall call) {
    String treeS = call.getString("tree");
    if (treeS == null) { call.reject("tree"); return; }
    new Thread(() -> {
      try {
        Uri tree = Uri.parse(treeS);
        if (!backupAccess(tree)) { call.reject("No access to the backup folder", "NO_ACCESS"); return; }
        JSArray files = new JSArray();
        for (BackupFiles.Entry e : BackupFiles.list(getContext().getContentResolver(), tree)) files.put(backupEntry(e));
        JSObject o = new JSObject();
        o.put("files", files);
        call.resolve(o);
      } catch (SecurityException se) {
        call.reject("No access to the backup folder", "NO_ACCESS");
      } catch (Exception ex) {
        call.reject(String.valueOf(ex.getMessage()));
      }
    }).start();
  }

  @PluginMethod
  public void backupRead(PluginCall call) {
    String uriS = call.getString("uri");
    if (uriS == null) { call.reject("uri"); return; }
    new Thread(() -> {
      try {
        JSObject o = new JSObject();
        o.put("text", BackupFiles.read(getContext().getContentResolver(), Uri.parse(uriS)));
        call.resolve(o);
      } catch (SecurityException se) {
        call.reject("No access to the backup folder", "NO_ACCESS");
      } catch (Exception ex) {
        call.reject(String.valueOf(ex.getMessage()));
      }
    }).start();
  }

  // ---- Movies and TV shows on the phone (see VideoLibrary) ----
  @PluginMethod
  public void pickVideoFolder(PluginCall call) {
    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    i.addFlags(
        Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    startActivityForResult(call, i, "onVideoFolderPicked");
  }

  @ActivityCallback
  private void onVideoFolderPicked(PluginCall call, ActivityResult result) {
    if (call == null) return;
    Intent data = result.getData();
    if (result.getResultCode() != Activity.RESULT_OK || data == null || data.getData() == null) {
      JSObject o = new JSObject();
      o.put("cancelled", true);
      call.resolve(o);
      return;
    }
    Uri tree = data.getData();
    ContentResolver cr = getContext().getContentResolver();
    try {
      // Kept, so the videos still play (and the folder can be scanned again) after a restart.
      cr.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION);
    } catch (Exception ignored) {
    }
    new Thread(
            () -> {
              try {
                call.resolve(VideoLibrary.walk(cr, tree));
              } catch (Exception e) {
                call.reject("Could not read that folder: " + e.getMessage());
              }
            })
        .start();
  }

  /** Lists a folder picked earlier again (new or removed videos). */
  @PluginMethod
  public void rescanVideoFolder(PluginCall call) {
    String t = call.getString("treeUri");
    if (t == null || t.isEmpty()) {
      call.reject("No folder");
      return;
    }
    ContentResolver cr = getContext().getContentResolver();
    new Thread(
            () -> {
              try {
                call.resolve(VideoLibrary.walk(cr, Uri.parse(t)));
              } catch (Exception e) {
                call.reject("That folder can't be read any more: " + e.getMessage());
              }
            })
        .start();
  }

  /** A folder taken out of the library gives its read permission back. */
  @PluginMethod
  public void forgetVideoFolder(PluginCall call) {
    String t = call.getString("treeUri");
    if (t != null && !t.isEmpty()) {
      try {
        getContext()
            .getContentResolver()
            .releasePersistableUriPermission(Uri.parse(t), Intent.FLAG_GRANT_READ_URI_PERMISSION);
      } catch (Exception ignored) {
      }
    }
    call.resolve();
  }

  /** Length, picture size and a poster still for one video (off the main thread). */
  @PluginMethod
  public void videoInfo(PluginCall call) {
    String u = call.getString("uri");
    boolean thumb = !Boolean.FALSE.equals(call.getBoolean("thumb", true));
    if (u == null || u.isEmpty()) {
      call.reject("No uri");
      return;
    }
    Context ctx = getContext();
    new Thread(() -> call.resolve(VideoLibrary.info(ctx, u, thumb))).start();
  }

  // ---- Choose Thumbnail (build 380): any frame of a video as its still ----
  // One reader stays open on the video while the person looks for a frame (opening it is the
  // slow part). Build 381: a frame that takes too long gives up on that reader (some phones'
  // decoders stall on an exact frame) and tries again with a new one and the nearest key frame;
  // anything going wrong is reported rather than leaving the page waiting.
  private final java.util.concurrent.ExecutorService frames =
      java.util.concurrent.Executors.newSingleThreadExecutor();
  private final java.util.concurrent.ExecutorService frameWork =
      java.util.concurrent.Executors.newCachedThreadPool();
  private volatile android.media.MediaMetadataRetriever frameReader;
  private volatile String frameUri;

  private void releaseFrameReader() {
    if (frameReader != null) {
      final android.media.MediaMetadataRetriever r = frameReader;
      frameWork.execute(
          () -> {
            try {
              r.release();
            } catch (Throwable ignored) {
            }
          });
    }
    frameReader = null;
    frameUri = null;
  }

  private android.media.MediaMetadataRetriever frameReaderFor(Context ctx, String u) throws Exception {
    if (frameReader == null || !u.equals(frameUri)) {
      releaseFrameReader();
      android.media.MediaMetadataRetriever r = new android.media.MediaMetadataRetriever();
      r.setDataSource(ctx, Uri.parse(u));
      frameReader = r;
      frameUri = u;
    }
    return frameReader;
  }

  private JSObject frameWithin(Context ctx, android.media.MediaMetadataRetriever r, String u, long ms, boolean exact, boolean save, long secs)
      throws Exception {
    // A reader given up on (it took too long) is let go as soon as it finishes, so it doesn't
    // keep hold of the phone's video decoder.
    java.util.concurrent.Future<JSObject> f =
        frameWork.submit(
            () -> {
              try {
                return VideoLibrary.frame(ctx, r, u, ms, exact, save);
              } finally {
                if (r != frameReader) {
                  try {
                    r.release();
                  } catch (Throwable ignored) {
                  }
                }
              }
            });
    try {
      return f.get(secs, java.util.concurrent.TimeUnit.SECONDS);
    } catch (java.util.concurrent.ExecutionException e) {
      Throwable c = e.getCause();
      throw new Exception(c == null || c.getMessage() == null ? "The picture couldn't be read" : c.getMessage());
    }
  }

  @PluginMethod
  public void videoFrame(PluginCall call) {
    final String u = call.getString("uri");
    if (u == null || u.isEmpty()) {
      call.reject("No uri");
      return;
    }
    final long ms = call.getData().optLong("ms", 0);
    final boolean save = Boolean.TRUE.equals(call.getBoolean("save", false));
    // Build 383: the exact frame (OPTION_CLOSEST) stalled the decoder on Mark's phone; the
    // nearest key frame is used unless the page asks for exact on purpose (it no longer does).
    final boolean exact = Boolean.TRUE.equals(call.getBoolean("exact", false));
    final Context ctx = getContext();
    frames.execute(
        () -> {
          try {
            // Build 384: the phone's software decoder first (see SoftFrame): it doesn't take one of
            // the few hardware decoders, and everything is let go after each frame.
            String softWhy = null;
            try {
              java.util.concurrent.Future<byte[]> f =
                  frameWork.submit(() -> SoftFrame.jpeg(ctx, Uri.parse(u), ms, exact || save, save ? 1280 : 480, 7000));
              byte[] jpg = f.get(9, java.util.concurrent.TimeUnit.SECONDS);
              JSObject o = VideoLibrary.frameResult(ctx, u, jpg, save);
              o.put("via", "software");
              call.resolve(o);
              return;
            } catch (java.util.concurrent.ExecutionException e) {
              Throwable c = e.getCause();
              softWhy = c == null || c.getMessage() == null ? "failed" : c.getMessage();
            } catch (java.util.concurrent.TimeoutException e) {
              softWhy = "took too long";
            }
            // A file the software decoder can't read (an .avi, say): the system's reader, and only
            // ever the nearest key frame (the exact one stalled it).
            android.media.MediaMetadataRetriever r = frameReaderFor(ctx, u);
            JSObject o;
            try {
              o = frameWithin(ctx, r, u, ms, false, save, 6);
            } catch (java.util.concurrent.TimeoutException te) {
              frameReader = null;
              frameUri = null;
              throw new Exception("The phone is taking too long to read this video (" + softWhy + ")");
            }
            o.put("via", "reader");
            o.put("softWhy", softWhy);
            call.resolve(o);
          } catch (Throwable e) {
            call.reject(e.getMessage() == null ? "The video can't be read" : e.getMessage());
          }
        });
  }

  @PluginMethod
  public void videoFrameDone(PluginCall call) {
    frames.execute(this::releaseFrameReader);
    call.resolve();
  }

  /** The name a folder's files are listed under (the start of each relPath). */
  private static String treeRootName(ContentResolver cr, Uri tree) {
    String rootId = DocumentsContract.getTreeDocumentId(tree);
    String rootName = displayName(cr, DocumentsContract.buildDocumentUriUsingTree(tree, rootId));
    if (rootName == null || rootName.isEmpty()) {
      int c = rootId.lastIndexOf(':');
      rootName = c >= 0 ? rootId.substring(c + 1) : rootId;
      int s = rootName.lastIndexOf('/');
      if (s >= 0) rootName = rootName.substring(s + 1);
      if (rootName.isEmpty()) rootName = "Music";
    }
    return rootName;
  }

  private static JSObject walkTree(ContentResolver cr, Uri tree) {
    String rootId = DocumentsContract.getTreeDocumentId(tree);
    String rootName = treeRootName(cr, tree);
    JSArray files = new JSArray();
    int count = 0;
    boolean truncated = false;
    String[] cols = {
      DocumentsContract.Document.COLUMN_DOCUMENT_ID,
      DocumentsContract.Document.COLUMN_DISPLAY_NAME,
      DocumentsContract.Document.COLUMN_MIME_TYPE,
      DocumentsContract.Document.COLUMN_SIZE,
      DocumentsContract.Document.COLUMN_LAST_MODIFIED
    };
    ArrayDeque<String[]> queue = new ArrayDeque<>(); // {docId, relDir, depth}
    queue.add(new String[] {rootId, rootName, "0"});
    while (!queue.isEmpty() && !truncated) {
      String[] dir = queue.poll();
      int depth = Integer.parseInt(dir[2]);
      Uri kids = DocumentsContract.buildChildDocumentsUriUsingTree(tree, dir[0]);
      try (Cursor c = cr.query(kids, cols, null, null, null)) {
        if (c == null) continue;
        while (c.moveToNext()) {
          String id = c.getString(0);
          String name = c.getString(1);
          String mime = c.getString(2);
          if (id == null || name == null || name.startsWith(".")) continue;
          if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) {
            if (depth < FOLDER_MAX_DEPTH) {
              queue.add(new String[] {id, dir[1] + "/" + name, String.valueOf(depth + 1)});
            }
            continue;
          }
          String m = mime == null ? "" : mime;
          int dot = name.lastIndexOf('.');
          String ext = dot >= 0 ? name.substring(dot + 1).toLowerCase(Locale.ROOT) : "";
          if (!m.startsWith("audio/")
              && !m.startsWith("image/")
              && !m.startsWith("video/")
              && !FOLDER_EXTS.contains(ext)) {
            continue;
          }
          JSObject f = new JSObject();
          f.put("uri", DocumentsContract.buildDocumentUriUsingTree(tree, id).toString());
          f.put("name", name);
          f.put("relPath", dir[1] + "/" + name);
          f.put("type", m);
          f.put("size", c.isNull(3) ? 0 : c.getLong(3));
          f.put("lastModified", c.isNull(4) ? 0 : c.getLong(4));
          files.put(f);
          if (++count >= FOLDER_MAX_FILES) {
            truncated = true;
            break;
          }
        }
      } catch (Exception ignored) {
        // An unreadable subfolder is skipped rather than failing the whole import.
      }
    }
    JSObject o = new JSObject();
    o.put("folder", rootName);
    o.put("treeUri", tree.toString());
    o.put("files", files);
    o.put("truncated", truncated);
    return o;
  }

  // ---- Downloads into a music or video folder (build 379: archive.org items) ----
  // One at a time, in the background. The page hears "folderDownload" as each file goes
  // ({id, index, count, name, done, total}) and gets back the files as a folder listing
  // would list them, so they can go straight into the library.
  private final java.util.concurrent.ExecutorService downloads =
      java.util.concurrent.Executors.newSingleThreadExecutor();
  private final java.util.Set<String> downloadsCancelled =
      java.util.Collections.synchronizedSet(new java.util.HashSet<>());

  @PluginMethod
  public void downloadToFolder(PluginCall call) {
    final String id = call.getString("id", "");
    final String t = call.getString("tree");
    final JSArray pathArr = call.getArray("path");
    final JSArray files = call.getArray("files");
    if (t == null || files == null) {
      call.reject("Missing details");
      return;
    }
    final Uri tree = Uri.parse(t);
    if (!canWrite(tree)) {
      call.reject("Amplify can't add files to this folder yet", "NO_WRITE");
      return;
    }
    final boolean keep = call.getBoolean("keep", false);
    final ContentResolver cr = getContext().getContentResolver();
    downloads.execute(
        () -> {
          try {
            java.util.List<String> path = new java.util.ArrayList<>();
            if (pathArr != null) for (int i = 0; i < pathArr.length(); i++) path.add(pathArr.getString(i));
            String folderId = FolderDownloads.folder(cr, tree, path.toArray(new String[0]));
            StringBuilder rel = new StringBuilder(treeRootName(cr, tree));
            for (String seg : path) rel.append('/').append(FolderDownloads.safeName(seg));
            JSArray out = new JSArray();
            JSArray failed = new JSArray();
            final int count = files.length();
            for (int i = 0; i < count; i++) {
              if (downloadsCancelled.contains(id)) throw new FolderDownloads.CancelledException();
              org.json.JSONObject f = files.getJSONObject(i);
              final String name = FolderDownloads.safeName(f.optString("name"));
              final int index = i;
              try {
                String[] got =
                    FolderDownloads.download(
                        cr, tree, folderId, name, f.optString("url"), f.optLong("size", 0), keep,
                        (done, total) -> {
                          JSObject ev = new JSObject();
                          ev.put("id", id);
                          ev.put("index", index);
                          ev.put("count", count);
                          ev.put("name", name);
                          ev.put("done", done);
                          ev.put("total", total);
                          notifyListeners("folderDownload", ev);
                        },
                        () -> downloadsCancelled.contains(id));
                JSObject o = new JSObject();
                o.put("uri", DocumentsContract.buildDocumentUriUsingTree(tree, got[0]).toString());
                o.put("name", got[4]);
                o.put("asked", name);
                o.put("relPath", rel + "/" + got[4]);
                o.put("type", FolderDownloads.mimeOf(name));
                o.put("size", Long.parseLong(got[1]));
                o.put("lastModified", Long.parseLong(got[2]));
                o.put("skipped", "1".equals(got[3]));
                out.put(o);
              } catch (FolderDownloads.CancelledException e) {
                throw e;
              } catch (Exception e) {
                JSObject o = new JSObject();
                o.put("name", name);
                o.put("why", e.getMessage() == null ? "It couldn't be downloaded" : e.getMessage());
                failed.put(o);
              }
            }
            JSObject res = new JSObject();
            res.put("files", out);
            res.put("failed", failed);
            res.put("folder", rel.toString());
            call.resolve(res);
          } catch (FolderDownloads.CancelledException e) {
            call.reject("Cancelled", "CANCELLED");
          } catch (SecurityException e) {
            call.reject("Amplify can't add files to this folder yet", "NO_WRITE");
          } catch (Exception e) {
            call.reject(e.getMessage() == null ? "The download failed" : e.getMessage());
          } finally {
            downloadsCancelled.remove(id);
          }
        });
  }

  @PluginMethod
  public void cancelDownload(PluginCall call) {
    String id = call.getString("id");
    if (id != null) downloadsCancelled.add(id);
    call.resolve();
  }

  /** Lists a music folder picked earlier again, to pick up songs added or removed since. */
  @PluginMethod
  public void rescanMusicFolder(PluginCall call) {
    String t = call.getString("treeUri");
    if (t == null || t.isEmpty()) {
      call.reject("No folder");
      return;
    }
    ContentResolver cr = getContext().getContentResolver();
    new Thread(
            () -> {
              try {
                call.resolve(walkTree(cr, Uri.parse(t)));
              } catch (Exception e) {
                call.reject("That folder can't be read any more: " + e.getMessage());
              }
            })
        .start();
  }

  // ---- Info & Tags: saving a song's edited tags into its file (see TagWriter) ----

  /** Same folder: the same storage provider and the same folder within it. */
  private static boolean sameTree(Uri a, Uri b) {
    try {
      return a.getAuthority() != null
          && a.getAuthority().equals(b.getAuthority())
          && DocumentsContract.getTreeDocumentId(a).equals(DocumentsContract.getTreeDocumentId(b));
    } catch (Exception e) {
      return false;
    }
  }

  /** Whether the folder a song came from was granted with permission to change its files. */
  private boolean canWrite(Uri doc) {
    for (android.content.UriPermission p :
        getContext().getContentResolver().getPersistedUriPermissions()) {
      if (p.isWritePermission() && sameTree(p.getUri(), doc)) return true;
    }
    return false;
  }

  /** {uri, data (base64 new tag), replace (bytes of the old tag), crc, size} -> {size, lastModified}. */
  @PluginMethod
  public void writeFileHead(PluginCall call) {
    final String u = call.getString("uri");
    final String b64 = call.getString("data");
    final Integer replace = call.getInt("replace");
    final long crc = call.getData().optLong("crc", -1);
    final long expect = call.getData().optLong("size", -1);
    if (u == null || b64 == null || replace == null || crc < 0) {
      call.reject("Missing details");
      return;
    }
    final Uri doc = Uri.parse(u);
    if (!canWrite(doc)) {
      call.reject("Amplify can't change files in this folder yet", "NO_WRITE");
      return;
    }
    final ContentResolver cr = getContext().getContentResolver();
    final File tmpDir = getContext().getCacheDir();
    new Thread(
            () -> {
              try {
                byte[] head = Base64.decode(b64, Base64.DEFAULT);
                TagWriter.replaceHead(
                    new TagWriter.Io() {
                      @Override
                      public long size() {
                        try (android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r")) {
                          return pfd == null ? -1 : pfd.getStatSize();
                        } catch (Exception e) {
                          return -1;
                        }
                      }

                      @Override
                      public java.io.InputStream read() throws java.io.IOException {
                        java.io.InputStream in = cr.openInputStream(doc);
                        if (in == null) throw new java.io.IOException("The file can't be opened");
                        return in;
                      }

                      @Override
                      public java.io.OutputStream rewrite() throws java.io.IOException {
                        java.io.OutputStream out = cr.openOutputStream(doc, "wt");
                        if (out == null) throw new java.io.IOException("The file can't be written");
                        return out;
                      }

                      @Override
                      public void writeInPlace(byte[] data) throws java.io.IOException {
                        try (android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "rw")) {
                          if (pfd == null) throw new java.io.IOException("The file can't be written");
                          try (FileOutputStream fos = new FileOutputStream(pfd.getFileDescriptor())) {
                            java.nio.channels.FileChannel ch = fos.getChannel();
                            java.nio.ByteBuffer buf = java.nio.ByteBuffer.wrap(data);
                            long pos = 0;
                            while (buf.hasRemaining()) pos += ch.write(buf, pos);
                            fos.getFD().sync();
                          }
                        }
                      }
                    },
                    head,
                    replace,
                    crc,
                    expect,
                    tmpDir);
                JSObject o = new JSObject();
                String[] cols = {
                  DocumentsContract.Document.COLUMN_SIZE, DocumentsContract.Document.COLUMN_LAST_MODIFIED
                };
                try (Cursor c = cr.query(doc, cols, null, null, null)) {
                  if (c != null && c.moveToFirst()) {
                    o.put("size", c.isNull(0) ? 0 : c.getLong(0));
                    o.put("lastModified", c.isNull(1) ? 0 : c.getLong(1));
                  }
                } catch (Exception ignored) {
                }
                call.resolve(o);
              } catch (TagWriter.Changed e) {
                call.reject(e.getMessage(), "CHANGED");
              } catch (SecurityException e) {
                call.reject("Amplify can't change files in this folder yet", "NO_WRITE");
              } catch (Exception e) {
                call.reject(e.getMessage() == null ? "Write failed" : e.getMessage());
              }
            })
        .start();
  }

  @PluginMethod
  public void writeFileRange(PluginCall call) {
    final String u = call.getString("uri");
    final String b64 = call.getString("data");
    final Integer replace = call.getInt("replace");
    final long offset = call.getData().optLong("offset", -1);
    final long crc = call.getData().optLong("crc", -1);
    final long expect = call.getData().optLong("size", -1);
    if (u == null || b64 == null || replace == null || offset < 0 || crc < 0) {
      call.reject("Missing details");
      return;
    }
    final Uri doc = Uri.parse(u);
    if (!canWrite(doc)) {
      call.reject("Amplify can't change files in this folder yet", "NO_WRITE");
      return;
    }
    final ContentResolver cr = getContext().getContentResolver();
    final File tmpDir = getContext().getCacheDir();
    new Thread(
            () -> {
              try {
                byte[] head = Base64.decode(b64, Base64.DEFAULT);
                TagWriter.replaceRange(
                    new TagWriter.Io() {
                      @Override
                      public long size() {
                        try (android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r")) {
                          return pfd == null ? -1 : pfd.getStatSize();
                        } catch (Exception e) {
                          return -1;
                        }
                      }

                      @Override
                      public java.io.InputStream read() throws java.io.IOException {
                        java.io.InputStream in = cr.openInputStream(doc);
                        if (in == null) throw new java.io.IOException("The file can't be opened");
                        return in;
                      }

                      @Override
                      public java.io.OutputStream rewrite() throws java.io.IOException {
                        java.io.OutputStream out = cr.openOutputStream(doc, "wt");
                        if (out == null) throw new java.io.IOException("The file can't be written");
                        return out;
                      }

                      @Override
                      public void writeInPlace(byte[] data) throws java.io.IOException {
                        try (android.os.ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "rw")) {
                          if (pfd == null) throw new java.io.IOException("The file can't be written");
                          try (FileOutputStream fos = new FileOutputStream(pfd.getFileDescriptor())) {
                            java.nio.channels.FileChannel ch = fos.getChannel();
                            java.nio.ByteBuffer buf = java.nio.ByteBuffer.wrap(data);
                            long pos = 0;
                            while (buf.hasRemaining()) pos += ch.write(buf, pos);
                            fos.getFD().sync();
                          }
                        }
                      }
                    },
                    head,
                    offset,
                    replace,
                    crc,
                    expect,
                    tmpDir);
                JSObject o = new JSObject();
                String[] cols = {
                  DocumentsContract.Document.COLUMN_SIZE, DocumentsContract.Document.COLUMN_LAST_MODIFIED
                };
                try (Cursor c = cr.query(doc, cols, null, null, null)) {
                  if (c != null && c.moveToFirst()) {
                    o.put("size", c.isNull(0) ? 0 : c.getLong(0));
                    o.put("lastModified", c.isNull(1) ? 0 : c.getLong(1));
                  }
                } catch (Exception ignored) {
                }
                call.resolve(o);
              } catch (TagWriter.Changed e) {
                call.reject(e.getMessage(), "CHANGED");
              } catch (SecurityException e) {
                call.reject("Amplify can't change files in this folder yet", "NO_WRITE");
              } catch (Exception e) {
                call.reject(e.getMessage() == null ? "Write failed" : e.getMessage());
              }
            })
        .start();
  }


  /** Asks again for a music folder, this time with permission to change its files. */
  @PluginMethod
  public void grantFolderWrite(PluginCall call) {
    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
    i.addFlags(
        Intent.FLAG_GRANT_READ_URI_PERMISSION
            | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
    String t = call.getString("treeUri");
    if (t != null && Build.VERSION.SDK_INT >= 26) {
      try {
        Uri tree = Uri.parse(t);
        i.putExtra(
            DocumentsContract.EXTRA_INITIAL_URI,
            DocumentsContract.buildDocumentUriUsingTree(
                tree, DocumentsContract.getTreeDocumentId(tree)));
      } catch (Exception ignored) {
      }
    }
    startActivityForResult(call, i, "onFolderWriteGranted");
  }

  @ActivityCallback
  private void onFolderWriteGranted(PluginCall call, ActivityResult result) {
    if (call == null) return;
    Intent data = result.getData();
    JSObject o = new JSObject();
    if (result.getResultCode() != Activity.RESULT_OK || data == null || data.getData() == null) {
      o.put("cancelled", true);
      call.resolve(o);
      return;
    }
    Uri picked = data.getData();
    int flags =
        data.getFlags()
            & (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
    try {
      getContext().getContentResolver().takePersistableUriPermission(picked, flags);
    } catch (Exception e) {
      call.reject("Permission wasn't kept: " + e.getMessage());
      return;
    }
    String want = call.getString("treeUri");
    o.put("treeUri", picked.toString());
    o.put("matches", want == null || sameTree(Uri.parse(want), picked));
    o.put("canWrite", (flags & Intent.FLAG_GRANT_WRITE_URI_PERMISSION) != 0);
    call.resolve(o);
  }

  @Nullable
  private static String displayName(ContentResolver cr, Uri doc) {
    try (Cursor c =
        cr.query(
            doc, new String[] {DocumentsContract.Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
      if (c != null && c.moveToFirst()) return c.getString(0);
    } catch (Exception ignored) {
    }
    return null;
  }

  /** Something else plays now (on the phone): the Chromecast stops the cast item. */
  private void leaveCast() {
    main.removeCallbacks(castLoadNow);
    relayAwake(false);
    if (!castActive) return;
    castActive = false;
    if (cast != null) cast.stopMedia();
  }

  public void onCarTookOver() {
    leaveCast();
    if (this.currentId == null) {
      return;
    }
    JSObject jSObjectSnapshot = snapshot();
    jSObjectSnapshot.put("isPlaying", false);
    jSObjectSnapshot.put("playWhenReady", false);
    jSObjectSnapshot.put("external", true);
    jSObjectSnapshot.put("car", true);
    notifyListeners("state", jSObjectSnapshot);
    this.currentId = null;
    this.lastMeta = null;
    this.main.removeCallbacks(this.progressTick);
  }

  public void announceCar() {
    MediaItem currentMediaItem;
    String string;
    SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
    ExoPlayer exoPlayerExo = exo();
    if (skipAwarePlayerSessionPlayer == null
        || exoPlayerExo == null
        || !skipAwarePlayerSessionPlayer.isNativeMode()
        || skipAwarePlayerSessionPlayer.isResumePending()
        || (currentMediaItem = exoPlayerExo.getCurrentMediaItem()) == null
        || currentMediaItem.mediaMetadata.extras == null
        || (string = currentMediaItem.mediaMetadata.extras.getString("amplify.item")) == null) {
      return;
    }
    StringBuilder sb = new StringBuilder("car:");
    int i = this.carSeq + 1;
    this.carSeq = i;
    this.currentId = sb.append(i).toString();
    this.lastMeta = null;
    notifyListeners("car", carSnapshot(string));
    this.main.removeCallbacks(this.progressTick);
    if (exoPlayerExo.isPlaying()) {
      this.main.postDelayed(this.progressTick, 500L);
    }
  }

  private JSObject carSnapshot(String str) {
    ExoPlayer exoPlayerExo = exo();
    JSObject jSObjectSnapshot = snapshot();
    try {
      jSObjectSnapshot.put("item", (Object) new JSObject(str));
    } catch (Exception unused) {
      jSObjectSnapshot.put("item", (Object) new JSObject());
    }
    jSObjectSnapshot.put("hasNext", exoPlayerExo != null && exoPlayerExo.hasNextMediaItem());
    jSObjectSnapshot.put("hasPrev", exoPlayerExo != null && exoPlayerExo.hasPreviousMediaItem());
    return jSObjectSnapshot;
  }

  @PluginMethod
  public void carNowPlaying(final PluginCall pluginCall) {
    run(
        pluginCall,
        () -> {
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          ExoPlayer exoPlayerExo = exo();
          String string = null;
          MediaItem currentMediaItem =
              exoPlayerExo == null ? null : exoPlayerExo.getCurrentMediaItem();
          if (currentMediaItem != null && currentMediaItem.mediaMetadata.extras != null) {
            string = currentMediaItem.mediaMetadata.extras.getString("amplify.item");
          }
          if (skipAwarePlayerSessionPlayer == null
              || !skipAwarePlayerSessionPlayer.isNativeMode()
              || string == null
              || skipAwarePlayerSessionPlayer.isResumePending()) {
            pluginCall.resolve(new JSObject());
            return;
          }
          String str = this.currentId;
          if (str == null || !str.startsWith("car:")) {
            StringBuilder sb = new StringBuilder("car:");
            int i = this.carSeq + 1;
            this.carSeq = i;
            this.currentId = sb.append(i).toString();
          }
          pluginCall.resolve(carSnapshot(string));
          this.main.removeCallbacks(this.progressTick);
          if (exoPlayerExo.isPlaying()) {
            this.main.postDelayed(this.progressTick, 500L);
          }
        });
  }

  @PluginMethod
  public void carSkip(final PluginCall pluginCall) {
    final boolean zEquals = Boolean.TRUE.equals(pluginCall.getBoolean("next", true));
    run(
        pluginCall,
        () -> {
          ExoPlayer exoPlayerExo = exo();
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          if (skipAwarePlayerSessionPlayer == null
              || !skipAwarePlayerSessionPlayer.isNativeMode()) {
            pluginCall.reject("Not playing from the car");
            return;
          }
          if (zEquals) {
            if (exoPlayerExo.hasNextMediaItem()) {
              exoPlayerExo.seekToNextMediaItem();
            }
          } else if (exoPlayerExo.getCurrentPosition() > 3000
              || !exoPlayerExo.hasPreviousMediaItem()) {
            exoPlayerExo.seekTo(0L);
          } else {
            exoPlayerExo.seekToPreviousMediaItem();
          }
          pluginCall.resolve();
        });
  }

  @PluginMethod
  public void setCarCatalog(final PluginCall pluginCall) {
    final String string = pluginCall.getString("json");
    if (string == null || string.isEmpty()) {
      pluginCall.reject("No catalog");
    } else {
      new Thread(
              () -> {
                try {
                  CarLibrary.saveCatalog(getContext(), string);
                  this.main.post(
                      () -> {
                        PlaybackService playbackService = PlaybackService.instance;
                        if (playbackService != null) {
                          playbackService.onSnapshotChanged(true, false);
                        }
                      });
                  pluginCall.resolve();
                } catch (Exception e) {
                  pluginCall.reject(String.valueOf(e.getMessage()));
                }
              })
          .start();
    }
  }

  @PluginMethod
  public void setCarLibrary(final PluginCall pluginCall) {
    final String string = pluginCall.getString("json");
    if (string == null || string.isEmpty()) {
      pluginCall.reject("No library");
    } else {
      new Thread(
              () -> {
                try {
                  CarLibrary.saveLibrary(getContext(), string);
                  this.main.post(
                      () -> {
                        PlaybackService playbackService = PlaybackService.instance;
                        if (playbackService != null) {
                          playbackService.onSnapshotChanged(false, true);
                        }
                      });
                  pluginCall.resolve();
                } catch (Exception e) {
                  pluginCall.reject(String.valueOf(e.getMessage()));
                }
              })
          .start();
    }
  }

  @PluginMethod
  public void setCarQueue(final PluginCall pluginCall) {
    final String string = pluginCall.getString("forId", "");
    final String string2 = pluginCall.getString("json", "[]");
    run(
        pluginCall,
        () -> {
          PlaybackService playbackService = PlaybackService.instance;
          SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
          if (playbackService == null || skipAwarePlayerSessionPlayer == null) {
            pluginCall.resolve();
          } else {
            playbackService.onPageQueue(
                string,
                string2,
                pluginCall.getString("current"),
                Boolean.TRUE.equals(pluginCall.getBoolean("follow", false)));
            pluginCall.resolve();
          }
        });
  }

  /** Privacy mode, as the page has it; answers whether the car is connected. */
  @PluginMethod
  public void setPrivacy(PluginCall call) {
    Boolean on = call.getBoolean("on", null);
    if (on != null) CarPrivacy.setOn(getContext(), on);
    JSObject o = new JSObject();
    o.put("car", CarPrivacy.carConnected(getContext()));
    call.resolve(o);
  }

  void notifyPrivateCar() {
    try {
      notifyListeners("privatecar", new JSObject());
    } catch (Throwable ignored) {
    }
  }

  @PluginMethod
  public void carDebug(final PluginCall pluginCall) {
    run(
        pluginCall,
        () -> {
          PlaybackService playbackService = PlaybackService.instance;
          JSObject jSObject = new JSObject();
          jSObject.put(
              "text",
              playbackService == null ? "service not running" : playbackService.debugText());
          pluginCall.resolve(jSObject);
        });
  }

  @PluginMethod
  public void setCarResume(final PluginCall pluginCall) {
    final String string = pluginCall.getString("json");
    if (string == null || string.isEmpty()) {
      pluginCall.reject("No item");
    } else {
      run(
          pluginCall,
          () -> {
            String str2;
            PlaybackService playbackService = PlaybackService.instance;
            SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
            boolean z = false;
            boolean z2 =
                skipAwarePlayerSessionPlayer != null
                    && skipAwarePlayerSessionPlayer.isNativeMode()
                    && skipAwarePlayerSessionPlayer.isResumePending();
            if (playbackService != null
                && (skipAwarePlayerSessionPlayer == null
                    || !skipAwarePlayerSessionPlayer.isNativeMode()
                    || z2)) {
              ExoPlayer exoPlayerExo = exo();
              MediaItem currentMediaItem =
                  exoPlayerExo == null ? null : exoPlayerExo.getCurrentMediaItem();
              if (!z2
                  && currentMediaItem != null
                  && (str2 = this.currentId) != null
                  && str2.equals(currentMediaItem.mediaId)) {
                z = true;
              }
              playbackService.rememberPageItem(
                  string,
                  null,
                  z ? exoPlayerExo.getCurrentPosition() : -1L,
                  z ? currentMediaItem.mediaId : null);
              if (z2) {
                playbackService.restoreLastPlayed(true);
              }
            }
            pluginCall.resolve();
          });
    }
  }

  @PluginMethod
  public void setCarLibraryPart(PluginCall pluginCall) {
    String str = "";
    String string = pluginCall.getString("data", "");
    boolean zEquals = Boolean.TRUE.equals(pluginCall.getBoolean("first", false));
    boolean zEquals2 = Boolean.TRUE.equals(pluginCall.getBoolean("last", false));
    try {
      Context context = getContext();
      if (string != null) {
        str = string;
      }
      CarLibrary.appendLibraryPart(context, str, zEquals, zEquals2);
      if (zEquals2) {
        this.main.post(
            () -> {
              PlaybackService playbackService = PlaybackService.instance;
              if (playbackService != null) {
                playbackService.onSnapshotChanged(false, true);
              }
            });
      }
      pluginCall.resolve();
    } catch (Exception e) {
      pluginCall.reject(String.valueOf(e.getMessage()));
    }
  }

  @PluginMethod
  public void carArtKeys(PluginCall pluginCall) {
    JSArray jSArray = new JSArray();
    File[] fileArrListFiles = ArtProvider.localArtDir(getContext()).listFiles();
    if (fileArrListFiles != null) {
      for (File file : fileArrListFiles) {
        String name = file.getName();
        if (name.endsWith(".jpg") && file.length() > 0) {
          jSArray.put(name.substring(0, name.length() - 4));
        }
      }
    }
    JSObject jSObject = new JSObject();
    jSObject.put("keys", (Object) jSArray);
    pluginCall.resolve(jSObject);
  }

  /** Build 752: the Now Streaming albums the car found by itself (car_streaming.json), for the app's artist pages. */
  @PluginMethod
  public void carStreaming(PluginCall call) {
    JSObject r = new JSObject();
    r.put("json", CarStreaming.readAll(getContext()).toString());
    call.resolve(r);
  }

  /** Album art for the car, uploaded by the page as base64 JPEG (see carArtKeys). */
  @PluginMethod
  public void putCarArt(PluginCall call) {
    String key = ArtProvider.safeKey(call.getString("key"));
    String data = call.getString("data", "");
    if (key.isEmpty() || data == null || data.isEmpty()) {
      call.reject("Bad art");
      return;
    }
    File dest = ArtProvider.localArt(getContext(), key);
    File part = new File(dest.getPath() + ".part");
    try {
      try (FileOutputStream out = new FileOutputStream(part)) {
        out.write(Base64.decode(data, Base64.DEFAULT));
      }
      if (!part.renameTo(dest)) {
        part.delete();
        call.reject("Rename failed");
      } else {
        call.resolve();
      }
    } catch (Exception e) {
      part.delete();
      call.reject("Write failed: " + e.getMessage());
    }
  }

  // Listening time (build 369): the player's own count of time spent playing (see ListenClock).
  @PluginMethod
  public void listenClock(PluginCall call) {
    JSObject o = new JSObject();
    o.put("ms", ListenClock.ms());
    o.put("playing", ListenClock.isPlaying());
    call.resolve(o);
  }

  @PluginMethod
  public void takeCarHistory(PluginCall pluginCall) {
    JSObject jSObject = new JSObject();
    try {
      jSObject.put("history", (Object) new JSArray(CarHistory.takeAll(getContext()).toString()));
    } catch (Exception unused) {
      jSObject.put("history", (Object) new JSArray());
    }
    pluginCall.resolve(jSObject);
  }

  @PluginMethod
  public void takeCarProgress(PluginCall call) {
    JSObject o = new JSObject();
    try {
      o.put("progress", new JSObject(CarProgress.takeAll(getContext()).toString()));
    } catch (Exception e) {
      o.put("progress", new JSObject());
    }
    call.resolve(o);
  }

  public JSObject snapshot() {
    String str;
    if (castActive) return castSnapshot();
    if (VlcEngine.isActive()) return vlcSnapshot();
    ExoPlayer exoPlayerExo = exo();
    JSObject jSObject = new JSObject();
    jSObject.put("id", this.currentId);
    if (exoPlayerExo == null) {
      return jSObject;
    }
    SkipAwarePlayer skipAwarePlayerSessionPlayer = sessionPlayer();
    StreamTitle onAir =
        skipAwarePlayerSessionPlayer == null ? null : skipAwarePlayerSessionPlayer.getOnAir();
    String str2 = "";
    jSObject.put("onAirTitle", onAir == null ? "" : onAir.title);
    if (onAir != null) {
      str2 = onAir.artist;
    }
    jSObject.put("onAirArtist", str2);
    long duration = exoPlayerExo.getDuration();
    jSObject.put("position", Math.max(0L, exoPlayerExo.getCurrentPosition()) / 1000.0d);
    jSObject.put("duration", duration == -9223372036854775807L ? -1.0d : duration / 1000.0d);
    jSObject.put(
        "live",
        exoPlayerExo.isCurrentMediaItemLive()
            || (duration == -9223372036854775807L && !exoPlayerExo.isCurrentMediaItemSeekable()));
    jSObject.put("isPlaying", exoPlayerExo.isPlaying());
    jSObject.put("playWhenReady", exoPlayerExo.getPlayWhenReady());
    int playbackState = exoPlayerExo.getPlaybackState();
    if (playbackState == 2) {
      str = "buffering";
    } else if (playbackState == 3) {
      str = "ready";
    } else if (playbackState == 4) {
      str = "ended";
    } else {
      str = "idle";
    }
    jSObject.put("state", str);
    // Build 151: when it was sent, and whether the phone will carry on with its queue by
    // itself if the page doesn't answer (so a page that was asleep doesn't skip a song).
    jSObject.put("at", System.currentTimeMillis());
    if (playbackState == 4) {
      jSObject.put("takeover", willTakeOverPageQueue());
    }
    // Build 230: the sleep timer stopped it at the end of this item; the page doesn't go on.
    if (sleepHold()) jSObject.put("sleepHold", true);
    return jSObject;
  }

  // ---- the phone carries on by itself (build 151) ----
  // A song the page started ends while the page is asleep (screen off, or in the car with the
  // phone in a pocket): nothing would start the next one until the app was opened again. So
  // if the page hasn't loaded anything two seconds after a song ends, the player takes the
  // queue the page last handed it (the one the car shows) and plays on from it, as if the car
  // had started it. The page follows it when it wakes, and ignores the late "ended".
  private static final long PAGE_TAKEOVER_MS = 2000L;
  private String pageEndedFor;
  private final Runnable pageTakeover = this::takeOverPageQueue;

  private boolean willTakeOverPageQueue() {
    SkipAwarePlayer sp = sessionPlayer();
    if (sp == null || sp.isNativeMode() || sleepHold()) return false;
    List<MediaItem> q = sp.pageQueueNow();
    return q != null && !q.isEmpty();
  }

  private void schedulePageTakeover() {
    main.removeCallbacks(pageTakeover);
    ExoPlayer p = exo();
    if (p == null || !willTakeOverPageQueue()) return;
    MediaItem cur = p.getCurrentMediaItem();
    pageEndedFor = cur == null ? null : cur.mediaId;
    main.postDelayed(pageTakeover, PAGE_TAKEOVER_MS);
  }

  private void takeOverPageQueue() {
    SkipAwarePlayer sp = sessionPlayer();
    ExoPlayer p = exo();
    if (sp == null || p == null || sp.isNativeMode() || p.getPlaybackState() != Player.STATE_ENDED || sleepHold()) return;
    MediaItem cur = p.getCurrentMediaItem();
    if (cur == null || pageEndedFor == null || !pageEndedFor.equals(cur.mediaId)) return;
    List<MediaItem> q = sp.pageQueueNow();
    if (q == null || q.isEmpty()) return;
    try {
      sp.setMediaItems(new ArrayList<>(q), 0, 0L);
      sp.prepare();
      sp.play();
    } catch (RuntimeException e) {
      // Left as it was: the page picks up when it wakes.
    }
  }

  public void emitState(boolean z) {
    if (this.currentId == null) {
      return;
    }
    JSObject jSObjectSnapshot = snapshot();
    jSObjectSnapshot.put("external", z);
    notifyListeners("state", jSObjectSnapshot);
  }

  public void progressTick() {
    if (castActive) {
      if (cast == null || this.currentId == null
          || cast.playerState() != com.google.android.gms.cast.MediaStatus.PLAYER_STATE_PLAYING) return;
      notifyListeners("progress", castSnapshot());
      this.main.postDelayed(this.progressTick, 500L);
      return;
    }
    ExoPlayer exoPlayerExo = exo();
    boolean playing = VlcEngine.isActive() ? VlcEngine.isPlaying() : exoPlayerExo != null && exoPlayerExo.isPlaying();
    if (!playing || this.currentId == null) {
      return;
    }
    notifyListeners("progress", snapshot());
    this.main.postDelayed(this.progressTick, 500L);
  }

  // ---------------- network ----------------

  /**
   * Fetches a text file (a channel playlist or directory) for the page. A page can only read other
   * sites that allow it (CORS), and most IPTV playlist hosts don't, so the Video section's "Add
   * Channels" goes through here: {url, max} -> {text, url (after redirects)}. Follows up to five
   * redirects, including http <-> https, which plain Java does not.
   */
  // Build 242: two downloads at a time at most, so several large ones can't fill the app's
  // memory together (Mark's phone ran out twice: OutOfMemoryError in amplify-fetch, then in a
  // plugin call while the memory was still full).
  private static final java.util.concurrent.Semaphore FETCH_SLOTS = new java.util.concurrent.Semaphore(2, true);

  @PluginMethod
  public void fetchText(PluginCall call) {
    String url = call.getString("url");
    // Build 242: a limit in bytes (was 48 M characters, ~96 MB in memory before the copies).
    final int max = Math.max(64 * 1024, Math.min(call.getInt("max", 24 * 1024 * 1024), 32 * 1024 * 1024));
    if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) {
      call.reject("Not a web address");
      return;
    }
    new Thread(
            () -> {
              java.net.HttpURLConnection c = null;
              boolean slot = false;
              String current = url;
              try {
                FETCH_SLOTS.acquire();
                slot = true;
                for (int hop = 0; hop < 6; hop++) {
                  c = (java.net.HttpURLConnection) new java.net.URL(current).openConnection();
                  c.setConnectTimeout(10000);
                  c.setReadTimeout(20000);
                  c.setInstanceFollowRedirects(false);
                  c.setRequestProperty("User-Agent", "Amplify/1.0 (Android)");
                  int code = c.getResponseCode();
                  String loc = c.getHeaderField("Location");
                  if (code >= 300 && code < 400 && loc != null) {
                    current = new java.net.URL(new java.net.URL(current), loc).toString();
                    c.disconnect();
                    c = null;
                    continue;
                  }
                  if (code != 200) throw new Exception("HTTP " + code);
                  long declared = c.getContentLengthLong();
                  if (declared > max) throw new Exception("File is too large");
                  java.io.ByteArrayOutputStream bytes =
                      new java.io.ByteArrayOutputStream(declared > 0 ? (int) declared : 64 * 1024);
                  try (java.io.InputStream in = c.getInputStream()) {
                    byte[] buf = new byte[64 * 1024];
                    int n;
                    while ((n = in.read(buf)) > 0) {
                      bytes.write(buf, 0, n);
                      if (bytes.size() > max) throw new Exception("File is too large");
                    }
                  }
                  int size = bytes.size();
                  String text = bytes.toString("UTF-8");
                  bytes = null;
                  if (size > 4 * 1024 * 1024) {
                    CrashLog.info(getContext(), "large download " + (size / (1024 * 1024)) + " MB: " + current);
                  }
                  JSObject o = new JSObject();
                  o.put("text", text);
                  o.put("url", current);
                  call.resolve(o);
                  return;
                }
                throw new Exception("Too many redirects");
              } catch (OutOfMemoryError oom) {
                // Too big for the memory left: this download fails, the app carries on.
                CrashLog.info(getContext(), "download too large for memory: " + current);
                call.reject("File is too large");
              } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
              } finally {
                if (c != null) c.disconnect();
                if (slot) FETCH_SLOTS.release();
              }
            },
            "amplify-fetch")
        .start();
  }

  // ---------------- files ----------------

  // Build 191: a copy of the page's own saved lists (Favorites, My Channels, playlists...) in
  // SharedPreferences. The WebView keeps localStorage writes in memory and puts them on disk
  // later (later still when the page writes a lot), so closing the app soon after a change
  // could lose it. commit() writes to disk before returning; plugin calls run off the main
  // thread, in order.
  private static final String KV_PREFS = "amplify_kv";
  @PluginMethod
  public void kvSet(PluginCall call) {
    String key = call.getString("key");
    if (key == null || key.isEmpty()) { call.reject("key"); return; }
    android.content.SharedPreferences.Editor e = getContext().getSharedPreferences(KV_PREFS, Context.MODE_PRIVATE).edit();
    if (call.getData().has("value") && !call.getData().isNull("value")) e.putString(key, call.getString("value"));
    else e.remove(key);
    boolean ok = e.commit();
    JSObject r = new JSObject();
    r.put("ok", ok);
    call.resolve(r);
  }
  @PluginMethod
  public void kvGetAll(PluginCall call) {
    java.util.Map<String, ?> all = getContext().getSharedPreferences(KV_PREFS, Context.MODE_PRIVATE).getAll();
    JSObject values = new JSObject();
    for (java.util.Map.Entry<String, ?> en : all.entrySet()) {
      if (en.getValue() instanceof String) values.put(en.getKey(), (String) en.getValue());
    }
    JSObject r = new JSObject();
    r.put("values", values);
    call.resolve(r);
  }

  // Build 274: followed podcasts' newest episodes from their own feeds (see PodcastFeeds).
  // podcastFeedsGet: what the hourly background refresh last saved. podcastRefresh: read every
  // feed now (several at once) and answer with the result.
  @PluginMethod
  public void podcastFeedsGet(PluginCall call) {
    new Thread(() -> {
      try {
        call.resolve(JSObject.fromJSONObject(PodcastFeeds.read(getContext())));
      } catch (Exception e) {
        call.reject(String.valueOf(e.getMessage()));
      }
    }).start();
  }
  @PluginMethod
  public void podcastRefresh(PluginCall call) {
    new Thread(() -> {
      try {
        call.resolve(JSObject.fromJSONObject(PodcastFeeds.refreshAll(getContext())));
      } catch (Exception e) {
        call.reject(String.valueOf(e.getMessage()));
      }
    }).start();
  }

  /** Export: writes {name, text, mime} into Downloads and says where it went (build 48). */
  @PluginMethod
  public void saveToDownloads(PluginCall call) {
    String name = call.getString("name", "amplify-backup.json");
    try {
      DownloadsSaver.Result r =
          DownloadsSaver.save(
              getContext(),
              name,
              call.getString("text", "").getBytes(StandardCharsets.UTF_8),
              call.getString("mime", "application/json"));
      JSObject o = new JSObject();
      o.put("name", r.name);
      o.put("folder", r.folder);
      o.put("uri", r.uri);
      o.put("bytes", r.bytes);
      call.resolve(o);
    } catch (Exception e) {
      call.reject("Could not save " + name + ": " + e.getMessage());
    }
  }

  /**
   * Podcast video, which plays in the page (build 45): full screen hides the system bars (and holds
   * landscape when asked), and the screen stays on while a video shows.
   */
  // ---- Picture-in-picture ----
  // The page says when leaving the app should shrink the video into a floating window: while a
  // video is playing (a channel, a stream with a picture, or a podcast episode's video). Android
  // 12+ does it by itself on the home gesture (auto-enter); older versions are asked from
  // MainActivity.onUserLeaveHint. The page is told when the window opens and closes ("pip"), and
  // shows the picture full screen while it is open.
  private volatile boolean pipAllowed = false;

  private int pipW = 16, pipH = 9;

  boolean pipAllowed() {
    return pipAllowed;
  }

  /**
   * Build 500: on a Chromebook the Android app already lives in a floating window, and the
   * system shrank it into a 288x162 picture-in-picture window as Now Playing went full screen,
   * leaving the video drawn into that tiny window and hidden. There the page never asks for
   * picture-in-picture, and Android is told not to enter it by itself.
   */
  private boolean onChromeOs() {
    try {
      android.content.pm.PackageManager pm = getContext().getPackageManager();
      return pm.hasSystemFeature("org.chromium.arc")
          || pm.hasSystemFeature("org.chromium.arc.device_management");
    } catch (Exception e) {
      return false;
    }
  }

  @Nullable
  PictureInPictureParams pipParams() {
    if (Build.VERSION.SDK_INT < 26) return null;
    // Android refuses shapes wider than 2.39:1 or taller than 1:2.39.
    float r = (float) pipW / Math.max(1, pipH);
    int w = pipW, h = Math.max(1, pipH);
    if (r > 2.39f) {
      w = 239;
      h = 100;
    } else if (r < 1 / 2.39f) {
      w = 100;
      h = 239;
    }
    PictureInPictureParams.Builder b =
        new PictureInPictureParams.Builder().setAspectRatio(new Rational(w, h));
    if (Build.VERSION.SDK_INT >= 31) {
      b.setAutoEnterEnabled(pipAllowed);
      b.setSeamlessResizeEnabled(true);
    }
    return b.build();
  }

  @PluginMethod
  public void setPip(PluginCall call) {
    pipAllowed = Boolean.TRUE.equals(call.getBoolean("allowed", false)) && !onChromeOs();
    Integer w = call.getInt("width"), h = call.getInt("height");
    if (w != null && h != null && w > 0 && h > 0) {
      pipW = w;
      pipH = h;
    }
    Activity activity = getActivity();
    if (activity == null || Build.VERSION.SDK_INT < 26) {
      call.resolve();
      return;
    }
    activity.runOnUiThread(
        () -> {
          try {
            PictureInPictureParams params = pipParams();
            if (params != null) activity.setPictureInPictureParams(params);
          } catch (Exception ignored) {
            // A phone that has picture-in-picture turned off for the app refuses; nothing to do.
          }
          call.resolve();
        });
  }

  void onPipChanged(boolean active) {
    JSObject o = new JSObject();
    o.put("active", active);
    notifyListeners("pip", o);
  }

  @PluginMethod
  public void setVideoUi(PluginCall call) {
    // Build 502: a Chromebook runs the app in a window. Hiding the system bars or locking the
    // turn there makes ChromeOS reshape the window, which undid the switch to full screen; the
    // page's own full screen fills the window by itself.
    boolean chromeOs = onChromeOs();
    boolean fullscreen = Boolean.TRUE.equals(call.getBoolean("fullscreen", false)) && !chromeOs;
    boolean landscape = Boolean.TRUE.equals(call.getBoolean("landscape", false)) && !chromeOs;
    boolean awake = Boolean.TRUE.equals(call.getBoolean("awake", false));
    Activity activity = getActivity();
    if (activity == null) {
      call.resolve();
      return;
    }
    activity.runOnUiThread(
        () -> {
          Window window = activity.getWindow();
          WindowInsetsControllerCompat bars =
              WindowCompat.getInsetsController(window, window.getDecorView());
          if (fullscreen) {
            bars.setSystemBarsBehavior(
                WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            bars.hide(WindowInsetsCompat.Type.systemBars());
          } else {
            bars.show(WindowInsetsCompat.Type.systemBars());
          }
          if (awake || fullscreen) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
          else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
          activity.setRequestedOrientation(
              fullscreen && landscape
                  ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                  : ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
          call.resolve();
        });
  }

  // ---------------- video ----------------

  // The page's video controls (build 181), drawn on the picture by VideoOverlay/VideoControls.
  private boolean ctlEnabled, ctlPlaying, ctlLive, ctlFull, ctlQuiet;
  private double ctlPos, ctlDur;
  private String ctlAccent = "";
  private boolean ctlSteps, ctlHasPrev, ctlHasNext;
  private boolean ctlMuted, ctlCastAvail, ctlCastOn;

  /**
   * What the controls on the picture show: {enabled (false on the floating window), playing,
   * pos and dur in seconds, live, full, accent "#rrggbb"}. Their buttons come back as
   * "videoctl" events {action: play|pause|seek|full, value}.
   */
  @PluginMethod
  public void setVideoControls(PluginCall call) {
    final boolean enabled = Boolean.TRUE.equals(call.getBoolean("enabled", false));
    final boolean playing = Boolean.TRUE.equals(call.getBoolean("playing", false));
    final boolean live = Boolean.TRUE.equals(call.getBoolean("live", false));
    final boolean full = Boolean.TRUE.equals(call.getBoolean("full", false));
    Double p = call.getDouble("pos");
    Double d = call.getDouble("dur");
    final double pos = p == null ? 0 : p;
    final double dur = d == null ? 0 : d;
    final String accent = call.getString("accent", "");
    // Build 303: Previous / Next while the video is part of a queue.
    final boolean steps = Boolean.TRUE.equals(call.getBoolean("steps", false));
    final boolean hasPrev = Boolean.TRUE.equals(call.getBoolean("hasPrev", false));
    final boolean hasNext = Boolean.TRUE.equals(call.getBoolean("hasNext", false));
    // Build 573: Mute and Cast beside Stop.
    final boolean muted = Boolean.TRUE.equals(call.getBoolean("muted", false));
    final boolean castAvail = Boolean.TRUE.equals(call.getBoolean("castAvail", false));
    final boolean castOn = Boolean.TRUE.equals(call.getBoolean("castOn", false));
    // Build 316: a video following on from the last one: don't show the controls as it starts.
    final boolean quiet = Boolean.TRUE.equals(call.getBoolean("quiet", false));
    // Build 503: whether the page's own controls are showing (a Chromebook draws to match).
    final Boolean shownOnPage = call.getBoolean("shown", null);
    main.post(
        () -> {
          ctlQuiet = quiet;
          ctlEnabled = enabled;
          ctlPlaying = playing;
          ctlLive = live;
          ctlFull = full;
          ctlPos = pos;
          ctlDur = dur;
          ctlAccent = accent == null ? "" : accent;
          ctlSteps = steps;
          ctlHasPrev = hasPrev;
          ctlHasNext = hasNext;
          ctlMuted = muted;
          ctlCastAvail = castAvail;
          ctlCastOn = castOn;
          if (video != null) {
            video.setQuiet(quiet);
            video.setControls(enabled, playing, pos, dur, live, full, ctlAccent);
            video.setSteps(steps, hasPrev, hasNext);
            video.setExtras(muted, castAvail, castOn);
            if (shownOnPage != null) video.showControlsFromPage(shownOnPage);
          }
          call.resolve();
        });
  }

  private JSObject videoJson() {
    JSObject o = new JSObject();
    o.put("id", currentId);
    o.put("hasVideo", hasVideo);
    o.put("width", Math.round(videoW * videoRatio));
    o.put("height", videoH);
    return o;
  }

  private void emitVideo() {
    if (currentId != null) notifyListeners("video", videoJson());
  }

  /**
   * Whether the current stream has a picture (the page asks on start; changes arrive as events).
   */
  @PluginMethod
  public void videoState(PluginCall call) {
    main.post(() -> call.resolve(videoJson()));
  }

  /**
   * Where the page's video box is: {show, x, y, width, height} in CSS pixels relative to the
   * WebView. show=false whenever there is nothing to show or the box is covered.
   */
  /** Build 316: {on} holds the picture on screen as it is between two videos watched full screen. */
  @PluginMethod
  public void holdVideo(PluginCall call) {
    final boolean on = Boolean.TRUE.equals(call.getBoolean("on", false));
    main.post(
        () -> {
          if (video != null) video.hold(on);
          call.resolve();
        });
  }

  @PluginMethod
  public void setVideoView(PluginCall call) {
    boolean show = Boolean.TRUE.equals(call.getBoolean("show", false));
    float x = call.getFloat("x", 0f), y = call.getFloat("y", 0f);
    float w = call.getFloat("width", 0f), h = call.getFloat("height", 0f);
    main.post(
        () -> {
          if (getActivity() == null || getBridge() == null) {
            call.resolve();
            return;
          }
          if (video == null) {
            if (!show) {
              call.resolve();
              return;
            }
            video =
                new VideoOverlay(
                    getActivity(),
                    getBridge().getWebView(),
                    new VideoOverlay.Listener() {
                      @Override
                      public void onTap() {
                        JSObject o = new JSObject();
                        o.put("id", currentId);
                        notifyListeners("videotap", o);
                      }

                      @Override
                      public void onDrag(String phase, float dxPx, float dyPx) {
                        // In page pixels, as the page measures everything.
                        float d = getContext().getResources().getDisplayMetrics().density;
                        JSObject o = new JSObject();
                        o.put("phase", phase);
                        o.put("dx", dxPx / d);
                        o.put("dy", dyPx / d);
                        notifyListeners("videodrag", o);
                      }

                      @Override
                      public void onPinch(String phase, float scale) {
                        JSObject o = new JSObject();
                        o.put("phase", phase);
                        o.put("scale", scale);
                        notifyListeners("videopinch", o);
                      }

                      @Override
                      public void onControl(String action, double value) {
                        JSObject o = new JSObject();
                        o.put("action", action);
                        o.put("value", value);
                        notifyListeners("videoctl", o);
                      }
                    });
            video.setVideoSize(videoW, videoH, videoRatio);
            video.setQuiet(ctlQuiet);
            video.setControls(ctlEnabled, ctlPlaying, ctlPos, ctlDur, ctlLive, ctlFull, ctlAccent);
            video.setSteps(ctlSteps, ctlHasPrev, ctlHasNext);
            video.setExtras(ctlMuted, ctlCastAvail, ctlCastOn);
          }
          if (show && hasVideo) {
            if (VlcEngine.isActive()) video.show(VlcEngine.getTarget(), x, y, w, h);
            else video.show(exo(), x, y, w, h);
          } else video.hide();
          // What was drawn, for Diagnostics (build 156).
          JSObject r = video.state();
          r.put("hasVideo", hasVideo);
          call.resolve(r);
        });
  }

  private static List<MediaItem.SubtitleConfiguration> subtitleConfigs(@Nullable JSArray subs) {
    List<MediaItem.SubtitleConfiguration> out = new ArrayList<>();
    if (subs == null) return out;
    for (int i = 0; i < subs.length(); i++) {
      try {
        org.json.JSONObject o = subs.getJSONObject(i);
        String uri = o.optString("uri", "");
        String name = o.optString("name", "");
        if (uri.isEmpty()) continue;
        String lower = name.toLowerCase(Locale.ROOT);
        String mime =
            lower.endsWith(".vtt")
                ? MimeTypes.TEXT_VTT
                : (lower.endsWith(".ass") || lower.endsWith(".ssa"))
                    ? MimeTypes.TEXT_SSA
                    : MimeTypes.APPLICATION_SUBRIP;
        MediaItem.SubtitleConfiguration.Builder b =
            new MediaItem.SubtitleConfiguration.Builder(Uri.parse(uri))
                .setMimeType(mime)
                .setId("side" + i)
                .setLabel(o.optString("label", "Subtitles"))
                .setSelectionFlags(i == 0 ? C.SELECTION_FLAG_DEFAULT : 0);
        String lang = o.optString("language", "");
        if (!lang.isEmpty()) b.setLanguage(lang);
        out.add(b.build());
      } catch (Exception ignored) {
        // A subtitle entry that can't be read is left out; the video still plays.
      }
    }
    return out;
  }

  private static String trackLabel(Format f, int n, boolean audio) {
    String lang = f.language;
    String name = null;
    if (lang != null && !lang.isEmpty() && !"und".equals(lang)) {
      try {
        name = Locale.forLanguageTag(lang).getDisplayLanguage();
      } catch (Exception ignored) {
      }
      if (name == null || name.isEmpty()) name = lang;
    }
    String label = f.label;
    if (label != null && !label.isEmpty()) {
      if (name == null || label.toLowerCase(Locale.ROOT).contains(name.toLowerCase(Locale.ROOT))) {
        name = label;
      } else {
        name = name + " (" + label + ")";
      }
    }
    if (name == null || name.isEmpty()) name = (audio ? "Audio " : "Subtitles ") + n;
    if (audio && f.channelCount >= 6) name += " 5.1";
    return name;
  }

  /** The audio and subtitle tracks of what's playing, and which are on. */
  @PluginMethod
  public void videoTracks(PluginCall call) {
    run(
        call,
        () -> {
          if (VlcEngine.isActive()) {
            call.resolve(vlcTracks());
            return;
          }
          ExoPlayer p = exo();
          JSArray audio = new JSArray(), text = new JSArray();
          int na = 0, nt = 0;
          java.util.List<Tracks.Group> groups = p.getCurrentTracks().getGroups();
          for (int gi = 0; gi < groups.size(); gi++) {
            Tracks.Group g = groups.get(gi);
            int type = g.getType();
            if (type != C.TRACK_TYPE_AUDIO && type != C.TRACK_TYPE_TEXT) continue;
            for (int ti = 0; ti < g.length; ti++) {
              if (!g.isTrackSupported(ti)) continue;
              boolean isAudio = type == C.TRACK_TYPE_AUDIO;
              JSObject t = new JSObject();
              t.put("group", gi);
              t.put("track", ti);
              t.put("label", trackLabel(g.getTrackFormat(ti), isAudio ? ++na : ++nt, isAudio));
              t.put("selected", g.isTrackSelected(ti));
              (isAudio ? audio : text).put(t);
            }
          }
          JSObject o = new JSObject();
          o.put("audio", audio);
          o.put("text", text);
          o.put(
              "textOff",
              p.getTrackSelectionParameters().disabledTrackTypes.contains(C.TRACK_TYPE_TEXT));
          call.resolve(o);
        });
  }

  /** Picks an audio or subtitle track ({type, group, track}), or turns subtitles off. */
  @PluginMethod
  public void selectVideoTrack(PluginCall call) {
    String type = call.getString("type", "text");
    boolean off = Boolean.TRUE.equals(call.getBoolean("off", false));
    // Build 163: "on" turns subtitles/captions back on without naming a track (a channel's
    // captions may not be listed while they are off): the first one there is, or the default.
    boolean on = Boolean.TRUE.equals(call.getBoolean("on", false));
    int group = call.getInt("group", -1);
    int track = call.getInt("track", 0);
    run(
        call,
        () -> {
          if (VlcEngine.isActive()) {
            int id = track;
            if (on) {
              java.util.List<kotlin.Triple<Integer, String, Boolean>> ts = VlcEngine.tracks("audio".equals(type));
              id = ts.isEmpty() ? -1 : ts.get(0).getFirst();
            }
            VlcEngine.selectTrack("audio".equals(type), off ? -1 : id);
            call.resolve();
            return;
          }
          ExoPlayer p = exo();
          int t = "audio".equals(type) ? C.TRACK_TYPE_AUDIO : C.TRACK_TYPE_TEXT;
          TrackSelectionParameters.Builder b = p.getTrackSelectionParameters().buildUpon();
          if (off) {
            b.setTrackTypeDisabled(t, true);
          } else if (on) {
            b.setTrackTypeDisabled(t, false).clearOverridesOfType(t);
            for (Tracks.Group g : p.getCurrentTracks().getGroups()) {
              if (g.getType() != t) continue;
              int pick = -1;
              for (int i = 0; i < g.length; i++) {
                if (g.isTrackSupported(i)) {
                  pick = i;
                  break;
                }
              }
              if (pick >= 0) {
                b.setOverrideForType(new TrackSelectionOverride(g.getMediaTrackGroup(), pick));
                break;
              }
            }
          } else {
            java.util.List<Tracks.Group> groups = p.getCurrentTracks().getGroups();
            if (group < 0 || group >= groups.size()) {
              call.reject("No such track");
              return;
            }
            b.setTrackTypeDisabled(t, false)
                .setOverrideForType(
                    new TrackSelectionOverride(groups.get(group).getMediaTrackGroup(), track));
          }
          p.setTrackSelectionParameters(b.build());
          if (off && t == C.TRACK_TYPE_TEXT && video != null) video.setCues(null);
          call.resolve();
        });
  }

  private void onCues(CueGroup cues) {
    if (video == null) return;
    StringBuilder sb = new StringBuilder();
    for (Cue c : cues.cues) {
      if (c.text == null) continue;
      if (sb.length() > 0) sb.append('\n');
      sb.append(c.text);
    }
    video.setCues(sb.length() == 0 ? null : sb.toString());
  }

  private String icyNameFor;

  /** A stream's own name (the icy-name header), so a pasted link can be titled properly. */
  private void emitStreamName(Tracks tracks) {
    if (currentId == null || currentId.equals(icyNameFor)) return;
    for (Tracks.Group g : tracks.getGroups()) {
      for (int i = 0; i < g.length; i++) {
        Format f = g.getTrackFormat(i);
        if (f.metadata == null) continue;
        for (int j = 0; j < f.metadata.length(); j++) {
          androidx.media3.common.Metadata.Entry e = f.metadata.get(j);
          if (e instanceof androidx.media3.extractor.metadata.icy.IcyHeaders) {
            String name = ((androidx.media3.extractor.metadata.icy.IcyHeaders) e).name;
            if (name != null && !name.trim().isEmpty()) {
              icyNameFor = currentId;
              JSObject o = new JSObject();
              o.put("id", currentId);
              o.put("name", name.trim());
              notifyListeners("streamname", o);
              return;
            }
          }
        }
      }
    }
  }

  private void onTracks(Tracks tracks) {
    emitStreamName(tracks);
    boolean v = tracks.containsType(C.TRACK_TYPE_VIDEO);
    if (v == hasVideo) return;
    hasVideo = v;
    if (!v) {
      videoW = videoH = 0;
      videoRatio = 1f;
      if (video != null) video.hide();
    }
    emitVideo();
  }

  private void onVideoSize(VideoSize size) {
    if (size.width == videoW && size.height == videoH && size.pixelWidthHeightRatio == videoRatio) {
      return;
    }
    videoW = size.width;
    videoH = size.height;
    videoRatio = size.pixelWidthHeightRatio > 0 ? size.pixelWidthHeightRatio : 1f;
    if (video != null) video.setVideoSize(videoW, videoH, videoRatio);
    if (hasVideo) emitVideo();
  }

  // ---------------- VLC (build 159) ----------------
  // Videos of your own play in VLC (VlcEngine) instead of the phone's player, with nothing
  // else changing: the same calls, the same events back to the page, the same picture box,
  // and VLC standing in for the phone's player in the media session while it plays.

  private void loadInVlc(
      String url,
      String id,
      boolean play,
      double startSec,
      Double rate,
      Double volume,
      @Nullable JSArray subs,
      @Nullable Boolean textOff,
      boolean hw) {
    ExoPlayer exoPlayerExo = exo();
    SkipAwarePlayer sp = sessionPlayer();
    if (sp != null) {
      sp.exitNativeMode();
      sp.clearOnAir();
    }
    main.removeCallbacks(pageTakeover);
    // The phone's player lets go (its own events are ignored from here on).
    this.currentId = id;
    if (exoPlayerExo != null) {
      exoPlayerExo.stop();
      exoPlayerExo.clearMediaItems();
    }
    if (this.video != null) this.video.setCues(null);
    List<Uri> side = new ArrayList<>();
    if (subs != null) {
      for (int i = 0; i < subs.length(); i++) {
        try {
          String u = subs.getJSONObject(i).optString("uri", "");
          if (!u.isEmpty()) side.add(Uri.parse(u));
        } catch (Exception ignored) {
        }
      }
    }
    PlaybackService ps = PlaybackService.instance;
    if (ps != null) ps.useVlcSession(true);
    VlcSessionPlayer vsp = VlcSessionPlayer.getCurrent();
    if (vsp != null) vsp.setMetadata(lastMeta);
    VlcEngine.load(
        getContext(),
        id,
        Uri.parse(url),
        (long) (startSec * 1000.0d),
        play,
        rate == null ? 1f : rate.floatValue(),
        volume == null ? 1f : volume.floatValue(),
        hw,
        side,
        textOff);
    // A video: the page puts up the picture box straight away; VLC starts drawing into it.
    this.hasVideo = true;
    this.videoW = this.videoH = 0;
    this.videoRatio = 1f;
    emitVideo();
  }

  /** Back to the phone's player for whatever plays next. */
  private void leaveVlc() {
    if (!VlcEngine.isActive()) return;
    VlcEngine.deactivate();
    if (this.video != null) this.video.hide();
    PlaybackService ps = PlaybackService.instance;
    if (ps != null) ps.useVlcSession(false);
  }

  private JSObject vlcSnapshot() {
    JSObject o = new JSObject();
    o.put("id", this.currentId);
    o.put("onAirTitle", "");
    o.put("onAirArtist", "");
    long dur = VlcEngine.durationMs();
    o.put("position", Math.max(0L, VlcEngine.positionMs()) / 1000.0d);
    o.put("duration", dur > 0 ? dur / 1000.0d : -1.0d);
    o.put("live", false);
    o.put("isPlaying", VlcEngine.isPlaying());
    o.put("playWhenReady", VlcEngine.getPlayWhenReady());
    int st = VlcEngine.getPlaybackState();
    o.put(
        "state",
        st == Player.STATE_BUFFERING
            ? "buffering"
            : st == Player.STATE_READY ? "ready" : st == Player.STATE_ENDED ? "ended" : "idle");
    o.put("at", System.currentTimeMillis());
    if (st == Player.STATE_ENDED) o.put("takeover", false);
    return o;
  }

  private JSObject vlcTracks() {
    JSArray audio = new JSArray(), text = new JSArray();
    int n = 0;
    for (kotlin.Triple<Integer, String, Boolean> t : VlcEngine.tracks(true)) {
      JSObject o = new JSObject();
      o.put("group", 0);
      o.put("track", t.getFirst());
      o.put("label", t.getSecond().isEmpty() ? "Audio " + (++n) : t.getSecond());
      o.put("selected", t.getThird());
      audio.put(o);
    }
    n = 0;
    for (kotlin.Triple<Integer, String, Boolean> t : VlcEngine.tracks(false)) {
      JSObject o = new JSObject();
      o.put("group", 0);
      o.put("track", t.getFirst());
      o.put("label", t.getSecond().isEmpty() ? "Subtitles " + (++n) : t.getSecond());
      o.put("selected", t.getThird());
      text.put(o);
    }
    JSObject o = new JSObject();
    o.put("audio", audio);
    o.put("text", text);
    o.put("textOff", VlcEngine.subtitlesOff());
    return o;
  }

  private final VlcEngine.Listener vlcListener =
      new VlcEngine.Listener() {
        @Override
        public void onVlcState(boolean external) {
          if (!VlcEngine.isActive() || currentId == null || !currentId.equals(VlcEngine.getCurrentId())) return;
          emitState(external);
          main.removeCallbacks(progressTick);
          if (VlcEngine.isPlaying() || VlcEngine.getPlayWhenReady()) main.postDelayed(progressTick, 500);
        }

        @Override
        public void onVlcVideo() {
          if (!VlcEngine.isActive()) return;
          videoW = VlcEngine.getVideoWidth();
          videoH = VlcEngine.getVideoHeight();
          videoRatio = VlcEngine.getPixelRatio();
          if (video != null) video.setVideoSize(videoW, videoH, videoRatio);
          emitVideo();
        }

        @Override
        public void onVlcFirstFrame() {
          if (VlcEngine.isActive() && video != null) video.firstFrame(); // build 316
        }

        @Override
        public void onVlcError(String message) {
          if (currentId == null) return;
          JSObject o = new JSObject();
          o.put("id", currentId);
          o.put("code", 4001);
          o.put("name", "VLC");
          o.put("message", message);
          notifyListeners("error", o);
        }
      };

  private final class ExoListener implements Player.Listener {
    @Override
    public void onTracksChanged(Tracks tracks) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      onTracks(tracks);
    }

    @Override
    public void onVideoSizeChanged(VideoSize videoSize) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      onVideoSize(videoSize);
    }

    @Override
    public void onCues(CueGroup cueGroup) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      AmplifyPlayerPlugin.this.onCues(cueGroup);
    }

    // Build 316: the next video's first frame is drawn (the held still can go).
    @Override
    public void onRenderedFirstFrame() {
      if (VlcEngine.isActive() || castActive) return;
      if (video != null) video.firstFrame();
    }

    private ExoListener() {}

    @Override
    public void onPlaybackStateChanged(int state) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      if (state == Player.STATE_ENDED) schedulePageTakeover();
      else main.removeCallbacks(pageTakeover);
      emitState(false);
    }

    @Override
    public void onIsPlayingChanged(boolean isPlaying) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      emitState(false);
      main.removeCallbacks(progressTick);
      if (isPlaying) main.postDelayed(progressTick, 500);
    }

    @Override // androidx.media3.common.Player.Listener
    public void onPlayWhenReadyChanged(boolean z, int i) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      SkipAwarePlayer skipAwarePlayerSessionPlayer = AmplifyPlayerPlugin.this.sessionPlayer();
      if (z
          && skipAwarePlayerSessionPlayer != null
          && skipAwarePlayerSessionPlayer.isNativeMode()
          && (AmplifyPlayerPlugin.this.currentId == null
              || !AmplifyPlayerPlugin.this.currentId.startsWith("car:"))) {
        AmplifyPlayerPlugin.this.announceCar();
      }
      AmplifyPlayerPlugin.this.emitState((i == 1 || i == 5) ? false : true);
    }

    @Override // androidx.media3.common.Player.Listener
    public void onMediaItemTransition(MediaItem mediaItem, int i) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      AmplifyPlayerPlugin.this.announceCar();
    }

    @Override
    public void onPositionDiscontinuity(
        Player.PositionInfo oldPosition, Player.PositionInfo newPosition, int reason) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      if (currentId != null) notifyListeners("progress", snapshot());
    }

    @Override
    public void onPlayerError(PlaybackException error) {
      if (VlcEngine.isActive() || castActive) return; // the phone's player is idle while VLC plays (or while casting)
      if (currentId == null) return;
      JSObject o = new JSObject();
      o.put("id", currentId);
      o.put("code", error.errorCode);
      o.put("name", error.getErrorCodeName());
      o.put("message", String.valueOf(error.getMessage()));
      notifyListeners("error", o);
    }
  }
}
