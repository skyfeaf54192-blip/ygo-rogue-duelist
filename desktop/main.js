// PC app: a window on the web edition, served from the app's own files (resources/game). Saves stay in the app's
// profile (%APPDATA%\YGO Rogue Duelist Synchro), tied to the fixed port below.
const { app, BrowserWindow, shell, dialog } = require('electron');
const path = require('node:path');
const { serve } = require('./server');

const PORTS = [47913, 47914, 47915];
const GAME = app.isPackaged ? path.join(process.resourcesPath, 'game') : path.join(__dirname, 'game');

if (!app.requestSingleInstanceLock()) app.quit();

let win = null;
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });

app.whenReady().then(async () => {
  let started;
  try { started = await serve(GAME, PORTS); }
  catch (error) {
    dialog.showErrorBox('YGO Rogue Duelist', `Le jeu n'a pas pu démarrer : les ports ${PORTS.join(', ')} sont occupés.\n\n${error.message}`);
    app.quit(); return;
  }
  const origin = `http://127.0.0.1:${started.port}`;
  win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 800, minHeight: 500, backgroundColor: '#081923', autoHideMenuBar: true,
    title: 'YGO Rogue Duelist (Synchro)', icon: path.join(GAME, 'icon-512.png'),
    webPreferences: { contextIsolation: true, sandbox: true },
  });
  // Links to other sites (Discord, itch.io, GitHub) open in the normal browser, never inside the game window.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url) && !url.startsWith(origin)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith(origin)) { event.preventDefault(); if (/^https?:/i.test(url)) shell.openExternal(url); }
  });
  win.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && input.key === 'F11') { win.setFullScreen(!win.isFullScreen()); event.preventDefault(); }
  });
  win.on('closed', () => { win = null; });
  win.loadURL(origin + '/');
});

app.on('window-all-closed', () => app.quit());
