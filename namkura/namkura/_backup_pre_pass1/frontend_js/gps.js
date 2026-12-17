/* NammaSolution — GPS capture using the browser Geolocation API.
   Never fabricates coordinates: on denial/unavailability it rejects with a
   typed reason so the UI can offer the manual-location fallback. */
(function (global) {
  function getPosition(options) {
    return new Promise((resolve, reject) => {
      if (!("geolocation" in navigator)) {
        return reject({ reason: "unavailable", message: I18N.t("gps.unavailable") });
      }
      const opts = Object.assign(
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
        options || {}
      );
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          resolve({
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy: pos.coords.accuracy != null ? Math.round(pos.coords.accuracy) : null,
            altitude: pos.coords.altitude,
            timestamp: pos.timestamp,
          }),
        (err) => {
          let reason = "error";
          if (err.code === err.PERMISSION_DENIED) reason = "denied";
          else if (err.code === err.POSITION_UNAVAILABLE) reason = "unavailable";
          else if (err.code === err.TIMEOUT) reason = "timeout";
          reject({ reason, message: err.message, code: err.code });
        },
        opts
      );
    });
  }

  function watchPosition(cb, errCb) {
    if (!("geolocation" in navigator)) return null;
    return navigator.geolocation.watchPosition(
      (pos) =>
        cb({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy: pos.coords.accuracy != null ? Math.round(pos.coords.accuracy) : null,
        }),
      errCb,
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 }
    );
  }

  global.GPS = { getPosition, watchPosition };
})(window);
