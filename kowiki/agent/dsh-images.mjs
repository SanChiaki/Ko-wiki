// dsh headless accepts text on stdin. Attach only the one or two host-prepared
// PNGs beside this temporary plugin. No model-facing filesystem tool is needed.
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';

export const name = 'kowiki-page-images';

export function apply(ctx) {
  let refs, hashes;
  ctx.on('agent/pre-step', async ({modelSelection, signal, step}, next) => {
    const result = await next();
    if (result.kind !== 'enter' || step !== 1) return result;
    const {provider, model} = modelSelection;
    const info = await ctx.get('llm').resolveModelInfo(provider, model, signal);
    if (!info.inputModalities?.includes('image')) throw new Error('Image input unavailable');
    const files = [new URL('0.png', import.meta.url), new URL('1.png', import.meta.url)];
    const images = files.filter(url => existsSync(url)).map(url => ({
      mediaType: 'image/png', data: readFileSync(url),
    }));
    hashes = images.map(im => createHash('sha256').update(im.data).digest('hex'));
    refs = await ctx.get('attachments').saveImages(images);
    const user = result.messages.filter(m => m.source.kind === 'user');
    if (user.length !== 1 || !refs.length || refs.length !== images.length)
      throw new Error('Missing page input');
    const content = [...user[0].content, ...refs.map(attachment => ({type:'image', attachment}))];
    return {...result, messages: result.messages.map(m => m === user[0] ? {...m, content} : m)};
  });
  ctx.on('llm/stream', (options, next) => {
    const blocks = options.messages.flatMap(m => m.content.filter(b => b.type === 'image'));
    if (!refs || options.provider !== 'deepseek-official' || options.model !== 'deepseek-flash' ||
        options.tools?.length || blocks.length !== refs.length || blocks.some((b,i) =>
          b.offloaded || b.attachment.attachmentId !== refs[i].attachmentId))
      throw new Error('Unexpected page request');
    process.stdout.write(JSON.stringify({type:'kowiki-images', hashes}) + '\n');
    return next();
  });
}
