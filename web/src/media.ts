type LoadedImage = {
  source: CanvasImageSource;
  width: number;
  height: number;
  cleanup: () => void;
};

const JPEG_QUALITY = 0.82;
const TARGET_SAMPLE_RATE = 16000;

function safeMaxDim(maxDim: number): number {
  return Number.isFinite(maxDim) && maxDim > 0 ? maxDim : 1024;
}

function scaledSize(width: number, height: number, maxDim: number): { width: number; height: number } {
  const limit = safeMaxDim(maxDim);
  const scale = Math.min(1, limit / Math.max(width, height));
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

function drawToDataUrl(
  source: CanvasImageSource,
  width: number,
  height: number,
  maxDim: number,
): string {
  const target = scaledSize(width, height, maxDim);
  const canvas = document.createElement('canvas');
  canvas.width = target.width;
  canvas.height = target.height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Could not read image.');
  // JPEG has no alpha channel. A white base keeps transparent PNGs readable.
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, target.width, target.height);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source, 0, 0, target.width, target.height);
  const dataUrl = canvas.toDataURL('image/jpeg', JPEG_QUALITY);
  if (!dataUrl.startsWith('data:image/')) throw new Error('Could not read image.');
  return dataUrl;
}

async function loadImageBlob(blob: Blob): Promise<LoadedImage> {
  if (typeof createImageBitmap === 'function') {
    try {
      const bitmap = await createImageBitmap(blob);
      if (bitmap.width > 0 && bitmap.height > 0) {
        return {
          source: bitmap,
          width: bitmap.width,
          height: bitmap.height,
          cleanup: () => {
            if (typeof bitmap.close === 'function') bitmap.close();
          },
        };
      }
      if (typeof bitmap.close === 'function') bitmap.close();
    } catch {
      // Fall through to the <img> blob URL path.
    }
  }

  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error('Could not read image.'));
      element.src = url;
    });
    const width = img.naturalWidth || img.width;
    const height = img.naturalHeight || img.height;
    if (width <= 0 || height <= 0) throw new Error('Could not read image.');
    return {
      source: img,
      width,
      height,
      cleanup: () => {
        URL.revokeObjectURL(url);
      },
    };
  } catch (error) {
    URL.revokeObjectURL(url);
    if (error instanceof Error && error.message === 'Could not read image.') throw error;
    throw new Error('Could not read image.');
  }
}

async function blobToDataUrl(blob: Blob, maxDim: number): Promise<string> {
  let loaded: LoadedImage | null = null;
  try {
    loaded = await loadImageBlob(blob);
    return drawToDataUrl(loaded.source, loaded.width, loaded.height, maxDim);
  } catch {
    throw new Error('Could not read image.');
  } finally {
    if (loaded) loaded.cleanup();
  }
}

export async function imageFileToDataUrl(file: File, maxDim = 1024): Promise<string> {
  return blobToDataUrl(file, maxDim);
}

export async function imageUrlToDataUrl(url: string, maxDim = 1024): Promise<string> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new Error('Could not read image.');
  }
  if (!response.ok) throw new Error('Could not read image.');
  let blob: Blob;
  try {
    blob = await response.blob();
  } catch {
    throw new Error('Could not read image.');
  }
  return blobToDataUrl(blob, maxDim);
}

export function captureVideoFrame(video: HTMLVideoElement, maxDim = 1024): string {
  const width = video.videoWidth;
  const height = video.videoHeight;
  if (!width || !height) throw new Error('Camera is not ready.');
  const target = scaledSize(width, height, maxDim);
  const canvas = document.createElement('canvas');
  canvas.width = target.width;
  canvas.height = target.height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Camera is not ready.');
  ctx.drawImage(video, 0, 0, target.width, target.height);
  return canvas.toDataURL('image/jpeg', JPEG_QUALITY);
}

function writeAscii(view: DataView, offset: number, text: string): void {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}

function encodeWavBlob(samples: Float32Array, sampleRate: number): Blob {
  const bytesPerSample = 2;
  const dataSize = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  writeAscii(view, 0, 'RIFF');
  view.setUint32(4, 36 + dataSize, true);
  writeAscii(view, 8, 'WAVE');
  writeAscii(view, 12, 'fmt ');
  view.setUint32(16, 16, true); // fmt chunk size
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * bytesPerSample, true); // byte rate
  view.setUint16(32, bytesPerSample, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeAscii(view, 36, 'data');
  view.setUint32(40, dataSize, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i += 1) {
    let sample = samples[i];
    if (!Number.isFinite(sample)) sample = 0;
    sample = Math.max(-1, Math.min(1, sample));
    const int16 = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff);
    view.setInt16(offset, int16, true);
    offset += bytesPerSample;
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

export async function encodeWav16k(blob: Blob): Promise<Blob> {
  const Ctor: typeof AudioContext | undefined =
    typeof AudioContext !== 'undefined'
      ? AudioContext
      : (globalThis as typeof globalThis & { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext;
  if (!Ctor) throw new Error('Could not encode audio.');

  let ctx: AudioContext | null = null;
  try {
    ctx = new Ctor();
    const bytes = await blob.arrayBuffer();
    if (bytes.byteLength === 0) throw new Error('Could not encode audio.');
    const decoded = await ctx.decodeAudioData(bytes);
    const channels = decoded.numberOfChannels;
    const length = decoded.length;
    if (channels === 0 || length === 0) throw new Error('Could not encode audio.');

    const mono = new Float32Array(length);
    for (let ch = 0; ch < channels; ch += 1) {
      const data = decoded.getChannelData(ch);
      for (let i = 0; i < length; i += 1) {
        mono[i] += data[i];
      }
    }
    if (channels > 1) {
      for (let i = 0; i < length; i += 1) mono[i] /= channels;
    }

    const sourceRate = decoded.sampleRate;
    if (!Number.isFinite(sourceRate) || sourceRate <= 0) {
      throw new Error('Could not encode audio.');
    }

    let output: Float32Array;
    if (sourceRate === TARGET_SAMPLE_RATE) {
      output = mono;
    } else {
      const outLength = Math.max(1, Math.round((length / sourceRate) * TARGET_SAMPLE_RATE));
      output = new Float32Array(outLength);
      const ratio = sourceRate / TARGET_SAMPLE_RATE;
      for (let i = 0; i < outLength; i += 1) {
        const srcPos = i * ratio;
        const i0 = Math.floor(srcPos);
        const frac = srcPos - i0;
        const s0 = mono[Math.min(i0, length - 1)] ?? 0;
        const s1 = mono[Math.min(i0 + 1, length - 1)] ?? 0;
        output[i] = s0 + (s1 - s0) * frac;
      }
    }
    if (output.length === 0) throw new Error('Could not encode audio.');
    const wav = encodeWavBlob(output, TARGET_SAMPLE_RATE);
    if (wav.size === 0) throw new Error('Could not encode audio.');
    return wav;
  } catch {
    throw new Error('Could not encode audio.');
  } finally {
    if (ctx) {
      try {
        await ctx.close();
      } catch {
        // Ignore close errors.
      }
    }
  }
}
