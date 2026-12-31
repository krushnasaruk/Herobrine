import { type FirebaseError, initializeApp } from "firebase/app";
import {
  type Auth,
  GoogleAuthProvider,
  browserPopupRedirectResolver,
  createUserWithEmailAndPassword,
  inMemoryPersistence,
  initializeAuth,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
} from "firebase/auth";

// These values are public. They name the project and give no access to it.
const PROJECT = {
  apiKey: "AIzaSyDEsjQyMHpXb9Chg36H7BOBhA0bjVxTIlc",
  authDomain: "takrarsetu.firebaseapp.com",
  projectId: "takrarsetu",
  appId: "1:848343247505:web:e7a8f9844062ad7a5bed30",
};
// The server makes the same address for a staff username (firebase_identity.py).
const STAFF_DOMAIN = "staff.takrarsetu.invalid";

let ready: Auth | null = null;

/** Call it when the page opens: a browser may block the Google window if this loads only on the click. */
export function firebaseAuth(): Auth {
  // Our own session is the one that lasts, so Firebase remembers nobody.
  ready ??= initializeAuth(initializeApp(PROJECT), {
    persistence: inMemoryPersistence,
    popupRedirectResolver: browserPopupRedirectResolver,
  });
  return ready;
}

/** Each of these returns the ID token that our API exchanges for a session. */
export const googleToken = async () =>
  (await signInWithPopup(firebaseAuth(), new GoogleAuthProvider())).user.getIdToken();

export const passwordToken = async (email: string, password: string) =>
  (await signInWithEmailAndPassword(firebaseAuth(), email, password)).user.getIdToken();

export const newAccountToken = async (email: string, password: string) =>
  (await createUserWithEmailAndPassword(firebaseAuth(), email, password)).user.getIdToken();

export const staffToken = (username: string, password: string) =>
  passwordToken(`${username.trim().toLowerCase()}@${STAFF_DOMAIN}`, password);

export const sendResetLink = (email: string) => sendPasswordResetEmail(firebaseAuth(), email);

/** What to tell the person, or null when they closed the Google window themselves. */
export function signInProblem(err: unknown): string | null {
  switch ((err as Partial<FirebaseError> | null)?.code) {
    case "auth/popup-closed-by-user":
    case "auth/cancelled-popup-request":
      return null;
    case "auth/invalid-credential":
    case "auth/invalid-email":
    case "auth/user-not-found":
    case "auth/wrong-password":
      return "The name or password is wrong.";
    case "auth/email-already-in-use":
      return "This email address already has an account.";
    case "auth/too-many-requests":
      return "Too many wrong tries. Wait a few minutes.";
    case "auth/popup-blocked":
      return "Your browser blocked the Google window. Allow pop-ups for this site and try again.";
    default:
      return "We could not reach the sign-in service. Please try again.";
  }
}
