/** Where the phone is now, sent with a photo as proof that somebody was at the place. */
export interface Place {
  latitude: number;
  longitude: number;
  accuracyM: number;
  capturedAt: string;
}

export function readPlace(): Promise<Place> {
  return new Promise((resolve, reject) => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      reject(new Error("This browser cannot read your location. Use a phone with GPS."));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) =>
        resolve({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracyM: pos.coords.accuracy,
          capturedAt: new Date(pos.timestamp || Date.now()).toISOString(),
        }),
      () => reject(new Error("We could not read your location. Turn it on, allow it for this page and try again.")),
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 60_000 },
    );
  });
}

export function placeHeaders(place: Place): Record<string, string> {
  return {
    "X-Device-Latitude": place.latitude.toFixed(6),
    "X-Device-Longitude": place.longitude.toFixed(6),
    "X-Device-Accuracy-M": place.accuracyM.toFixed(1),
    "X-Device-Captured-At": place.capturedAt,
  };
}

export function placeText(place: Place): string {
  return `${place.latitude.toFixed(5)}, ${place.longitude.toFixed(5)}, exact to ${Math.round(place.accuracyM)} m`;
}
