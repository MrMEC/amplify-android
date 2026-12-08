package com.markcoleman.amplify;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;

/**
 * Privacy mode and the car (Mark): nothing played in Privacy mode appears or plays on Android
 * Auto. While it is on, nothing is kept for the car; something the phone started in it is not
 * played, or is taken off the player, while the car is connected.
 */
final class CarPrivacy {
  /** Sent by Android Auto when the car connects or disconnects. */
  static final String CONNECTION_CHANGED =
      "androidx.car.app.connection.action.CAR_CONNECTION_UPDATED";

  /** The phone's loaded item was started in Privacy mode. */
  static volatile boolean privateItem;

  private CarPrivacy() {}

  static void setOn(Context c, boolean on) {
    c.getSharedPreferences("amplify_privacy", Context.MODE_PRIVATE)
        .edit().putBoolean("on", on).apply();
  }

  static boolean isOn(Context c) {
    return c.getSharedPreferences("amplify_privacy", Context.MODE_PRIVATE).getBoolean("on", false);
  }

  /** Android Auto (or an Android Automotive screen) is connected now. */
  static boolean carConnected(Context c) {
    Uri uri = Uri.parse("content://androidx.car.app.connection");
    try (Cursor cur =
        c.getContentResolver()
            .query(uri, new String[] {"CarConnectionState"}, null, null, null)) {
      if (cur == null || !cur.moveToNext()) return false;
      int col = cur.getColumnIndex("CarConnectionState");
      return col >= 0 && cur.getInt(col) != 0;
    } catch (Exception e) {
      return false;
    }
  }
}
