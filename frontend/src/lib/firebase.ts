import { initializeApp } from 'firebase/app'
import { getAuth, GoogleAuthProvider, signInWithPopup, signOut as firebaseSignOut } from 'firebase/auth'

const firebaseConfig = {
  projectId: 'auto-expense-501305',
  appId: '1:539088643122:web:5300c89de805ea2885082b',
  storageBucket: 'auto-expense-501305.firebasestorage.app',
  apiKey: 'AIzaSyAAPbNDT7u5Qya2wSCrUAN5B6gD4TzxzA4',
  authDomain: 'auto-expense-501305.firebaseapp.com',
  messagingSenderId: '539088643122',
}

const app = initializeApp(firebaseConfig)
export const auth = getAuth(app)

const provider = new GoogleAuthProvider()

export async function signInWithGoogle(): Promise<void> {
  await signInWithPopup(auth, provider)
}

export async function signOut(): Promise<void> {
  await firebaseSignOut(auth)
}
