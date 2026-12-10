/* window.MediaApp for the pages of the server, as the Android app gives it (MainActivity.Bridge): the pages use it to
   open the app's settings, mark the Music tab while music plays and show the battery while a book is read. */
'use strict';
const { contextBridge, ipcRenderer } = require('electron');

const api = {
  openSettings: () => ipcRenderer.send('page:openSettings'),
  isTv: () => false,
  desktop: () => true,
  playing: on => ipcRenderer.send('page:playing', !!on),
  keyboard: () => {},
  screen: () => '{}',
  version: () => ipcRenderer.sendSync('page:version'),
  exitFullScreen: () => ipcRenderer.send('page:exitFullScreen'),
};
// a laptop's battery (Linux: /sys/class/power_supply); elsewhere the page asks the browser (navigator.getBattery)
if (process.platform === 'linux') api.battery = () => ipcRenderer.sendSync('page:battery');

contextBridge.exposeInMainWorld('MediaApp', api);
