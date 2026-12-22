// Firebase Authentication for Daksh Intelligence.
// 1) Fill in firebaseConfig in firebase-config.js.
// 2) Open this project using VS Code Live Server (not file://).
import { initializeApp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";
import {
  getAuth, setPersistence, browserLocalPersistence, browserSessionPersistence,
  createUserWithEmailAndPassword, signInWithEmailAndPassword, signInWithPopup,
  GoogleAuthProvider, sendPasswordResetEmail, updateProfile, onAuthStateChanged,
  signOut, RecaptchaVerifier, signInWithPhoneNumber
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";
import { getFirestore, doc, getDoc, setDoc, serverTimestamp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";
import { firebaseConfig } from "./firebase-config.js";

const loginScreen = document.getElementById('loginScreen');
const homeScreen = document.getElementById('homeScreen');
const loginForm = document.getElementById('loginForm');
const usernameInput = document.getElementById('username');
const passcodeInput = document.getElementById('passcode');
const displayNameInput = document.getElementById('displayNameInput');
const nameFieldWrap = document.getElementById('nameFieldWrap');
const handleInput = document.getElementById('handleInput');
const handleFieldWrap = document.getElementById('handleFieldWrap');
const usernameLabel = document.getElementById('usernameLabel');
const confirmFieldWrap = document.getElementById('confirmFieldWrap');
const confirmPasscode = document.getElementById('confirmPasscode');
const phoneAuthPanel = document.getElementById('phoneAuthPanel');
const phoneNumberInput = document.getElementById('phoneNumber');
const otpCodeInput = document.getElementById('otpCode');
const otpWrap = document.getElementById('otpWrap');
const rememberSession = document.getElementById('rememberSession');
const submitAuth = document.getElementById('submitAuth');
const authMessage = document.getElementById('authMessage');
const accountButton = document.getElementById('accountButton');
const accountMenu = document.getElementById('accountMenu');
const accountName = document.getElementById('accountName');
const avatarLetters = document.getElementById('avatarLetters');
const menuUser = document.getElementById('menuUser');
const themeButton = document.getElementById('themeButton');
const wallpaperButton = document.getElementById('wallpaperButton');
const wallpaper = document.querySelector('.wallpaper');

// Robust live wallpaper autoplay & path fallback engine
if (wallpaper) {
  wallpaper.play().catch(() => {});
  const playWallpaperOnce = () => {
    wallpaper.play().catch(() => {});
  };
  document.addEventListener('click', playWallpaperOnce, { once: true });
  document.addEventListener('touchstart', playWallpaperOnce, { once: true });
  document.addEventListener('keydown', playWallpaperOnce, { once: true });
}

const modal = document.getElementById('appModal');
const settingsModal = document.getElementById('settingsModal');
const settingsMessage = document.getElementById('settingsMessage');
const profilePreview = document.getElementById('profilePreview');
const profileFile = document.getElementById('profileFile');
const settingsPhotoUrl = document.getElementById('settingsPhotoUrl');
const settingsUsernameInput = document.getElementById('settingsUsername');
const usernamePromptModal = document.getElementById('usernamePromptModal');
const promptHandleInput = document.getElementById('promptHandleInput');
const usernamePromptMsg = document.getElementById('usernamePromptMsg');
let authMode = 'login';
let auth;
let db;
let currentUser = null;
let currentUsername = '';
let pendingSignupUsername = '';
let uploadedPhotoDataUrl = '';
let recaptchaVerifier = null;
let phoneConfirmation = null;

function showAuthError(error) {
  const messages = {
    'auth/email-already-in-use': 'An account already exists with this email. Try logging in.',
    'auth/invalid-email': 'Please enter a valid email address.',
    'auth/weak-password': 'Choose a stronger password (at least 6 characters).',
    'auth/invalid-credential': 'Email or password is incorrect.',
    'auth/user-not-found': 'No account was found for that email. Create an account first.',
    'auth/wrong-password': 'Email or password is incorrect.',
    'auth/popup-closed-by-user': 'Google sign-in was closed before completion.',
    'auth/popup-blocked': 'Your browser blocked the Google sign-in popup. Allow popups and try again.',
    'auth/unauthorized-domain': 'This website domain is not authorised in Firebase Authentication settings.',
    'auth/network-request-failed': 'Network error. Check your internet connection and try again.',
    'auth/too-many-requests': 'Too many attempts. Wait a little before trying again.'
  };
  return messages[error?.code] || `Could not complete that action (${error?.code || 'unknown error'}). Check Firebase setup and try again.`;
}

function setMessage(message, target = authMessage, good = false) {
  target.textContent = message;
  target.style.color = good ? '#8ef0bf' : '#ffd3a1';
}
function initials(nameOrEmail) {
  return (nameOrEmail || 'D').split(/[\s@._-]+/).filter(Boolean).map(p => p[0]).join('').slice(0,2).toUpperCase() || 'D';
}
function normalizeHandle(raw) {
  return String(raw || '').trim().replace(/^@+/, '').toLowerCase();
}
function suggestHandle(user) {
  const seed = (user?.displayName || user?.email?.split('@')[0] || 'daksh').toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '');
  const base = seed.length >= 3 ? seed.slice(0, 18) : `user_${seed || 'daksh'}`;
  const tail = String(user?.uid || '').replace(/[^a-z0-9]/gi, '').toLowerCase().slice(-4);
  return (base + (tail ? `_${tail}` : '')).slice(0, 22);
}
async function syncConnectSSO(user, explicitHandle = '') {
  if (!user) return null;
  const un = normalizeHandle(explicitHandle || currentUsername || user.username || '');
  const payload = {
    username: un,
    displayName: user.displayName || user.email?.split('@')[0] || 'Daksh Member',
    email: user.email || '',
    uid: user.uid || '',
    isGuest: !!user.isGuest
  };
  try {
    if (!user.isGuest && typeof user.getIdToken === 'function') {
      payload.idToken = await user.getIdToken();
    }
    if (!payload.idToken && !(payload.isGuest && payload.uid)) return null;
    const res = await fetch('/connect/api/auth/sso', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      const data = await res.json();
      if (data?.user?.username) {
        currentUsername = data.user.username;
        if (user.uid) localStorage.setItem(`daksh_username_${user.uid}`, currentUsername);
        if (settingsUsernameInput) settingsUsernameInput.value = currentUsername;
        menuUser.textContent = `@${currentUsername}${user.email ? ' · ' + user.email : ''}`;
      }
      return data.user || null;
    }
  } catch (e) {}
  return null;
}
async function saveUserProfile(user, extra = {}) {
  if (!db || !user || user.isGuest) return;
  const data = {
    uid: user.uid,
    displayName: user.displayName || '',
    email: user.email || '',
    phoneNumber: user.phoneNumber || '',
    photoURL: user.photoURL || '',
    providers: (user.providerData || []).map(p => p.providerId),
    updatedAt: serverTimestamp(),
    ...extra
  };
  if (currentUsername) data.username = currentUsername;
  await setDoc(doc(db, 'users', user.uid), data, { merge: true });
}
async function hydrateUsername(user) {
  if (!user) return;
  let found = normalizeHandle(pendingSignupUsername || user.username || localStorage.getItem(`daksh_username_${user.uid}`) || '');
  pendingSignupUsername = '';
  if (!found && db && !user.isGuest) {
    try {
      const snap = await getDoc(doc(db, 'users', user.uid));
      if (snap.exists() && snap.data()?.username) {
        found = normalizeHandle(snap.data().username);
      }
    } catch (e) {}
  }
  if (found) {
    currentUsername = found;
    localStorage.setItem(`daksh_username_${user.uid}`, found);
    if (settingsUsernameInput) settingsUsernameInput.value = found;
    menuUser.textContent = `@${found}${user.email ? ' · ' + user.email : ''}`;
    saveUserProfile(user, { username: found }).catch(() => {});
    await syncConnectSSO(user, found);
  } else if (user.isGuest) {
    const guestHandle = suggestHandle(user);
    currentUsername = guestHandle;
    localStorage.setItem(`daksh_username_${user.uid}`, guestHandle);
    await syncConnectSSO(user, guestHandle);
  } else {
    const synced = await syncConnectSSO(user, '');
    if (synced?.username) {
      currentUsername = synced.username;
      localStorage.setItem(`daksh_username_${user.uid}`, currentUsername);
      saveUserProfile(user, { username: currentUsername }).catch(() => {});
    } else if (usernamePromptModal && promptHandleInput && !localStorage.getItem(`daksh_username_prompted_${user.uid}`)) {
      promptHandleInput.value = suggestHandle(user);
      usernamePromptMsg.textContent = '';
      usernamePromptModal.classList.remove('hidden');
    }
  }
}
function renderUser(user) {
  if (!user) return;
  currentUser = user;
  if (!user.isGuest) {
    saveUserProfile(user).catch(err => console.error('Could not save Firestore profile:', err));
  }
  const name = user.displayName || user.email?.split('@')[0] || 'Daksh';
  accountName.textContent = name;
  avatarLetters.textContent = initials(name);
  const storedUn = normalizeHandle(pendingSignupUsername || user.username || localStorage.getItem(`daksh_username_${user.uid}`) || '');
  if (storedUn) currentUsername = storedUn;
  menuUser.textContent = currentUsername ? `@${currentUsername} · ${user.email || 'Signed in'}` : (user.email || 'Signed in');
  const photo = user.photoURL || 'daksh-logo.png';
  profilePreview.src = photo;
  settingsName.value = user.displayName || '';
  if (settingsUsernameInput) settingsUsernameInput.value = currentUsername || '';
  settingsEmail.textContent = user.email || 'Google account';
  settingsPhotoUrl.value = user.photoURL || '';
  loginScreen.classList.add('hidden');
  homeScreen.classList.remove('hidden');
  syncUserToChat(user);
  hydrateUsername(user).catch(() => {});
}
function setAuthMode(mode) {
  authMode = mode;
  const creating = mode === 'create';
  const phoneMode = mode === 'phone';
  document.getElementById('loginTab').classList.toggle('active', mode === 'login');
  document.getElementById('createTab').classList.toggle('active', creating);
  document.getElementById('phoneTab').classList.toggle('active', phoneMode);
  document.getElementById('loginTab').setAttribute('aria-selected', String(mode === 'login'));
  document.getElementById('createTab').setAttribute('aria-selected', String(creating));
  document.getElementById('phoneTab').setAttribute('aria-selected', String(phoneMode));
  loginForm.classList.toggle('hidden', phoneMode);
  phoneAuthPanel.classList.toggle('hidden', !phoneMode);
  document.getElementById('forgotPassword').classList.toggle('hidden', creating || phoneMode);
  document.getElementById('googleButton').classList.toggle('hidden', phoneMode);
  document.querySelector('.auth-divider').classList.toggle('hidden', phoneMode);
  nameFieldWrap.classList.toggle('hidden', !creating);
  displayNameInput.required = creating;
  if (handleFieldWrap) handleFieldWrap.classList.toggle('hidden', !creating);
  if (handleInput) handleInput.required = creating;
  if (usernameLabel) usernameLabel.textContent = creating ? 'Email address' : 'Email or @username';
  usernameInput.type = creating ? 'email' : 'text';
  usernameInput.placeholder = creating ? 'you@example.com' : 'you@example.com or @username';
  confirmFieldWrap.classList.toggle('hidden', !creating);
  confirmPasscode.required = creating;
  passcodeInput.autocomplete = creating ? 'new-password' : 'current-password';
  submitAuth.innerHTML = creating ? 'Create secure account <span>↗</span>' : 'Enter workspace <span>↗</span>';
  setMessage('');
}
document.getElementById('loginTab').addEventListener('click', () => setAuthMode('login'));
document.getElementById('createTab').addEventListener('click', () => setAuthMode('create'));
document.getElementById('phoneTab').addEventListener('click', () => setAuthMode('phone'));

try {
  const app = initializeApp(firebaseConfig);
  auth = getAuth(app);
  db = getFirestore(app);
} catch (error) {
  setMessage('Firebase is not configured yet. Open firebase-config.js and add your Firebase project settings.');
}

loginForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!auth) return setMessage('Firebase setup required. Follow SETUP-FIREBASE.txt.');
  const rawIdent = usernameInput.value.trim().toLowerCase();
  const password = passcodeInput.value;
  try {
    await setPersistence(auth, rememberSession.checked ? browserLocalPersistence : browserSessionPersistence);
    if (authMode === 'create') {
      const handle = normalizeHandle(handleInput ? handleInput.value : '');
      if (!/^[a-z0-9_]{3,22}$/.test(handle)) {
        return setMessage('Choose a username (3–22 characters: lowercase letters, numbers, or underscores).');
      }
      if (password !== confirmPasscode.value) return setMessage('The passwords do not match.');
      if (password.length < 6) return setMessage('Use a password with at least 6 characters.');
      try {
        const chk = await fetch(`/connect/api/auth/check-username?username=${encodeURIComponent(handle)}`);
        if (chk.ok) {
          const chkData = await chk.json();
          if (chkData.available === false) {
            return setMessage(chkData.reason || 'That username is already taken. Choose another one.');
          }
        }
      } catch (e) {}
      pendingSignupUsername = handle;
      const credential = await createUserWithEmailAndPassword(auth, rawIdent, password);
      const displayName = displayNameInput.value.trim();
      if (displayName) await updateProfile(credential.user, { displayName });
      localStorage.setItem(`daksh_username_${credential.user.uid}`, handle);
      currentUsername = handle;
      saveUserProfile(credential.user, { username: handle }).catch(() => {});
      await syncConnectSSO(credential.user, handle);
      renderUser(auth.currentUser);
      loginForm.reset();
      rememberSession.checked = true;
    } else {
      let loginEmail = rawIdent;
      if (!loginEmail.includes('@') || loginEmail.startsWith('@')) {
        const res = await fetch(`/connect/api/auth/resolve?identifier=${encodeURIComponent(rawIdent)}`);
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.email) {
          return setMessage(data.detail || 'Username not found. Enter your email address to log in.');
        }
        loginEmail = data.email;
      }
      await signInWithEmailAndPassword(auth, loginEmail, password);
      renderUser(auth.currentUser);
      loginForm.reset();
      rememberSession.checked = true;
    }
    setMessage('');
  } catch (error) {
    pendingSignupUsername = '';
    setMessage(showAuthError(error));
  }
});

document.getElementById('sendOtpButton').addEventListener('click', async () => {
  if (!auth) return setMessage('Firebase setup required. Follow SETUP-FIREBASE.txt.');
  const phoneNumber = phoneNumberInput.value.trim().replace(/[\s()-]/g, '');
  if (!/^\+[1-9]\d{7,14}$/.test(phoneNumber)) return setMessage('Enter a valid international phone number, for example +919876543210.');
  try {
    await setPersistence(auth, rememberSession.checked ? browserLocalPersistence : browserSessionPersistence);
    if (recaptchaVerifier) { try { await recaptchaVerifier.clear(); } catch {} }
    recaptchaVerifier = new RecaptchaVerifier(auth, 'recaptcha-container', { size: 'normal' });
    await recaptchaVerifier.render();
    phoneConfirmation = await signInWithPhoneNumber(auth, phoneNumber, recaptchaVerifier);
    otpWrap.classList.remove('hidden');
    setMessage('SMS verification code sent. Enter it below.', authMessage, true);
  } catch (error) {
    setMessage(showAuthError(error));
    if (recaptchaVerifier) { try { await recaptchaVerifier.clear(); } catch {} recaptchaVerifier = null; }
  }
});
document.getElementById('verifyOtpButton').addEventListener('click', async () => {
  if (!phoneConfirmation) return setMessage('Send a verification code first.');
  const code = otpCodeInput.value.trim();
  if (!code) return setMessage('Enter the SMS verification code.');
  try {
    const result = await phoneConfirmation.confirm(code);
    await saveUserProfile(result.user, { phoneVerifiedAt: serverTimestamp() });
    renderUser(result.user);
    phoneConfirmation = null;
    otpCodeInput.value = '';
    setMessage('');
  } catch (error) { setMessage(showAuthError(error)); }
});

document.getElementById('googleButton').addEventListener('click', async () => {
  if (!auth) return setMessage('Firebase setup required. Follow SETUP-FIREBASE.txt.');
  try {
    await setPersistence(auth, rememberSession.checked ? browserLocalPersistence : browserSessionPersistence);
    const provider = new GoogleAuthProvider();
    provider.setCustomParameters({ prompt: 'select_account' });
    await signInWithPopup(auth, provider);
    setMessage('');
  } catch (error) {
    setMessage(showAuthError(error));
  }
});

document.getElementById('forgotPassword').addEventListener('click', async () => {
  if (!auth) return setMessage('Firebase setup required. Follow SETUP-FIREBASE.txt.');
  const email = usernameInput.value.trim().toLowerCase();
  if (!email) return setMessage('Enter your email address first, then click Forgot password.');
  try {
    await sendPasswordResetEmail(auth, email);
    setMessage('If an account exists for that email, a password reset message has been sent. Check your inbox and spam folder.', authMessage, true);
  } catch (error) {
    setMessage(showAuthError(error));
  }
});

onAuthStateChanged(auth, user => {
  if (user) renderUser(user);
  else {
    currentUser = null;
    const chatScreen = document.getElementById('chatScreen');
    if (chatScreen) {
      chatScreen.classList.add('hidden');
      chatScreen.style.display = 'none';
    }
    const eduprepScreen = document.getElementById('eduprepScreen');
    if (eduprepScreen) {
      eduprepScreen.classList.add('hidden');
      eduprepScreen.style.display = 'none';
    }
    const connectScreen = document.getElementById('connectScreen');
    if (connectScreen) {
      connectScreen.classList.add('hidden');
      connectScreen.style.display = 'none';
    }
    homeScreen.classList.add('hidden');
    loginScreen.classList.remove('hidden');
  }
});

accountButton.addEventListener('click', () => {
  const willOpen = accountMenu.classList.contains('hidden');
  accountMenu.classList.toggle('hidden');
  accountButton.setAttribute('aria-expanded', String(willOpen));
});
document.addEventListener('click', event => {
  if (!event.target.closest('.topbar-right')) {
    accountMenu.classList.add('hidden');
    accountButton.setAttribute('aria-expanded', 'false');
  }
});
themeButton.addEventListener('click', () => {
  document.body.classList.toggle('light-theme');
  const isLight = document.body.classList.contains('light-theme');
  themeButton.innerHTML = `${isLight ? 'Switch to dark theme' : 'Switch to light theme'} <span>◐</span>`;
});
wallpaperButton.addEventListener('click', () => {
  if (wallpaper.paused) {
    wallpaper.play().catch(() => {});
    wallpaperButton.innerHTML = 'Pause live wallpaper <span>Ⅱ</span>';
  } else {
    wallpaper.pause();
    wallpaperButton.innerHTML = 'Play live wallpaper <span>▶</span>';
  }
});
document.getElementById('logoutButton').addEventListener('click', async () => {
  accountMenu.classList.add('hidden');
  modal.classList.add('hidden');
  settingsModal.classList.add('hidden');
  currentUser = null;
  currentUsername = '';
  localStorage.removeItem('daksh_auth_session');
  if (auth) { try { await signOut(auth); } catch (e) { setMessage(showAuthError(e)); } }
});

document.getElementById('settingsButton').addEventListener('click', () => {
  accountMenu.classList.add('hidden');
  if (currentUser) renderUser(currentUser);
  settingsMessage.textContent = '';
  settingsModal.classList.remove('hidden');
});
function closeSettings(){ settingsModal.classList.add('hidden'); uploadedPhotoDataUrl = ''; }
document.getElementById('closeSettings').addEventListener('click', closeSettings);
settingsModal.addEventListener('click', event => { if (event.target === settingsModal) closeSettings(); });

profileFile.addEventListener('change', () => {
  const file = profileFile.files?.[0];
  if (!file) return;
  if (!['image/png','image/jpeg','image/webp'].includes(file.type)) {
    setMessage('Choose a PNG, JPG, or WebP image.', settingsMessage); profileFile.value = ''; return;
  }
  if (file.size > 2 * 1024 * 1024) {
    setMessage('That image is larger than 2 MB. Please choose a smaller image.', settingsMessage); profileFile.value = ''; return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    uploadedPhotoDataUrl = reader.result;
    profilePreview.src = uploadedPhotoDataUrl;
    settingsPhotoUrl.value = '';
    setMessage('Preview ready. Save settings to apply this profile picture for this session.', settingsMessage, true);
  };
  reader.readAsDataURL(file);
});

document.getElementById('settingsForm').addEventListener('submit', async event => {
  event.preventDefault();
  if (!currentUser) return;
  const displayName = document.getElementById('settingsName').value.trim();
  const newHandle = normalizeHandle(settingsUsernameInput ? settingsUsernameInput.value : currentUsername);
  const photoURL = settingsPhotoUrl.value.trim();
  if (newHandle && !/^[a-z0-9_]{3,22}$/.test(newHandle)) {
    return setMessage('Username must be 3–22 characters (a-z, 0-9, _).', settingsMessage);
  }
  const profile = { displayName: displayName || null };
  if (photoURL) profile.photoURL = photoURL;
  else if (uploadedPhotoDataUrl) {
    setMessage('A local photo preview is selected, but permanent uploads need Firebase Storage. Add a profile image URL or configure Storage to save it permanently.', settingsMessage);
    return;
  }
  try {
    if (newHandle && newHandle !== currentUsername) {
      const chk = await fetch(`/connect/api/auth/check-username?username=${encodeURIComponent(newHandle)}&uid=${encodeURIComponent(currentUser.uid || '')}`);
      if (chk.ok) {
        const chkData = await chk.json();
        if (chkData.available === false) {
          return setMessage(chkData.reason || 'That username is already taken.', settingsMessage);
        }
      }
      currentUsername = newHandle;
      localStorage.setItem(`daksh_username_${currentUser.uid}`, newHandle);
    }
    if (!currentUser.isGuest) {
      await updateProfile(currentUser, profile).catch(() => {});
      saveUserProfile(currentUser, currentUsername ? { username: currentUsername } : {}).catch(() => {});
    } else {
      currentUser.displayName = displayName || currentUser.displayName;
    }
    await syncConnectSSO(currentUser, currentUsername);
    renderUser(currentUser);
    setMessage('Account profile updated across the whole app.', settingsMessage, true);
  } catch (error) {
    setMessage(showAuthError(error), settingsMessage);
  }
});

const usernamePromptForm = document.getElementById('usernamePromptForm');
if (usernamePromptForm) {
  usernamePromptForm.addEventListener('submit', async event => {
    event.preventDefault();
    const handle = normalizeHandle(promptHandleInput.value);
    if (!/^[a-z0-9_]{3,22}$/.test(handle)) {
      return setMessage('Username must be 3–22 characters (a-z, 0-9, _).', usernamePromptMsg);
    }
    const submitBtn = usernamePromptForm.querySelector('button[type="submit"]');
    if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = 'Saving...'; }
    try {
      const uid = currentUser?.uid || 'usr-local';
      const chk = await fetch(`/connect/api/auth/check-username?username=${encodeURIComponent(handle)}&uid=${encodeURIComponent(uid)}`).catch(() => null);
      if (chk && chk.ok) {
        const chkData = await chk.json();
        if (chkData.available === false) {
          if (submitBtn) { submitBtn.disabled = false; submitBtn.innerHTML = 'Save username <span>↗</span>'; }
          return setMessage(chkData.reason || 'That username is already taken.', usernamePromptMsg);
        }
      }
      currentUsername = handle;
      localStorage.setItem(`daksh_username_${uid}`, handle);
      localStorage.setItem(`daksh_username_prompted_${uid}`, '1');
      if (currentUser) {
        saveUserProfile(currentUser, { username: handle }).catch(() => {});
        await Promise.race([
          syncConnectSSO(currentUser, handle),
          new Promise(res => setTimeout(res, 2500))
        ]).catch(() => {});
      }
      usernamePromptModal.classList.add('hidden');
      if (currentUser) {
        menuUser.textContent = `@${handle}${currentUser.email ? ' · ' + currentUser.email : ''}`;
        if (settingsUsernameInput) settingsUsernameInput.value = handle;
        syncUserToChat(currentUser);
      }
    } catch (e) {
      setMessage('Could not save username right now.', usernamePromptMsg);
    } finally {
      if (submitBtn) { submitBtn.disabled = false; submitBtn.innerHTML = 'Save username <span>↗</span>'; }
    }
  });
}
document.getElementById('changePassword').addEventListener('click', async () => {
  if (!currentUser?.email) return setMessage('No email address is available for password reset.', settingsMessage);
  try {
    await sendPasswordResetEmail(auth, currentUser.email);
    setMessage('Password reset email sent. Check your inbox and spam folder.', settingsMessage, true);
  } catch (error) {
    setMessage(showAuthError(error), settingsMessage);
  }
});

const descriptions = {
  'AI Chat': 'A dedicated chat interface for asking questions, brainstorming, writing, and exploring ideas. The AI backend can be connected in the next development step.',
  'EduPer with Daksh': 'A focused study companion for chapter notes, concept explanations, practice questions, revision plans, and exam preparation.',
  'Daksh Connect': 'Private username-based friend chat, live online presence, and WebRTC voice and video calling.'
};
const symbols = {'AI Chat':'✳','EduPer with Daksh':'⌁','Daksh Connect':'☎'};
document.querySelectorAll('.app-card').forEach(card => card.addEventListener('click', async () => {
  const app = card.dataset.app;
  if (app === 'AI Chat') {
    // 🤖 1. AI Chat: Opens directly when selected, without asking user to log in again!
    openAIChatApp();
    return;
  }

  if (app === 'EduPer with Daksh') {
    await openEduPrepApp();
    return;
  }

  if (app === 'Daksh Connect') {
    await openConnectApp();
    return;
  }

  // Fallback info modal
  document.getElementById('modalTitle').textContent = app;
  document.getElementById('modalDescription').textContent = descriptions[app] || '';
  document.getElementById('modalSymbol').textContent = symbols[app] || '✦';
  const notice = document.querySelector('.modal-notice');
  if (notice) {
    notice.innerHTML = `<span class="status-dot"></span> In Active Development · This module will be added in the next update!`;
  }
  modal.classList.remove('hidden');
}));
function closeModal(){ modal.classList.add('hidden'); }
document.getElementById('closeModal').addEventListener('click', closeModal);
document.getElementById('backHome').addEventListener('click', closeModal);
modal.addEventListener('click', event => { if (event.target === modal) closeModal(); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    closeModal(); closeSettings();
    accountMenu.classList.add('hidden');
  }
});


// ================= WORKSPACE INTERFACE FLOW CONTROLLER =================

function openAIChatApp() {
  const home = document.getElementById('homeScreen');
  if (home) {
    home.classList.add('hidden');
    home.style.display = 'none';
  }
  const login = document.getElementById('loginScreen');
  if (login) {
    login.classList.add('hidden');
    login.style.display = 'none';
  }

  const chatScreen = document.getElementById('chatScreen');
  if (chatScreen) {
    chatScreen.classList.remove('hidden');
    chatScreen.style.display = 'flex';
  }

  const appLayout = document.getElementById('app-main-layout');
  if (appLayout) {
    appLayout.classList.remove('hidden');
    appLayout.style.display = 'flex';
  }

  const viewChat = document.getElementById('view-chat');
  if (viewChat) {
    viewChat.classList.remove('hidden');
  }

  if (currentUser && window.syncUserToChat) {
    window.syncUserToChat(currentUser);
  }

  // Ensure active conversation exists so chat doesn't render blank
  if (window.appState) {
    if (!window.appState.conversations || window.appState.conversations.length === 0) {
      const initialSession = { id: `session-${Date.now()}`, title: 'Workstation Session', messages: [] };
      window.appState.conversations = [initialSession];
      window.appState.activeConversationId = initialSession.id;
    }
  }

  if (window.renderConversationsList) {
    window.renderConversationsList();
  }
  if (window.renderMessages) {
    window.renderMessages();
  }
  if (window.applySidebarState) {
    window.applySidebarState();
  }
  if (window.lucide) {
    window.lucide.createIcons();
  }
  if (window.scrollChatToBottom) {
    window.scrollChatToBottom();
  }
}

function returnToDashboard() {
  const chatScreen = document.getElementById('chatScreen');
  if (chatScreen) {
    chatScreen.classList.add('hidden');
    chatScreen.style.display = 'none';
  }
  const eduprepScreen = document.getElementById('eduprepScreen');
  if (eduprepScreen) {
    eduprepScreen.classList.add('hidden');
    eduprepScreen.style.display = 'none';
  }
  const connectScreen = document.getElementById('connectScreen');
  if (connectScreen) {
    connectScreen.classList.add('hidden');
    connectScreen.style.display = 'none';
  }
  const homeScreen = document.getElementById('homeScreen');
  if (homeScreen) {
    homeScreen.classList.remove('hidden');
    homeScreen.style.display = '';
  }
}

async function openEduPrepApp() {
  const home = document.getElementById('homeScreen');
  if (home) {
    home.classList.add('hidden');
    home.style.display = 'none';
  }
  const login = document.getElementById('loginScreen');
  if (login) {
    login.classList.add('hidden');
    login.style.display = 'none';
  }

  const eduprepScreen = document.getElementById('eduprepScreen');
  const frame = document.getElementById('eduprepFrame');
  const offlineNotice = document.getElementById('eduprepOfflineNotice');
  const statusText = document.getElementById('eduprepStatusText');
  const extLink = document.getElementById('eduprepExternalLink');

  if (eduprepScreen) {
    eduprepScreen.classList.remove('hidden');
    eduprepScreen.style.display = 'flex';
  }
  if (offlineNotice) offlineNotice.classList.add('hidden');
  if (frame) frame.classList.remove('hidden');
  if (statusText) statusText.textContent = 'Starting EduPrep With Daksh...';

  const eduprepHost = window.location.hostname === 'localhost' ? 'localhost' : '127.0.0.1';
  let baseUrl = `http://${eduprepHost}:8001`;
  let launchedOk = false;

  try {
    const res = await fetch('/api/launch-eduprep', { method: 'POST' });
    if (res.ok) {
      const data = await res.json();
      if (data.url) {
        baseUrl = data.url.startsWith('/')
          ? `${window.location.origin}${data.url}`
          : data.url.replace('127.0.0.1', eduprepHost);
      }
      launchedOk = !!data.ok;
    }
  } catch (e) {}

  if (!launchedOk) {
    try {
      const ping = await fetch(`${baseUrl}/health`, { mode: 'cors' });
      launchedOk = ping.ok;
    } catch (e) {}
  }

  let targetUrl = baseUrl;
  try {
    if (currentUser && typeof currentUser.getIdToken === 'function') {
      const idToken = await currentUser.getIdToken();
      if (idToken) {
        const cleanBase = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
        targetUrl = `${cleanBase}#sso_token=${encodeURIComponent(idToken)}`;
      }
    }
  } catch (e) {}

  if (extLink) extLink.href = targetUrl;

  if (launchedOk) {
    if (statusText) statusText.textContent = 'Connected · Live';
    if (frame) frame.src = targetUrl;
  } else {
    if (statusText) statusText.textContent = 'Server offline';
    if (frame) frame.classList.add('hidden');
    if (offlineNotice) offlineNotice.classList.remove('hidden');
  }
}

function returnToDashboardFromEduPrep() {
  returnToDashboard();
}

function reloadEduPrepFrame() {
  const frame = document.getElementById('eduprepFrame');
  if (frame && frame.src) {
    frame.src = frame.src;
  } else {
    openEduPrepApp();
  }
}

async function openConnectApp() {
  const home = document.getElementById('homeScreen');
  if (home) {
    home.classList.add('hidden');
    home.style.display = 'none';
  }
  const login = document.getElementById('loginScreen');
  if (login) {
    login.classList.add('hidden');
    login.style.display = 'none';
  }

  const connectScreen = document.getElementById('connectScreen');
  const frame = document.getElementById('connectFrame');
  const offlineNotice = document.getElementById('connectOfflineNotice');
  const statusText = document.getElementById('connectStatusText');
  const extLink = document.getElementById('connectExternalLink');

  if (connectScreen) {
    connectScreen.classList.remove('hidden');
    connectScreen.style.display = 'flex';
  }
  if (offlineNotice) offlineNotice.classList.add('hidden');
  if (frame) frame.classList.remove('hidden');
  if (statusText) statusText.textContent = 'Starting Daksh Connect...';

  const host = window.location.hostname === 'localhost' ? 'localhost' : '127.0.0.1';
  let baseUrl = `http://${host}:8002`;
  let launchedOk = false;

  try {
    const res = await fetch('/api/launch-connect', { method: 'POST' });
    if (res.ok) {
      const data = await res.json();
      if (data.url) {
        baseUrl = data.url.startsWith('/')
          ? `${window.location.origin}${data.url}`
          : data.url.replace('127.0.0.1', host);
      }
      launchedOk = !!data.ok;
    }
  } catch (e) {}

  if (!launchedOk) {
    try {
      const ping = await fetch(`${baseUrl}/health`, { mode: 'cors' });
      launchedOk = ping.ok;
    } catch (e) {}
  }

  const cleanBase = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
  let targetUrl = cleanBase;
  try {
    const un = normalizeHandle(currentUsername || currentUser?.username || '');
    const nm = currentUser?.displayName || '';
    const em = currentUser?.email || '';
    const qp = new URLSearchParams();
    if (currentUser && typeof currentUser.getIdToken === 'function') {
      const idToken = await currentUser.getIdToken();
      if (idToken) qp.set('sso_token', idToken);
    } else if (currentUser?.isGuest && currentUser?.uid) {
      qp.set('guest', '1');
      qp.set('uid', currentUser.uid);
    }
    if (un) qp.set('username', un);
    if (nm) qp.set('name', nm);
    if (em) qp.set('email', em);
    const hashStr = qp.toString();
    if (hashStr) targetUrl = `${cleanBase}#${hashStr}`;
  } catch (e) {}

  if (extLink) extLink.href = targetUrl;

  if (launchedOk) {
    if (statusText) statusText.textContent = 'Connected · Live';
    if (frame) frame.src = targetUrl;
  } else {
    if (statusText) statusText.textContent = 'Server offline';
    if (frame) frame.classList.add('hidden');
    if (offlineNotice) offlineNotice.classList.remove('hidden');
  }
}

function returnToDashboardFromConnect() {
  returnToDashboard();
}

function reloadConnectFrame() {
  const frame = document.getElementById('connectFrame');
  if (frame && frame.src) {
    frame.src = frame.src;
  } else {
    openConnectApp();
  }
}

function syncUserToChat(user) {
  if (!user) return;
  const name = user.displayName || user.email?.split('@')[0] || 'Daksh Bugalia';
  const initial = (name[0] || 'D').toUpperCase();
  const avatarUrl = user.photoURL || '';

  const headAvatar = document.getElementById('header-avatar');
  if (headAvatar) {
    if (avatarUrl && !avatarUrl.includes('daksh-logo.png')) {
      headAvatar.innerHTML = `<img src="${avatarUrl}" class="w-full h-full object-cover rounded-full">`;
    } else {
      headAvatar.innerText = initial;
    }
  }
  const headUser = document.getElementById('header-username');
  if (headUser) headUser.innerText = name;

  const sideAvatar = document.getElementById('sidebar-avatar');
  if (sideAvatar) {
    if (avatarUrl && !avatarUrl.includes('daksh-logo.png')) {
      sideAvatar.innerHTML = `<img src="${avatarUrl}" class="w-full h-full object-cover rounded-full">`;
    } else {
      sideAvatar.innerText = initial;
    }
  }
  const sideUser = document.getElementById('sidebar-username');
  if (sideUser) sideUser.innerText = name;

  const mobAvatar = document.getElementById('mobile-sidebar-avatar');
  if (mobAvatar) {
    if (avatarUrl && !avatarUrl.includes('daksh-logo.png')) {
      mobAvatar.innerHTML = `<img src="${avatarUrl}" class="w-full h-full object-cover rounded-xl">`;
    } else {
      mobAvatar.innerText = initial;
    }
  }
  const mobUser = document.getElementById('mobile-sidebar-username');
  if (mobUser) mobUser.innerText = name;

  const sessionObj = {
    id: user.uid || 'usr-active',
    name: name,
    username: currentUsername || user.username || '',
    email: user.email || 'user@workspace.local',
    role: 'Verified Member',
    isOwner: (user.email || '').toLowerCase().includes('dakshbugalia1'),
    photoURL: avatarUrl,
    isGuest: !!user.isGuest
  };

  if (window.currentUser !== undefined) {
    window.currentUser = sessionObj;
  }

  localStorage.setItem('daksh_auth_session', JSON.stringify(sessionObj));
}

// Attach to window so inline onclick handlers can call them
window.openAIChatApp = openAIChatApp;
window.openEduPrepApp = openEduPrepApp;
window.returnToDashboardFromEduPrep = returnToDashboardFromEduPrep;
window.reloadEduPrepFrame = reloadEduPrepFrame;
window.openConnectApp = openConnectApp;
window.returnToDashboardFromConnect = returnToDashboardFromConnect;
window.reloadConnectFrame = reloadConnectFrame;
window.returnToDashboard = returnToDashboard;
window.syncUserToChat = syncUserToChat;

// Menu button to open chat
const openChatMenuBtn = document.getElementById('openChatMenuButton');
if (openChatMenuBtn) {
  openChatMenuBtn.addEventListener('click', () => {
    accountMenu.classList.add('hidden');
    openAIChatApp();
  });
}

// Instant Guest Access button on login screen
const guestBtn = document.getElementById('guestAccessButton');
if (guestBtn) {
  guestBtn.addEventListener('click', () => {
    const guestUser = {
      uid: `guest-${Date.now()}`,
      displayName: 'Daksh Guest',
      email: 'guest@daksh.workspace',
      photoURL: 'daksh-logo.png',
      isGuest: true
    };
    renderUser(guestUser);
  });
}

// Check saved session on startup
document.addEventListener('DOMContentLoaded', () => {
  try {
    const saved = localStorage.getItem('daksh_auth_session');
    if (saved && !currentUser) {
      const parsed = JSON.parse(saved);
      if (parsed && parsed.email) {
        renderUser({
          uid: parsed.id || 'usr-saved',
          displayName: parsed.name,
          username: parsed.username || '',
          email: parsed.email,
          photoURL: parsed.photoURL || '',
          isGuest: !!parsed.isGuest
        });
      }
    }
  } catch (e) {}
});
