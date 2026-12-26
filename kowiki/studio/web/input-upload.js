// Transport only. Roles, formats, parsing and evidence are decided by the host.
import { demoSession, request } from './session.js';

const block = 2 * 1024 ** 2;
export const inputName = file => file.webkitRelativePath || file.name;
export function selectedFiles(files) {
  const list = Array.from(files).filter(file => !file.webkitRelativePath ||
    !['.DS_Store', 'Thumbs.db', 'desktop.ini'].includes(file.name));
  if (!list[0]?.webkitRelativePath) return list;
  // Use the CLI's depth-first order within a folder. Preserve explicit file selections.
  return list.sort((a, b) => {
    const right = inputName(b).split('/');
    for (const [i, part] of inputName(a).split('/').entries()) {
      if (part !== right[i]) return part < right[i] ? -1 : 1;
    }
    return 0;
  });
}

export function base64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = reader.onabort = () => reject(Error('读取文件失败，请重新选择原件'));
    reader.readAsDataURL(file);
  });
}

const transfer = data => request('/api/studio/input', data);
const cancel = upload => transfer({upload, cancel:true}).catch(() => {});

export async function inputData(file, stage = false) {
  if (demoSession() || (!stage && file.size <= block)) return base64(file);
  let upload, offset = 0;
  try {
    do {
      const end = Math.min(offset + block, file.size);
      const data = await base64(file.slice(offset, end));
      const receipt = await transfer({upload, offset, data, final:end === file.size});
      upload = receipt.upload;
      if (!upload || receipt.offset !== end) throw Error('资料传输不完整，请重试');
      offset = end;
    } while (offset < file.size);
    return {upload, size:file.size};
  } catch (err) {
    if (upload) await cancel(upload);
    throw err;
  }
}

// Bound the inline portion of one request even for thousands of small attachments.
export async function inputRows(files, paths) {
  const rows = [];
  let inline = 0;
  try {
    for (const file of files) {
      const data = await inputData(file, inline + file.size > 2 * block);
      if (typeof data === 'string') inline += file.size;
      rows.push(paths ? {path:paths[rows.length], data} : {name:inputName(file), data});
    }
    return rows;
  } catch (err) {
    for (const {data} of rows) if (data.upload) await cancel(data.upload);
    throw err;
  }
}
