// 只传递系统文件选择框给出的文件。网页不能指定可执行文件、命令或工程路径。
const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('filmcraft', {
  status: () => ipcRenderer.invoke('filmcraft:status'),
  locate: () => ipcRenderer.invoke('filmcraft:locate'),
  download: () => ipcRenderer.invoke('filmcraft:download'),
  create: (file, markers) => ipcRenderer.invoke('filmcraft:create', webUtils.getPathForFile(file), markers),
  reveal: () => ipcRenderer.invoke('filmcraft:reveal'),
});
