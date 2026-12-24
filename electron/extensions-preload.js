// 控制面板只可管理主进程登记的扩展。
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('extensionManager', {
  list: () => ipcRenderer.invoke('extensions:manage', 'list'),
  manage: (action, id) => ipcRenderer.invoke('extensions:manage', action, id),
  onProgress: callback => { ipcRenderer.on('extensions:progress', (_, id, percent) => callback(id, percent)); },
});
