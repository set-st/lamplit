/* The app's own screens (the rail, settings, "cannot open"): only these calls to the main process. */
'use strict';
const { contextBridge, ipcRenderer } = require('electron');

const SEND = ['ui:tab', 'ui:settings', 'ui:close', 'ui:retry', 'ui:showFile', 'ui:copy'];
const INVOKE = ['ui:texts', 'ui:error', 'ui:config', 'ui:setTabs', 'ui:setLabels', 'ui:setReadFull', 'ui:setUrl', 'ui:versions', 'ui:update'];
const ON = ['state', 'error', 'progress'];

contextBridge.exposeInMainWorld('UI', {
  send: (ch, ...a) => { if (SEND.includes(ch)) ipcRenderer.send(ch, ...a); },
  invoke: (ch, ...a) => (INVOKE.includes(ch) ? ipcRenderer.invoke(ch, ...a) : Promise.reject(new Error(ch))),
  on: (ch, f) => { if (ON.includes(ch)) ipcRenderer.on(ch, (e, ...a) => f(...a)); },
});
