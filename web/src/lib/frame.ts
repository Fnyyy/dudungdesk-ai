// Binary frame header for /ws/screen (contract 3.2): 10 bytes, big-endian.
//   u8 version | u8 format (0 jpeg, 1 webp) | u16 width | u16 height | u32 seq | payload
export const HEADER_SIZE = 10;

export interface ParsedFrame {
  version: number;
  format: 0 | 1;
  width: number;
  height: number;
  seq: number;
  payload: Uint8Array;
}

export function parseFrame(buf: ArrayBuffer): ParsedFrame | null {
  if (buf.byteLength <= HEADER_SIZE) return null;
  const dv = new DataView(buf);
  const version = dv.getUint8(0);
  const format = dv.getUint8(1);
  if (version !== 1 || (format !== 0 && format !== 1)) return null;
  return {
    version,
    format,
    width: dv.getUint16(2, false),
    height: dv.getUint16(4, false),
    seq: dv.getUint32(6, false),
    payload: new Uint8Array(buf, HEADER_SIZE),
  };
}

export const mimeOf = (f: 0 | 1): string => (f === 0 ? "image/jpeg" : "image/webp");
